"""Job handlers and the scheduler."""
import logging
import threading
from datetime import timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core.db import SessionLocal
from ..core.errors import AppError
from ..models import CollectionRun, Design, DesignVersion, Job, Order, Product, ResearchDocument, Shop, utcnow
from . import analyst, jobs, listings, opportunities, orders, research, studio
from . import settings as S
from .ai import router
from .etsy.client import market_snapshot
from .jobs import JobContext, handler
from .platform import audit, notify

log = logging.getLogger(__name__)


# ---- research ------------------------------------------------------------------------------------
@handler("research.opportunities")
def _opps(ctx: JobContext):
    ctx.step(10, "Reading market evidence")
    made, r = opportunities.generate(ctx.db, int(ctx.params.get("count", 5)), niche=ctx.params.get("niche", ""),
                                     confirmed=bool(ctx.params.get("confirmed")))
    ctx.step(90, f"Scored {len(made)} opportunities")
    n = sum(o.eligible for o in made)
    notify(ctx.db, f"{len(made)} opportunities generated", f"{n} pass all mandatory filters", "info", "/opportunities", f"opp-{ctx.job.id}")
    return {"created": len(made), "eligible": n, "cost_usd": r.cost_usd, "model": f"{r.provider}/{r.model}", "cached": r.cached}


@handler("research.etsy_snapshot")
def _snap(ctx: JobContext):
    from .market.sources import require_etsy_permission
    require_etsy_permission(ctx.db)
    out = []
    kws = ctx.params["keywords"]
    for n, k in enumerate(kws):
        ctx.step(int(n / len(kws) * 100), f"Etsy search: {k}")
        total, prices, cur = market_snapshot(ctx.db, k)
        research.etsy_snapshot(ctx.db, k, total, prices, cur)
        out.append({"keyword": k, "listings": total, "price_sample": len(prices)})
        ctx.db.commit()
    return {"keywords": out}


class Insight(BaseModel):
    need: str = Field(max_length=300)
    excerpt: str = Field(max_length=300)
    kind: str = Field(max_length=40)


class Insights(BaseModel):
    insights: list[Insight] = Field(max_length=15)
    underserved_groups: list[str] = Field(max_length=6)
    personalization_ideas: list[str] = Field(max_length=8)


@handler("research.reviews")
def _reviews(ctx: JobContext):
    d = ctx.db.get(ResearchDocument, ctx.job.entity_id)
    ctx.step(20, "Analysing reviews")
    r = router.run(ctx.db, agent="competitor_analysis", task="review analysis", tier="standard", prompt="review_insights",
                   variables={"topic": d.topic}, schema=Insights, untrusted={"reviews": d.body},
                   simulate=lambda: Insights(insights=[], underserved_groups=[], personalization_ideas=[]),
                   confirmed=bool(ctx.params.get("confirmed")))
    hay = " ".join(d.body.lower().split())
    items = []
    for i in r.value.insights:  # an insight whose quote is not in the text is discarded, not shown
        ex = " ".join(i.excerpt.lower().strip(" .\"'“”…").split())
        if ex and ex in hay:
            items.append(i.model_dump())
    d.analysis = {"insights": items, "discarded_unsupported": len(r.value.insights) - len(items),
                  "underserved_groups": r.value.underserved_groups, "personalization_ideas": r.value.personalization_ideas,
                  "model": f"{r.provider}/{r.model}", "simulated": r.simulated, "nature": "estimated"}
    return {"insights": len(items)}


@handler("research.collect")
def _collect(ctx: JobContext):
    from .market import collect
    run_id = ctx.params.get("run_id")
    if not run_id:  # started by the scheduler
        run, _ = collect.start_scheduled(ctx.db, ctx.job)
        run_id = run.id
    try:
        return collect.execute(ctx.db, ctx.db.get(CollectionRun, run_id), ctx.step)
    except Exception as e:
        ctx.db.rollback()
        stopped = isinstance(e, jobs.Cancelled) or getattr(e, "code", "") == "emergency_stop"
        collect.mark_stopped(ctx.db, run_id, "cancelled" if stopped else "failed", getattr(e, "message", "Unexpected error"))
        raise


def recover_runs(db: Session) -> None:
    """Closes collections whose job is no longer alive and removes licensed data that has expired."""
    from .market import collect, store
    for r in db.scalars(select(CollectionRun).where(CollectionRun.status == "running")).all():
        j = db.get(Job, r.job_id) if r.job_id else db.scalar(select(Job).where(Job.entity_id == r.id).limit(1))
        if j is None or j.status not in ("queued", "running", "cancelling"):
            collect.mark_stopped(db, r.id, "failed", "Cancelled" if j and j.status == "cancelled" else "Interrupted")
    store.purge_expired(db)


# ---- creation ------------------------------------------------------------------------------------
@handler("design.generate")
def _design(ctx: JobContext):
    prompts = ctx.params["prompts"]
    ids = []
    for n, p in enumerate(prompts):
        ctx.step(int(n / len(prompts) * 100), f"Generating variation {n + 1} of {len(prompts)}")
        d = ctx.db.get(Design, ctx.job.entity_id)
        v = studio.generate_ai_version(ctx.db, d, p, ctx.params.get("quality", "medium"), bool(ctx.params.get("confirmed")))
        ids.append(v.id)
        ctx.db.commit()
    return {"versions": ids}


@handler("design.edit")
def _edit(ctx: JobContext):
    ctx.step(20, ctx.params["op"].replace("_", " "))
    v = studio.edit_version(ctx.db, ctx.db.get(DesignVersion, ctx.params["version_id"]), ctx.params["op"], ctx.params.get("params", {}))
    return {"version": v.id}


@handler("listing.generate")
def _listing(ctx: JobContext):
    ctx.step(20, "Writing listing variants")
    p = ctx.db.get(Product, ctx.job.entity_id)
    out = listings.generate(ctx.db, p, int(ctx.params.get("count", 2)), bool(ctx.params.get("use_ai", True)),
                            bool(ctx.params.get("confirmed")))
    return {"listings": [x.id for x in out]}


@handler("product.prepare")
def _prepare(ctx: JobContext):
    from . import guide
    return guide.prepare(ctx.db, ctx.db.get(Product, ctx.job.entity_id), ctx.step, bool(ctx.params.get("confirmed")))


@handler("workflow.run")
def _workflow(ctx: JobContext):
    from . import discovery, launch, workflow  # noqa: F401  (importing registers the flows)
    return workflow.execute(ctx)


# ---- operations ----------------------------------------------------------------------------------
@handler("orders.sync")
def _sync(ctx: JobContext):
    shops = list(ctx.db.scalars(select(Shop).where(Shop.environment == "live", Shop.status == "connected")))
    if not shops:
        raise AppError("no_shop", "No Etsy shop is connected")
    res = {}
    for s in shops:
        ctx.step(20, f"Reading orders from {s.name}")
        res[s.name] = orders.sync_etsy(ctx.db, s)
    return res


@handler("orders.ledger")
def _ledger(ctx: JobContext):
    return {s.name: orders.sync_ledger(ctx.db, s) for s in ctx.db.scalars(select(Shop).where(
        Shop.environment == "live", Shop.status == "connected")).all()}


@handler("orders.process")
def _process(ctx: JobContext):
    """Prepares new orders and, only where explicitly authorised, submits them."""
    db, auto = ctx.db, S.load(ctx.db, S.Automation)
    env = S.workspace(db)
    res = {"prepared": 0, "submitted": 0, "blocked": []}
    if not auto.auto_prepare_fulfillment or auto.mode == "manual":
        return {"skipped": "Automatic preparation is off"}
    for oid in [x for (x,) in db.execute(select(Order.id).where(Order.environment == env, Order.status.in_(("new", "ready")))
                                         .order_by(Order.ordered_at)).all()]:
        ctx.checkpoint()
        o = db.get(Order, oid)
        if all(i.is_digital for i in o.items):
            continue
        try:
            if o.status == "new":
                orders.prepare(db, o, "automation")
                db.commit()
                res["prepared"] += 1
            if auto.mode == "autonomous" and auto.auto_submit_fulfillment:
                orders.submit(db, db.get(Order, oid), "automation", automatic=True)
                res["submitted"] += 1
        except AppError as e:
            db.rollback()
            res["blocked"].append({"order": oid, "reason": e.message})
            if e.code == "emergency_stop":
                raise
    return res


@handler("orders.tracking")
def _tracking(ctx: JobContext):
    n, errs = 0, []
    env = S.workspace(ctx.db)
    for oid in [x for (x,) in ctx.db.execute(select(Order.id).where(Order.environment == env, Order.status.in_(
            ("in_production", "shipped")))).all()]:
        ctx.checkpoint()
        try:
            orders.refresh_tracking(ctx.db, ctx.db.get(Order, oid), "automation", automatic=True)
            n += 1
        except AppError as e:
            ctx.db.rollback()
            errs.append({"order": oid, "error": e.message})
    late = len(orders.detect_delays(ctx.db, env))
    return {"checked": n, "late": late, "errors": errs, "purged": orders.purge_personal_data(ctx.db)}


@handler("analyst.run")
def _analyst(ctx: JobContext):
    ctx.step(20, "Evaluating performance")
    return analyst.analyse(ctx.db, S.workspace(ctx.db), bool(ctx.params.get("use_ai")), bool(ctx.params.get("confirmed")))


# ---- scheduler -----------------------------------------------------------------------------------
def schedule(db: Session) -> list[dict]:
    """(kind, hours, params, condition). Evaluated against the last run, so restarts do not cause bursts."""
    a = S.load(db, S.Automation)
    live = S.workspace(db) == "live"
    shop = db.scalar(select(Shop.id).where(Shop.environment == "live", Shop.status == "connected").limit(1)) is not None
    has_ai = router.ai_on(db)
    off = a.mode == "manual"
    mk = S.load(db, S.Market)
    rows = [
        dict(kind="research.collect", hours=mk.every_hours, params={}, on=not off and mk.schedule_enabled,
             why="Manual mode" if off else "Switched off"),
        dict(kind="research.opportunities", hours=a.research_interval_hours, params={"count": a.opportunities_per_run},
             on=not off and (has_ai or not live) and not mk.schedule_enabled,
             why="Manual mode" if off else "Included in market data collection" if mk.schedule_enabled
             else "No AI provider" if not has_ai and live else ""),
        dict(kind="orders.sync", hours=1, params={}, on=not off and live and shop, why="Needs a connected shop in the live workspace"),
        dict(kind="orders.process", hours=1, params={}, on=not off and a.auto_prepare_fulfillment, why="Off in settings"),
        dict(kind="orders.tracking", hours=3, params={}, on=not off, why="Manual mode"),
        dict(kind="orders.ledger", hours=24, params={}, on=not off and live and shop, why="Needs a connected shop in the live workspace"),
        dict(kind="analyst.run", hours=24, params={}, on=not off, why="Manual mode")]
    for r in rows:
        last = db.scalar(select(Job).where(Job.kind == r["kind"], Job.trigger == "schedule").order_by(Job.created_at.desc()).limit(1))
        r["last_run"] = last.created_at if last else None
        r["last_status"] = last.status if last else None
        r["next_run"] = (last.created_at + timedelta(hours=r["hours"]) if last else utcnow()) if r["on"] else None
        r["why"] = "" if r["on"] else r["why"]
    return rows


def tick(db: Session) -> list[str]:
    """Starts due jobs. A transaction lock makes it safe to run in several processes."""
    recover_runs(db)  # commits, so it must come before the lock
    if not db.scalar(text("select pg_try_advisory_xact_lock(hashtext('scheduler'))")):
        return []
    a = S.load(db, S.Automation)
    if a.emergency_stop:
        return []
    due = [r for r in schedule(db) if r["on"] and r["next_run"] <= utcnow()]
    started = []
    for r in due:
        jobs.enqueue(db, r["kind"], r["params"], dedupe=f"sched:{r['kind']}", trigger="schedule")
        started.append(r["kind"])
    return started


_stop = threading.Event()


def start_scheduler_thread() -> None:
    def loop():
        while not _stop.wait(60):
            try:
                with SessionLocal() as db:
                    tick(db)
            except Exception:
                log.exception("scheduler tick failed")
    threading.Thread(target=loop, daemon=True, name="scheduler").start()


def emergency_stop(db: Session, actor: str) -> int:
    a = S.load(db, S.Automation)
    a.emergency_stop = True
    S.save(db, a)
    n = jobs.cancel_all_scheduled(db)
    audit(db, "automation", "emergency_stop", actor=actor, summary=f"Activated; {n} jobs stopped")
    notify(db, "Emergency stop activated", "Scheduled jobs and external actions are paused.", "error", "/automations")
    return n
