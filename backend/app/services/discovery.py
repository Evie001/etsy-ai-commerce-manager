"""Generate Product Ideas: one click from market data to ranked, costed product proposals.

Reuses the market collection (`market/collect.py`), the idea generator and the scoring and gates in
`opportunities.py`. Nothing here invents a figure: when data is missing the card says so and the limitation is listed.
"""
import time
from decimal import Decimal
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import CollectionRun, Job, Observation, Opportunity, Workflow, utcnow
from . import opportunities, research
from . import settings as S
from . import workflow as W
from .catalog import get_type
from .platform import get_credential

D = Decimal
SOURCE_NOTE = {
    "not_connected": "is not connected", "expired": "refused the saved key; reconnect it", "error": "did not answer properly",
    "unreachable": "could not be reached", "quota": "has no credits left this month", "limit": "reached the spending limit you set",
    "denied": "refused access", "blocked": "was blocked by a safety rule", "off": "is switched off",
    "needs_permission": "needs written permission first", "skipped": "only knows today's data",
    "free_mode": "costs money, so Free Mode keeps it off", "payment": "started asking for payment and was switched off"}


def _latest_run(db: Session, env: str) -> CollectionRun | None:
    return db.scalar(select(CollectionRun).where(CollectionRun.environment == env, CollectionRun.status.in_(("succeeded", "partial")))
                     .order_by(CollectionRun.created_at.desc()).limit(1))


def freshness(db: Session, env: str) -> dict[str, Any]:
    """Is the evidence recent enough to generate ideas without asking the sources again?"""
    hours = S.load(db, S.Market).stale_after_hours
    run = _latest_run(db, env)
    newest = db.scalar(select(Observation.retrieved_at).where(Observation.environment == env).order_by(Observation.retrieved_at.desc()).limit(1))
    age = (utcnow() - newest).total_seconds() / 3600 if newest else None
    return {"fresh": age is not None and age <= hours, "age_hours": None if age is None else round(age, 1), "stale_after_hours": hours,
            "last_run": run.id if run else None, "last_run_at": run.finished_at if run else None}


# ---- steps ---------------------------------------------------------------------------------------
def _business(db: Session, wf: Workflow) -> str:
    """Current performance and capital set the bar: an idea the budget cannot carry is rejected later, not recommended."""
    from . import capital, learning
    pos = capital.position(db, wf.environment)
    perf = learning.overview(db, wf.environment)["summary"]
    wf.result = {**wf.result, "capital": {k: str(pos[k]) for k in ("available_cash", "spendable", "reserve_minimum", "realized_profit", "currency")}
                 | {"capital_status": pos["capital_status"]}, "performance": perf}
    money = (f"{pos['spendable']} {pos['currency']} can be spent above your reserve of {pos['reserve_minimum'] or 0}"
             if pos["spendable"] is not None else f"No money limit set; {pos['realized_profit']} {pos['currency']} profit recorded")
    return f"{money}; {perf['live']} live products, {perf['orders']} orders so far"


def _review(db: Session, wf: Workflow) -> str:
    f = jsonable_encoder(freshness(db, wf.environment))  # stored as JSON: dates become strings
    wf.result = {**wf.result, "freshness": f}
    if f["age_hours"] is None:
        return "No market data yet, so it will be collected now"
    return f"Newest market data is {f['age_hours']:.0f} hours old" + ("" if f["fresh"] else ", which is too old")


def _refresh(db: Session, wf: Workflow) -> str:
    from .market import collect
    if wf.result.get("freshness", {}).get("fresh") and not wf.params.get("force"):
        return "Skipped: the data is recent enough"
    # A collection the scheduler or another click started is joined rather than duplicated.
    other = db.scalar(select(Job).where(Job.kind == "research.collect", Job.status.in_(("queued", "running", "cancelling"))))
    if other:
        for _ in range(600):
            time.sleep(3)
            db.refresh(other)
            if other.status not in ("queued", "running", "cancelling"):
                break
        run = db.get(CollectionRun, other.params.get("run_id", "")) if other.params.get("run_id") else _latest_run(db, wf.environment)
    else:
        m = S.load(db, S.Market)
        a, b = collect.window(m.schedule_period)
        run = CollectionRun(environment=wf.environment, period=m.schedule_period, starts_on=a, ends_on=b, trigger="manual", started_by=wf.started_by,
                            counts={}, sources={}, summary={}, job_id=wf.job_id,
                            stages=[{"key": k, "label": label, "status": "waiting", "detail": ""} for k, label in collect.STAGES])
        db.add(run)
        db.commit()
        rid = run.id
        try:
            collect.execute(db, run, lambda pct, msg: None)
        except Exception as e:
            db.rollback()
            collect.mark_stopped(db, rid, "failed", getattr(e, "message", "Unexpected error"))
            raise
        run = db.get(CollectionRun, rid)
    if run is None:
        raise AppError("no_run", "Market data could not be collected")
    wf.result = {**wf.result, "run_id": run.id, "from_refresh": [x["id"] for x in run.summary.get("opportunities", [])],
                 "ideas_note": run.summary.get("ideas_note", "")}
    c = run.counts
    return f"{c.get('records', 0)} new figures from {sum(1 for s in run.sources.values() if s.get('status') == 'ok')} sources"


def _ideas(db: Session, wf: Workflow) -> str:
    want = S.load(db, S.Automation).opportunities_per_run
    if wf.result.get("from_refresh"):
        return f"{len(wf.result['from_refresh'])} ideas created from the new data"
    run = _latest_run(db, wf.environment)
    kws = [r["keyword"] for r in research.keyword_table(db, wf.environment, limit=200)]
    if not kws:
        raise AppError("no_research", "No market figure is available, so no idea was invented. Connect a data source in Settings, then try again.",
                       status=409)
    made: list[Opportunity] = []
    note = ""
    if S.load(db, S.Market).use_ai:
        try:
            made, _ = opportunities.generate(db, want, keywords=kws, run_id=run.id if run else wf.id, confirmed=bool(wf.params.get("confirmed")))
        except AppError as e:
            if e.code == "cost_confirmation":
                raise
            note = e.message
    if not made and run is not None:
        from .market import collect
        from .market.store import Ctx
        made = collect.rule_ideas(Ctx(db, run, S.load(db, S.Preferences).target_countries or ["US"]), kws, want)
        note = f"Built by rules, without AI. {note}".strip()
    wf.result = {**wf.result, "from_refresh": [o.id for o in made], "ideas_note": note}
    return f"{len(made)} ideas from existing data" + (f". {note}" if note else "")


def _rank(db: Session, wf: Workflow) -> str:
    want = S.load(db, S.Automation).opportunities_per_run
    rows = list(db.scalars(select(Opportunity).where(Opportunity.environment == wf.environment,
                                                     Opportunity.status.in_(("new", "saved", "monitoring", "insufficient")), ~Opportunity.data_expired)))
    for o in rows:
        opportunities.evaluate(db, o)
    fresh = set(wf.result.get("from_refresh", []))
    from . import costs
    digital_first = costs.free_mode(db)  # no stock, no supplier bills, no shipping: nothing to pay before a sale
    rows.sort(key=lambda o: (o.eligible, digital_first and o.business_model == "digital", o.id in fresh, o.score), reverse=True)
    top = [o for o in rows if o.status == "new"][:want]
    passed = [o for o in top if o.eligible]
    weak = len(top) - len(passed)
    # The run may conclude that nothing deserves a recommendation; it never promotes a weak idea to fill the list.
    if passed:
        conclusion = {"verdict": "found", "count": len(passed),
                      "message": f"{len(passed)} of {len(top)} ideas pass every check, including your capital policy. Review the evidence before approving."}
    elif top:
        conclusion = {"verdict": "none", "count": 0,
                      "message": "No idea meets your criteria right now. Preserving capital is the right move: nothing is recommended. "
                                 "Try again when new market data arrives, or review the rejected ideas to see which check failed."}
    else:
        conclusion = {"verdict": "none", "count": 0, "message": "No idea could be supported by evidence this time. Nothing is recommended."}
    wf.result = {**wf.result, "opportunities": [o.id for o in top], "eligible": len(passed), "rejected_by_checks": weak,
                 "conclusion": conclusion, "limitations": limitations(db, wf.environment)}
    if not top:
        return "No idea could be supported by evidence this time"
    return f"{len(top)} ideas challenged: {len(passed)} pass every check, {weak} rejected by the checks"


W.flow("discover", [W.Step("business", "Reviewing business performance and available capital", _business),
                    W.Step("review", "Reviewing existing market data", _review),
                    W.Step("refresh", "Collecting permitted market information", _refresh),
                    W.Step("ideas", "Identifying and costing opportunities", _ideas),
                    W.Step("rank", "Challenging assumptions, rejecting weak ideas and ranking the rest", _rank)])


def start(db: Session, actor: str, force: bool = False, confirmed: bool = False) -> Workflow:
    env = S.workspace(db)
    return W.start(db, "discover", entity_id=f"discover-{env}", actor=actor, params={"force": force, "confirmed": confirmed}, environment=env)


# ---- what the owner sees -------------------------------------------------------------------------
def limitations(db: Session, env: str) -> list[str]:
    """Plain statements of what could not be measured. Shown instead of invented figures."""
    out = []
    run = _latest_run(db, env)
    from .market import sources as src
    for k, s in (run.sources if run else {}).items():
        st = s.get("status")
        if st in SOURCE_NOTE and k in src.SOURCES and src.SOURCES[k].access != "unavailable":
            out.append(f"{src.SOURCES[k].label} {SOURCE_NOTE[st]}.")
    pref = S.load(db, S.Preferences)
    if "pod" in pref.business_models and not get_credential(db, "printful") and not get_credential(db, "printify") and env == "live":
        out.append("No supplier is connected, so printed products have no verified cost and cannot pass the profit check.")
    from .ai import router
    if not router.ai_on(db) and env == "live":
        out.append("No local AI model is running, so ideas are built by simple rules from keyword data. Start Ollama to improve them.")
    if not get_credential(db, "alura"):
        out.append("Without Alura there are no Etsy search counts, competition or market prices; demand comes from Google, Pinterest or Wikipedia only.")
    return out[:8]


def _num(x: Any) -> Decimal | None:
    try:
        return D(str(x)) if x not in (None, "") else None
    except Exception:
        return None


def card(db: Session, o: Opportunity) -> dict[str, Any]:
    """A product idea in plain words. Every figure keeps its source; missing ones are None, never guessed."""
    e, i = o.economics or {}, o.inputs or {}
    comps = {c["key"]: c for c in (o.scoring or {}).get("components", [])}
    trend = None
    ev = (comps.get("demand") or {}).get("evidence", "")
    import re
    m = re.search(r"([+-]\d+)%", ev)
    if m:
        v = int(m.group(1))
        trend = "rising" if v > 5 else "falling" if v < -5 else "steady"
    cost = None
    if (pc := _num(i.get("production_cost"))) is not None and (sc := _num(i.get("shipping_cost"))) is not None:
        cost = pc + sc
    elif o.business_model == "digital":
        cost = D(0)
    fees = _num(e.get("fees_total"))
    demand = (comps.get("demand") or {})
    dev = demand.get("evidence", "")
    level = ("No demand evidence" if demand.get("value") is None else
             "Measured Etsy demand" if "searches/month" in dev and "Google" not in dev else "Indirect signals only (Google, Pinterest or Wikipedia)")
    pod_warning = None
    if o.business_model == "pod":
        days = S.load(db, S.General).payout_delay_days
        pod_warning = (f"Needs working capital: for each order you pay the supplier about {cost or '?'} {e.get('currency') or ''} for production and "
                       f"shipping before Etsy pays you (payout after about {days} days). Samples are extra.").replace("  ", " ")
    blockers = [f for f in o.filters if f["status"] == "fail"]
    reviews = [f for f in o.filters if f["status"] == "review"]
    return {
        "id": o.id, "name": o.name, "concept": o.concept, "type": get_type(o.product_type).label, "product_type": o.product_type,
        "business_model": o.business_model, "audience": o.audience or "Not specified", "why": o.differentiation or o.concept,
        "keywords": o.keywords[:5], "evidence": o.evidence, "competition": (o.scoring or {}).get("competition_level"), "trend": trend,
        "price": _num(i.get("price")), "price_source": i.get("price_source", ""), "price_from_market": bool(i.get("price")) and not i.get("price_circular"),
        "currency": e.get("currency") or S.load(db, S.General).listing_currency,
        "cost": cost, "cost_source": i.get("cost_detail", "") if o.business_model != "digital" else "Digital download: no production cost",
        "fees": fees, "profit": _num(e.get("contribution_profit")), "margin": _num(e.get("margin_percent")),
        "score": float(o.score), "confidence": (o.scoring or {}).get("confidence"), "coverage": (o.scoring or {}).get("coverage_percent"),
        "eligible": o.eligible, "status": o.status, "risks": [*o.risks, *[f["message"] for f in reviews]][:6],
        "blockers": [f"{f['name']}: {f['message']}" for f in blockers], "supplier": o.supplier or None,
        "components": list(comps.values()), "filters": o.filters, "data_expired": o.data_expired, "created_at": o.created_at,
        "evidence_level": level, "capital_warning": pod_warning, "free_tools": free_tools(o.product_type),
        "free_tools_note": FREE_TOOLS.get(o.product_type, "Needs a supplier account (free) and money for each order")}


# What can be made entirely with free tools: ChatGPT by hand for pictures, the app's own generators for the files.
FREE_TOOLS = {"planner": "The app builds the planner PDF itself", "template": "Artwork from ChatGPT; the app makes the PDF, PNG and ZIP",
              "wall_art": "Artwork from ChatGPT; the app makes the print-size files and ZIP", "invitation": "Artwork from ChatGPT; the app makes PDF and PNG",
              "budget": "The app builds the spreadsheet itself"}


def free_tools(product_type: str) -> bool:
    return product_type in FREE_TOOLS


def ideas_view(db: Session, wf: Workflow | None, env: str) -> dict[str, Any]:
    ids = (wf.result.get("opportunities") if wf else None) or []
    shown = [o for x in ids if (o := db.get(Opportunity, x)) and o.status in ("new", "saved")]
    saved = list(db.scalars(select(Opportunity).where(Opportunity.environment == env, Opportunity.status == "saved")
                            .order_by(Opportunity.updated_at.desc()).limit(20)))
    if not ids:  # nothing generated yet in this session: show the best open ideas
        shown = list(db.scalars(select(Opportunity).where(Opportunity.environment == env, Opportunity.status == "new", ~Opportunity.data_expired)
                                .order_by(Opportunity.eligible.desc(), Opportunity.score.desc()).limit(S.load(db, S.Automation).opportunities_per_run)))
    return {"workflow": W.view(wf), "ideas": [card(db, o) for o in shown if o.status == "new"],
            "saved": [card(db, o) for o in saved], "freshness": freshness(db, env),
            "limitations": (wf.result.get("limitations") if wf else None) or limitations(db, env),
            "note": (wf.result.get("ideas_note") if wf else "") or ""}

