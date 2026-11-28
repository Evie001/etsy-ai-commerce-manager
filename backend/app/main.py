import logging
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api import business, costs, create, guide, inbox, market, operate, platform, shopdata, simple
from .api.deps import client_ip, limiter
from .core.config import get_config
from .core.db import SessionLocal
from .core.errors import AppError
from .core.logging import request_id, setup_logging
from .services import jobs, seed, tasks

log = logging.getLogger("acm")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    with SessionLocal() as db:
        seed.seed(db)
        db.commit()
        jobs.recover_stale(db)
        tasks.recover_runs(db)
        from .services import discovery, launch, workflow  # noqa: F401  (importing registers the flows)
        workflow.recover(db)
        from .services import costs as cost_rules
        from .services.platform import notify
        for problem in cost_rules.check_infrastructure(db):
            notify(db, "Free Mode: paid infrastructure configured", problem, "warning", "/costs", "infra-" + problem[:40])
        db.commit()
    if get_config().job_backend == "inline" and get_config().run_scheduler and get_config().environment != "test":
        tasks.start_scheduler_thread()
    yield
    tasks._stop.set()


_dev = get_config().environment != "production"
app = FastAPI(title="Etsy AI Commerce Manager", version="0.1.0", lifespan=lifespan, docs_url="/api/docs" if _dev else None,
              redoc_url=None, openapi_url="/api/openapi.json" if _dev else None)


def _err(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": jsonable_encoder(details)}}, status_code=status)


@app.middleware("http")
async def context(request: Request, call_next):
    rid = uuid.uuid4().hex[:12]
    request_id.set(rid)
    cfg = get_config()
    try:
        limiter.check(f"ip:{client_ip(request)}", cfg.rate_limit_per_minute * 2)
    except AppError as e:
        return _err(e.status, e.code, e.message)
    cl = request.headers.get("content-length", "0")
    if cl.isdigit() and int(cl) > (cfg.max_upload_mb + 2) * 1024 * 1024:
        return _err(413, "too_large", "Request is too large")
    r = await call_next(request)
    r.headers["X-Request-ID"] = rid
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("X-Frame-Options", "DENY")
    r.headers.setdefault("Referrer-Policy", "no-referrer")
    r.headers.setdefault("Cache-Control", "no-store")
    return r


@app.exception_handler(AppError)
async def app_error(_: Request, e: AppError):
    return _err(e.status, e.code, e.message, e.details)


@app.exception_handler(RequestValidationError)
async def validation(_: Request, e: RequestValidationError):
    msg = "; ".join(f"{'.'.join(str(x) for x in i['loc'][1:])}: {i['msg']}" for i in e.errors()[:6])
    return _err(422, "validation", msg)


@app.exception_handler(Exception)
async def unexpected(_: Request, e: Exception):
    log.exception("unhandled error")
    return _err(500, "internal", f"Something went wrong. Reference: {request_id.get()}")


STARTED_AT = datetime.now(UTC)


@app.get("/api/health")
def health():
    with SessionLocal() as db:
        db.execute(text("select 1"))
    # started_at lets scripts\dev.ps1 notice an app that is older than the code on disk and restart it.
    return {"ok": True, "started_at": STARTED_AT.isoformat()}


for r in (guide.api, market.api, platform.api, create.api, operate.api, simple.api, costs.api, business.api, shopdata.api, inbox.api):
    app.include_router(r, prefix="/api")
