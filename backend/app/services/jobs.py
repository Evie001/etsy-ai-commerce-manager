"""Background jobs. State lives in PostgreSQL; execution is a thread pool (inline) or Celery."""
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from ..core.config import get_config
from ..core.db import SessionLocal
from ..core.errors import AppError
from ..core.logging import redact
from ..models import Job, utcnow
from . import settings as S
from .platform import notify

log = logging.getLogger(__name__)
HANDLERS: dict[str, Callable] = {}
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="job")
run_sync = False  # tests execute jobs in the calling thread


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


class Cancelled(AppError):
    def __init__(self, why: str):
        super().__init__("cancelled", why)


class JobContext:
    def __init__(self, db: Session, job: Job):
        self.db, self.job = db, job

    @property
    def params(self) -> dict[str, Any]:
        return self.job.params

    def checkpoint(self) -> None:
        """Call between steps. Honours cancellation and the emergency stop."""
        self.db.refresh(self.job, ["status"])
        if self.job.status == "cancelling":
            raise Cancelled("Cancelled by user")
        if self.job.trigger == "schedule" and S.load(self.db, S.Automation).emergency_stop:
            raise Cancelled("Emergency stop")

    def step(self, progress: int, message: str) -> None:
        self.checkpoint()
        self.job.progress, self.job.message = progress, message
        self.job.log = [*self.job.log, {"at": utcnow().isoformat(), "msg": message}]
        self.db.commit()


def enqueue(db: Session, kind: str, params: dict | None = None, *, entity: Any = None, dedupe: str | None = None,
            trigger: str = "manual") -> Job:
    if kind not in HANDLERS:
        raise AppError("unknown_job", f"Unknown job kind {kind}")
    if trigger == "schedule" and S.load(db, S.Automation).emergency_stop:
        raise AppError("emergency_stop", "Emergency stop is active")
    if kind == "research.collect":
        dedupe = "collect"  # manual and scheduled collections never overlap
    if dedupe:
        db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": "job:" + dedupe})
        existing = db.scalar(select(Job).where(Job.dedupe_key == dedupe,
                                               Job.status.in_(("queued", "running", "cancelling"))))
        if existing:
            db.commit()
            return existing
    job = Job(kind=kind, params=jsonable_encoder(params or {}), dedupe_key=dedupe, trigger=trigger, log=[], result={},
              entity_type=entity.__tablename__ if entity is not None else "",
              entity_id=entity.id if entity is not None else "", status="queued", progress=0)
    db.add(job)
    db.commit()
    if run_sync:
        execute(job.id)
        db.refresh(job)
    elif get_config().job_backend == "celery":
        from ..worker import run_job
        run_job.delay(job.id)
    else:
        _pool.submit(execute, job.id)
    return job


def execute(job_id: str) -> None:
    with SessionLocal() as db:
        # Atomic claim: a redelivered Celery message cannot run the same job twice.
        claimed = db.execute(update(Job).where(Job.id == job_id, Job.status == "queued")
                             .values(status="running", started_at=utcnow())).rowcount
        db.commit()
        if not claimed:
            return
        job = db.get(Job, job_id)
        from .costs import AUTOMATIC
        token = AUTOMATIC.set(job.trigger == "schedule")  # scheduled work may never use anything that costs money
        try:
            result = HANDLERS[job.kind](JobContext(db, job)) or {}
            db.commit()
            job.status, job.progress, job.result, job.message = "succeeded", 100, jsonable_encoder(result), "Done"
        except Cancelled as e:
            db.rollback()
            job = db.get(Job, job_id)
            job.status, job.message = "cancelled", e.message
        except AppError as e:
            db.rollback()
            job = db.get(Job, job_id)
            job.status, job.message = "failed", redact(e.message)
            job.result = {"code": e.code, "details": jsonable_encoder(e.details)}
        except Exception as e:
            log.exception("job %s failed", job_id)
            db.rollback()
            job = db.get(Job, job_id)
            job.status, job.message = "failed", f"Unexpected error: {redact(str(e))[:400]}"
        AUTOMATIC.reset(token)
        job.finished_at = utcnow()
        job.log = [*job.log, {"at": utcnow().isoformat(), "msg": f"{job.status}: {job.message}"}]
        if job.status == "failed":
            notify(db, f"Job failed: {job.kind}", job.message, "error", "/activity", dedupe=f"job-{job.id}")
        db.commit()


def recover_stale(db: Session) -> int:
    """After a crash, running jobs are marked failed rather than silently re-run: they may have had side effects."""
    cutoff = utcnow() - timedelta(minutes=30) if get_config().job_backend == "celery" else utcnow()
    n = db.execute(update(Job).where(Job.status.in_(("running", "cancelling")), Job.started_at < cutoff).values(
        status="failed", message="Interrupted by a restart. Review before running again.",
        finished_at=utcnow())).rowcount
    if get_config().job_backend == "inline":
        for (jid,) in db.execute(select(Job.id).where(Job.status == "queued")).all():
            _pool.submit(execute, jid)
    db.commit()
    return n


def cancel_all_scheduled(db: Session) -> int:
    n = db.execute(update(Job).where(Job.status == "queued").values(
        status="cancelled", message="Emergency stop", finished_at=utcnow())).rowcount
    n += db.execute(update(Job).where(Job.status == "running").values(status="cancelling")).rowcount
    return n
