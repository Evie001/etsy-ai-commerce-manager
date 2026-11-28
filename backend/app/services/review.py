"""Weekly review: the listing that needs attention, the observation behind it, and one practical next action.

Advisory only. Nothing here changes a listing, buys advertising or spends money; a suggested experiment is a form the
owner fills in and starts. Diagnoses are hypotheses stated with the figures they rest on. Below the evidence
thresholds of the capital policy (min_visits_for_decision, min_days_for_decision) the advice is a concrete collection
step and a date to look again, except for what must never wait: a confirmed loss on a sale, or books that do not
reconcile.
"""
import math
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Experiment, Order, OrderItem, Product
from . import capital, finance, learning, shopdata
from . import settings as S

D0 = Decimal(0)
ORDER = {"loss": 0, "margin": 1, "no_orders": 2, "visibility": 3, "no_data": 4, "too_little": 5, "healthy": 6}


def _dt(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time(), tzinfo=UTC)


def _figures(m: dict[str, Any]) -> dict[str, Any]:
    keys = ("impressions", "views", "visits_known", "favorites_known", "orders", "units", "conversion", "revenue", "fees", "refunds", "costs", "profit", "expected_profit")
    return {("visits" if k == "visits_known" else "favorites" if k == "favorites_known" else k): m[k] for k in keys} | {
        "coverage": m["coverage"], "days": m["days"], "gaps": m["gaps"], "fees_from": m["fees_from"], "conversion_basis": m["conversion_basis"]}


def _change(a: Any, b: Any) -> dict[str, Any] | None:
    if a is None or b is None:
        return None
    a, b = float(a), float(b)
    return {"delta": round(a - b, 2), "percent": round((a - b) / b * 100, 1) if b else None}


def diagnose(db: Session, p: Product, ev: dict[str, Any], days_live: int, cur: str) -> dict[str, Any]:
    """`ev` covers the evaluation window (since publication, at most 90 days)."""
    pol = capital.policy(db)
    v, o, imp, fav = ev["visits_known"], ev["orders"], ev["impressions"], ev["favorites_known"]
    floor = float(capital.margin_floor(db, p.business_model))
    basis = (f"{v if v is not None else 'unknown'} visits, {o} orders, {days_live} days live"
             + (f", {imp} impressions" if imp is not None else ", impressions unknown"))
    enough = (v or 0) >= pol.min_visits_for_decision and days_live >= pol.min_days_for_decision
    pace = (v or 0) / max(days_live, 1)
    need = max(0, pol.min_visits_for_decision - (v or 0))
    when = max(date.today() + timedelta(days=7), (date.today() + timedelta(days=math.ceil(need / pace))) if pace > 0 and need else date.today(),
               (date.today() + timedelta(days=pol.min_days_for_decision - days_live)) if days_live < pol.min_days_for_decision else date.today())

    def out(key, title, observation, hypotheses, action, strength, review_on=None):
        return {"key": key, "title": title, "observation": observation, "hypotheses": hypotheses, "action": action, "strength": strength, "basis": basis,
                "review_on": (review_on or date.today() + timedelta(days=7)).isoformat(), "urgent": key in ("loss",)}
    exp = {"product_id": p.id, "baseline_days": min(max(days_live, 7), 30)}
    if o and ev["profit"] < 0 and ev["fees_from"] == "statement":
        return out("loss", "A sale lost money", f"After Etsy's own fees from your statement, this listing made {ev['profit']} {cur} on {o} order(s).",
                   ["The price does not cover Etsy's fees and your costs", "An Offsite Ads fee or a refund took the margin", "The cost per sale is higher than planned"],
                   {"kind": "fix", "label": "See the fee lines behind it", "href": f"/shop?tab=profit#p-{p.id}"}, "confirmed")
    if o and ev["margin"] is not None and ev["margin"] < floor:
        return out("margin", "Sales, but a thin margin", f"{o} sale(s) brought {ev['revenue']} {cur}; after fees and costs {ev['profit']} {cur} is left "
                   f"({ev['margin']}%, your minimum for {'digital' if p.business_model == 'digital' else 'physical'} products is {floor:.0f}%)."
                   + (" Fees here are the app's estimates until a statement covers these days." if ev["fees_from"] != "statement" else ""),
                   ["The price is low for Etsy's fees: each sale pays a fixed processing fee as well as percentages",
                    "An Offsite Ads or currency conversion fee applied to these sales", "Your cost per sale is higher than when you planned the price"],
                   {"kind": "experiment", "label": "Test a higher price", "template": exp | {
                       "title": f"Price test: {p.name}"[:200], "metric": "profit", "change": f"Raise the price from {p.price or '?'} to …",
                       "hypothesis": "A higher price keeps most buyers and leaves a margin above my minimum",
                       "target": f"Margin at least {floor:.0f}% with at least the same number of orders", "review_days": 30}},
                   "moderate" if o >= 3 else "weak")
    if v is None:
        return out("no_data", "No traffic figures yet", "The app has no visits for this listing, so it cannot tell whether shoppers see it.", [],
                   {"kind": "collect", "label": "Enter last week's visits", "href": f"/shop?tab=traffic&product={p.id}",
                    "detail": "Shop Manager > Stats: choose last week's dates and this listing, then copy Views, Visits, Favorites and Orders."},
                   "insufficient")
    if v >= pol.min_visits_for_decision and o == 0:
        hyp = ["The price looks high next to similar listings", "The first photo does not show what the buyer gets",
               "The description does not answer what is included and how the download works" if p.business_model == "digital" else "Delivery time or shipping cost puts buyers off"]
        if fav and fav >= max(3, v // 20):
            hyp.insert(0, f"{fav} favourites: people like it but hesitate, which often points at the price")
        return out("no_orders", "Visits, but no orders", f"{v} visits in {days_live} days and no order yet.", hyp,
                   {"kind": "experiment", "label": "Test one change", "template": exp | {
                       "title": f"First photo test: {p.name}"[:200], "metric": "conversion", "change": "Replace the first photo with …",
                       "hypothesis": "A first photo that shows the finished pages turns more visits into orders",
                       "target": f"At least 1 order per {max(50, pol.min_visits_for_decision)} visits", "review_days": 30}},
                   "moderate" if v >= 2 * pol.min_visits_for_decision else "weak")
    if days_live >= pol.min_days_for_decision and v < pol.min_visits_for_decision:
        if imp is None:
            return out("visibility", "Few visits, and the reason cannot be seen yet", f"Only {v} visits in {days_live} days. Without impressions the app cannot tell "
                       "whether few shoppers see it in search, or many see it and do not click.",
                       ["Shoppers rarely see it: the title and tags may not match what buyers type", "Shoppers see it but do not click: the photo or price in the results"],
                       {"kind": "collect", "label": "Record impressions", "href": f"/shop?tab=traffic&product={p.id}",
                        "detail": "If Shop Manager shows search impressions for the listing, enter them with the visits for the same dates."}, "weak")
        ctr = v / imp * 100 if imp else None
        if imp and ctr is not None and ctr < 1:
            return out("visibility", "Seen in search, rarely clicked", f"{imp} impressions but only {v} visits ({ctr:.1f}% clicked).",
                       ["The first photo does not stand out in search results", "The price shown in results looks high", "The title does not match the search"],
                       {"kind": "experiment", "label": "Test the first photo", "template": exp | {
                           "title": f"Thumbnail test: {p.name}"[:200], "metric": "visits", "change": "Replace the first photo with …",
                           "hypothesis": "A clearer first photo gets more of the people who see it to click", "target": "Visits up by a half for the same impressions",
                           "review_days": 30}}, "weak")
        return out("visibility", "Few shoppers see it", f"Only {imp} impressions and {v} visits in {days_live} days.",
                   ["The title and tags do not match what buyers type", "The category or attributes are too general"],
                   {"kind": "experiment", "label": "Test the title and tags", "template": exp | {
                       "title": f"Title and tags test: {p.name}"[:200], "metric": "visits", "change": "Rewrite the title to start with …",
                       "hypothesis": "A title that starts with the buyer's own phrase appears in more searches", "target": "Impressions and visits up by a half",
                       "review_days": 30}}, "weak")
    if not enough:
        return out("too_little", "Too early to judge", f"{v} visits and {o} order(s) in {days_live} days. Your rule is {pol.min_visits_for_decision} visits "
                   f"and {pol.min_days_for_decision} days before drawing a conclusion.", [],
                   {"kind": "collect", "label": "Keep it live and enter visits weekly", "href": f"/shop?tab=traffic&product={p.id}",
                    "detail": f"At the current pace ({pace:.1f} visits a day) you reach {pol.min_visits_for_decision} visits around {when.isoformat()}."},
                   "insufficient", when)
    return out("healthy", "Selling with a healthy margin", f"{o} order(s), {ev['profit']} {cur} profit after fees and costs.", [],
               {"kind": "none", "label": "Keep it as it is and keep measuring"}, "moderate" if o >= 5 else "weak")


def weekly(db: Session, env: str, until: date | None = None, days: int = 7) -> dict[str, Any]:
    until = until or date.today()
    a, b = until - timedelta(days=days - 1), until
    pa, pb = a - timedelta(days=days), a - timedelta(days=1)
    cur = S.load(db, S.General).reporting_currency
    pol = capital.policy(db)
    items = []
    for p in db.scalars(select(Product).where(Product.environment == env, ~Product.archived)):
        if p.meta.get("lifecycle") in ("paused", "discontinued"):
            continue
        pub = learning.published_at(db, p) if p.stage == "published" else None
        if pub is None:
            continue
        now = _dt(until + timedelta(days=1))
        days_live = max(0, (now - pub).days)
        ev = learning.metrics(db, env, p, max(pub, now - timedelta(days=90)), now)
        week = learning.metrics(db, env, p, _dt(a), _dt(b + timedelta(days=1)))
        prior = learning.metrics(db, env, p, _dt(pa), _dt(pb + timedelta(days=1))) if _dt(pb + timedelta(days=1)) > pub else None
        d = diagnose(db, p, ev, days_live, cur)
        wf, pf = _figures(week), _figures(prior) if prior else None
        running = db.scalar(select(Experiment).where(Experiment.environment == env, Experiment.product_id == p.id, Experiment.status.in_(("planned", "running"))).limit(1))
        items.append({"product": {"id": p.id, "name": p.name, "business_model": p.business_model, "days_live": days_live, "time_hours": round((p.meta.get("time_minutes") or 0) / 60, 1)},
                      "diagnosis": d, "week": wf, "prior": pf,
                      "changes": {k: _change(wf[k], pf[k]) for k in ("visits", "orders", "revenue", "profit")} if pf else None,
                      "since_launch": _figures(ev), "experiment": {"id": running.id, "title": running.title, "status": running.status} if running else None})
    items.sort(key=lambda x: (ORDER[x["diagnosis"]["key"]], -(x["since_launch"]["visits"] or 0)))
    books = shopdata.profit(db, env, _dt(a - timedelta(days=83)), _dt(b + timedelta(days=1)))
    alerts = []
    if books["certainty"]["status"] == "incomplete":
        alerts.append({"level": "bad", "text": "Your books do not reconcile yet: " + "; ".join(books["certainty"]["issues"][:3]), "href": "/shop?tab=profit"})
    losses = _confirmed_losses(db, env, _dt(a - timedelta(days=83)), _dt(b + timedelta(days=1)))
    for x in losses:
        alerts.append({"level": "bad", "text": f"Order #{x['order']} ({x['product']}) lost {x['amount']} {cur} after Etsy's fees from your statement.",
                       "href": f"/shop?tab=profit#p-{x['product_id']}"})
    lead = items[0] if items and items[0]["diagnosis"]["key"] != "healthy" else None
    return {"period": {"from": a.isoformat(), "to": b.isoformat(), "days": days}, "prior_period": {"from": pa.isoformat(), "to": pb.isoformat()},
            "currency": cur, "lead": lead, "items": items, "alerts": alerts, "thresholds": {"visits": pol.min_visits_for_decision, "days": pol.min_days_for_decision},
            "books": {"status": books["certainty"]["status"], "label": books["certainty"]["label"], "net_profit": books["totals"]["net_profit"]},
            "notes": ["Recommendations are advice: nothing here changes a listing, buys ads or spends money.",
                      "Possible causes are hypotheses to test one at a time, not facts.",
                      "Time invested is the total you recorded for the listing, not per week."]}


def _confirmed_losses(db: Session, env: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    out = []
    for o in db.scalars(select(Order).where(Order.environment == env, Order.ordered_at >= start, Order.ordered_at < end, Order.status != "cancelled")):
        rows = [r for r in finance.entries(db, env, start - timedelta(days=60), end + timedelta(days=60)) if r.order_id == o.id and r.category not in finance.NON_PNL]
        if not any(r.source == "etsy_statement" for r in rows) or any(r.source == "fee_engine" for r in rows):
            continue
        total = sum((r.amount_base for r in rows), D0)
        if total < 0:
            pid = next((i.product_id for i in db.scalars(select(OrderItem).where(OrderItem.order_id == o.id))), None)
            p = db.get(Product, pid) if pid else None
            out.append({"order": o.external_id, "amount": finance.q(total), "product": p.name if p else "an unlinked listing", "product_id": pid})
    return out
