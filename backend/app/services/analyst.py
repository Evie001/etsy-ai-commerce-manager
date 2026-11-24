"""Dashboard metrics, rule-based recommendations, the AI second opinion and the assistant."""
import json
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Design,
    Fulfillment,
    Listing,
    ListingStat,
    Opportunity,
    Order,
    OrderItem,
    Product,
    Recommendation,
    SupplierItem,
    utcnow,
)
from . import finance, research
from . import settings as S
from .ai import router
from .platform import audit, notify

D0 = Decimal(0)


# ---- metrics -------------------------------------------------------------------------------------
def product_performance(db: Session, env: str, start: datetime, end: datetime) -> list[dict]:
    rows: dict[str, dict] = {}
    for r in finance.entries(db, env, start, end):
        if not r.product_id:
            continue
        x = rows.setdefault(r.product_id, {"revenue": D0, "profit": D0})
        if r.category in finance.INCOME:
            x["revenue"] += r.amount_base
        if r.category not in finance.NON_PNL:
            x["profit"] += r.amount_base
    units = dict(db.execute(select(OrderItem.product_id, func.sum(OrderItem.quantity)).join(Order, Order.id == OrderItem.order_id)
                 .where(Order.environment == env, Order.ordered_at >= start, Order.ordered_at < end, Order.status != "cancelled",
                        OrderItem.product_id.is_not(None)).group_by(OrderItem.product_id)).all())
    visits = dict(db.execute(select(ListingStat.product_id, func.sum(ListingStat.visits)).where(
        ListingStat.environment == env, ListingStat.day >= start.date(), ListingStat.day < end.date() + timedelta(days=1))
        .group_by(ListingStat.product_id)).all())
    out = []
    for p in db.scalars(select(Product).where(Product.environment == env, ~Product.archived)):
        x = rows.get(p.id, {"revenue": D0, "profit": D0})
        u, v = int(units.get(p.id) or 0), visits.get(p.id)
        out.append({"id": p.id, "name": p.name, "stage": p.stage, "units": u, "revenue": finance.q(x["revenue"]),
                    "profit": finance.q(x["profit"]), "visits": v, "conversion": round(u / v * 100, 2) if v else None,
                    "margin": float(finance.q(x["profit"] / x["revenue"] * 100)) if x["revenue"] else None})
    return sorted(out, key=lambda x: x["profit"], reverse=True)


def dashboard(db: Session, env: str, start: datetime, end: datetime) -> dict[str, Any]:
    span = end - start
    cur, prev = finance.pnl(db, env, start, end), finance.pnl(db, env, start - span, start)

    def conv(a, b):
        v = db.scalar(select(func.sum(ListingStat.visits)).where(ListingStat.environment == env, ListingStat.day >= a.date(),
                                                                 ListingStat.day <= b.date()))
        n = db.scalar(select(func.count()).select_from(Order).where(Order.environment == env, Order.ordered_at >= a,
                                                                    Order.ordered_at < b, Order.status != "cancelled"))
        return round(n / v * 100, 2) if v else None

    def count(stmt):
        return db.scalar(select(func.count()).select_from(stmt.subquery()))
    perf = product_performance(db, env, start, end)
    sold = [p for p in perf if p["units"]]
    live = [p for p in perf if p["stage"] == "published"]
    flow = finance.cash_flow(db, env, 30)
    return {
        "environment": env, "currency": cur["currency"], "nature": cur["nature"], "current": cur, "previous": prev,
        "conversion": {"current": conv(start, end), "previous": conv(start - span, start)},
        "active_listings": count(select(Listing.id).join(Product, Product.id == Listing.product_id).where(
            Product.environment == env, Listing.status == "published")),
        "pending_approvals": {
            "opportunities": count(select(Opportunity.id).where(Opportunity.environment == env, Opportunity.status == "new")),
            "designs": count(select(Design.id).join(Product, Product.id == Design.product_id).where(
                Product.environment == env, Design.status == "draft")),
            "listings": count(select(Product.id).where(Product.environment == env, Product.stage == "approval"))},
        "pending_orders": count(select(Order.id).where(Order.environment == env, Order.status.in_(
            ("new", "ready", "needs_attention")))),
        "best": sold[:5], "worst": [x for x in sorted((sold or live), key=lambda x: (x["profit"], x["units"]))
                  if len(sold) > 5 or x["profit"] < 0 or x["id"] not in {b["id"] for b in sold[:5]}][:5],
        "series": finance.daily_series(db, env, start, end),
        "cash": {k: flow[k] for k in ("available_capital", "outstanding_payouts", "lowest_balance", "lowest_on", "shortfall", "nature")},
        "recommendations": [jsonable_encoder(rec_dict(r)) for r in db.scalars(select(Recommendation).where(
            Recommendation.environment == env, Recommendation.status == "open").order_by(Recommendation.created_at.desc()).limit(4))],
    }


def rec_dict(r: Recommendation) -> dict:
    return {c: getattr(r, c) for c in ("id", "kind", "title", "supporting_data", "reasoning", "expected_benefit", "risks",
                                       "confidence", "action", "origin", "status", "product_id", "created_at", "environment")}


# ---- rules ---------------------------------------------------------------------------------------
class Rec(BaseModel):
    kind: str
    title: str
    data: dict[str, Any]
    reasoning: str
    benefit: str
    risks: str
    confidence: Literal["low", "medium", "high"]
    action: str
    product_id: str | None = None
    key: str


def rules(db: Session, env: str) -> list[Rec]:
    now = utcnow()
    pref, auto = S.load(db, S.Preferences), S.load(db, S.Automation)
    a30, a60 = now - timedelta(days=30), now - timedelta(days=60)
    cur = {p["id"]: p for p in product_performance(db, env, a30, now)}
    old = {p["id"]: p for p in product_performance(db, env, a60, a30)}
    out: list[Rec] = []
    for pid, p in cur.items():
        name, u = p["name"], p["units"]
        conf = "high" if u >= 20 else "medium" if u >= 5 else "low"
        if u and p["margin"] is not None and p["profit"] < 0:
            out.append(Rec(kind="unprofitable", title=f"{name} is losing money", data={"units_30d": u, "profit_30d": p["profit"],
                       "margin_percent": p["margin"]}, confidence=conf, product_id=pid, key=f"loss:{pid}",
                       reasoning=f"{u} units in 30 days produced {p['profit']} of contribution.",
                       benefit="Stops further losses on each sale.", risks="A higher price may reduce sales; pausing removes search history.",
                       action="Raise the price above break-even or pause the listing."))
        elif u and p["margin"] is not None and p["margin"] < float(pref.min_margin_percent):
            out.append(Rec(kind="increase_price", title=f"Raise the price of {name}", data={"margin_percent": p["margin"],
                       "minimum_percent": pref.min_margin_percent, "units_30d": u}, confidence=conf, product_id=pid,
                       key=f"price:{pid}", reasoning=f"Margin {p['margin']:.1f}% is under your {pref.min_margin_percent}% minimum.",
                       benefit="Restores your minimum margin on each order.", risks="Demand may fall; the effect is unknown until tested.",
                       action="Open the product and compare the recommended price."))
        if p["visits"] and p["visits"] >= 100 and p["conversion"] is not None and p["conversion"] < 1:
            out.append(Rec(kind="improve_listing", title=f"{name} gets visits but few sales", data={"visits_30d": p["visits"],
                       "conversion_percent": p["conversion"]}, confidence="medium", product_id=pid, key=f"conv:{pid}",
                       reasoning="At least 100 visits with conversion under 1%. Shoppers arrive but leave.",
                       benefit="Better images, price or copy could turn existing visits into orders.",
                       risks="Edits can temporarily change search placement.", action="Review the first image, price and description."))
        o = old.get(pid)
        if o and o["units"] >= 5 and u < o["units"] * 0.5:
            out.append(Rec(kind="declining", title=f"Sales of {name} halved", data={"units_30d": u, "units_previous_30d": o["units"]},
                       confidence="medium", product_id=pid, key=f"decline:{pid}", reasoning=f"{o['units']} units became {u}.",
                       benefit="Finding the cause early limits lost sales.", risks="The drop may be seasonal.",
                       action="Check seasonality, stock, reviews and recent edits."))
        if u >= 10 and p["margin"] and p["margin"] >= float(pref.min_margin_percent) and p["profit"] > 0:
            out.append(Rec(kind="expand", title=f"Create variations of {name}", data={"units_30d": u, "profit_30d": p["profit"]},
                       confidence=conf, product_id=pid, key=f"expand:{pid}", reasoning="Consistent profitable sales.",
                       benefit="Related designs can reuse proven demand.", risks="Variations may compete with the original.",
                       action="Create two or three new designs for the same audience."))
        pr = db.get(Product, pid)
        pub = db.scalar(select(Listing).where(Listing.product_id == pid, Listing.status == "published").limit(1))
        if pub and not u and pub.updated_at < now - timedelta(days=60):
            out.append(Rec(kind="stale", title=f"{name} has not sold recently", data={"units_30d": 0, "stage": pr.stage},
                       confidence="low", product_id=pid, key=f"stale:{pid}", reasoning="Published over 60 days ago with no sale in 30 days.",
                       benefit="Refreshing or retiring it focuses effort and saves renewal fees.", risks="Seasonal items may recover.",
                       action="Refresh keywords and images, or let the listing expire."))
        if pub and pub.quality.get("score", 100) < 60:
            out.append(Rec(kind="seo", title=f"Improve the listing quality of {name}", data={"quality_score": pub.quality["score"]},
                       confidence="medium", product_id=pid, key=f"seo:{pid}", reasoning="The listing quality score is below 60.",
                       benefit="Better keyword coverage and completeness.", risks="Score is a heuristic, not an Etsy ranking.",
                       action="Generate a new listing variant and compare."))
    # supplier cost drift: invoiced versus planned
    drift: dict[str, list[tuple[Decimal, Decimal]]] = defaultdict(list)
    for o, f in db.execute(select(Order, Fulfillment).join(Fulfillment, Fulfillment.order_id == Order.id).where(
            Order.environment == env, Fulfillment.cost_nature == "actual", Order.ordered_at >= a30)).all():
        ids = {i.product_id for i in o.items}
        if len(ids) == 1 and (pid := ids.pop()) and (p := db.get(Product, pid)) and p.production_cost is not None:
            n = sum(i.quantity for i in o.items)
            drift[pid].append((f.cost, p.production_cost * n + (p.shipping_cost or D0)))
    for pid, xs in drift.items():
        real, plan = sum((x[0] for x in xs), D0), sum((x[1] for x in xs), D0)
        if plan and real > plan * Decimal("1.1"):
            p = db.get(Product, pid)
            out.append(Rec(kind="supplier_cost", title=f"Supplier cost of {p.name} rose", data={"invoiced": finance.q(real),
                       "planned": finance.q(plan), "orders": len(xs)}, confidence="high", product_id=pid, key=f"cost:{pid}",
                       reasoning=f"Invoices are {(real / plan - 1) * 100:.0f}% above the recorded cost.",
                       benefit="Correct costs keep prices profitable.", risks="Some invoices may include one-off charges.",
                       action="Update the product cost and review the price."))
    m = finance.pnl(db, env, a30, now)
    if m["advertising"] > 0 and m["roas"] is not None and m["roas"] < 2:
        out.append(Rec(kind="ads", title="Advertising is returning little", data={"spend_30d": m["advertising"], "roas": m["roas"]},
                   confidence="medium", key="ads", reasoning=f"Total revenue is only {m['roas']}× ad spend.",
                   benefit="Lower spend improves profit directly.", risks="Less traffic; some sales come from ads.",
                   action="Reduce the daily ad budget and watch revenue for two weeks."))
    cf = finance.cash_flow(db, env, 30)
    if cf["shortfall"]:
        out.append(Rec(kind="cash", title="Cash may run short", data={"lowest_balance": cf["lowest_balance"], "on": cf["lowest_on"]},
                   confidence="medium", key="cash", reasoning="The forecast goes below zero before payouts arrive.",
                   benefit="Avoids unfulfilled orders.", risks="The forecast repeats recent averages and may be wrong.",
                   action="Add working capital or lower daily supplier limits."))
    if env == "live" and (b := router.budget_status(db)) and auto.ai_monthly_limit and b["month"] > auto.ai_monthly_limit * Decimal("0.8"):
        out.append(Rec(kind="ai_cost", title="AI spend is near its monthly limit", data=jsonable_encoder(b), confidence="high",
                   key="ai", reasoning="More than 80% of the limit is used.", benefit="Prevents interrupted work.",
                   risks="None.", action="Route light tasks to Ollama or raise the limit."))
    for r in research.keyword_table(db, env, limit=40):
        mom = (r.get("trend") or {}).get("momentum_percent")
        if mom and mom >= 25 and not db.scalar(select(Opportunity.id).where(Opportunity.environment == env,
                                                                           Opportunity.keywords.contains([r["keyword"]])).limit(1)):
            out.append(Rec(kind="niche", title=f"Rising interest: {r['keyword']}", data={"momentum_percent": mom}, confidence="low",
                       key=f"niche:{r['keyword']}", reasoning=f"Imported trend data rose {mom}% quarter on quarter.",
                       benefit="Early entry into a growing search.", risks="Relative interest says nothing about absolute volume.",
                       action="Import volume data and generate opportunities for this keyword."))
    old_costs = db.scalar(select(func.count()).select_from(SupplierItem).where(SupplierItem.environment == env,
                          SupplierItem.retrieved_at < now - timedelta(days=30)))
    if old_costs:
        out.append(Rec(kind="refresh", title="Supplier prices are over 30 days old", data={"offers": old_costs}, confidence="high",
                   key="stale-costs", reasoning="Profit estimates use these prices.", benefit="Accurate margins.", risks="None.",
                   action="Refresh supplier offers."))
    return out


def analyse(db: Session, env: str, use_ai: bool = False, confirmed: bool = False) -> dict[str, int]:
    found = rules(db, env)
    keys = {r.key for r in found}
    existing = {r.dedupe_key: r for r in db.scalars(select(Recommendation).where(Recommendation.environment == env,
                                                                                Recommendation.status.in_(("open", "dismissed"))))}
    added = 0
    for r in found:
        e = existing.get(r.key)
        if e:
            if e.status == "open":
                e.supporting_data, e.reasoning = jsonable_encoder(r.data), r.reasoning
            elif e.updated_at > utcnow() - timedelta(days=30):
                continue
            else:
                e.status = "open"
            continue
        db.add(Recommendation(environment=env, kind=r.kind, title=r.title[:200], supporting_data=jsonable_encoder(r.data),
                              reasoning=r.reasoning, expected_benefit=r.benefit, risks=r.risks, confidence=r.confidence, action=r.action,
                              dedupe_key=r.key, product_id=r.product_id))
        added += 1
    closed = 0
    for k, e in existing.items():
        if e.origin == "rules" and e.status == "open" and k not in keys:
            e.status, closed = "done", closed + 1
    ai = 0
    if use_ai:
        ai = _ai_recs(db, env, found, confirmed)
    if added:
        notify(db, f"{added} new recommendations", link="/analyst", dedupe=f"recs-{utcnow():%Y%m%d}-{env}")
    audit(db, "analyst", "analyse", summary=f"{added} new, {closed} resolved, {ai} from AI")
    return {"new": added, "resolved": closed, "ai": ai, "open": len(found)}


class AiRec(BaseModel):
    title: str = Field(max_length=180)
    supporting_metrics: list[str] = Field(min_length=1, max_length=6)
    reasoning: str = Field(max_length=1200)
    expected_benefit: str = Field(max_length=500)
    risks: str = Field(max_length=500)
    confidence: Literal["low", "medium"]  # a model may not claim high confidence
    action: str = Field(max_length=500)


class AiRecs(BaseModel):
    recommendations: list[AiRec] = Field(max_length=6)


def _ai_recs(db: Session, env: str, found: list[Rec], confirmed: bool) -> int:
    r = router.run(db, agent="business_intelligence", task="business analysis", tier="complex", prompt="business_summary",
                   variables=dict(count=3), schema=AiRecs, simulate=lambda: AiRecs(recommendations=[]),
                   data=json.dumps(jsonable_encoder({"metrics": snapshot(db, env), "existing": [x.title for x in found]})),
                   confirmed=confirmed)
    db.query(Recommendation).filter(Recommendation.environment == env, Recommendation.origin == "ai",
                                    Recommendation.status == "open").update({"status": "done"})
    for x in r.value.recommendations:
        db.add(Recommendation(environment=env, kind="ai", origin="ai", title=x.title, confidence=x.confidence, action=x.action,
                              supporting_data={"metrics": x.supporting_metrics, "model": f"{r.provider}/{r.model}"}, reasoning=x.reasoning,
                              expected_benefit=x.expected_benefit, risks=x.risks, dedupe_key=f"ai:{x.title[:80]}"))
    return len(r.value.recommendations)


# ---- assistant -----------------------------------------------------------------------------------
def snapshot(db: Session, env: str) -> dict[str, Any]:
    """Facts the assistant may use. Contains no buyer personal data and no secrets."""
    now = utcnow()
    orders = db.execute(select(Order.status, func.count()).where(Order.environment == env).group_by(Order.status)).all()
    cf = finance.cash_flow(db, env, 30)
    return jsonable_encoder({
        "workspace": env, "as_of": now, "last_30_days": finance.pnl(db, env, now - timedelta(days=30), now),
        "previous_30_days": finance.pnl(db, env, now - timedelta(days=60), now - timedelta(days=30)),
        "products": product_performance(db, env, now - timedelta(days=30), now)[:25], "orders_by_status": dict(orders),
        "cash": {k: v for k, v in cf.items() if k != "series"},
        "top_opportunities": [{"name": o.name, "score": o.score, "eligible": o.eligible, "status": o.status,
                               "evidence_coverage_percent": o.scoring.get("coverage_percent")} for o in db.scalars(
            select(Opportunity).where(Opportunity.environment == env).order_by(Opportunity.score.desc()).limit(10))],
        "keywords": [{"keyword": k["keyword"], "metrics": {m: f"{v['value']} {v['unit']} ({v['nature']})" for m, v in k["metrics"].items()}}
                     for k in research.keyword_table(db, env, limit=15)],
        "recommendations": [r.title for r in db.scalars(select(Recommendation).where(
            Recommendation.environment == env, Recommendation.status == "open").limit(15))],
        "ai_budget": router.budget_status(db), "automation": S.load(db, S.Automation).model_dump(include={
            "mode", "emergency_stop", "live_actions_enabled"})})


class Answer(BaseModel):
    answer: str = Field(max_length=4000)
    data_used: list[str] = Field(max_length=10)


def ask(db: Session, question: str, history: list[dict], confirmed: bool = False):
    env = S.workspace(db)
    convo = "\n".join(f"{h['role']}: {h['text'][:1500]}" for h in history[-6:])
    return router.run(db, agent="assistant", task="assistant answer", tier="standard", prompt="assistant", variables={}, schema=Answer,
                      data="BUSINESS DATA\n" + json.dumps(snapshot(db, env)) + (f"\n\nCONVERSATION SO FAR\n{convo}" if convo else "") +
                      f"\n\nQUESTION\n{question}", confirmed=confirmed,
                      simulate=lambda: Answer(answer="[Simulated] Configure an AI provider to get real answers.", data_used=[]))
