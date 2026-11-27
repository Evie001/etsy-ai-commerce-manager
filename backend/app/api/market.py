"""One-click market data collection and data source management."""
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core.errors import AppError
from ..models import AiCall, CollectionRun, Credential, DataSource, KeywordCandidate, Opportunity, utcnow
from ..services import settings as S
from ..services.market import collect, store
from ..services.market import sources as src
from ..services.platform import audit
from .deps import Db, Operator, Owner, Viewer, get_or_404, row

api = APIRouter()


class Fetch(BaseModel):
    period: str = Field("today", pattern="^(today|7d|30d|custom)$")
    start: date | None = None
    end: date | None = None


def view(db, r: CollectionRun) -> dict:
    ids = [x["id"] for x in r.summary.get("opportunities", [])]
    opps = {o.id: o for o in db.scalars(select(Opportunity).where(Opportunity.id.in_(ids)))} if ids else {}
    names = [{"id": i, "name": opps[i].name, "score": opps[i].score, "eligible": opps[i].eligible, "status": opps[i].status,
              "data_expired": opps[i].data_expired} for i in ids if i in opps]
    if r.status == "running":
        r.ai_cost_usd = db.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(
            AiCall.created_at >= r.created_at, AiCall.agent.in_(("market_research", "product_discovery"))))
        db.expunge(r)  # shown live; the run itself records the final figure
    return row(r, results=names, labels={k: s.label for k, s in src.SOURCES.items()})


@api.post("/market/collect")
def fetch(body: Fetch, db: Db, user: Operator):
    run, job = collect.start(db, body.period, user.email, starts_on=body.start, ends_on=body.end)
    return {"run": view(db, run), "job_id": job.id}


@api.get("/market/runs")
def runs(db: Db, user: Viewer, limit: int = Query(10, le=50)):
    env = S.workspace(db)
    return [view(db, r) for r in db.scalars(select(CollectionRun).where(CollectionRun.environment == env).order_by(CollectionRun.created_at.desc()).limit(limit))]


@api.get("/market/runs/{rid}")
def run(rid: str, db: Db, user: Viewer):
    return view(db, get_or_404(db, CollectionRun, rid))


@api.post("/market/runs/{rid}/cancel")
def cancel(rid: str, db: Db, user: Operator):
    from ..models import Job
    r = get_or_404(db, CollectionRun, rid)
    for j in db.scalars(select(Job).where(Job.entity_id == r.id, Job.status.in_(("queued", "running")))):
        if j.status == "queued":
            j.status, j.finished_at = "cancelled", utcnow()
            collect.mark_stopped(db, r.id, "cancelled", "Cancelled")
        else:
            j.status = "cancelling"
    audit(db, "market", "collect_cancel", actor=user.email, entity=r)
    db.commit()
    return view(db, r)


@api.get("/market/candidates")
def candidates(db: Db, user: Viewer, run: str = ""):
    st = select(KeywordCandidate).where(KeywordCandidate.environment == S.workspace(db))
    if run:
        st = st.where(KeywordCandidate.run_id == run)
    return [row(c) for c in db.scalars(st.order_by(KeywordCandidate.last_seen_at.desc()).limit(300))]


@api.get("/market/sources")
def list_sources(db: Db, user: Viewer):
    rows = src.ensure_rows(db)
    creds = {c.provider: c for c in db.scalars(select(Credential))}
    out = []
    for k, s in src.SOURCES.items():
        r: DataSource | None = rows.get(k)
        state, why = src.readiness(db, k, r) if r else ("unavailable", s.note)
        c = creds.get(s.credential)
        out.append({**s.__dict__, "state": state, "reason": why, "row": row(r) if r else None, "connected": c is not None, "hint": c.hint if c else "",
                    "usage": store.usage(db, k) if r else None, "snapshot_only": k in collect.SNAPSHOT_ONLY})
    db.commit()
    plan = next((x for x in out if x["key"] == "alura"), None)
    m = S.load(db, S.Market)
    return jsonable_encoder({"sources": out, "ready": sum(x["state"] == "ready" for x in out), "settings": m.model_dump(),
                             "estimate": {"alura_credits": 10 + m.max_keywords if plan and plan["state"] == "ready" else 0,
                                          "dataforseo_usd": 0.09 if any(x["key"] == "dataforseo" and x["state"] == "ready" for x in out) else 0}})


class SourceEdit(BaseModel):
    enabled: bool | None = None
    daily_limit: Decimal | None = Field(None, ge=0, le=100000)
    monthly_limit: Decimal | None = Field(None, ge=0, le=1000000)


@api.put("/market/sources/{key}")
def edit_source(key: str, body: SourceEdit, db: Db, user: Owner):
    r = src.ensure_rows(db).get(key)
    if r is None:
        raise AppError("unavailable", src.SOURCES[key].note if key in src.SOURCES else "Unknown source", status=409)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(r, k, v)
    if r.daily_limit > r.monthly_limit and src.SOURCES[key].unit:
        raise AppError("limits", "The daily limit cannot be above the monthly limit")
    audit(db, "market", "source_settings", actor=user.email, entity=r, summary=key, details=body.model_dump(exclude_none=True))
    db.commit()
    return row(r)


@api.post("/market/sources/{key}/test")
def test_source(key: str, db: Db, user: Operator):
    r = src.ensure_rows(db).get(key)
    try:
        msg, ok = src.test(db, key), True
    except AppError as e:
        msg, ok = e.message, False
    if r:
        r.status, r.message, r.last_attempt_at = "ok" if ok else "error", msg[:400], utcnow()
        c = db.scalar(select(Credential).where(Credential.provider == src.SOURCES[key].credential)) if src.SOURCES[key].credential else None
        if c:
            c.status, c.status_message, c.last_tested_at = "ok" if ok else "error", msg[:400], utcnow()
        db.commit()
    return {"ok": ok, "message": msg}


class Permission(BaseModel):
    statement: str = ""


@api.post("/market/etsy-permission")
def etsy_permission(body: Permission, db: Db, user: Owner):
    """Records the owner's statement that Etsy permits analytics use in writing. The app cannot verify it."""
    r = src.ensure_rows(db)["etsy_market"]
    if body.statement == "REVOKE":
        r.config, r.enabled = {}, False
    elif body.statement == "I HAVE ETSY'S WRITTEN PERMISSION":
        r.config, r.enabled = {"permission_confirmed_by": user.email, "permission_confirmed_at": utcnow().isoformat()}, True
    else:
        raise AppError("confirm", "Type the sentence exactly to confirm")
    audit(db, "market", "etsy_permission", actor=user.email, entity=r, summary=body.statement)
    db.commit()
    return row(r)


@api.get("/market/status")
def status(db: Db, user: Viewer):
    env = S.workspace(db)
    last = db.scalar(select(CollectionRun).where(CollectionRun.environment == env, CollectionRun.status.in_(("succeeded", "partial")))
                     .order_by(CollectionRun.created_at.desc()).limit(1))
    active = db.scalar(select(CollectionRun).where(CollectionRun.environment == env, CollectionRun.status == "running",
                                                   CollectionRun.created_at > utcnow() - timedelta(hours=3)).order_by(CollectionRun.created_at.desc()).limit(1))
    return jsonable_encoder({"active": view(db, active) if active else None, "last": view(db, last) if last else None,
                             "total_runs": db.scalar(select(func.count()).select_from(CollectionRun).where(CollectionRun.environment == env))})
