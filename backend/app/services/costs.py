"""Free Mode: the central cost authorisation. Nothing that can cost money runs unless the owner allowed it.

Every outside operation is classified:

  free         verified free (local software, open data, free official APIs)
  quota        free within a quota; stops at the quota, never upgrades itself
  chargeable   may cost money depending on account settings (for example a cloud project with billing enabled)
  paid         costs money every time
  unknown      not classified: treated like paid

In Free Mode (the default) only `free` and `quota` run. `paid` marketplace and supplier actions that the owner confirms one by one
(publishing on Etsy, sending an order to production) are allowed only with that explicit confirmation, never automatically.
Anything else needs a standing exception the owner switched on, and never runs from a scheduled job.

Two enforcement points cover every path: `check()` for named operations (AI router, guard, sources, Etsy writes), and `gate_http()`,
called by the single outbound HTTP function, which refuses hosts that are not classified free.
"""
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import get_config
from ..core.errors import Blocked
from . import settings as S

AUTOMATIC: ContextVar[bool] = ContextVar("acm_automatic", default=False)  # set while a scheduled job runs
FREE, QUOTA, CHARGEABLE, PAID, UNKNOWN = "free", "quota", "chargeable", "paid", "unknown"
LABEL = {FREE: "Verified free", QUOTA: "Free with a usage quota", CHARGEABLE: "Potentially chargeable", PAID: "Known paid", UNKNOWN: "Unknown cost"}


@dataclass(frozen=True)
class Op:
    key: str
    label: str
    cls: str
    category: str      # ai | research | hosting | storage | supplier | marketplace | marketing | software
    note: str
    confirmable: bool = False  # a paid action the owner approves one at a time (marketplace fee, production cost)


OPS: dict[str, Op] = {o.key: o for o in [
    Op("ai.ollama", "Local AI (Ollama)", FREE, "ai", "Runs on this computer. No account, no charges."),
    Op("ai.simulated", "Practice AI", FREE, "ai", "Made-up text for practice mode only."),
    Op("ai.anthropic", "Anthropic API", PAID, "ai", "Billed per token. A Claude subscription does not include API use."),
    Op("ai.openai", "OpenAI API", PAID, "ai", "Billed per token and per image. ChatGPT Plus does not include API use."),
    Op("ai.gemini", "Google Gemini API", CHARGEABLE, "ai", "Has a free tier, but a project with billing enabled is charged without warning."),
    Op("ai.image", "AI image generation API", PAID, "ai", "Billed per image. Use ChatGPT by hand instead (the prompts are prepared for you)."),
    Op("market.calendar", "Holidays (Nager.Date)", FREE, "research", "Open data, no key."),
    Op("market.google_trending", "Google Trending Now feed", FREE, "research", "Public feed, no key."),
    Op("market.wikimedia", "Wikipedia pageviews", FREE, "research", "Official open API, no key."),
    Op("market.alura", "Alura free plan", QUOTA, "research", "100 credits a month on the free plan. Stops when they run out; never upgrades."),
    Op("market.pinterest", "Pinterest Trends", QUOTA, "research", "Free with a developer app; rate limited."),
    Op("market.dataforseo", "DataForSEO", PAID, "research", "Prepaid, about $0.09 per 1,000 keywords."),
    Op("market.printful", "Printful catalogue", FREE, "research", "Free; shipping quotes need a free token."),
    Op("market.printify", "Printify catalogue", FREE, "research", "Free account and API."),
    Op("market.etsy_market", "Etsy search totals", FREE, "research", "Free API, but needs Etsy's written permission for analytics."),
    Op("fx.rates", "Exchange rates (ExchangeRate-API open access, ECB)", FREE, "research", "Free, includes MAD."),
    Op("etsy.read", "Etsy: read shop, orders, ledger, categories", FREE, "marketplace", "Free API."),
    Op("etsy.create_draft", "Etsy: create a draft listing", FREE, "marketplace", "Drafts are free; the fee is charged when published."),
    Op("etsy.update_listing", "Etsy: edit a listing or its price", FREE, "marketplace", "Free."),
    Op("etsy.sync_tracking", "Etsy: send tracking", FREE, "marketplace", "Free."),
    Op("etsy.publish", "Etsy: publish a listing", PAID, "marketplace", "Etsy charges its listing fee (US$0.20 for 4 months).", confirmable=True),
    Op("etsy.renew", "Etsy: renew a listing", PAID, "marketplace", "Each renewal charges the listing fee again. Automatic renewal is off.", confirmable=True),
    Op("etsy.ads", "Etsy Ads / Etsy Plus", PAID, "marketing", "Not used by the app."),
    Op("supplier.read", "Supplier: catalogue, quotes, status", FREE, "supplier", "Free with a standard account."),
    Op("supplier.create_product", "Supplier: create an unpublished product", FREE, "supplier", "Free with a standard account."),
    Op("supplier.submit_order", "Supplier: send an order to production", PAID, "supplier", "The supplier charges production and shipping.", confirmable=True),
    Op("hosting.local", "Hosting on this computer", FREE, "hosting", "Next.js, FastAPI, PostgreSQL and Ollama run locally."),
    Op("storage.local", "File storage on this computer", FREE, "storage", "Files stay on this disk."),
    Op("storage.s3", "S3 file storage", CHARGEABLE, "storage", "Billed by the storage provider. Off unless configured."),
    Op("marketing.organic", "Social media posts (copy and paste)", FREE, "marketing", "Prepared text and pictures; you post them yourself."),
]}

# Outbound hosts and the operation they belong to. Anything not listed is unknown.
HOSTS = {"date.nager.at": "market.calendar", "trends.google.com": "market.google_trending", "wikimedia.org": "market.wikimedia",
         "en.wikipedia.org": "market.wikimedia", "api.alura.io": "market.alura", "api.pinterest.com": "market.pinterest",
         "api.dataforseo.com": "market.dataforseo", "api.printful.com": "supplier.read", "api.printify.com": "supplier.read",
         "images.printify.com": "supplier.read", "images-api.printify.com": "supplier.read", "order.gelatoapis.com": "supplier.read",
         "open.er-api.com": "fx.rates", "www.ecb.europa.eu": "fx.rates", "api.etsy.com": "etsy.read", "openapi.etsy.com": "etsy.read",
         "www.etsy.com": "etsy.read", "127.0.0.1": "ai.ollama", "localhost": "ai.ollama"}
# Paid operations with no reservation path in services/capital.py: refused in every mode, with every switch.
UNSUPPORTED = {"etsy.ads", "etsy.renew", "storage.s3"}
# POST requests that only read: shipping quotes, cost estimates, searches, OAuth token exchange and refresh.
READ_ONLY_POSTS = ("/oauth/token", "/orders/shipping.json", "/shipping/rates", "/orders/estimate-costs", "/orders:search")
AI_OPS = {"ollama": "ai.ollama", "anthropic": "ai.anthropic", "openai": "ai.openai", "gemini": "ai.gemini", "simulated": "ai.simulated"}
SOURCE_OPS = {k: f"market.{k}" for k in ("calendar", "google_trending", "wikimedia", "alura", "pinterest", "dataforseo", "printful", "printify", "etsy_market")}


def settings(db: Session) -> S.FreeMode:
    return S.load(db, S.FreeMode)


def free_mode(db: Session) -> bool:
    return settings(db).enabled


def op(key: str) -> Op:
    return OPS.get(key) or Op(key, key, UNKNOWN, "software", "Not classified, so treated as paid.")


def allowed(db: Session, key: str, *, authorized: bool = False, automatic: bool = False, environment: str | None = None) -> tuple[bool, str]:
    """-> (allowed, reason). `authorized`: the owner explicitly confirmed this one action just now.

    `environment`: 'simulation' when the action only touches the practice workspace (nothing can be charged there).
    """
    o = op(key)
    automatic = automatic or AUTOMATIC.get()
    if o.cls in (FREE, QUOTA):
        return True, ""
    if key in UNSUPPORTED:
        return False, f"{o.label} can cost money and has no path through the capital authority yet, so the app never runs it."
    from . import business
    if business.development(db):
        # Outranks Free Mode being off, its exceptions and every confirmation: development spending is exactly zero.
        if o.confirmable and authorized and environment == "simulation" and not automatic:
            return True, ""
        return False, f"{o.label} can cost money and Development Mode is on, so it is blocked. Nothing was charged."
    fm = settings(db)
    if not fm.enabled:
        return True, ""
    if automatic:
        return False, f"{o.label} can cost money ({LABEL[o.cls].lower()}), so Free Mode never runs it automatically."
    if o.confirmable and authorized:
        return True, ""
    if key in fm.exceptions and o.cls != UNKNOWN:
        return True, ""
    if o.confirmable:
        return False, f"{o.label} costs money. It needs your explicit confirmation each time."
    return False, f"{o.label} is {LABEL[o.cls].lower()}, and Free Mode is on. Nothing was charged. Use a free alternative, or allow it in Costs & Free Mode."


def check(db: Session, key: str, *, authorized: bool = False, automatic: bool = False, actor: str = "system",
          environment: str | None = None) -> None:
    ok, why = allowed(db, key, authorized=authorized, automatic=automatic, environment=environment)
    if not ok:
        from . import business
        from .platform import audit
        code = "development_mode" if business.development(db) else "free_mode"
        audit(db, code, key, actor=actor, summary=why, outcome="blocked")
        db.commit()
        raise Blocked(code, why, {"operation": key, "class": op(key).cls})


def host_op(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if host in HOSTS:
        return HOSTS[host]
    for h, k in HOSTS.items():
        if host.endswith("." + h):
            return k
    return "unknown:" + host


def gate_http(method: str, url: str) -> None:
    """Called for every outbound request made through services.http. Opens its own short session."""
    key = host_op(url)
    write = method.upper() not in ("GET", "HEAD", "OPTIONS")
    marketplace = key.startswith(("etsy.", "supplier."))
    token = urlsplit(url).path.endswith(READ_ONLY_POSTS)  # quotes, searches and token refresh change nothing and cost nothing
    if op(key).cls in (FREE, QUOTA) and not (write and marketplace and not token):
        return
    from ..core.db import SessionLocal
    with SessionLocal() as db:
        from . import business
        if write and marketplace and not token and business.development(db):
            from .platform import audit
            why = f"{method} to {urlsplit(url).hostname} refused: {business.REASON}"
            audit(db, "development_mode", "http", summary=why, outcome="blocked")
            db.commit()
            raise Blocked("development_mode", why, {"operation": key})
        if op(key).cls in (FREE, QUOTA):
            return
        ok, why = allowed(db, key)
        if not ok:
            from .platform import audit
            audit(db, "free_mode", "http", summary=f"{method} {urlsplit(url).hostname}: {why}", outcome="blocked")
            db.commit()
            raise Blocked("free_mode", why, {"operation": key})


def storage_op() -> str:
    return "storage.s3" if get_config().storage_backend == "s3" else "storage.local"


def check_infrastructure(db: Session) -> list[str]:
    """Paid infrastructure that is configured. Reported, and refused at start-up checks in Free Mode."""
    out = []
    if not allowed(db, storage_op())[0]:
        out.append("S3 storage is configured; set ACM_STORAGE_BACKEND=local to keep files on this computer.")
    return out


# ---- the Costs & Free Mode page ------------------------------------------------------------------
def overview(db: Session) -> dict[str, Any]:
    from ..models import AiCall, DataSource, SourceCall
    from . import finance
    from .guard import day_start
    from .market import sources as src
    from .platform import get_credential
    env = S.workspace(db)
    start = day_start().replace(day=1)
    end = day_start() + timedelta(days=1)
    ai = db.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(AiCall.created_at >= start)) or Decimal(0)
    research = db.scalar(select(func.coalesce(func.sum(SourceCall.cost), 0)).where(SourceCall.created_at >= start, SourceCall.unit == "USD",
                                                                                     SourceCall.status != "error")) or Decimal(0)
    p = finance.pnl(db, env, start, end)
    neg = lambda v: abs(Decimal(str(v or 0)))  # noqa: E731
    lines = [
        {"key": "ai", "label": "AI services", "amount": ai, "currency": "USD", "kind": "service", "nature": "actual"},
        {"key": "research", "label": "Market research", "amount": research, "currency": "USD", "kind": "service", "nature": "actual"},
        {"key": "hosting", "label": "Hosting", "amount": Decimal(0), "currency": "USD", "kind": "service", "nature": "actual",
         "note": "Runs on this computer"},
        {"key": "storage", "label": "File storage", "amount": Decimal(0) if storage_op() == "storage.local" else None, "currency": "USD", "kind": "service",
         "nature": "actual" if storage_op() == "storage.local" else "unknown", "note": "Local disk" if storage_op() == "storage.local" else "S3 is configured: see its bill"},
        {"key": "software", "label": "Software subscriptions", "amount": neg(p.get("software")), "currency": p["currency"], "kind": "service", "nature": p["nature"]},
        {"key": "ads", "label": "Advertising", "amount": neg(p.get("advertising")), "currency": p["currency"], "kind": "business", "nature": p["nature"]},
        {"key": "etsy", "label": "Etsy fees", "amount": neg(p.get("fees")), "currency": p["currency"], "kind": "marketplace", "nature": p["nature"]},
        {"key": "supplier", "label": "Supplier production and shipping", "amount": neg(p.get("supplier_expenses")), "currency": p["currency"], "kind": "business",
         "nature": p["nature"]},
    ]
    service = sum((x["amount"] for x in lines if x["kind"] == "service" and x["amount"] is not None and x["currency"] == "USD"), Decimal(0)) + \
        sum((x["amount"] for x in lines if x["key"] == "software"), Decimal(0))
    fm = settings(db)
    rows = {r.key: r for r in db.scalars(select(DataSource))}
    services = []
    for o in OPS.values():
        status = "available"
        if o.key.startswith("market."):
            k = o.key.split(".", 1)[1]
            r = rows.get(k)
            s = src.SOURCES.get(k)
            if s and s.credential and s.access != "open" and not get_credential(db, s.credential):
                status = "not connected"
            elif r is not None and not r.enabled:
                status = "off"
        if o.key in ("ai.anthropic", "ai.openai", "ai.gemini") and not get_credential(db, o.key.split(".")[1]):
            status = "not connected"
        ok, _ = allowed(db, o.key)
        services.append({"key": o.key, "label": o.label, "class": o.cls, "class_label": LABEL[o.cls], "category": o.category, "note": o.note,
                         "allowed": ok or o.confirmable, "needs_confirmation": o.confirmable and fm.enabled, "status": status,
                         "exception": o.key in fm.exceptions})
    quotas = []
    for k, r in rows.items():
        q = r.quota or {}
        if q.get("allowance"):
            used, allowance = Decimal(str(q.get("used", 0))), Decimal(str(q["allowance"]))
            quotas.append({"source": k, "label": src.SOURCES[k].label if k in src.SOURCES else k, "used": used, "allowance": allowance,
                           "remaining": q.get("remaining"), "percent": round(float(used / allowance * 100), 1) if allowance else None,
                           "resets": q.get("resets_at") or q.get("period_end")})
    blocked = []
    from ..models import AuditLog
    for a in db.scalars(select(AuditLog).where(AuditLog.category == "free_mode", AuditLog.created_at >= start).order_by(AuditLog.created_at.desc()).limit(10)):
        blocked.append({"at": a.created_at, "what": a.action, "why": a.summary})
    from .finance import active_rules
    fees = [{"label": r.label, "percent": r.percent, "fixed": r.fixed_amount, "currency": r.fixed_currency, "verification": r.verification, "base": r.base}
            for r in active_rules(db, S.load(db, S.General).seller_country, day_start().date()).values()]
    return {"free_mode": fm.enabled, "exceptions": fm.exceptions, "month_start": start, "lines": lines, "service_total_usd": service,
            "no_service_charges": fm.enabled and service == 0, "services": services, "quotas": quotas, "blocked": blocked,
            "infrastructure": check_infrastructure(db), "marketplace_fees": fees, "environment": env,
            "budgets": {"ai_monthly_limit": S.load(db, S.Automation).ai_monthly_limit, "ads": S.load(db, S.Automation).ad_monthly_limit}}


def quota_warnings(db: Session, key: str, quota: dict) -> None:
    """Notifies once per period when a free quota passes the warning threshold."""
    from .platform import notify
    try:
        used, allowance = float(quota.get("used", 0)), float(quota.get("allowance", 0))
    except (TypeError, ValueError):
        return
    if allowance and used / allowance * 100 >= settings(db).quota_warn_percent:
        notify(db, f"{key.replace('_', ' ').title()} free quota almost used", f"{used:.0f} of {allowance:.0f} used this period. When it runs out the source "
               "pauses until the quota resets; nothing is bought.", "warning", "/costs", f"quota-{key}-{quota.get('period_end') or quota.get('resets_at') or ''}")
