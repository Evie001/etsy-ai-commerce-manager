import json
import logging
import re
import sys
from contextvars import ContextVar

request_id: ContextVar[str] = ContextVar("request_id", default="-")

# Defence in depth: credentials are never logged on purpose, but exception text may quote them.
_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{20,}|Bearer\s+[A-Za-z0-9._\-]{8,}"
    r"|(?i:api[_-]?key|secret|token|password)[\"'\s:=]+[A-Za-z0-9._\-]{8,})")


def redact(text: str) -> str:
    return _SECRET.sub("[REDACTED]", text)


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        d = {"ts": self.formatTime(r), "level": r.levelname, "logger": r.name,
             "request_id": request_id.get(), "msg": redact(r.getMessage())}
        if r.exc_info:
            d["exc"] = redact(self.formatException(r.exc_info))
        return json.dumps(d)


def setup_logging() -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    logging.root.handlers = [h]
    logging.root.setLevel(logging.INFO)
    for n in ("httpx", "httpcore", "httpx2", "uvicorn.access"):
        logging.getLogger(n).setLevel(logging.WARNING)
