"""Celery entry point: `celery -A app.worker worker` and `celery -A app.worker beat`."""
from celery import Celery

from .core.config import get_config
from .core.logging import setup_logging

setup_logging()
celery = Celery("acm", broker=get_config().redis_url)
celery.conf.update(task_acks_late=True, worker_prefetch_multiplier=1, broker_connection_retry_on_startup=True,
                   task_ignore_result=True, worker_hijack_root_logger=False,
                   beat_schedule={"tick": {"task": "acm.tick", "schedule": 60.0}})


@celery.task(name="acm.run_job")
def run_job(job_id: str) -> None:
    from .services import jobs, tasks  # noqa: F401 - registers handlers
    jobs.execute(job_id)


@celery.task(name="acm.tick")
def tick() -> None:
    from .core.db import SessionLocal
    from .services import tasks
    with SessionLocal() as db:
        tasks.tick(db)
