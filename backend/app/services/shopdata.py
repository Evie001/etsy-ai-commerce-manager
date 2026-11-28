"""My shop data: the first real shop data workflow, from an empty workspace to a profit figure traced to the statement.

Guidance is derived from facts on every call (never stored), like services/guide.py. Steps:
  shop       which shop this workspace is about (connected through Etsy, or named by the owner)
  access     read-only Etsy access, or the manual path (no API key needed)
  listings   at least one listing identified (imported from Etsy or entered by hand)
  traffic    Shop Manager figures for a clearly defined period
  statement  an Etsy statement CSV previewed and imported
  reconcile  every sale has its costs, no statement row is left unresolved, fees come from Etsy rather than estimates
"""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import (
    LedgerEntry,
    Listing,
    ListingStat,
    Order,
    OrderItem,
    Product,
    Setting,
    Shop,
    StatementImport,
    TrafficPeriod,
    new_id,
    utcnow,
)
from . import finance, integrations, learning, statements, traffic
from . import settings as S
from .platform import audit, get_credential

D0 = Decimal(0)
ENV_LABEL = {"simulation": "Practice workspace (made-up and test data; never mixed with your real shop)", "live": "Real shop"}


def _setting(db: Session, key: str) -> Setting | None:
    return db.scalar(select(Setting).where(Setting.key == key))


def manual_shop(db: Session, env: str) -> dict[str, Any] | None:
    row = _setting(db, f"manual_shop:{env}")
    return row.value if row else None


def set_manual_shop(db: Session, env: str, name: str, url: str, actor: str) -> dict[str, Any]:
    name = name.strip()
    if len(name) < 2:
        raise AppError("bad_name", "Enter your Etsy shop name as it appears on Etsy")
    val = {"name": name[:120], "url": url.strip()[:300], "path": "manual", "chosen_at": utcnow().isoformat(), "by": actor}
    row = _setting(db, f"manual_shop:{env}")
    if row:
        row.value = val
    else:
        db.add(Setting(key=f"manual_shop:{env}", value=val))
    db.flush()
    audit(db, "shopdata", "manual_shop", actor=actor, summary=name)
    return val


def _etsy_shop(db: Session, env: str) -> Shop | None:
    shops = list(db.scalars(select(Shop).where(Shop.environment == env).order_by(Shop.created_at)))
    active = integrations.active_shop_id(db, env)
    return next((s for s in shops if s.id == active), shops[0] if shops else None)


def listings(db: Session, env: str) -> list[dict[str, Any]]:
    """Listings the owner's figures can be attached to: products with an Etsy listing number or a published listing."""
    out = []
    for p in db.scalars(select(Product).where(Product.environment == env, ~Product.archived).order_by(Product.created_at)):
        li = db.scalar(select(Listing).where(Listing.product_id == p.id).order_by(Listing.variant).limit(1))
        lid = p.etsy_listing_id or (li.etsy_listing_id if li else None)
        out.append({"id": p.id, "name": p.name, "etsy_listing_id": lid, "business_model": p.business_model, "price": p.price, "currency": p.currency,
                    "cost_per_sale": p.production_cost, "cost_known": p.production_cost is not None, "stage": p.stage,
                    "source": "Etsy (read-only import)" if p.meta.get("imported") else "Entered by hand" if p.meta.get("manual_listing") else "Made in this app",
                    "on_etsy": bool(lid) or p.stage == "published", "url": p.meta.get("etsy_url")})
    return out


def identify_listing(db: Session, env: str, *, actor: str, listing_id: str, title: str, price: Decimal | None, currency: str, digital: bool,
                     cost_per_sale: Decimal, product_id: str | None = None, url: str = "", live_since: date | None = None) -> Product:
    """Records an Etsy listing without API access, or ties an existing product of this app to its Etsy listing."""
    import re
    m = re.search(r"(\d{6,})", listing_id or "") or re.search(r"/listing/(\d+)", url or "")
    if not m:
        raise AppError("bad_listing", "Enter the listing number: it is the long number in the listing's web address, after /listing/")
    lid = m.group(1)
    other = db.scalar(select(Product).where(Product.environment == env, Product.etsy_listing_id == lid))
    if other and other.id != product_id:
        raise AppError("listing_known", f"Listing #{lid} is already recorded as “{other.name}”.", {"product_id": other.id})
    if product_id:
        p = db.get(Product, product_id)
        if p is None or p.environment != env:
            raise AppError("bad_product", "Choose one of your products")
        # The owner states that this product is live on Etsy as listing #lid (published by hand, outside the app). The app
        # records that fact; it sends nothing to Etsy.
        p.etsy_listing_id = lid
        if cost_per_sale is not None:
            p.production_cost = cost_per_sale
        p.meta = {**p.meta, "etsy_url": url or p.meta.get("etsy_url") or f"https://www.etsy.com/listing/{lid}", "listing_linked_by": actor,
                  "published_outside_app": True, "published_at": p.meta.get("published_at") or utcnow().isoformat(),
                  **({"live_since": datetime.combine(live_since, datetime.min.time(), tzinfo=UTC).isoformat()} if live_since else {})}
        li = db.scalar(select(Listing).where(Listing.product_id == p.id).order_by(Listing.variant).limit(1))
        if li is None:
            li = Listing(product_id=p.id, title=p.name, price=p.price, currency=p.currency, origin="manual",
                         listing_type="download" if p.business_model == "digital" else "physical")
            db.add(li)
        li.etsy_listing_id, li.status = lid, "published"
        li.etsy_state = {**(li.etsy_state or {}), "state": "active", "manual": True, "linked_by": actor}
        p.stage = "published"
    else:
        if len(title.strip()) < 3:
            raise AppError("bad_title", "Enter the listing title (the first words are enough)")
        p = Product(environment=env, name=title.strip()[:200], business_model="digital" if digital else "pod", product_type="template" if digital else "gift",
                    sku=f"ETSY-{lid}"[:40] if not db.scalar(select(Product.id).where(Product.sku == f"ETSY-{lid}")) else f"ETSY-{lid}-{new_id()[:4]}",
                    price=price, currency=currency, production_cost=cost_per_sale, shipping_cost=D0, stage="published", etsy_listing_id=lid,
                    cost_nature="estimated", cost_source="Entered by you", supplier_ref={}, personalization=[],
                    meta={"manual_listing": True, "entered_at": utcnow().isoformat(), "etsy_url": url or f"https://www.etsy.com/listing/{lid}",
                          "published_at": utcnow().isoformat(), "note": "Entered by hand from Etsy. Nothing is sent to Etsy.",
                          **({"live_since": datetime.combine(live_since, datetime.min.time(), tzinfo=UTC).isoformat()} if live_since else {})})
        db.add(p)
        db.flush()
        db.add(Listing(product_id=p.id, title=title.strip()[:2000], price=price, currency=currency, status="published", etsy_listing_id=lid,
                       origin="manual", listing_type="download" if digital else "physical", etsy_state={"state": "active", "manual": True}))
    db.flush()
    audit(db, "shopdata", "identify_listing", actor=actor, entity=p, summary=f"#{lid} {p.name}")
    return p


def set_cost(db: Session, p: Product, cost: Decimal, actor: str) -> None:
    p.production_cost = cost
    p.cost_nature, p.cost_source = "estimated", "Entered by you"
    for o in db.scalars(select(Order).join(OrderItem, OrderItem.order_id == Order.id).where(Order.environment == p.environment, OrderItem.product_id == p.id)):
        from . import orders
        orders.process(db, o)  # re-books the estimated costs of past orders with the corrected figure
    audit(db, "shopdata", "cost_per_sale", actor=actor, entity=p, summary=str(cost))


# ---- steps ---------------------------------------------------------------------------------------------------------------
def overview(db: Session, env: str) -> dict[str, Any]:
    etsy_shop, manual = _etsy_shop(db, env), manual_shop(db, env)
    key = bool(get_credential(db, "etsy"))
    rows = listings(db, env)
    on_etsy = [r for r in rows if r["on_etsy"]]
    t_last = db.scalar(select(func.max(TrafficPeriod.updated_at)).where(TrafficPeriod.environment == env))
    d_last = db.scalar(select(func.max(ListingStat.updated_at)).where(ListingStat.environment == env, ListingStat.visits.is_not(None)))
    t_count = (db.scalar(select(func.count()).select_from(TrafficPeriod).where(TrafficPeriod.environment == env, TrafficPeriod.kind != "snapshot")) or 0) + (
        db.scalar(select(func.count()).select_from(ListingStat).where(ListingStat.environment == env)) or 0)
    imports = list(db.scalars(select(StatementImport).where(StatementImport.environment == env).order_by(StatementImport.created_at.desc()).limit(20)))
    committed = [i for i in imports if i.status == "committed"]
    open_preview = next((i for i in imports if i.status == "preview" and i.created_at > utcnow() - timedelta(days=2)), None)
    orders_by = dict(db.execute(select(Order.source, func.count()).where(Order.environment == env).group_by(Order.source)).all())
    o_last = db.scalar(select(func.max(Order.updated_at)).where(Order.environment == env))
    now = utcnow()
    pr = profit(db, env, now - timedelta(days=90), now + timedelta(seconds=1))
    shop_name = etsy_shop.name if etsy_shop else (manual or {}).get("name")
    connected = bool(etsy_shop and etsy_shop.status == "connected")
    steps = [
        {"key": "shop", "title": "Choose your shop", "done": bool(shop_name),
         "detail": f"{shop_name}" + (" (connected to Etsy)" if connected else " (entered by hand)") if shop_name else "Not chosen yet",
         "where": "Your shop name is in the address of your shop page: etsy.com/shop/YourShopName.", "tab": "shop"},
        {"key": "access", "title": "Connect read-only access, or use the manual path", "done": connected or bool(manual),
         "detail": ("Read-only Etsy access" + (" verified for real on " + str((integrations.verification(db, "etsy") or {}).get("last_ok_at", ""))[:10]
                                                if (integrations.verification(db, "etsy") or {}).get("last_ok_at") else " connected, not verified yet"))
         if connected else "Manual path: you type figures from Shop Manager and import statement files" if manual else
         ("Etsy key saved; connect the shop in Settings > Integrations" if key else "No Etsy key: the manual path needs none"),
         "where": "The manual path needs no API key. For read-only access, register a free app at etsy.com/developers.", "tab": "shop"},
        {"key": "listings", "title": "Add your listing", "done": bool(on_etsy),
         "detail": f"{len(on_etsy)} listing(s): " + ", ".join(r["name"] for r in on_etsy[:3]) if on_etsy else "No listing identified yet",
         "where": "Open the listing on Etsy: the number after /listing/ in the address is the listing number.", "tab": "listings"},
        {"key": "traffic", "title": "Record traffic for a period", "done": t_count > 0,
         "detail": f"{t_count} period(s) or day(s) of figures; last entered {_d(max(x for x in (t_last, d_last) if x) if (t_last or d_last) else None)}" if t_count else "No figures yet",
         "where": "Shop Manager > Stats: choose the dates and the listing, then copy what Etsy shows.", "tab": "traffic"},
        {"key": "statement", "title": "Import an Etsy statement", "done": bool(committed),
         "detail": (f"Last: {committed[0].filename or 'statement'} ({committed[0].period_start} to {committed[0].period_end}), imported {_d(committed[0].committed_at)}"
                    if committed else "A preview is waiting for your choices" if open_preview else "No statement imported yet"),
         "where": "Shop Manager > Finances > Monthly statements: choose the month, then Download CSV.", "tab": "statement"},
        {"key": "reconcile", "title": "Reconcile: costs and unmatched rows", "done": bool(committed) and pr["certainty"]["status"] == "reconciled",
         "detail": pr["certainty"]["label"] + (": " + "; ".join(pr["certainty"]["issues"][:2]) if pr["certainty"]["issues"] else ""),
         "where": "Enter the cost per sale for each listing (0 if a digital file costs you nothing per sale) and resolve every statement row.", "tab": "profit"},
    ]
    nxt = next((s for s in steps if not s["done"]), None)
    return {"environment": env, "environment_label": ENV_LABEL[env],
            "shop": {"name": shop_name, "source": "etsy" if etsy_shop else "manual" if manual else None, "connected": connected,
                     "url": (manual or {}).get("url") or (f"https://www.etsy.com/shop/{etsy_shop.name}" if etsy_shop and etsy_shop.name else None),
                     "listings_synced_at": (etsy_shop.config.get("listings_synced_at") if etsy_shop else None), "has_key": key},
            "data": [
                {"what": "Listings", "count": len(on_etsy), "updated": max((r for r in [etsy_shop.config.get("listings_synced_at") if etsy_shop else None] if r), default=None),
                 "from": sorted({r["source"] for r in on_etsy})},
                {"what": "Traffic", "count": t_count, "updated": t_last or d_last, "from": _traffic_sources(db, env)},
                {"what": "Orders", "count": sum(orders_by.values()), "updated": o_last,
                 "from": [{"etsy": "Etsy (synchronised)", "etsy_statement": "Statement file", "manual": "Entered by hand", "simulated": "Practice data"}.get(k, k)
                          for k in orders_by]},
                {"what": "Statements", "count": len(committed), "updated": committed[0].committed_at if committed else None, "from": ["Statement file"] if committed else []},
            ],
            "steps": steps, "next": nxt, "complete": nxt is None, "open_preview": open_preview.id if open_preview else None,
            "listings": rows, "traffic": traffic.recent(db, env),
            "statements": [{"id": i.id, "filename": i.filename, "status": i.status, "period": [i.period_start, i.period_end], "at": i.committed_at or i.created_at,
                            "counts": (i.report or {}).get("counts")} for i in imports], "where": traffic.WHERE}


def _d(v: Any) -> str:
    if not v:
        return "never"
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    return v.date().isoformat()


def _traffic_sources(db: Session, env: str) -> list[str]:
    out = set()
    for (src,) in db.execute(select(TrafficPeriod.source).where(TrafficPeriod.environment == env).distinct()):
        out.add({"manual": "Entered by hand", "file": "File", "etsy_api": "Etsy"}.get(src, src))
    if db.scalar(select(ListingStat.id).where(ListingStat.environment == env, ListingStat.source.like("Etsy API%")).limit(1)):
        out.add("Etsy (views only)")
    if db.scalar(select(ListingStat.id).where(ListingStat.environment == env, ~ListingStat.source.like("Etsy API%")).limit(1)):
        out.add("Entered by hand (daily)")
    return sorted(out)


# ---- profit ----------------------------------------------------------------------------------------------------------------
LABEL = {"revenue": "Sales", "shipping_revenue": "Shipping charged", "refund": "Refunds", "fee_listing": "Listing fees", "fee_transaction": "Transaction fees",
         "fee_processing": "Payment processing fees", "fee_conversion": "Currency conversion fees", "fee_ads": "Offsite Ads fees", "fee_other": "Other Etsy fees and taxes",
         "production": "Production cost", "supplier_shipping": "Supplier shipping", "advertising": "Etsy Ads", "software": "Software", "ai": "AI", "tax": "Tax",
         "other": "Other", "payout": "Deposits to your bank", "capital": "Capital you put in", "withdrawal": "Money you took out"}


def profit(db: Session, env: str, start: datetime, end: datetime) -> dict[str, Any]:
    """Expected profit (the app's estimate at the time of each sale) next to actual recorded profit (the ledger, with
    Etsy's statement replacing estimates for the days it covers), per listing, plus shop-level costs and cash movements."""
    cur = S.load(db, S.General).reporting_currency
    rows = finance.entries(db, env, start, end)
    products = {p.id: p for p in db.scalars(select(Product).where(Product.environment == env))}
    per: dict[str, dict[str, Any]] = {}
    shop: dict[str, Decimal] = {}
    cash: dict[str, Decimal] = {}
    lines: dict[str, list] = {}
    for r in sorted(rows, key=lambda x: x.occurred_at):
        if r.category in finance.NON_PNL:
            cash[r.category] = cash.get(r.category, D0) + r.amount_base
            continue
        if r.product_id and r.product_id in products:
            lines.setdefault(r.product_id, []).append(_line(db, env, r))
        else:
            shop[r.category] = shop.get(r.category, D0) + r.amount_base
            lines.setdefault("shop", []).append(_line(db, env, r))
    issues: list[str] = []
    windows = statements.windows(db, env)
    sold_ids = set(db.scalars(select(OrderItem.product_id).join(Order, Order.id == OrderItem.order_id).where(
        Order.environment == env, Order.ordered_at >= start, Order.ordered_at < end, Order.status != "cancelled")))
    for pid in sorted({*lines.keys(), *(x for x in sold_ids if x)} - {"shop"}):
        p = products.get(pid)
        if p is None:
            continue
        m = learning.metrics(db, env, p, start, end)
        missing = []
        if m["orders"] and p.production_cost is None:
            missing.append("cost per sale not entered")
        if m["orders"] and m["fees_from"] in ("estimate", "mixed"):
            missing.append("some fees are the app's estimates: no Etsy statement covers those days yet")
        per[pid] = {"id": pid, "name": p.name, "orders": m["orders"], "units": m["units"], "revenue": m["revenue"], "fees": m["fees"], "refunds": m["refunds"],
                    "costs": m["costs"], "advertising": m["advertising"], "actual_profit": m["profit"], "expected_profit": m["expected_profit"] if m["orders"] else None,
                    "fees_from": m["fees_from"], "missing": missing, "lines": lines.get(pid, [])[:60],
                    "cost_per_sale": p.production_cost, "margin": m["margin"]}
        issues += [f"{p.name}: {x}" for x in missing]
    unlinked = db.scalar(select(func.count(func.distinct(Order.id))).join(OrderItem, OrderItem.order_id == Order.id).where(
        Order.environment == env, Order.ordered_at >= start, Order.ordered_at < end, OrderItem.product_id.is_(None))) or 0
    if unlinked:
        issues.append(f"{unlinked} order(s) are not linked to a listing")
    pending = db.scalar(select(func.count()).select_from(StatementImport).where(StatementImport.environment == env, StatementImport.status == "preview",
                                                                                 StatementImport.created_at > utcnow() - timedelta(days=2)))
    if pending:
        issues.append("a statement preview has not been imported yet")
    last = db.scalar(select(StatementImport).where(StatementImport.environment == env, StatementImport.status == "committed")
                     .order_by(StatementImport.committed_at.desc()).limit(1))
    if last and (last.report or {}).get("errors"):
        issues.append(f"{len(last.report['errors'])} row(s) of the last statement could not be read and were skipped")
    if last and (last.report or {}).get("skipped"):
        n = last.report["skipped"] - len(last.report.get("errors") or [])
        if n > 0:
            issues.append(f"you skipped {n} row(s) of the last statement")
    order_days = [o.ordered_at for o in db.scalars(select(Order).where(Order.environment == env, Order.ordered_at >= start, Order.ordered_at < end,
                                                                         Order.status != "cancelled"))]
    uncovered = [d for d in order_days if not any(a <= d <= b for a, b in windows)]
    if uncovered:
        issues.append(f"{len(uncovered)} sale(s) fall on days no imported statement covers, so their fees are estimates")
    status = ("no_data" if not rows and not order_days else "estimated" if not windows else "reconciled" if not issues else "incomplete")
    label = {"no_data": "No money recorded yet", "estimated": "Estimated: no Etsy statement imported", "reconciled": "Reconciled with your Etsy statement",
             "incomplete": "Not fully reconciled"}[status]
    listing_profit = sum((x["actual_profit"] for x in per.values()), D0)
    shop_total = sum(shop.values(), D0)
    return {"currency": cur, "from": start.date().isoformat(), "to": (end - timedelta(seconds=1)).date().isoformat(),
            "listings": list(per.values()),
            "shop_level": [{"category": k, "label": LABEL.get(k, k), "amount": finance.q(v)} for k, v in sorted(shop.items())],
            "shop_lines": lines.get("shop", [])[:60],
            "cash": [{"category": k, "label": LABEL.get(k, k), "amount": finance.q(v)} for k, v in sorted(cash.items())],
            "totals": {"revenue": finance.q(sum((x["revenue"] for x in per.values()), D0) + shop.get("revenue", D0) + shop.get("shipping_revenue", D0)),
                       "listing_profit": finance.q(listing_profit), "shop_level": finance.q(shop_total), "net_profit": finance.q(listing_profit + shop_total),
                       "expected_profit": finance.q(sum((x["expected_profit"] or D0 for x in per.values()), D0))},
            "certainty": {"status": status, "label": label, "issues": issues,
                          "explain": "Reconciled means every figure here comes from your Etsy statement or your own entries, every sale has its costs, and no statement row is waiting for you."},
            "notes": ["Deposits and payouts are money moving to your bank, not profit.",
                      "Shop-level costs could not be tied to one listing (for example a regulatory fee or an account credit), so they are shown apart.",
                      "Expected profit is what the app estimated for each sale with its fee rules; actual profit is what the ledger holds now."]}


def _line(db: Session, env: str, r: LedgerEntry) -> dict[str, Any]:
    t = statements.trace(db, env, r.external_ref) if r.source == "etsy_statement" else None
    src = {"etsy_statement": "Etsy statement", "fee_engine": "App estimate", "order": "Order record", "manual": "Entered by you"}.get(r.source, r.source)
    if r.source == "order" and r.order_id and (o := db.get(Order, r.order_id)) is not None and o.source == "etsy_statement":
        t, src = statements.trace_sale(db, env, o.external_id), "Etsy statement"
        if r.category in ("production", "supplier_shipping"):
            t, src = None, "Your cost per sale"
    return {"date": r.occurred_at.date().isoformat(), "category": r.category, "label": LABEL.get(r.category, r.category), "amount": finance.q(r.amount_base),
            "source": src, "nature": r.nature, "description": r.description[:160], "statement": t}


def window_from(days: int, until: date | None = None) -> tuple[datetime, datetime]:
    end = datetime.combine((until or utcnow().date()) + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
    return end - timedelta(days=days), end
