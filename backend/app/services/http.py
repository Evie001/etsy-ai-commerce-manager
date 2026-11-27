"""Outbound HTTP with timeouts, backoff and side-effect-aware retries."""
import random
import time
from typing import Any

import httpx

from ..core.errors import ExternalError
from ..core.logging import redact

TIMEOUT = httpx.Timeout(30, connect=10)
USER_AGENT = "etsy-ai-commerce-manager/0.1"
sleep = time.sleep  # patched in tests


def request(provider: str, method: str, url: str, *, retries: int = 3, **kw: Any) -> httpx.Response:
    """GETs retry on any transient failure. Writes retry only when the server certainly did not act (429, no connection).

    A write that times out or returns 5xx after being sent is reported as *ambiguous* so callers never repeat it blindly.
    """
    from .costs import gate_http
    gate_http(method, url)  # Free Mode: refuses hosts that are not classified free, before anything is sent
    safe = method.upper() in ("GET", "HEAD")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json", **kw.pop("headers", {})}
    for attempt in range(retries + 1):
        last = attempt == retries
        wait = min(20.0, 0.6 * 2 ** attempt + random.random() * 0.4)
        try:
            r = httpx.request(method, url, headers=headers, timeout=TIMEOUT, follow_redirects=False, **kw)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if last:
                raise ExternalError(provider, "Could not connect", retryable=True) from e
            sleep(wait)
            continue
        except httpx.HTTPError as e:
            if safe and not last:
                sleep(wait)
                continue
            raise ExternalError(provider, f"Request failed ({type(e).__name__})", retryable=safe, ambiguous=not safe) from e
        if r.status_code == 429 and not last:
            try:
                wait = min(60.0, float(r.headers.get("retry-after", wait)))
            except ValueError:
                pass
            sleep(wait)
            continue
        if r.status_code >= 500 and safe and not last:
            sleep(wait)
            continue
        if r.status_code >= 400:
            try:
                body: Any = r.json()
            except ValueError:
                body = r.text[:300]
            msg = body.get("error_description") or body.get("error") or body.get("message") or body \
                if isinstance(body, dict) else body
            if r.status_code == 402:
                msg = f"The provider now asks for payment. Nothing was bought. ({msg})"
            raise ExternalError(provider, f"{r.status_code}: {redact(str(msg))[:300]}", redact_body(body),
                                retryable=r.status_code in (429, *range(500, 600)),
                                ambiguous=not safe and r.status_code >= 500, http_status=r.status_code)
        return r
    raise AssertionError("unreachable")


def redact_body(body: Any) -> Any:
    return redact(str(body))[:1000]
