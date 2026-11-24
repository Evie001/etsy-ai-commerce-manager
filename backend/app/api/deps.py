import hmac
import threading
import time
from collections import defaultdict
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from ..core.config import get_config
from ..core.db import get_db
from ..core.errors import AppError, NotFound
from ..core.security import token_digest
from ..models import AuthSession, User, utcnow

Db = Annotated[Session, Depends(get_db)]
COOKIE = "acm_session"
RANK = {"viewer": 0, "operator": 1, "owner": 2}


class RateLimiter:
    """Fixed window per key. Uses Redis when several processes run, memory otherwise."""

    def __init__(self):
        self._hits: dict[str, tuple[int, int]] = defaultdict(lambda: (0, 0))
        self._lock = threading.Lock()
        self._redis = None

    def check(self, key: str, limit: int) -> None:
        win = int(time.time() // 60)
        cfg = get_config()
        if cfg.job_backend == "celery":
            import redis
            try:
                self._redis = self._redis or redis.Redis.from_url(cfg.redis_url, socket_timeout=1)
                k = f"rl:{key}:{win}"
                n = int(self._redis.incr(k))
                self._redis.expire(k, 120)
            except redis.RedisError:
                n = self._local(key, win)
        else:
            n = self._local(key, win)
        if n > limit:
            raise AppError("rate_limited", "Too many requests. Wait a minute and try again.", status=429)

    def _local(self, key: str, win: int) -> int:
        with self._lock:
            w, n = self._hits[key]
            n = n + 1 if w == win else 1
            self._hits[key] = (win, n)
            if len(self._hits) > 10_000:
                self._hits = defaultdict(lambda: (0, 0), {k: v for k, v in self._hits.items() if v[0] == win})
            return n


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def current_user(request: Request, db: Db) -> User:
    tok = request.cookies.get(COOKIE)
    s = db.scalar(select(AuthSession).where(AuthSession.token_digest == token_digest(tok))) if tok else None
    if s is None or s.expires_at < utcnow() or not s.user.is_active:
        raise AppError("unauthenticated", "Sign in to continue", status=401)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get("x-csrf-token", "")
        if not sent or not hmac.compare_digest(token_digest(sent), s.csrf_digest):
            raise AppError("csrf", "Security token missing or expired. Reload the page.", status=403)
    limiter.check(f"u:{s.user_id}", get_config().rate_limit_per_minute)
    return s.user


def require(role: str):
    def dep(user: Annotated[User, Depends(current_user)]) -> User:
        if RANK[user.role] < RANK[role]:
            raise AppError("forbidden", f"This action needs the {role} role", status=403)
        return user
    return dep


Viewer = Annotated[User, Depends(require("viewer"))]
Operator = Annotated[User, Depends(require("operator"))]
Owner = Annotated[User, Depends(require("owner"))]

HIDDEN = {"password_hash", "token_digest", "csrf_digest", "secret", "token", "buyer", "payload", "storage_key"}


def row(o: Any, **extra: Any) -> dict[str, Any]:
    """Column dump that never emits secret or personal-data columns."""
    d = {c.key: getattr(o, c.key) for c in inspect(o.__class__).column_attrs if c.key not in HIDDEN}
    return jsonable_encoder({**d, **extra})


def get_or_404(db: Session, cls: type, id_: str) -> Any:
    o = db.get(cls, id_)
    if o is None:
        raise NotFound(cls.__name__)
    return o
