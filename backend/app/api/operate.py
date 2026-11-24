"""Suppliers, Etsy shops, orders, customer service, marketing, finance and analysis."""
import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Query, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.errors import AppError, Blocked
from ..core.security import decrypt_json
from ..models import (
    Campaign,
    ContentItem,
    CustomerCase,
    FeeRule,
    Fulfillment,
    FxRate,
    LedgerEntry,
    Listing,
    ListingStat,
    Order,
    Product,
    Recommendation,
    Shop,
    SupplierItem,
    utcnow,
)
from ..services import analyst, engagement, finance, guard, jobs, opportunities, orders, studio
from ..services import settings as S
from ..services.etsy import client as etsy
from ..services.listings import _csv_safe, full_description
from ..services.platform import audit, read_asset
from ..services.suppliers.adapters import REGISTRY, get_adapter
from .deps import Db, Operator, Owner, Viewer, get_or_404, row

api = APIRouter()


# ---- suppliers -----------------------------------------------------------------------------------
@api.get("/suppliers")
def suppliers(db: Db, user: Viewer, product_type: str = ""):
    env = S.workspace(db)
    st = select(SupplierItem).where(SupplierItem.environment == env)
    if product_type:
        st = st.where(SupplierItem.product_type == product_type)
    return {"items": [row(i) for i in db.scalars(st.order_by(SupplierItem.updated_at.desc()).limit(300))],
            "adapters": [{"name": n, "verification": a.verification, "manual_steps": a.manual_steps} for n, a in REGISTRY.items()],
            "environment": env}


@api.get("/suppliers/compare")
def compare(db: Db, user: Viewer, product_type: str):
    return jsonable_encoder(opportunities.compare_suppliers(db, S.workspace(db), product_type, S.load(db, S.Preferences).target_countries))


@api.get("/suppliers/{name}/search")
def supplier_search(name: str, db: Db, user: Viewer, q: str = Query(min_length=2)):
    return get_adapter(db, name, S.workspace(db)).search(q)


class ImportOffers(BaseModel):
    external_id: str = Field(max_length=120)
    product_type: str = Field(max_length=40)
    country: str = Field("US", min_length=2, max_length=2)


@api.post("/suppliers/{name}/offers")
def import_offers(name: str, body: ImportOffers, db: Db, user: Operator):
    env = S.workspace(db)
    ad = get_adapter(db, name, env)
    n = 0
    for o in ad.offers(body.external_id, body.country.upper()):
        i = db.scalar(select(SupplierItem).where(SupplierItem.environment == env, SupplierItem.provider == name,
                                                 SupplierItem.external_id == o.external_id, SupplierItem.variant == o.variant))
        if i is None:
            i = SupplierItem(environment=env, provider=name, external_id=o.external_id, variant=o.variant, title=o.title)
            db.add(i)
        keep_cost = i.production_cost if o.production_cost is None else o.production_cost
        i.title, i.print_provider, i.currency, i.production_cost, i.product_type = o.title[:255], o.print_provider, o.currency, keep_cost, body.product_type
        i.shipping_cost = o.shipping_cost if o.shipping_cost is not None else i.shipping_cost
        i.regions, i.delivery_days_min, i.delivery_days_max, i.in_stock, i.specs = o.regions, o.days_min, o.days_max, o.in_stock, o.specs
        i.nature, i.source, i.retrieved_at = ("simulated" if env == "simulation" else "observed"), f"{name} API ({body.country})", utcnow()
        n += 1
    audit(db, "supplier", "import_offers", actor=user.email, summary=f"{name} {body.external_id}: {n}")
    db.commit()
    return {"imported": n}


class OfferIn(BaseModel):
    provider: str = Field(min_length=2, max_length=40)
    external_id: str = Field("manual", max_length=120)
    variant: str = Field("", max_length=120)
    product_type: str = Field(max_length=40)
    title: str = Field(min_length=2, max_length=255)
    print_provider: str = Field("", max_length=120)
    currency: str = Field("USD", pattern="^(USD|EUR|GBP|MAD)$")
    production_cost: Decimal | None = Field(None, ge=0)
    shipping_cost: Decimal | None = Field(None, ge=0)
    regions: list[str] = Field(default=[], max_length=60)
    delivery_days_min: int | None = Field(None, ge=0, le=120)
    delivery_days_max: int | None = Field(None, ge=0, le=120)
    in_stock: bool | None = None
    reliability: Decimal | None = Field(None, ge=0, le=100)
    reliability_source: str = Field("", max_length=200)
    source: str = Field("Entered by you", max_length=120)


@api.put("/suppliers/offer")
def put_offer(body: OfferIn, db: Db, user: Operator):
    if body.reliability is not None and not body.reliability_source.strip():
        raise AppError("source_required", "State where the reliability figure comes from")
    env = S.workspace(db)
    i = db.scalar(select(SupplierItem).where(SupplierItem.environment == env, SupplierItem.provider == body.provider.lower(),
                                             SupplierItem.external_id == body.external_id, SupplierItem.variant == body.variant))
    if i is None:
        i = SupplierItem(environment=env)
        db.add(i)
    for k, v in body.model_dump().items():
        setattr(i, k, v)
    i.provider, i.nature, i.retrieved_at = body.provider.lower(), "simulated" if env == "simulation" else "observed", utcnow()
    db.flush()
    audit(db, "supplier", "offer", actor=user.email, entity=i, summary=i.title)
    db.commit()
    return row(i)


@api.delete("/suppliers/offer/{iid}")
def del_offer(iid: str, db: Db, user: Operator):
    db.delete(get_or_404(db, SupplierItem, iid))
    db.commit()
    return {"ok": True}


class SupplierProduct(BaseModel):
    offer_id: str
    variant_ids: list[int] = Field(default=[], max_length=100)


@api.post("/products/{pid}/supplier-product")
def supplier_product(pid: str, body: SupplierProduct, db: Db, user: Operator):
    """Creates an unpublished product at the supplier from the approved design."""
    p = get_or_404(db, Product, pid)
    item = get_or_404(db, SupplierItem, body.offer_id)
    if item.environment != p.environment:
        raise AppError("environment", "Offer and product belong to different workspaces")
    v = studio.approved_version(db, p)
    if v is None:
        raise AppError("design_required", "Approve a design first")
    if v.simulated and p.environment == "live":
        raise Blocked("simulated", "Simulated designs cannot be sent to a supplier")
    guard.authorize(db, "supplier.create_product", environment=p.environment, actor=user.email)
    ad = get_adapter(db, item.provider, p.environment)
    variants = body.variant_ids or [x["id"] for x in item.specs.get("variants", [])][:50] or [1]
    li = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status.in_(("approved", "etsy_draft", "published"))).limit(1))
    req = {"external_id": item.external_id, "title": p.name, "description": full_description(li) if li else p.name,
           "variant_ids": variants, "price_cents": int((p.price or Decimal(20)) * 100)}
    art, iid = read_asset(v.asset), item.id
    res = guard.once(db, f"supplier:product:{p.id}:{iid}:{v.id}", "supplier.create_product", lambda: ad.create_product(req, art))
    p = db.get(Product, pid)
    item = db.get(SupplierItem, iid)
    p.supplier, p.supplier_ref = item.provider, {**p.supplier_ref, **res, "offer_id": item.id, "print_spec": item.specs.get("print_spec")}
    if res.get("production_cost"):
        p.production_cost, p.cost_nature, p.cost_source = Decimal(res["production_cost"]), "actual", f"{item.provider} API"
    if item.shipping_cost is not None:
        p.shipping_cost = finance.convert(db, item.shipping_cost, item.currency, p.currency)
    audit(db, "supplier", "create_product", actor=user.email, entity=p, summary=f"{item.provider} {res.get('product_id')}")
    db.commit()
    return row(p)


@api.post("/products/{pid}/supplier-mockups")
def supplier_mockups(pid: str, db: Db, user: Operator):
    """Imports the supplier's own mockups for this product (the preferred listing images)."""
    from ..services.http import request
    from ..services.platform import validate_upload_image
    p = get_or_404(db, Product, pid)
    if p.environment != "live" or not p.supplier_ref.get("product_id"):
        raise AppError("not_linked", "Create the supplier product in the live workspace first")
    urls = get_adapter(db, p.supplier, "live").mockups(p.supplier_ref)
    n = 0
    for u in urls[:8]:
        if not u.startswith("https://images-api.printify.com/") and not u.startswith("https://images.printify.com/"):
            continue  # only fetch from the supplier's own image hosts
        mime, data = validate_upload_image(request("Printify", "GET", u).content)
        studio.add_image(db, p, data, "supplier_mockup", f"Supplier mockup {n + 1}", mime=mime, rights=True, version=studio.approved_version(db, p))
        n += 1
    audit(db, "mockup", "supplier_import", actor=user.email, entity=p, summary=f"{n} images")
    db.commit()
    return {"imported": n}


# ---- Etsy shops ----------------------------------------------------------------------------------
@api.get("/shops")
def shops(db: Db, user: Viewer):
    return [row(s) for s in db.scalars(select(Shop).order_by(Shop.created_at))]


@api.post("/shops/connect")
def connect(db: Db, user: Owner):
    url = etsy.start_oauth(db, user.id)
    db.commit()
    return {"url": url}


class Callback(BaseModel):
    url: str = Field(min_length=10, max_length=4000)


@api.post("/shops/callback")
def callback(body: Callback, db: Db, user: Owner):
    s = etsy.finish_oauth(db, user.id, body.url)
    audit(db, "etsy", "connect", actor=user.email, entity=s, summary=s.name)
    db.commit()
    return row(s)


@api.get("/shops/{sid}/options")
def shop_options(sid: str, db: Db, user: Operator):
    return etsy.EtsyClient(db, get_or_404(db, Shop, sid)).setup_options()


class ShopConfig(BaseModel):
    shipping_profile_id: int | None = None
    readiness_state_id: int | None = None
    return_policy_id: int | None = None
    production_partner_id: int | None = None


@api.put("/shops/{sid}/config")
def shop_config(sid: str, body: ShopConfig, db: Db, user: Operator):
    s = get_or_404(db, Shop, sid)
    s.config = {**s.config, **body.model_dump(exclude_unset=True)}
    audit(db, "etsy", "shop_config", actor=user.email, entity=s, summary=s.name)
    db.commit()
    return row(s)


@api.delete("/shops/{sid}")
def disconnect(sid: str, db: Db, user: Owner):
    s = get_or_404(db, Shop, sid)
    s.token, s.status = "", "disconnected"
    audit(db, "etsy", "disconnect", actor=user.email, entity=s, summary=s.name)
    db.commit()
    return {"ok": True}


@api.get("/shops/{sid}/listings")
def shop_listings(sid: str, db: Db, user: Viewer, state: str = Query("active", pattern="^(active|inactive|draft|expired|sold_out)$")):
    rows = etsy.EtsyClient(db, get_or_404(db, Shop, sid)).listings(state)
    return [{k: x.get(k) for k in ("listing_id", "title", "state", "quantity", "price", "url", "views", "num_favorers", "tags")} for x in rows]


# ---- orders --------------------------------------------------------------------------------------
def order_view(db, o: Order, full: bool = False) -> dict:
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id))
    d = row(o, items=[row(i) for i in o.items], fulfillment=row(f) if f else None)
    if full and o.buyer:
        d["address"] = decrypt_json(o.buyer)
    return d


@api.get("/orders")
def list_orders(db: Db, user: Viewer, status: str = "", q: str = "", limit: int = Query(100, le=300), offset: int = 0):
    st = select(Order).where(Order.environment == S.workspace(db))
    if status == "open":
        st = st.where(Order.status.in_(("new", "ready", "needs_attention")))
    elif status:
        st = st.where(Order.status == status)
    if q:
        st = st.where(Order.external_id.contains(q, autoescape=True))
    return [order_view(db, o) for o in db.scalars(st.order_by(Order.ordered_at.desc()).limit(limit).offset(offset))]


@api.get("/orders/{oid}")
def one_order(oid: str, db: Db, user: Operator):
    return order_view(db, get_or_404(db, Order, oid), full=True)


class SimOrders(BaseModel):
    count: int = Field(5, ge=1, le=100)
    days: int = Field(30, ge=1, le=180)


@api.post("/orders/simulate")
def sim_orders(body: SimOrders, db: Db, user: Operator):
    n = len(orders.simulate_orders(db, body.count, body.days))
    db.commit()
    return {"created": n}


@api.post("/orders/sync")
def sync_orders(db: Db, user: Operator):
    return row(jobs.enqueue(db, "orders.sync", {}, dedupe="manual:orders.sync"))


class Link(BaseModel):
    item_id: str
    product_id: str


@api.post("/orders/{oid}/link")
def link_item(oid: str, body: Link, db: Db, user: Operator):
    o = get_or_404(db, Order, oid)
    p = get_or_404(db, Product, body.product_id)
    it = next((i for i in o.items if i.id == body.item_id), None)
    if it is None or p.environment != o.environment:
        raise AppError("bad_link", "Item or product not valid for this order")
    it.sku = p.sku
    orders.process(db, o)
    audit(db, "order", "link_item", actor=user.email, entity=o, summary=f"{it.title} → {p.name}")
    db.commit()
    return order_view(db, o, True)


class Ack(BaseModel):
    code: str


@api.post("/orders/{oid}/acknowledge")
def ack_issue(oid: str, body: Ack, db: Db, user: Operator):
    if body.code in ("address_incomplete", "address_missing", "unknown_product", "no_supplier", "no_supplier_product", "variant_unmapped"):
        raise AppError("not_waivable", "This problem must be fixed, not acknowledged")
    o = get_or_404(db, Order, oid)
    o.issues = [{**i, "acknowledged": True} if i["code"] == body.code else i for i in o.issues]
    audit(db, "order", "acknowledge", actor=user.email, entity=o, summary=body.code)
    db.commit()
    return order_view(db, o, True)


@api.post("/orders/{oid}/prepare")
def prepare(oid: str, db: Db, user: Operator):
    o = get_or_404(db, Order, oid)
    orders.prepare(db, o, user.email)
    db.commit()
    return order_view(db, o, True)


class SubmitIn(BaseModel):
    confirm: bool = False


@api.post("/orders/{oid}/submit")
def submit(oid: str, body: SubmitIn, db: Db, user: Operator):
    o = get_or_404(db, Order, oid)
    if not body.confirm:
        f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id))
        raise Blocked("confirm_spend", f"This orders production at {f.provider if f else 'the supplier'} for "
                      f"{f.cost if f else '?'} {f.currency if f else ''}. Confirm to continue.")
    orders.submit(db, o, user.email)
    return order_view(db, db.get(Order, oid), True)


@api.post("/orders/{oid}/tracking")
def tracking(oid: str, db: Db, user: Operator):
    return order_view(db, orders.refresh_tracking(db, get_or_404(db, Order, oid), user.email), True)


class Manual(BaseModel):
    status: str = Field(pattern="^(shipped|delivered|cancelled|needs_attention)$")
    tracking_code: str = Field("", max_length=80)
    carrier: str = Field("", max_length=60)
    cost: Decimal | None = Field(None, ge=0)


@api.post("/orders/{oid}/manual")
def manual(oid: str, body: Manual, db: Db, user: Operator):
    """Records something done outside the application. It does not contact Etsy or a supplier."""
    o = get_or_404(db, Order, oid)
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id))
    if body.status == "cancelled" and f and f.status in guard.COMMITTED:
        raise AppError("in_production", "Cancel at the supplier first, then refresh tracking")
    o.status = body.status
    o.tracking_code, o.tracking_carrier = body.tracking_code or o.tracking_code, body.carrier or o.tracking_carrier
    if body.status == "shipped":
        o.shipped_at = o.shipped_at or utcnow()
    if body.cost is not None:
        if f is None:
            f = Fulfillment(order_id=o.id, provider="manual", status="submitted", submitted_at=utcnow(), approved_by=user.email)
            db.add(f)
        elif f.external_id:
            raise AppError("has_invoice", "This order's cost comes from the supplier")
        f.cost, f.currency, f.cost_nature = body.cost, o.currency, "actual"
        f.status = body.status if body.status in ("shipped", "delivered") else f.status
        db.flush()
    orders.compute_profit(db, o)
    orders.record_ledger(db, o)
    audit(db, "order", "manual_update", actor=user.email, entity=o, summary=body.status)
    db.commit()
    return order_view(db, o, True)


@api.post("/orders/{oid}/sync-tracking")
def sync_tracking(oid: str, db: Db, user: Operator):
    o = get_or_404(db, Order, oid)
    orders.sync_tracking(db, o, user.email)
    return order_view(db, o, True)


class ResolveFul(BaseModel):
    outcome: str = Field(pattern="^(submitted|not_submitted)$")
    external_id: str = Field("", max_length=80)


@api.post("/orders/{oid}/resolve")
def resolve_ful(oid: str, body: ResolveFul, db: Db, user: Owner):
    """After checking the supplier's dashboard, states what really happened to an ambiguous submission."""
    o = get_or_404(db, Order, oid)
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id).with_for_update())
    if f is None or f.status not in ("unknown", "submitting"):
        raise AppError("not_ambiguous", "This fulfilment does not need resolving")
    if body.outcome == "submitted":
        if not body.external_id:
            raise AppError("id_required", "Enter the supplier's order id")
        f.status, f.external_id, f.error, o.status = "submitted", body.external_id, "", "in_production"
    else:
        from ..models import IdempotencyKey
        ref = orders.reference(o)
        for k in db.scalars(select(IdempotencyKey).where(IdempotencyKey.key.in_(
                (f"supplier:draft:{f.provider}:{ref}", f"supplier:confirm:{f.provider}:{ref}")), IdempotencyKey.status.in_(("pending", "unknown")))):
            k.status = "failed"
        f.status, f.submitted_at, o.status = "prepared", None, "ready"
    audit(db, "order", "resolve_fulfillment", actor=user.email, entity=o, summary=f"{body.outcome} {body.external_id}")
    db.commit()
    return order_view(db, o, True)


# ---- customer service ----------------------------------------------------------------------------
class CaseIn(BaseModel):
    category: str
    customer_message: str = Field(min_length=2, max_length=6000)
    order_id: str | None = None


@api.get("/cases")
def cases(db: Db, user: Viewer, status: str = ""):
    st = select(CustomerCase)
    if status:
        st = st.where(CustomerCase.status == status)
    out = []
    for c in db.scalars(st.order_by(CustomerCase.created_at.desc()).limit(200)):
        o = db.get(Order, c.order_id) if c.order_id else None
        out.append(row(c, order_number=o.external_id if o else None))
    return {"cases": out, "categories": engagement.CS_CATEGORIES}


@api.post("/cases")
def add_case(body: CaseIn, db: Db, user: Operator):
    if body.category not in engagement.CS_CATEGORIES:
        raise AppError("bad_category", "Unknown category")
    if body.order_id:
        get_or_404(db, Order, body.order_id)
    c = CustomerCase(**body.model_dump())
    db.add(c)
    db.flush()
    audit(db, "customer_service", "open", actor=user.email, entity=c, summary=c.category)
    db.commit()
    return row(c)


class DraftIn(BaseModel):
    use_ai: bool = True
    confirmed: bool = False


@api.post("/cases/{cid}/draft")
def draft_case(cid: str, body: DraftIn, db: Db, user: Operator):
    c = engagement.draft_reply(db, get_or_404(db, CustomerCase, cid), body.use_ai, body.confirmed)
    db.commit()
    return row(c)


class CaseEdit(BaseModel):
    draft: str | None = Field(None, max_length=6000)
    status: str | None = Field(None, pattern="^(drafted|approved|sent_manually|closed)$")


@api.patch("/cases/{cid}")
def edit_case(cid: str, body: CaseEdit, db: Db, user: Operator):
    c = get_or_404(db, CustomerCase, cid)
    if body.draft is not None:
        c.draft = body.draft
        c.warnings = engagement.check_reply(body.draft, engagement.case_facts(db, c))
        if c.status in ("approved", "open"):
            c.status = "drafted"
    if body.status == "approved":
        c.approved_by = user.email
    if body.status == "sent_manually" and c.status != "approved":
        raise AppError("approve_first", "Approve the reply before marking it as sent")
    if body.status:
        c.status = body.status
    audit(db, "customer_service", body.status or "edit", actor=user.email, entity=c)
    db.commit()
    return row(c)


# ---- marketing -----------------------------------------------------------------------------------
class CampaignIn(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    kind: str = Field("launch", pattern="^(launch|seasonal|discount|evergreen)$")
    starts_on: date | None = None
    ends_on: date | None = None
    budget: Decimal = Field(Decimal(0), ge=0)
    brief: str = Field("", max_length=3000)


@api.get("/campaigns")
def campaigns(db: Db, user: Viewer):
    return {"campaigns": [row(c, items=[row(i) for i in db.scalars(select(ContentItem).where(ContentItem.campaign_id == c.id)
                                                                     .order_by(ContentItem.scheduled_for))],
                              performance=engagement.campaign_performance(c))
                          for c in db.scalars(select(Campaign).order_by(Campaign.created_at.desc()).limit(100))],
            "calendar": engagement.seasonal_calendar(date.today()), "channels": engagement.CHANNELS}


@api.post("/campaigns")
def add_campaign(body: CampaignIn, db: Db, user: Operator):
    lim = S.load(db, S.Automation).ad_monthly_limit
    if body.budget > lim:
        raise Blocked("ad_limit", f"Budget {body.budget} exceeds your monthly advertising limit of {lim}.")
    c = Campaign(**body.model_dump(), metrics={})
    db.add(c)
    db.flush()
    audit(db, "marketing", "campaign", actor=user.email, entity=c, summary=c.name)
    db.commit()
    return row(c)


class ContentGen(BaseModel):
    product_ids: list[str] = Field(min_length=1, max_length=10)
    channels: list[str] = Field(min_length=1, max_length=6)
    use_ai: bool = True
    confirmed: bool = False


@api.post("/campaigns/{cid}/generate")
def gen_content(cid: str, body: ContentGen, db: Db, user: Operator):
    out = engagement.generate_content(db, get_or_404(db, Campaign, cid), body.product_ids, body.channels, body.use_ai, body.confirmed)
    db.commit()
    return [row(i) for i in out]


@api.put("/campaigns/{cid}/metrics")
def metrics(cid: str, body: dict[str, Decimal], db: Db, user: Operator):
    c = get_or_404(db, Campaign, cid)
    c.metrics = {k: float(v) for k, v in body.items() if k in ("impressions", "clicks", "saves", "orders", "revenue", "spend")}
    audit(db, "marketing", "metrics", actor=user.email, entity=c, summary=c.name)
    db.commit()
    return row(c, performance=engagement.campaign_performance(c))


class ContentEdit(BaseModel):
    title: str | None = Field(None, max_length=255)
    body: str | None = Field(None, max_length=4000)
    hashtags: list[str] | None = Field(None, max_length=30)
    scheduled_for: date | None = None
    status: str | None = Field(None, pattern="^(draft|approved|published_manually|rejected)$")


@api.patch("/content/{iid}")
def edit_content(iid: str, body: ContentEdit, db: Db, user: Operator):
    i = get_or_404(db, ContentItem, iid)
    if body.status == "published_manually" and i.status != "approved":
        raise AppError("approve_first", "Approve the content before marking it as published")
    vals = body.model_dump(exclude_unset=True)
    if vals.keys() & {"title", "body"} and i.status == "approved" and "status" not in vals:
        vals["status"] = "draft"
    for k, v in vals.items():
        setattr(i, k, v)
    audit(db, "marketing", body.status or "edit", actor=user.email, entity=i, summary=i.title)
    db.commit()
    return row(i)


# ---- finance -------------------------------------------------------------------------------------
def _range(start: date | None, end: date | None) -> tuple[datetime, datetime]:
    tz = utcnow().tzinfo
    e = datetime.combine(end or utcnow().date(), datetime.min.time(), tz) + timedelta(days=1)
    s = datetime.combine(start, datetime.min.time(), tz) if start else e - timedelta(days=30)
    return s, e


@api.get("/finance")
def finance_home(db: Db, user: Viewer, start: date | None = None, end: date | None = None, days: int = Query(30, ge=7, le=120)):
    env = S.workspace(db)
    s, e = _range(start, end)
    return jsonable_encoder({
        "environment": env, "pnl": finance.pnl(db, env, s, e), "previous": finance.pnl(db, env, s - (e - s), s),
        "cash_flow": finance.cash_flow(db, env, days), "fees": [row(f) for f in db.scalars(select(FeeRule).order_by(FeeRule.code, FeeRule.effective_from))],
        "fx": [row(f) for f in db.scalars(select(FxRate).order_by(FxRate.as_of.desc(), FxRate.created_at.desc()).limit(40))],
        "categories": finance.CATEGORIES})


@api.get("/finance/ledger")
def ledger(db: Db, user: Viewer, category: str = "", start: date | None = None, end: date | None = None, limit: int = Query(200, le=1000)):
    s, e = _range(start, end)
    st = select(LedgerEntry).where(LedgerEntry.environment == S.workspace(db), LedgerEntry.occurred_at >= s, LedgerEntry.occurred_at < e)
    if category:
        st = st.where(LedgerEntry.category == category)
    return [row(x) for x in db.scalars(st.order_by(LedgerEntry.occurred_at.desc()).limit(limit))]


@api.get("/finance/export")
def ledger_export(db: Db, user: Viewer, start: date | None = None, end: date | None = None):
    s, e = _range(start, end)
    b = io.StringIO()
    w = csv.writer(b)
    w.writerow(["date", "category", "amount", "currency", "amount_base", "base_currency", "nature", "source", "description", "order_id"])
    for x in sorted(finance.entries(db, S.workspace(db), s, e), key=lambda r: r.occurred_at):
        w.writerow([x.occurred_at.isoformat(), x.category, x.amount, x.currency, x.amount_base, x.base_currency, x.nature, x.source,
                    _csv_safe(x.description), x.order_id or ""])
    return Response(b.getvalue().encode("utf-8-sig"), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="ledger.csv"'})


class Expense(BaseModel):
    category: str
    amount: Decimal = Field(gt=0)
    currency: str = Field("USD", pattern="^(USD|EUR|GBP|MAD)$")
    occurred_on: date
    description: str = Field(min_length=2, max_length=300)
    product_id: str | None = None


OUT = ("advertising", "software", "tax", "other", "fee_other", "refund", "production", "supplier_shipping", "fee_ads")


@api.post("/finance/expense")
def add_expense(body: Expense, db: Db, user: Operator):
    if body.category not in OUT:
        raise AppError("bad_category", f"Choose one of: {', '.join(OUT)}")
    env = S.workspace(db)
    le = finance.post(db, environment=env, category=body.category, amount=-body.amount, currency=body.currency, product_id=body.product_id,
                      occurred_at=datetime.combine(body.occurred_on, datetime.min.time(), utcnow().tzinfo), description=body.description,
                      nature="actual" if env == "live" else "simulated")
    audit(db, "finance", "expense", actor=user.email, entity=le, summary=f"{body.category} {body.amount} {body.currency}")
    db.commit()
    return row(le)


@api.delete("/finance/ledger/{eid}")
def del_entry(eid: str, db: Db, user: Operator):
    le = get_or_404(db, LedgerEntry, eid)
    if le.source != "manual":
        raise AppError("not_manual", "Only manual entries can be deleted")
    audit(db, "finance", "delete_entry", actor=user.email, entity=le, summary=f"{le.category} {le.amount} {le.currency}")
    db.delete(le)
    db.commit()
    return {"ok": True}


class FxIn(BaseModel):
    base: str = Field(pattern="^(USD|EUR|GBP|MAD)$")
    quote: str = Field(pattern="^(USD|EUR|GBP|MAD)$")
    rate: Decimal = Field(gt=0, le=100000)
    as_of: date
    source: str = Field(min_length=3, max_length=120)


@api.post("/finance/fx")
def add_fx(body: FxIn, db: Db, user: Operator):
    r = finance.set_fx(db, body.base, body.quote, body.rate, body.source, body.as_of)
    audit(db, "finance", "fx", actor=user.email, entity=r, summary=f"{r.base}/{r.quote} {r.rate}")
    db.commit()
    return row(r)


@api.post("/finance/fx/ecb")
def ecb(db: Db, user: Operator):
    n = len(finance.refresh_ecb(db))
    audit(db, "finance", "fx_ecb", actor=user.email, summary=f"{n} rates")
    db.commit()
    return {"updated": n, "note": "The ECB does not publish MAD. Enter MAD manually, for example from Bank Al-Maghrib."}


class FeeIn(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    label: str = Field(min_length=2, max_length=120)
    country: str = Field("MA", min_length=2, max_length=2)
    percent: Decimal = Field(Decimal(0), ge=0, le=60)
    fixed_amount: Decimal = Field(Decimal(0), ge=0)
    fixed_currency: str = Field("USD", pattern="^(USD|EUR|GBP|MAD)$")
    base: str = Field(pattern="^(item_and_shipping|order_total|conversion|per_listing|per_deposit|seller_fees)$")
    threshold_amount: Decimal | None = None
    enabled: bool = True
    effective_from: date
    source_url: str = Field("", max_length=500, pattern=r"^(https://.*)?$")
    notes: str = Field("", max_length=1000)
    verified: bool = False


@api.post("/finance/fees")
def new_fee(body: FeeIn, db: Db, user: Owner):
    """Adds a new version. Older versions stay, so past orders keep the fee that applied then."""
    vals = body.model_dump(exclude={"verified"})
    prev = db.scalar(select(FeeRule).where(FeeRule.code == body.code, FeeRule.country == body.country, FeeRule.effective_to.is_(None))
                     .order_by(FeeRule.effective_from.desc()).limit(1))
    if prev and prev.effective_from >= body.effective_from:
        if prev.effective_from > body.effective_from:
            raise AppError("bad_date", f"A version starting {prev.effective_from} already exists")
        for k, v in vals.items():
            setattr(prev, k, v)
        f = prev
    else:
        if prev:
            prev.effective_to = body.effective_from - timedelta(days=1)
        f = FeeRule(**vals)
        db.add(f)
    f.verification, f.verified_on = ("user", date.today()) if body.verified else ("unverified", None)
    db.flush()
    audit(db, "finance", "fee_rule", actor=user.email, entity=f, summary=f"{f.code} {f.percent}% + {f.fixed_amount} {f.fixed_currency}")
    db.commit()
    return row(f)


class Stat(BaseModel):
    product_id: str
    day: date
    visits: int = Field(ge=0)
    favorites: int = Field(0, ge=0)
    ad_spend: Decimal = Field(Decimal(0), ge=0)
    source: str = Field("Etsy Shop Manager", max_length=60)


@api.put("/stats")
def put_stat(body: Stat, db: Db, user: Operator):
    """Etsy's API has no visits endpoint, so daily visits are typed in from Shop Manager."""
    env = S.workspace(db)
    get_or_404(db, Product, body.product_id)
    s = db.scalar(select(ListingStat).where(ListingStat.environment == env, ListingStat.product_id == body.product_id, ListingStat.day == body.day))
    if s is None:
        s = ListingStat(environment=env, product_id=body.product_id, day=body.day)
        db.add(s)
    s.visits, s.favorites, s.ad_spend, s.source = body.visits, body.favorites, body.ad_spend, body.source
    s.nature = "actual" if env == "live" else "simulated"
    db.commit()
    return row(s)


# ---- analysis ------------------------------------------------------------------------------------
@api.get("/analyst")
def analyst_home(db: Db, user: Viewer, status: str = "open"):
    env = S.workspace(db)
    now = utcnow()
    st = select(Recommendation).where(Recommendation.environment == env)
    if status:
        st = st.where(Recommendation.status == status)
    return jsonable_encoder({"recommendations": [analyst.rec_dict(r) for r in db.scalars(st.order_by(Recommendation.created_at.desc()).limit(100))],
                             "performance": analyst.product_performance(db, env, now - timedelta(days=30), now), "environment": env})


class AnalyseIn(BaseModel):
    use_ai: bool = False
    confirmed: bool = False


@api.post("/analyst/run")
def run_analyst(body: AnalyseIn, db: Db, user: Operator):
    return row(jobs.enqueue(db, "analyst.run", body.model_dump(), dedupe="manual:analyst"))


@api.post("/recommendations/{rid}")
def rec_decide(rid: str, db: Db, user: Operator, status: str = Query(pattern="^(accepted|dismissed|done|open)$")):
    r: Any = get_or_404(db, Recommendation, rid)
    r.status = status
    audit(db, "analyst", status, actor=user.email, entity=r, summary=r.title)
    db.commit()
    return analyst.rec_dict(r)
