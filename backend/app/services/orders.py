"""Order intake, validation, profitability, fulfilment and tracking."""
import hashlib
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError, Blocked, ExternalError
from ..core.security import decrypt_json, encrypt_json
from ..models import Fulfillment, LedgerEntry, Order, OrderItem, Product, Shop, utcnow
from . import finance, guard
from . import settings as S
from .etsy.client import EtsyClient
from .platform import audit, notify
from .suppliers.adapters import get_adapter

D = Decimal
D0 = D(0)


def _money(m: dict | None) -> Decimal:
    return D(m["amount"]) / D(m["divisor"]) if m and m.get("divisor") else D0


def _ts(v: Any) -> datetime:
    return datetime.fromtimestamp(int(v), UTC)


# ---- intake --------------------------------------------------------------------------------------
def ingest_receipt(db: Session, shop: Shop, r: dict) -> Order:
    ext = str(r["receipt_id"])
    o = db.scalar(select(Order).where(Order.environment == shop.environment, Order.external_id == ext))
    new = o is None
    if new:
        o = Order(environment=shop.environment, external_id=ext, shop_id=shop.id, source="etsy", items=[], issues=[], profit={},
                  ordered_at=_ts(r.get("created_timestamp") or r.get("create_timestamp")), status="new")
        db.add(o)
    o.currency = (r.get("grandtotal") or {}).get("currency_code", shop.currency)
    o.subtotal, o.shipping_charged = _money(r.get("subtotal")), _money(r.get("total_shipping_cost"))
    o.tax, o.discount = _money(r.get("total_tax_cost")) + _money(r.get("total_vat_cost")), _money(r.get("discount_amt"))
    o.total = _money(r.get("grandtotal"))
    o.refunded = sum((_money(x.get("amount")) for x in r.get("refunds") or []), D0)
    o.country, o.buyer_message = r.get("country_iso") or "", r.get("message_from_buyer") or ""
    o.buyer = encrypt_json({"name": r.get("name") or "", "line1": r.get("first_line") or "", "line2": r.get("second_line") or "",
                            "city": r.get("city") or "", "state": r.get("state") or "", "zip": r.get("zip") or "",
                            "country": o.country})
    if new:
        for t in r.get("transactions") or []:
            vs = t.get("variations") or []
            pers = "; ".join(v.get("formatted_value", "") for v in vs if v.get("property_id") == 54)
            o.items.append(OrderItem(external_listing_id=str(t.get("listing_id") or ""), sku=t.get("sku") or "",
                                     title=t.get("title") or "", quantity=int(t.get("quantity") or 1),
                                     price=_money(t.get("price")), is_digital=bool(t.get("is_digital")), personalization=pers,
                                     variations=[{"name": v.get("formatted_name"), "value": v.get("formatted_value")}
                                                 for v in vs if v.get("property_id") != 54]))
        exp = [t["expected_ship_date"] for t in r.get("transactions") or [] if t.get("expected_ship_date")]
        o.ship_by = _ts(min(exp)) if exp else None
    for s in r.get("shipments") or []:
        o.tracking_code = s.get("tracking_code") or o.tracking_code
        o.tracking_carrier = s.get("carrier_name") or o.tracking_carrier
        o.tracking_synced = bool(o.tracking_code) or o.tracking_synced
    db.flush()
    st = str(r.get("status", "")).lower()
    if st in ("canceled", "cancelled"):
        o.status = "cancelled"
    elif r.get("is_shipped") and o.status not in ("delivered", "cancelled"):
        o.status, o.shipped_at = "shipped", o.shipped_at or utcnow()
    elif not r.get("is_paid", True):
        o.status = "awaiting_payment"
    elif new or o.status == "awaiting_payment":
        o.status = "new"
    process(db, o)
    return o


def process(db: Session, o: Order) -> None:
    validate(db, o)
    compute_profit(db, o)
    record_ledger(db, o)


def sync_etsy(db: Session, shop: Shop) -> dict[str, int]:
    guard.check_not_stopped(db)
    c = EtsyClient(db, shop)
    since = (shop.last_sync_at or utcnow() - timedelta(days=60)) - timedelta(hours=1)
    started = utcnow()
    before = {x for (x,) in db.execute(select(Order.external_id).where(Order.shop_id == shop.id))}
    rows = c.receipts(int(since.timestamp()))
    failed = []
    for r in rows:
        try:
            with db.begin_nested():
                o = ingest_receipt(db, shop, r)
            if o.external_id not in before and o.status != "cancelled":
                notify(db, f"New order {o.external_id}", f"{o.total:.2f} {o.currency}", "success", "/orders", f"order-{o.id}")
        except AppError as e:
            failed.append({"receipt": r.get("receipt_id"), "error": e.message})
    if not failed:
        shop.last_sync_at = started  # otherwise the same window is read again next time
    db.commit()
    return {"received": len(rows), "new": sum(str(r["receipt_id"]) not in before for r in rows), "failed": failed}


# Etsy ledger entry types → our categories. Sales and refunds come from receipts, so they are skipped here.
LEDGER_MAP = [("offsite", "fee_ads"), ("prolist", "advertising"), ("etsy_ads", "advertising"), ("transaction", "fee_transaction"),
              ("renew", "fee_listing"), ("listing", "fee_listing"), ("processing", "fee_processing"), ("conversion", "fee_conversion"),
              ("disburse", "payout"), ("deposit_fee", "fee_other"), ("vat", "fee_other"), ("tax", "fee_other"),
              ("operating", "fee_other"), ("fee", "fee_other")]
LEDGER_SKIP = ("payment", "refund", "sales_tax", "buyer_tax")


def sync_ledger(db: Session, shop: Shop, days: int = 31) -> dict[str, Any]:
    guard.check_not_stopped(db)
    c, end = EtsyClient(db, shop), utcnow()
    start = end - timedelta(days=min(days, 31))
    added, unmapped = 0, set()
    for e in c.ledger(int(start.timestamp()), int(end.timestamp())):
        kind = str(e.get("ledger_type") or e.get("description") or "").lower()
        cat = next((v for k, v in LEDGER_MAP if k in kind), None)
        if any(kind == s or kind.startswith(s + "_gross") for s in LEDGER_SKIP):
            continue
        if cat is None:
            unmapped.add(kind)
            continue
        amt = D(e["amount"]) / 100
        if cat == "payout":
            amt = -amt  # leaving the Etsy balance is arriving in the bank
        added += finance.post(db, environment=shop.environment, category=cat, amount=amt, currency=e["currency"],
                              occurred_at=_ts(e.get("created_timestamp") or e["create_date"]), source="etsy_ledger",
                              external_ref=f"etsy:{shop.etsy_shop_id}:{e['entry_id']}", description=kind) is not None
    old = shop.config.get("ledger_window")
    # Only extend a window that is contiguous, so uncovered days keep their fee estimates.
    s0 = min(datetime.fromisoformat(old[0]), start) if old and datetime.fromisoformat(old[1]) >= start else start
    shop.config = {**shop.config, "ledger_window": [s0.isoformat(), end.isoformat()]}
    db.commit()
    return {"added": added, "unmapped_types": sorted(unmapped)}


# ---- validation & profit -------------------------------------------------------------------------
def validate(db: Session, o: Order) -> list[dict]:
    issues = []

    def add(code, msg, sev="block"):
        issues.append({"code": code, "message": msg, "severity": sev})
    for it in o.items:
        p = None
        if it.sku:
            p = db.scalar(select(Product).where(Product.environment == o.environment, Product.sku == it.sku)) or db.scalar(
                select(Product).where(Product.environment == o.environment, Product.sku == it.sku.rsplit("-", 1)[0]))
        if p is None and it.external_listing_id:
            p = db.scalar(select(Product).where(Product.environment == o.environment,
                                                Product.etsy_listing_id == it.external_listing_id))
        it.product_id = p.id if p else None
        if p is None:
            add("unknown_product", f"No product matches “{it.title}” (SKU {it.sku or 'none'}). Link it or fulfil manually.")
            continue
        if it.is_digital or p.business_model == "digital":
            continue
        if not p.supplier:
            add("no_supplier", f"{p.name}: no supplier selected")
        elif not p.supplier_ref.get("product_id") and o.environment == "live":
            add("no_supplier_product", f"{p.name}: not linked to a supplier product")
        vmap = p.supplier_ref.get("variant_map") or {}
        if o.environment == "live" and p.supplier_ref.get("product_id"):
            if it.variations:
                key = variation_key(it.variations)
                if key not in vmap:
                    add("variant_unmapped", f"{p.name}: variation “{key}” is not mapped to a supplier variant")
            elif not (p.supplier_ref.get("variant_ids") or vmap.get("default")):
                add("variant_unmapped", f"{p.name}: no default supplier variant")
        req = [q for q in p.personalization if q.get("required")]
        if req and not it.personalization.strip():
            add("personalization_missing", f"{p.name}: the buyer did not provide required personalization")
        mx = max([int(q.get("max_allowed_characters") or 0) for q in p.personalization], default=0)
        if mx and len(it.personalization) > mx * max(1, len(p.personalization)):
            add("personalization_long", f"{p.name}: personalization is longer than {mx} characters")
        if p.personalization and it.personalization:
            add("personalization_proof", f"{p.name}: personalized artwork must be prepared and checked before production")
    if o.buyer_message:
        add("buyer_message", "The buyer left a message. Read it before fulfilling.", "review")
    needs_ship = any(not i.is_digital for i in o.items)
    if needs_ship and o.buyer:
        a = decrypt_json(o.buyer)
        missing = [k for k in ("name", "line1", "city", "zip", "country") if not a.get(k)]
        if "zip" in missing and a.get("country") in ("AE", "HK", "IE", "QA"):
            missing.remove("zip")
        if missing:
            add("address_incomplete", "Shipping address is missing: " + ", ".join(missing))
    elif needs_ship:
        add("address_missing", "No shipping address")
    ack = {i["code"] for i in o.issues if i.get("acknowledged")}
    o.issues = [{**i, "acknowledged": i["code"] in ack} for i in issues]
    return o.issues


def variation_key(vs: list[dict]) -> str:
    return " / ".join(f"{v['name']}: {v['value']}" for v in sorted(vs, key=lambda x: str(x["name"])))


def blocking(o: Order) -> list[dict]:
    return [i for i in o.issues if i["severity"] == "block" and not i.get("acknowledged")]


def compute_profit(db: Session, o: Order) -> dict:
    """Actual revenue; costs are actual once the supplier invoices, otherwise estimated and labelled so."""
    prod = ship = D0
    nature, unknown = "actual", []
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id))
    if f and f.cost is not None and f.status != "cancelled":
        prod, nature = finance.convert(db, f.cost, f.currency, o.currency), f.cost_nature
    else:
        for it in o.items:
            p = db.get(Product, it.product_id) if it.product_id else None
            if p is None:
                unknown.append(it.title)
            elif p.business_model != "digital":
                prod += finance.convert(db, (p.production_cost or D0) * it.quantity, p.currency, o.currency)
                ship += finance.convert(db, p.shipping_cost or D0, p.currency, o.currency)
                nature = "estimated"
            elif p.production_cost:  # a digital product's own cost per sale (a font or clip-art licence, for example)
                prod += finance.convert(db, p.production_cost * it.quantity, p.currency, o.currency)
                nature = "estimated"
    units = sum(i.quantity for i in o.items) or 1
    net_item = o.subtotal - o.discount if o.subtotal - o.discount >= 0 else D0
    e = finance.Economics(currency=o.currency, price=net_item / units, quantity=units, shipping_charged=o.shipping_charged,
                          production_cost=prod / units, shipping_cost=ship, tax_collected=o.tax, cost_nature=nature)
    r = finance.compute(db, e, o.ordered_at.date())
    o.profit = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()
                if k not in ("fees", "break_even_price")} | {
        "fees": [{"code": x["code"], "label": x["label"], "amount": str(x["amount"])} for x in r["fees"]],
                 "refunded": str(o.refunded), "contribution_after_refunds": str(r["contribution_profit"] - o.refunded),
                 "unknown_items": unknown, "nature": "estimated" if unknown or nature != "actual" else "actual"}
    return o.profit


def record_ledger(db: Session, o: Order) -> None:
    if o.status == "awaiting_payment":
        return
    base = f"order:{o.environment}:{o.external_id}"
    # Re-post estimates each time so they follow corrected costs; actual rows are written once.
    for le in db.scalars(select(LedgerEntry).where(LedgerEntry.environment == o.environment, LedgerEntry.order_id == o.id,
                                                   LedgerEntry.source.in_(("order", "fee_engine")))):
        db.delete(le)
    db.flush()
    if o.status == "cancelled":
        return
    nat = "simulated" if o.environment == "simulation" else "actual"
    est = "simulated" if o.environment == "simulation" else "estimated"
    one = o.items[0].product_id if len({i.product_id for i in o.items}) == 1 and o.items else None
    kw = dict(environment=o.environment, currency=o.currency, occurred_at=o.ordered_at, order_id=o.id, product_id=one)

    def add(cat, amt, nature, source, ref):
        if amt:
            finance.post(db, category=cat, amount=amt, nature=nature, source=source, external_ref=f"{base}:{ref}", **kw)
    add("revenue", o.subtotal - o.discount, nat, "order", "rev")
    add("shipping_revenue", o.shipping_charged, nat, "order", "ship")
    add("refund", -o.refunded, nat, "order", "refund")
    for x in o.profit.get("fees", []):
        add(finance.FEE_TO_CATEGORY.get(x["code"], "fee_other"), -D(x["amount"]), est, "fee_engine", f"fee:{x['code']}")
    cost_n = nat if o.profit.get("cost_nature") == "actual" else est
    add("production", -D(o.profit.get("production_cost", "0")), cost_n, "order", "prod")
    add("supplier_shipping", -D(o.profit.get("shipping_cost", "0")), cost_n, "order", "sship")


# ---- fulfilment ----------------------------------------------------------------------------------
def prepare(db: Session, o: Order, actor: str) -> Fulfillment:
    if o.status in ("cancelled", "awaiting_payment", "shipped", "delivered"):
        raise AppError("bad_status", f"Order is {o.status}")
    validate(db, o)
    if b := blocking(o):
        o.status = "needs_attention"
        db.commit()
        raise Blocked("order_issues", "; ".join(x["message"] for x in b), b)
    phys = [(i, db.get(Product, i.product_id)) for i in o.items if not i.is_digital and i.product_id]
    phys = [(i, p) for i, p in phys if p.business_model != "digital"]
    if not phys:
        raise AppError("nothing_to_fulfil", "Digital orders are delivered by Etsy automatically")
    sup = {p.supplier for _, p in phys}
    if len(sup) > 1:
        raise Blocked("multi_supplier", "Items come from different suppliers. Fulfil this order manually.")
    name = sup.pop()
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id))
    if f and f.status not in ("prepared", "failed", "cancelled"):
        raise AppError("already_submitted", f"Fulfilment is already {f.status}")
    ad = get_adapter(db, name, o.environment)
    items = []
    for i, p in phys:
        ref = p.supplier_ref
        vm = ref.get("variant_map") or {}
        vid = vm.get(variation_key(i.variations)) if i.variations else vm.get("default") or (ref.get("variant_ids") or ["1"])[0]
        items.append({"product_id": ref.get("product_id", "SIM"), "variant_id": vid, "quantity": i.quantity,
                      "file_url": ref.get("file_url", "")})
    payload = ad.order_payload(reference(o), items, decrypt_json(o.buyer))
    quote = ad.quote(payload)
    if quote:
        cost, cur, nat = quote[0], quote[1], "quoted"
    else:
        cur, nat = o.currency, "estimated"
        cost = sum((finance.convert(db, (p.production_cost or D0) * i.quantity + (p.shipping_cost or D0), p.currency, cur)
                    for i, p in phys), D0)
    if f is None:
        f = Fulfillment(order_id=o.id, provider=name)
        db.add(f)
    f.provider, f.status, f.payload, f.error = name, "prepared", encrypt_json(payload), ""
    f.cost, f.currency, f.cost_nature = cost, cur, "estimated"
    o.status = "ready"
    db.flush()
    compute_profit(db, o)
    record_ledger(db, o)
    audit(db, "order", "prepare_fulfillment", actor=actor, entity=o, summary=f"{name}: {cost:.2f} {cur} ({nat})")
    return f


def reference(o: Order) -> str:
    """Stable per order. Suppliers see the same external id on any retry."""
    return "ACM-" + hashlib.sha256(f"{o.environment}:{o.external_id}".encode()).hexdigest()[:20]


def submit(db: Session, o: Order, actor: str, automatic: bool = False) -> Fulfillment:
    guard.authorize(db, "supplier.submit_order", environment=o.environment, actor=actor, automatic=automatic)
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id).with_for_update()
                  .execution_options(populate_existing=True))
    if f is None or f.status != "prepared":
        raise AppError("not_prepared", "Prepare this order first" if f is None else f"Fulfilment is already {f.status}")
    if validate(db, o) and blocking(o):
        raise Blocked("order_issues", "; ".join(x["message"] for x in blocking(o)), blocking(o))
    if o.status not in ("ready", "needs_attention"):
        raise AppError("bad_status", f"Order is {o.status}")
    g = S.load(db, S.General)
    cost = finance.convert(db, f.cost, f.currency, g.reporting_currency)
    try:
        guard.check_supplier_budget(db, o.environment, cost)
    except Blocked as e:
        audit(db, "guard", "supplier.submit_order", actor=actor, entity=o, summary=e.message, outcome="blocked")
        notify(db, f"Order {o.external_id} blocked", e.message, "warning", "/orders", f"blk-{o.id}-{e.code}")
        db.commit()
        raise
    if automatic and D(o.profit.get("contribution_profit", "0")) < 0:
        raise Blocked("loss_making", "This order would lose money. It needs a manual decision.")
    ad, payload, oid = get_adapter(db, f.provider, o.environment), decrypt_json(f.payload), o.id
    f.status, f.submitted_at, f.approved_by = "submitting", utcnow(), actor
    db.commit()  # the spend is now counted against budgets, even if we crash
    try:
        ref = reference(o)
        d = guard.once(db, f"supplier:draft:{f.provider}:{ref}", "supplier.create_order",
                       lambda: {"id": ad.create_draft_order(payload)})
        guard.check_not_stopped(db)  # last exit before money is committed
        guard.once(db, f"supplier:confirm:{f.provider}:{ref}", "supplier.confirm_order",
                   lambda: {"ok": ad.confirm_order(d["id"]) is None})
    except Exception as e:
        db.rollback()
        f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == oid))
        o = db.get(Order, oid)
        ambiguous = not isinstance(e, AppError) or (isinstance(e, ExternalError) and e.ambiguous) or (
            isinstance(e, Blocked) and e.code == "duplicate_operation")
        f.status, f.error = ("unknown" if ambiguous else "prepared"), str(e)[:500]
        if not ambiguous:
            f.submitted_at = None
        o.status = "needs_attention"
        notify(db, f"Fulfilment problem: order {o.external_id}", f.error, "error", "/orders", f"ful-{f.id}-{f.status}")
        audit(db, "order", "submit_fulfillment", actor=actor, entity=o, summary=f.error, outcome="error")
        db.commit()
        raise
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == oid))
    o = db.get(Order, oid)
    f.external_id, f.status, o.status = d["id"], "submitted", "in_production"
    audit(db, "order", "submit_fulfillment", actor=actor, entity=o, summary=f"{f.provider} {f.external_id}",
          details={"automatic": automatic, "cost": f.cost})
    db.commit()
    return f


def refresh_tracking(db: Session, o: Order, actor: str = "system", automatic: bool = False) -> Order:
    f = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id))
    if f is None or not f.external_id:
        raise AppError("not_submitted", "This order has not been sent to a supplier")
    s = get_adapter(db, f.provider, o.environment).status(f.external_id)
    f.status = s.status if s.status != "cancelled" else "cancelled"
    if s.cost is not None:
        f.cost, f.currency, f.cost_nature = s.cost, s.currency, "actual"
    if s.tracking_code:
        o.tracking_code, o.tracking_carrier = s.tracking_code, s.carrier
    if s.status in ("in_production", "shipped", "delivered"):
        o.status = s.status
        if s.status != "in_production":
            o.shipped_at = o.shipped_at or utcnow()
    elif s.status in ("failed", "cancelled"):
        o.status = "needs_attention"
        notify(db, f"Supplier reports '{s.raw_status}' for order {o.external_id}", "Check with the supplier.", "error",
               "/orders", f"sup-{o.id}-{s.raw_status}")
    compute_profit(db, o)
    record_ledger(db, o)
    db.commit()
    if o.tracking_code and not o.tracking_synced and o.shop_id and o.environment == "live":
        try:
            sync_tracking(db, o, actor, automatic)
        except (Blocked, ExternalError):
            if not automatic:
                raise
    return o


def sync_tracking(db: Session, o: Order, actor: str, automatic: bool = False) -> None:
    """Tells Etsy (and the buyer, by Etsy email) that the order shipped."""
    guard.authorize(db, "etsy.sync_tracking", environment=o.environment, actor=actor, automatic=automatic)
    if not o.tracking_code:
        raise AppError("no_tracking", "There is no tracking number yet")
    if o.environment == "live":
        shop = db.get(Shop, o.shop_id)
        c = EtsyClient(db, shop)
        guard.once(db, f"etsy:ship:{o.external_id}:{o.tracking_code}", "etsy.sync_tracking",
                   lambda: {"receipt": c.ship(o.external_id, o.tracking_code, o.tracking_carrier or "other").get("receipt_id")})
    o.tracking_synced = True
    audit(db, "order", "sync_tracking", actor=actor, entity=o, summary=o.tracking_code)
    db.commit()


def detect_delays(db: Session, env: str) -> list[Order]:
    now = utcnow()
    late = []
    for o in db.scalars(select(Order).where(Order.environment == env, Order.status.in_(
            ("new", "ready", "needs_attention", "in_production")))):
        due = o.ship_by or o.ordered_at + timedelta(days=7)
        if due < now and any(not i.is_digital for i in o.items):
            late.append(o)
            notify(db, f"Order {o.external_id} is late", f"Should have shipped by {due:%d %b %Y}", "warning", "/orders",
                   f"late-{o.id}")
    return late


def purge_personal_data(db: Session) -> int:
    """Removes buyer names, addresses and messages from finished orders after the retention period."""
    cutoff = utcnow() - timedelta(days=S.load(db, S.General).buyer_data_retention_days)
    n = 0
    for o in db.scalars(select(Order).where(Order.status.in_(("shipped", "delivered", "cancelled")), Order.ordered_at < cutoff,
                                            (Order.buyer != "") | (Order.buyer_message != ""))):
        o.buyer, o.buyer_message = "", ""
        for i in o.items:
            i.personalization = ""
        for f in db.scalars(select(Fulfillment).where(Fulfillment.order_id == o.id)):
            f.payload = ""
        n += 1
    if n:
        audit(db, "order", "purge_personal_data", summary=f"{n} orders past the retention period")
    db.commit()
    return n


# ---- simulation ----------------------------------------------------------------------------------
def simulate_orders(db: Session, count: int, days: int = 30) -> list[Order]:
    """Simulation workspace only: creates clearly simulated orders for existing simulated products."""
    if S.workspace(db) != "simulation":
        raise AppError("not_simulation", "Switch to the simulation workspace first")
    products = list(db.scalars(select(Product).where(Product.environment == "simulation", Product.price.is_not(None),
                                                     ~Product.archived)))
    if not products:
        raise AppError("no_products", "Create a simulated product with a price first")
    out = []
    for _ in range(count):
        p, qty = random.choice(products), random.choice([1, 1, 1, 2])
        digital = p.business_model == "digital"
        sub = p.price * qty
        o = Order(environment="simulation", external_id=f"SIM{random.randrange(10**9, 10**10)}", source="simulated",
                  ordered_at=utcnow() - timedelta(minutes=random.randrange(max(1, days * 1440))), status="new",
                  currency=p.currency, subtotal=sub, shipping_charged=D0 if digital else p.shipping_price,
                  total=sub + (D0 if digital else p.shipping_price), country="US", issues=[], profit={},
                  buyer=encrypt_json({"name": "Simulated Buyer", "line1": "1 Test Street", "city": "Testville", "state": "CA",
                                      "zip": "90001", "country": "US"}),
                  items=[OrderItem(product_id=p.id, sku=p.sku, title=p.name, quantity=qty, price=p.price, is_digital=digital)])
        db.add(o)
        db.flush()
        process(db, o)
        if digital:
            o.status = "delivered"
        out.append(o)
    audit(db, "order", "simulate", summary=f"{count} simulated orders")
    return out
