"""The simplified workflow: dashboard, Generate Product Ideas, product workspace, uploads, preview and publish."""
from datetime import timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core.errors import AppError
from ..models import (
    ContentItem,
    DataSource,
    DesignVersion,
    Opportunity,
    Order,
    Product,
    ProductImage,
    PromptSet,
    Shop,
    Workflow,
    utcnow,
)
from ..services import creative, discovery, finance, guide, intake, launch, listings, opportunities, studio
from ..services import settings as S
from ..services import workflow as W
from ..services.platform import audit, get_credential
from .create import _read, product_view
from .deps import Db, Operator, Viewer, get_or_404, row

api = APIRouter(prefix="/simple")

ORDER_SIMPLE = {"new": "New", "ready": "Processing", "submitting": "Processing", "submitted": "In production", "in_production": "In production",
                "shipped": "Shipped", "delivered": "Completed", "completed": "Completed", "cancelled": "Completed", "needs_attention": "Action required",
                "unknown": "Action required"}


def simple_status(o: Order) -> str:
    if o.issues and o.status not in ("delivered", "cancelled", "shipped"):
        return "Action required"
    return ORDER_SIMPLE.get(o.status, "Processing")


def product_phase(db, p: Product) -> str:
    """Where a product is in the simple workflow: preparing, images, ready, published."""
    if p.stage == "published":
        return "published"
    wf = W.active(db, "prepare", p.id) or W.active(db, "publish", p.id)
    if wf:
        return "publishing" if wf.kind == "publish" else "preparing"
    needs_art = p.business_model == "pod" or p.product_type in ("wall_art", "invitation", "template")
    has_art = launch.artwork(db, p) is not None
    has_img = db.scalar(select(ProductImage.id).where(ProductImage.product_id == p.id, ProductImage.status == "approved").limit(1)) is not None
    if (needs_art and not has_art) or not has_img:
        return "images"
    return "review"


# ---- dashboard -----------------------------------------------------------------------------------
@api.get("/home")
def home(db: Db, user: Viewer):
    env = S.workspace(db)
    g = S.load(db, S.General)
    prods = list(db.scalars(select(Product).where(Product.environment == env, ~Product.archived).order_by(Product.updated_at.desc()).limit(200)))
    phases: dict[str, list] = {"preparing": [], "images": [], "review": [], "publishing": [], "published": []}
    for p in prods:
        phases[product_phase(db, p)].append({"id": p.id, "name": p.name, "type": p.product_type, "thumb": product_view(db, p)["thumb"]})
    actions: list[dict[str, Any]] = []

    def act(kind: str, title: str, why: str, button: str, href: str, urgent: bool = False):
        actions.append({"kind": kind, "title": title, "why": why, "button": button, "href": href, "urgent": urgent})
    for s in guide.next_steps(db):  # existing derived guidance: orders, cash, unknown actions, messages, exchange rate
        if s["kind"] in ("check", "orders", "money", "messages", "setup"):
            act(s["kind"], s["title"], s["why"], s["button"], s["href"], s["urgent"])
    for p in prods:
        wf = W.latest(db, "publish", p.id) or W.latest(db, "prepare", p.id)
        if wf and wf.status in ("blocked", "failed"):
            act("problem", f"{p.name}: {wf.message[:120]}", "A step stopped and needs you.", "Open", f"/products/{p.id}?tab={'publish' if wf.kind == 'publish' else 'info'}", True)
    for x in phases["review"][:5]:
        r = launch.readiness(db, db.get(Product, x["id"]))
        if r["status"] == "ready":
            act("publish", f"Publish {x['name']}", "Everything is checked. Review it once and publish.", "Review and publish", f"/products/{x['id']}?tab=publish")
        elif r["status"] == "action":
            first = next(i for i in r["items"] if i["status"] == "action")
            act("fix", f"{x['name']}: {first['label'].lower()}", first["message"][:160], "Fix", f"/products/{x['id']}?tab={(first.get('fix') or {}).get('tab', 'publish')}")
    for x in phases["images"][:5]:
        act("images", f"Upload pictures for {x['name']}", "Copy the master prompt into ChatGPT, then drop the pictures here.", "Open", f"/products/{x['id']}?tab=prompts")
    new_ideas = db.scalar(select(func.count()).select_from(Opportunity).where(Opportunity.environment == env, Opportunity.status == "new",
                                                                               Opportunity.eligible)) or 0
    if new_ideas:
        act("ideas", f"Review {new_ideas} promising product idea{'s' if new_ideas > 1 else ''}", "Researched and costed. Pick the ones you like.", "See ideas", "/opportunities")
    for d in db.scalars(select(DataSource).where(DataSource.status.in_(("expired", "denied")))):
        act("setup", f"Reconnect {d.key.replace('_', ' ').title()}", d.message or "The saved key was refused.", "Reconnect", "/settings?tab=sources", True)
    end = utcnow()
    pnl = finance.pnl(db, env, end - timedelta(days=30), end)
    open_orders = list(db.scalars(select(Order).where(Order.environment == env, Order.status.not_in(("delivered", "cancelled")))))
    est = sum((Decimal(str(o.profit.get("contribution_profit"))) for o in open_orders if o.profit.get("contribution_profit") not in (None, "")), Decimal(0))
    recent = [{"id": o.id, "external_id": o.external_id, "status": simple_status(o), "total": o.total, "currency": o.currency, "ordered_at": o.ordered_at,
               "items": ", ".join(i.title[:40] for i in o.items)[:80]} for o in db.scalars(
        select(Order).where(Order.environment == env).order_by(Order.ordered_at.desc()).limit(5))]
    return jsonable_encoder({
        "actions": sorted(actions, key=lambda a: not a["urgent"])[:10], "phases": {k: v[:8] for k, v in phases.items()},
        "counts": {k: len(v) for k, v in phases.items()} | {"ideas": new_ideas, "open_orders": len(open_orders)},
        "money": {"currency": pnl["currency"], "revenue": pnl["revenue"], "profit": pnl["contribution_profit"], "nature": pnl["nature"],
                  "estimated_open_orders": est, "listing_currency": g.listing_currency,
                  "capital": finance.available_capital(db, env), "capital_currency": g.reporting_currency},
        "orders": recent, "discover": W.view(W.latest(db, "discover", f"discover-{env}")),
        "freshness": discovery.freshness(db, env), "environment": env})


# ---- discovery -----------------------------------------------------------------------------------
class Discover(BaseModel):
    force: bool = False
    confirmed: bool = False


@api.post("/discover")
def discover(body: Discover, db: Db, user: Operator):
    wf = discovery.start(db, user.email, body.force, body.confirmed)
    return discovery.ideas_view(db, db.get(Workflow, wf.id), S.workspace(db))


@api.get("/discover")
def discover_view(db: Db, user: Viewer):
    env = S.workspace(db)
    return jsonable_encoder(discovery.ideas_view(db, W.latest(db, "discover", f"discover-{env}"), env))


class CreateIn(BaseModel):
    acknowledge_weak: bool = False  # the owner saw why the evidence is weak and approves anyway


@api.post("/ideas/{oid}/create")
def create_product(oid: str, db: Db, user: Operator, body: CreateIn | None = None):
    p, wf = launch.create_from_idea(db, get_or_404(db, Opportunity, oid), user.email, acknowledge_weak=bool(body and body.acknowledge_weak))
    return {"product_id": p.id, "workflow": W.view(db.get(Workflow, wf.id))}


@api.post("/ideas/{oid}/{decision}")
def decide(oid: str, decision: str, db: Db, user: Operator):
    if decision not in ("save", "reject", "restore"):
        raise AppError("bad_decision", "Choose save, reject or restore")
    o = get_or_404(db, Opportunity, oid)
    opportunities.decide(db, o, {"save": "saved", "reject": "rejected", "restore": "new"}[decision], user.email)
    db.commit()
    return discovery.card(db, o)


# ---- products ------------------------------------------------------------------------------------
@api.get("/products")
def products(db: Db, user: Viewer, phase: str = ""):
    out = []
    for p in db.scalars(select(Product).where(Product.environment == S.workspace(db), ~Product.archived).order_by(Product.updated_at.desc()).limit(300)):
        ph = product_phase(db, p)
        if phase and ph != phase:
            continue
        li = launch.main_listing(db, p)
        out.append({**product_view(db, p), "phase": ph, "title": li.title if li else "", "etsy_url": p.meta.get("etsy_url"),
                    "etsy_listing_id": li.etsy_listing_id if li else None})
    return jsonable_encoder(out)


def _workspace(db, p: Product) -> dict[str, Any]:
    li = launch.main_listing(db, p)
    ps = creative.current(db, p)
    try:
        pricing = jsonable_encoder(listings.price_recommendation(db, p))
    except AppError as e:
        pricing = {"error": e.message}
    art = launch.artwork(db, p)
    imgs = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status != "rejected").order_by(ProductImage.rank)))
    o = db.get(Opportunity, p.opportunity_id) if p.opportunity_id else None
    return jsonable_encoder({
        "product": row(p), "type_label": product_view(db, p)["type_label"], "phase": product_phase(db, p),
        "listing": row(li) if li else None, "pricing": pricing, "supplier": p.meta.get("supplier_choice"),
        "prepare": W.view(W.latest(db, "prepare", p.id)), "publish": W.view(W.latest(db, "publish", p.id)),
        "prompts": row(ps) if ps else None, "prompt_versions": db.scalar(select(func.count()).select_from(PromptSet).where(PromptSet.product_id == p.id)),
        "checklist": creative.progress(db, p, ps), "pending": intake.pending(db, p),
        "artwork": row(art, asset=row(art.asset)) if art else None,
        "images": [row(i, asset=row(i.asset)) for i in imgs],
        "files": [row(f, asset=row(f.asset)) for f in studio_files(db, p)],
        "readiness": launch.readiness(db, p),
        "marketing": [row(c) for c in db.scalars(select(ContentItem).where(ContentItem.product_id == p.id).order_by(ContentItem.created_at))],
        "hooks": p.meta.get("hooks", []), "evidence": o.evidence if o else [], "idea": discovery.card(db, o) if o else None,
        "environment": p.environment, "chatgpt_url": "https://chatgpt.com/"})


def studio_files(db, p: Product):
    from ..models import DigitalFile
    return list(db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id)))


@api.get("/products/{pid}")
def workspace(pid: str, db: Db, user: Viewer):
    p = get_or_404(db, Product, pid)
    launch.sync_listing(db, p)
    studio.refresh_stage(db, p)
    if creative.current(db, p) is None and W.active(db, "prepare", p.id) is None:
        # Products made outside "Make this product" (product creator, sample data, Etsy import, older ideas) never ran
        # the prepare step, so write free rule-based prompts now instead of leaving the picture prompts tab empty.
        creative.generate(db, p, actor="system", use_ai=False)
    d = _workspace(db, p)
    db.commit()
    return d


class Prep(BaseModel):
    direction: str = Field("", max_length=1500)
    regenerate: bool = False
    reselect: bool = False
    confirmed: bool = False


@api.post("/products/{pid}/prepare")
def prepare(pid: str, body: Prep, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    wf = W.latest(db, "prepare", p.id)
    if wf and wf.status in ("blocked", "failed", "cancelled") and not body.regenerate and not body.reselect:
        W.resume(db, wf, user.email)
    else:
        launch.prepare(db, p, user.email, **body.model_dump())
    return _workspace(db, db.get(Product, pid))


@api.post("/workflows/{wid}/{op}")
def workflow_op(wid: str, op: str, db: Db, user: Operator):
    wf = get_or_404(db, Workflow, wid)
    if op == "resume":
        W.resume(db, wf, user.email)
    elif op == "cancel":
        W.cancel(db, wf, user.email)
    else:
        raise AppError("bad_op", "Choose resume or cancel")
    return W.view(db.get(Workflow, wid))


# ---- prompts -------------------------------------------------------------------------------------
class Direction(BaseModel):
    direction: str = Field("", max_length=1500)


@api.post("/products/{pid}/prompts")
def new_prompts(pid: str, body: Direction, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    ps = creative.generate(db, p, body.direction, user.email)
    db.commit()
    return row(ps)


@api.post("/products/{pid}/prompts/{key}/regenerate")
def regen_prompt(pid: str, key: str, db: Db, user: Operator):
    ps = creative.regenerate_one(db, get_or_404(db, Product, pid), key, user.email)
    db.commit()
    return row(ps)


@api.get("/products/{pid}/prompts/history")
def prompt_history(pid: str, db: Db, user: Viewer):
    return [row(x) for x in db.scalars(select(PromptSet).where(PromptSet.product_id == pid).order_by(PromptSet.version.desc()).limit(30))]


# ---- uploads -------------------------------------------------------------------------------------
@api.post("/products/{pid}/upload")
async def upload(pid: str, db: Db, user: Operator, files: list[UploadFile] = File(), ai_made: bool = Form(True), rights: bool = Form(False)):
    p = get_or_404(db, Product, pid)
    if len(files) > 25:
        raise AppError("too_many", "Upload at most 25 files at a time")
    got = [(f.filename or "upload", await _read(f)) for f in files]
    r = intake.receive(db, p, got, user.email, ai_made, rights)
    launch.sync_listing(db, p)
    db.commit()
    return jsonable_encoder(r)


class Assign(BaseModel):
    asset_id: str
    role: str


@api.post("/products/{pid}/assign")
def assign(pid: str, body: Assign, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    r = intake.apply(db, p, body.asset_id, body.role, user.email)
    launch.sync_listing(db, p)
    db.commit()
    return r


class Role(BaseModel):
    role: str


@api.post("/images/{iid}/role")
def image_role(iid: str, body: Role, db: Db, user: Operator):
    """Change what an uploaded picture is used for (for example make it the main image)."""
    i = get_or_404(db, ProductImage, iid)
    p = db.get(Product, i.product_id)
    if body.role not in intake.LISTING_ROLES | {"social"}:
        raise AppError("bad_role", "Choose a listing picture role or social")
    i.kind, i.label, i.alt_text = body.role, intake.LABEL[body.role], intake.alt_text(p, body.role)
    i.status = "draft" if body.role == "social" else "approved"
    if body.role == "main":
        rest = [x for x in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id).order_by(ProductImage.rank)) if x.id != i.id]
        for n, x in enumerate([i, *rest], 1):
            x.rank = n
    launch.sync_listing(db, p)
    studio.refresh_stage(db, p)
    audit(db, "intake", "role", actor=user.email, entity=i, summary=body.role)
    db.commit()
    return row(i)


class FixReq(BaseModel):
    action: str
    price: Decimal | None = Field(None, gt=0, le=50000)
    version_id: str | None = None
    product_id_at_supplier: str | None = Field(None, max_length=80)
    image_id: str | None = None


@api.post("/products/{pid}/fix")
def fix(pid: str, body: FixReq, db: Db, user: Operator):
    """One-click fixes offered by the readiness checks."""
    p = get_or_404(db, Product, pid)
    if body.action == "price" and body.price:
        p.price = body.price.quantize(Decimal("0.01"))
        p.meta = {**p.meta, "price_basis": "Set by you"}
    elif body.action == "remove_background":
        v = get_or_404(db, DesignVersion, body.version_id or "")
        studio.edit_version(db, v, "remove_background", {"tolerance": 32})
    elif body.action == "make_files":
        art = launch.artwork(db, p)
        if art is None:
            raise AppError("design_required", "Upload the artwork first")
        _make_files(db, p, art)
    elif body.action == "supplier_ref" and body.product_id_at_supplier:
        p.supplier_ref = {**p.supplier_ref, "product_id": body.product_id_at_supplier.strip(), "entered_by": user.email}
    elif body.action == "watermark" and body.image_id:
        from ..services import imaging
        from ..services.platform import read_asset, save_asset
        i = get_or_404(db, ProductImage, body.image_id)
        if i.product_id != p.id:
            raise AppError("bad_image", "That picture belongs to another product")
        a = save_asset(db, imaging.watermark(read_asset(i.asset)), f"{p.sku}-{i.kind}-preview.jpg", "image/jpeg", {"product": p.id})
        i.params = {**i.params, "unwatermarked_asset_id": i.asset_id, "watermarked": True}
        i.asset_id, i.asset = a.id, a
    elif body.action == "fx":
        finance.refresh_open_rates(db)
    else:
        raise AppError("bad_fix", "Unknown fix")
    audit(db, "product", f"fix_{body.action}", actor=user.email, entity=p)
    launch.sync_listing(db, p)
    studio.refresh_stage(db, p)
    db.commit()
    return _workspace(db, p)


def _make_files(db, p: Product, art) -> None:
    """Download files made from the uploaded artwork. Older generated files are replaced, uploads are kept."""
    from ..models import DigitalFile
    for f in db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id, DigitalFile.generator.in_(("wall_art", "design_pdf", "design_png")))):
        db.delete(f)
    db.flush()
    kind = "wall_art" if p.product_type in ("wall_art", "poster") else "design_pdf"
    studio.generate_file(db, p, kind, {}, version=art)
    studio.generate_file(db, p, "design_png", {}, version=art)


class ProductInfo(BaseModel):
    name: str | None = Field(None, min_length=3, max_length=200)
    price: Decimal | None = Field(None, gt=0, le=50000)
    title: str | None = Field(None, max_length=140)
    description: str | None = Field(None, max_length=20000)
    tags: list[str] | None = Field(None, max_length=13)
    offer_id: str | None = None


@api.patch("/products/{pid}")
def edit(pid: str, body: ProductInfo, db: Db, user: Operator):
    """Optional edits from the workspace. Any change invalidates an earlier approval automatically (content hash)."""
    p = get_or_404(db, Product, pid)
    v = body.model_dump(exclude_unset=True)
    if "name" in v:
        p.name = v["name"]
    if "price" in v and v["price"]:
        p.price = v["price"].quantize(Decimal("0.01"))
        p.meta = {**p.meta, "price_basis": "Set by you"}
    if v.get("offer_id"):
        from ..models import SupplierItem
        item = get_or_404(db, SupplierItem, v["offer_id"])
        if item.environment != p.environment or item.product_type != p.product_type:
            raise AppError("bad_offer", "That offer is for a different product or workspace")
        p.supplier, p.supplier_ref = item.provider, {k: x for k, x in p.supplier_ref.items() if k not in ("product_id", "variant_ids")} | {
            "offer_id": item.id, "print_spec": item.specs.get("print_spec")}
        p.production_cost = finance.convert(db, item.production_cost, item.currency, p.currency) if item.production_cost is not None else None
        p.shipping_cost = finance.convert(db, item.shipping_cost, item.currency, p.currency) if item.shipping_cost is not None else None
        p.cost_source, p.cost_nature = f"{item.provider} {item.title}"[:200], "actual" if item.nature == "observed" else "estimated"
        p.meta = {**p.meta, "supplier_choice": {**(p.meta.get("supplier_choice") or {}), "ok": True, "provider": item.provider, "title": item.title,
                                                "why": "Chosen by you"}}
    li = launch.main_listing(db, p)
    text = {k: v[k] for k in ("title", "description", "tags") if k in v}
    if text and li:
        if "tags" in text:
            text["tags"] = listings.clean_tags(text["tags"])
        listings.update(db, li, text, user.email)
    launch.sync_listing(db, p)
    studio.refresh_stage(db, p)
    audit(db, "product", "simple_edit", actor=user.email, entity=p, summary=", ".join(v))
    db.commit()
    return _workspace(db, p)


# ---- preview & publish ---------------------------------------------------------------------------
@api.get("/products/{pid}/preview")
def preview(pid: str, db: Db, user: Viewer):
    d = launch.preview(db, get_or_404(db, Product, pid))
    db.commit()
    return d


class Confirm(BaseModel):
    hash: str = Field(min_length=64, max_length=64)
    contribution: str = Field("", max_length=4000)
    acknowledge: bool = False


@api.post("/products/{pid}/publish")
def publish(pid: str, body: Confirm, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    wf = launch.confirm(db, p, hash_=body.hash, contribution=body.contribution, acknowledge=body.acknowledge, actor=user.email)
    return W.view(db.get(Workflow, wf.id))


# ---- orders --------------------------------------------------------------------------------------
@api.get("/orders")
def orders(db: Db, user: Viewer):
    env = S.workspace(db)
    out = []
    for o in db.scalars(select(Order).where(Order.environment == env).order_by(Order.ordered_at.desc()).limit(200)):
        out.append({"id": o.id, "external_id": o.external_id, "status": simple_status(o), "raw_status": o.status, "issues": o.issues,
                    "ordered_at": o.ordered_at, "ship_by": o.ship_by, "total": o.total, "currency": o.currency, "country": o.country,
                    "tracking": o.tracking_code, "carrier": o.tracking_carrier, "profit": o.profit.get("contribution_profit"),
                    "items": [{"title": i.title, "quantity": i.quantity, "personalization": i.personalization, "product_id": i.product_id,
                               "digital": i.is_digital} for i in o.items]})
    counts = {k: sum(1 for x in out if x["status"] == k) for k in ("New", "Processing", "In production", "Shipped", "Completed", "Action required")}
    return jsonable_encoder({"orders": out, "counts": counts, "shop": db.scalar(select(Shop.id).where(Shop.environment == "live").limit(1)) is not None,
                             "environment": env})


# ---- setup ---------------------------------------------------------------------------------------
@api.get("/setup")
def setup(db: Db, user: Viewer):
    pref, g, a, m = S.load(db, S.Preferences), S.load(db, S.General), S.load(db, S.Automation), S.load(db, S.Market)
    sources = {d.key: d.status for d in db.scalars(select(DataSource))}
    return jsonable_encoder({
        "etsy": {"credential": bool(get_credential(db, "etsy")), "shop": db.scalar(select(Shop.name).where(Shop.environment == "live").limit(1))},
        "ai": [x for x in ("anthropic", "openai", "gemini") if get_credential(db, x)],
        "market": {k: bool(get_credential(db, k)) for k in ("alura", "pinterest", "dataforseo")}, "sources": sources,
        "suppliers": {k: bool(get_credential(db, k)) for k in ("printify", "printful", "gelato")},
        "preferences": pref.model_dump(mode="json"), "general": g.model_dump(mode="json"),
        "automation": {k: getattr(a, k) for k in ("mode", "opportunities_per_run", "max_order_cost", "daily_supplier_limit", "max_financial_exposure",
                                                  "ai_daily_limit", "ai_monthly_limit", "auto_prepare_fulfillment", "auto_submit_fulfillment", "auto_sync_tracking")},
        "market_settings": m.model_dump(mode="json"), "fx_ready": guide.fx_ready(db),
        "planned_capital": S.load(db, S.Capital).starting_capital})


class SetupIn(BaseModel):
    business_models: list[str] | None = None
    target_countries: list[str] | None = Field(None, max_length=12)
    reporting_currency: str | None = None
    payout_currency: str | None = None
    listing_currency: str | None = None
    min_profit: Decimal | None = Field(None, ge=0)
    min_margin_percent: Decimal | None = Field(None, ge=0, le=95)
    max_order_cost: Decimal | None = Field(None, ge=0)
    daily_supplier_limit: Decimal | None = Field(None, ge=0)
    ai_monthly_limit: Decimal | None = Field(None, ge=0)
    opportunities_per_run: int | None = Field(None, ge=1, le=20)
    research_schedule: str | None = Field(None, pattern="^(off|daily|weekly)$")
    stale_after_hours: int | None = Field(None, ge=1, le=720)
    auto_prepare_fulfillment: bool | None = None
    auto_submit_fulfillment: bool | None = None
    auto_sync_tracking: bool | None = None
    planned_capital: Decimal | None = Field(None, ge=0)  # the capital policy's starting capital: a plan, not a deposit


@api.put("/setup")
def save_setup(body: SetupIn, db: Db, user: Operator):
    v = body.model_dump(exclude_none=True)
    pref, g, a, m = S.load(db, S.Preferences), S.load(db, S.General), S.load(db, S.Automation), S.load(db, S.Market)
    for k in ("business_models", "target_countries", "min_profit", "min_margin_percent"):
        if k in v:
            setattr(pref, k, [c.upper()[:2] for c in v[k]] if k == "target_countries" else v[k])
    if "planned_capital" in v:
        from ..services import capital
        try:
            cap = S.Capital.model_validate({**capital.policy(db).model_dump(), "starting_capital": v["planned_capital"]})
        except Exception as e:
            raise AppError("invalid_capital", "The planned capital must cover your reserve and budgets (Settings > Capital policy).") from e
        S.save(db, cap)
    for k in ("reporting_currency", "payout_currency", "listing_currency"):
        if k in v:
            setattr(g, k, v[k])
    for k in ("max_order_cost", "daily_supplier_limit", "ai_monthly_limit", "opportunities_per_run", "auto_prepare_fulfillment",
              "auto_submit_fulfillment", "auto_sync_tracking"):
        if k in v:
            setattr(a, k, v[k])
    if "research_schedule" in v:
        m.schedule_enabled = v["research_schedule"] != "off"
        m.every_hours = 168 if v["research_schedule"] == "weekly" else 24
    if "stale_after_hours" in v:
        m.stale_after_hours = v["stale_after_hours"]
    try:
        for model in (S.Preferences.model_validate(pref.model_dump()), S.General.model_validate(g.model_dump()),
                      S.Automation.model_validate(a.model_dump()), S.Market.model_validate(m.model_dump())):
            S.save(db, model)
    except ValueError as e:
        raise AppError("validation", str(e)[:300]) from e
    audit(db, "settings", "setup", actor=user.email, summary=", ".join(v))
    db.commit()
    return setup(db, user)
