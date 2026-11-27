"""Performance & Learning: per-product evidence, cautious recommendations and experiments.

Rules, not opinions. A recommendation states the data it rests on, and below the evidence thresholds in the capital
policy (`min_visits_for_decision`, `min_days_for_decision`) the only recommendation is to collect more evidence.
Impressions are not offered by the Etsy API: they are shown only when entered from Etsy's Stats page.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import Experiment, Listing, ListingStat, Order, OrderItem, Product, utcnow
from . import capital, finance, lifecycle
from . import settings as S

D0 = Decimal(0)
ACTIONS = {"improve": "Improve", "maintain": "Maintain", "reprice": "Reprice", "expand": "Expand", "pause": "Pause",
           "discontinue": "Discontinue", "collect_more": "Collect more evidence"}
METRICS = ("visits", "favorites", "orders", "conversion", "revenue", "profit")


def published_at(db: Session, p: Product) -> datetime | None:
    if v := p.meta.get("published_at"):
        return datetime.fromisoformat(v)
    li = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status == "published").limit(1))
    if li and (v := li.etsy_state.get("published_at")):
        return datetime.fromisoformat(v)
    return li.updated_at if li else None


def metrics(db: Session, env: str, p: Product, start: datetime, end: datetime) -> dict[str, Any]:
    st = db.execute(select(func.sum(ListingStat.visits), func.sum(ListingStat.favorites), func.sum(ListingStat.impressions),
                           func.count(ListingStat.impressions)).where(
        ListingStat.environment == env, ListingStat.product_id == p.id, ListingStat.day >= start.date(), ListingStat.day <= end.date())).one()
    orders = db.scalar(select(func.count(func.distinct(Order.id))).join(OrderItem, OrderItem.order_id == Order.id).where(
        Order.environment == env, OrderItem.product_id == p.id, Order.ordered_at >= start, Order.ordered_at < end, Order.status != "cancelled")) or 0
    revenue = profit = D0
    for r in finance.entries(db, env, start, end):
        if r.product_id != p.id or r.category in finance.NON_PNL:
            continue
        if r.category in finance.INCOME:
            revenue += r.amount_base
        profit += r.amount_base
    visits = int(st[0] or 0)
    return {"visits": visits, "favorites": int(st[1] or 0), "impressions": int(st[2]) if st[3] else None,
            "orders": int(orders), "revenue": finance.q(revenue), "profit": finance.q(profit),
            "conversion": round(orders / visits * 100, 2) if visits else None,
            "margin": float(finance.q(profit / revenue * 100)) if revenue else None,
            "has_visit_data": st[0] is not None}


def recommend(db: Session, p: Product, m: dict[str, Any], days_live: int | None) -> dict[str, Any] | None:
    pol = capital.policy(db)
    if days_live is None:
        return None
    hours = (p.meta.get("time_minutes") or 0) / 60

    def rec(action: str, reason: str, strength: str) -> dict[str, Any]:
        return {"action": action, "label": ACTIONS[action], "reason": reason, "strength": strength,
                "basis": f"{m['visits']} visits, {m['orders']} orders, {days_live} days live" + (f", {hours:.1f} h invested" if hours else "")}
    if not m["has_visit_data"] and m["orders"] == 0:
        return rec("collect_more", "No visit figures yet. Enter visits from Etsy's Stats page (or sync them) before judging this product.", "insufficient")
    if m["orders"] > 0 and m["margin"] is not None and m["margin"] < float(capital.margin_floor(db, p.business_model)):
        return rec("reprice", f"Sales exist but the realized margin is {m['margin']}%, below your minimum of {capital.margin_floor(db, p.business_model)}%.",
                   "moderate" if m["orders"] >= 3 else "weak")
    if days_live < pol.min_days_for_decision or m["visits"] < pol.min_visits_for_decision:
        return rec("collect_more", f"Too little evidence to conclude anything: your policy asks for {pol.min_visits_for_decision} visits and "
                   f"{pol.min_days_for_decision} days. Keep it live and promote it organically.", "insufficient")
    if m["orders"] == 0:
        if days_live >= 3 * pol.min_days_for_decision and m["visits"] >= 3 * pol.min_visits_for_decision:
            return rec("discontinue", "Many visits over a long period and no sale. Consider stopping it and not renewing the listing.", "moderate")
        if m["visits"] >= 2 * pol.min_visits_for_decision:
            return rec("pause", "Visitors come but nobody buys. Pause promotion and change one thing (photos, price or title) as an experiment.", "moderate")
        return rec("improve", "Enough visits to judge the listing, no sale yet. Improve the first photo, the title or the price.", "weak")
    if m["orders"] >= 5 and (m["conversion"] or 0) >= 2 and m["profit"] >= pol.min_contribution * m["orders"]:
        return rec("expand", "Repeated sales with a healthy contribution. Consider a variation for the same customer.", "moderate")
    return rec("maintain", "Selling with a positive contribution. Keep it as it is and keep measuring.", "weak" if m["orders"] < 5 else "moderate")


def product_rows(db: Session, env: str, days: int = 90) -> list[dict[str, Any]]:
    now = utcnow()
    out = []
    for p in db.scalars(select(Product).where(Product.environment == env).order_by(Product.updated_at.desc()).limit(300)):
        pub = published_at(db, p) if p.stage == "published" else None
        start = max(pub, now - timedelta(days=days)) if pub else now - timedelta(days=days)
        m = metrics(db, env, p, start, now)
        days_live = (now - pub).days if pub else None
        stage = lifecycle.product_stage(p, m if pub else None)
        out.append({"id": p.id, "name": p.name, "product_type": p.product_type, "business_model": p.business_model,
                    "lifecycle": lifecycle.view(stage), "days_live": days_live, "metrics": m,
                    "time_hours": round((p.meta.get("time_minutes") or 0) / 60, 1),
                    "recommendation": recommend(db, p, m, days_live) if pub and stage not in ("paused", "discontinued") else None})
    return out


def overview(db: Session, env: str) -> dict[str, Any]:
    rows = product_rows(db, env)
    live = [r for r in rows if r["days_live"] is not None and r["lifecycle"]["key"] not in ("paused", "discontinued")]
    exps = experiments(db, env)
    return {"currency": S.load(db, S.General).reporting_currency, "products": rows, "experiments": exps, "decisions": lifecycle.history(db, env, limit=50),
            "summary": {"live": len(live), "orders": capital.orders_count(db, env)["total"],
                        "running_experiments": sum(1 for e in exps if e["status"] == "running"),
                        "need_evidence": sum(1 for r in live if (r["recommendation"] or {}).get("action") == "collect_more")},
            "thresholds": {"visits": capital.policy(db).min_visits_for_decision, "days": capital.policy(db).min_days_for_decision},
            "notes": ["Impressions are not available from the Etsy API; enter them from Etsy's Stats page if you want them here.",
                      "Recommendations are rules applied to your own figures, not predictions."]}


# ---- product decisions ---------------------------------------------------------------------------
def set_product_state(db: Session, p: Product, state: str, reason: str, actor: str) -> None:
    if state not in ("paused", "discontinued", "active"):
        raise AppError("bad_state", "Choose paused, discontinued or active")
    m = dict(p.meta)
    if state == "active":
        m.pop("lifecycle", None)
    else:
        m["lifecycle"] = state
    p.meta = m
    now = utcnow()
    lifecycle.record(db, env=p.environment, entity_type="product", entity_id=p.id, name=p.name, decision=state, reason=reason, actor=actor,
                     evidence=metrics(db, p.environment, p, now - timedelta(days=90), now))


def set_time(db: Session, p: Product, minutes: int) -> None:
    p.meta = {**p.meta, "time_minutes": max(0, minutes)}


# ---- experiments ---------------------------------------------------------------------------------
def _window(db: Session, e: Experiment, before: bool) -> dict[str, Any] | None:
    if not e.product_id or not e.started_at:
        return None
    p = db.get(Product, e.product_id)
    end = e.ended_at or utcnow()
    length = max(end - e.started_at, timedelta(days=1))
    a, b = (e.started_at - length, e.started_at) if before else (e.started_at, end)
    return jsonable_encoder(metrics(db, e.environment, p, a, b) | {"from": a.date().isoformat(), "to": b.date().isoformat()})


def exp_view(db: Session, e: Experiment) -> dict[str, Any]:
    p = db.get(Product, e.product_id) if e.product_id else None
    current = _window(db, e, False) if e.status == "running" else e.observed or None
    pol = capital.policy(db)
    enough = bool(current) and current.get("visits", 0) >= pol.min_visits_for_decision
    return {"id": e.id, "title": e.title, "hypothesis": e.hypothesis, "change": e.change, "metric": e.metric, "target": e.target,
            "budget": e.budget, "time_minutes": e.time_minutes, "status": e.status, "started_at": e.started_at, "review_on": e.review_on,
            "ended_at": e.ended_at, "product": {"id": p.id, "name": p.name} if p else None, "baseline": e.baseline or None,
            "current": current, "enough_evidence": enough, "verdict": e.verdict, "verdict_label": ACTIONS.get(e.verdict, ""),
            "outcome": e.outcome, "created_at": e.created_at}


def experiments(db: Session, env: str) -> list[dict[str, Any]]:
    return [exp_view(db, e) for e in db.scalars(select(Experiment).where(Experiment.environment == env).order_by(Experiment.created_at.desc()).limit(100))]


def create_experiment(db: Session, env: str, *, product_id: str | None, title: str, hypothesis: str, change: str, metric: str,
                      target: str, budget: Decimal, review_days: int, actor: str) -> Experiment:
    if metric not in METRICS:
        raise AppError("bad_metric", "Unknown metric")
    if product_id and not (p := db.get(Product, product_id)) or (product_id and p.environment != env):
        raise AppError("bad_product", "Unknown product")
    if budget > 0:
        capital.require_spend(db, env, "experiment", budget, "This experiment's budget")
    e = Experiment(environment=env, product_id=product_id, title=title, hypothesis=hypothesis, change=change, metric=metric, target=target,
                   budget=budget, status="planned", review_on=date.today() + timedelta(days=review_days), created_by=actor)
    db.add(e)
    db.flush()
    if budget > 0:  # held against the experiment budget and the reserve until the experiment ends
        capital.reserve(db, env, key=f"experiment:{e.id}", budget="experiment", amount=budget, operation="experiment",
                        what=f"Experiment budget: {title}", actor=actor, entity=e)
    return e


def start_experiment(db: Session, e: Experiment) -> None:
    if e.status != "planned":
        raise AppError("bad_state", "Only a planned experiment can start")
    e.status, e.started_at = "running", utcnow()
    e.baseline = _window(db, e, True) or {}


def conclude(db: Session, e: Experiment, *, verdict: str, outcome: str, time_minutes: int, actor: str, abandon: bool = False) -> None:
    if e.status not in ("running", "planned"):
        raise AppError("bad_state", "This experiment is already closed")
    if not abandon and verdict not in ACTIONS:
        raise AppError("bad_verdict", "Choose what to do next")
    e.ended_at = utcnow()
    e.observed = _window(db, e, False) or {}
    e.status = "abandoned" if abandon else "concluded"
    e.verdict, e.outcome, e.time_minutes = ("" if abandon else verdict), outcome, time_minutes
    # The unused hold is released; money really spent is recorded as an expense in the ledger.
    capital.mark(db, e.environment, f"experiment:{e.id}", "released", actor, "experiment closed")
    lifecycle.record(db, env=e.environment, entity_type="experiment", entity_id=e.id, name=e.title,
                     decision="abandoned" if abandon else verdict, reason=outcome, actor=actor,
                     evidence={"baseline": e.baseline, "observed": e.observed, "hypothesis": e.hypothesis})
