"""Durable workflows: one owner click starts a sequence of existing services that survives restarts.

A workflow is a database row with an ordered list of steps. Each step stores its own status, so the runner always
continues at the first unfinished step. That makes every flow resumable and idempotent:

* internal steps (writing text, computing prices) check what already exists before creating anything;
* external steps (Etsy, suppliers) go through `guard.authorize` and `guard.once`, so a step that was interrupted while
  talking to a provider is refused on resume until a person confirms what happened. Nothing is ever sent twice.

Optional steps (marketing, for example) may fail without stopping the flow; the flow then ends as `partial`.
An emergency stop or a cancellation takes effect between steps.
"""
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core.errors import AppError, Blocked
from ..core.logging import redact
from ..models import Job, Workflow, utcnow
from . import jobs
from . import settings as S
from .platform import audit, notify

log = logging.getLogger(__name__)
ACTIVE = ("queued", "running")
DONE = ("done", "skipped")


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    fn: Callable[[Session, Workflow], str | None]  # returns a short plain-language detail
    optional: bool = False


FLOWS: dict[str, list[Step]] = {}


def flow(kind: str, steps: list[Step]) -> None:
    FLOWS[kind] = steps


def active(db: Session, kind: str, entity_id: str) -> Workflow | None:
    return db.scalar(select(Workflow).where(Workflow.kind == kind, Workflow.entity_id == entity_id, Workflow.status.in_(ACTIVE))
                     .order_by(Workflow.created_at.desc()).limit(1))


def latest(db: Session, kind: str, entity_id: str) -> Workflow | None:
    return db.scalar(select(Workflow).where(Workflow.kind == kind, Workflow.entity_id == entity_id)
                     .order_by(Workflow.created_at.desc()).limit(1))


def start(db: Session, kind: str, *, entity_id: str, entity_type: str = "", actor: str, params: dict | None = None,
          environment: str | None = None) -> Workflow:
    """Starts a flow, or returns the one already running for the same thing (a second click joins the first)."""
    if kind not in FLOWS:
        raise AppError("unknown_flow", f"Unknown workflow {kind}")
    db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": f"wf:{kind}:{entity_id}"})
    if wf := active(db, kind, entity_id):
        db.commit()
        return wf
    wf = Workflow(environment=environment or S.workspace(db), kind=kind, entity_type=entity_type, entity_id=entity_id,
                  status="queued", params=jsonable_encoder(params or {}), result={}, started_by=actor,
                  steps=[{"key": s.key, "label": s.label, "status": "waiting", "detail": "", "optional": s.optional}
                         for s in FLOWS[kind]])
    db.add(wf)
    db.flush()
    audit(db, "workflow", f"{kind}_start", actor=actor, entity=wf, summary=f"{kind} {entity_id}".strip())
    db.commit()
    _launch(db, wf)
    return wf


def resume(db: Session, wf: Workflow, actor: str) -> Workflow:
    """Continues a stopped flow from its first unfinished step. Finished steps are not repeated."""
    if wf.status in ACTIVE:
        return wf
    if wf.status == "succeeded":
        raise AppError("finished", "This has already finished")
    wf.steps = [{**s, "status": "waiting", "detail": ""} if s["status"] not in DONE else s for s in wf.steps]
    wf.status, wf.message, wf.finished_at = "queued", "", None
    audit(db, "workflow", f"{wf.kind}_resume", actor=actor, entity=wf)
    db.commit()
    _launch(db, wf)
    return wf


def cancel(db: Session, wf: Workflow, actor: str) -> Workflow:
    if wf.status not in ACTIVE:
        return wf
    job = db.get(Job, wf.job_id) if wf.job_id else None
    if job and job.status in ("queued", "running"):
        job.status = "cancelling" if job.status == "running" else "cancelled"
    if not job or job.status == "cancelled":
        wf.status, wf.message, wf.finished_at = "cancelled", "Stopped by you", utcnow()
    audit(db, "workflow", f"{wf.kind}_cancel", actor=actor, entity=wf)
    db.commit()
    return wf


def _launch(db: Session, wf: Workflow) -> None:
    wid = wf.id
    job = jobs.enqueue(db, "workflow.run", {"workflow_id": wid}, entity=wf, dedupe=f"wf:{wid}")
    wf = db.get(Workflow, wid)
    if wf.job_id != job.id and wf.status in ACTIVE:
        wf.job_id = job.id
        db.commit()
    db.refresh(wf)


def _set(db: Session, wf: Workflow, key: str, **kw: Any) -> None:
    wf.steps = [{**s, **jsonable_encoder(kw), "at": utcnow().isoformat()} if s["key"] == key else s for s in wf.steps]
    db.commit()


def execute(ctx: jobs.JobContext) -> dict:
    """Job handler. Runs every unfinished step in order."""
    db = ctx.db
    wid = ctx.params["workflow_id"]
    wf = db.get(Workflow, wid)
    if wf is None or wf.status not in ACTIVE:
        return {"skipped": True}
    wf.status, wf.job_id = "running", ctx.job.id
    db.commit()
    steps = {s.key: s for s in FLOWS[wf.kind]}
    n = len(wf.steps)
    for i, st in enumerate(list(wf.steps)):
        if st["status"] in DONE:
            continue
        step = steps[st["key"]]
        try:
            ctx.checkpoint()
        except jobs.Cancelled:
            return _finish(db, wid, "cancelled", "Stopped by you")
        if S.load(db, S.Automation).emergency_stop:
            return _finish(db, wid, "blocked", "Emergency stop is active. Resume it, then press Continue.")
        _set(db, wf, step.key, status="running", detail="")
        ctx.job.progress, ctx.job.message = int(i / n * 100), step.label
        db.commit()
        try:
            detail = step.fn(db, wf) or ""
            db.commit()
            wf = db.get(Workflow, wid)
            _set(db, wf, step.key, status="skipped" if detail.startswith("Skipped") else "done", detail=detail)
        except jobs.Cancelled:
            db.rollback()
            return _finish(db, wid, "cancelled", "Stopped by you")
        except Exception as e:
            db.rollback()
            wf = db.get(Workflow, wid)
            msg = e.message if isinstance(e, AppError) else f"Unexpected error: {redact(str(e))[:300]}"
            if not isinstance(e, AppError):
                log.exception("workflow %s step %s failed", wid, step.key)
            code = getattr(e, "code", "error")
            _set(db, wf, step.key, status="failed", detail=msg, code=code)
            if step.optional:
                continue
            blocked = isinstance(e, Blocked) or code in ("cost_confirmation", "no_provider")
            return _finish(db, wid, "blocked" if blocked else "failed", msg, code)
    wf = db.get(Workflow, wid)
    partial = any(s["status"] == "failed" for s in wf.steps)
    return _finish(db, wid, "partial" if partial else "succeeded", "Finished, but an optional part did not work" if partial else "Done")


def _finish(db: Session, wid: str, status: str, message: str, code: str = "") -> dict:
    wf = db.get(Workflow, wid)
    wf.status, wf.message, wf.finished_at = status, message, utcnow()
    if code:
        wf.result = {**wf.result, "code": code}
    audit(db, "workflow", f"{wf.kind}_{status}", entity=wf, summary=message[:300], outcome="ok" if status in ("succeeded", "partial") else "blocked")
    if status in ("failed", "blocked") and wf.kind != "discover":
        notify(db, "Action required", message, "warning", f"/products/{wf.entity_id}" if wf.entity_type == "products" else "/", f"wf-{wid}-{status}")
    db.commit()
    return {"workflow": wid, "status": status}


def recover(db: Session) -> int:
    """After a restart: a flow whose job died is continued from its unfinished step.

    Safe because finished steps are skipped and external steps are guarded by idempotency keys: an interrupted call to
    Etsy or a supplier leaves its key 'pending', so the resumed step stops and asks a person instead of repeating it.
    """
    n = 0
    for wf in db.scalars(select(Workflow).where(Workflow.status.in_(ACTIVE))).all():
        job = db.get(Job, wf.job_id) if wf.job_id else None
        if job and job.status in ("queued", "running"):
            continue
        wf.status = "queued"
        wf.steps = [{**s, "status": "waiting"} if s["status"] == "running" else s for s in wf.steps]
        audit(db, "workflow", f"{wf.kind}_recover", entity=wf, summary="Continued after a restart")
        db.commit()
        _launch(db, wf)
        n += 1
    return n


def view(wf: Workflow | None) -> dict | None:
    if wf is None:
        return None
    done = sum(s["status"] in DONE for s in wf.steps)
    return {"id": wf.id, "kind": wf.kind, "status": wf.status, "message": wf.message, "steps": wf.steps, "result": wf.result,
            "progress": round(done / max(1, len(wf.steps)) * 100), "created_at": wf.created_at, "finished_at": wf.finished_at,
            "running": wf.status in ACTIVE}
