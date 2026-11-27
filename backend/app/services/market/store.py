"""Writing observations: validated, de-duplicated, dated, and removed when a licence says so."""
import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ...core.errors import Blocked
from ...models import AiCache, CollectionRun, DataSource, Observation, Opportunity, SourceCall, utcnow
from .. import finance, research
from .. import settings as S
from ..guard import day_start

SIGNED = {"pinterest_growth", "etsy_change_3m"}  # only changes may be negative


@dataclass
class Ctx:
    """One collection run as seen by a source."""
    db: Session
    run: CollectionRun
    countries: list[str]
    phrases: list[str] = field(default_factory=list)   # candidates to check
    topics: list[str] = field(default_factory=list)    # plain subjects behind them
    signals: list[str] = field(default_factory=list)   # raw outside text, for AI inspiration only (untrusted)
    soon: dict[str, int] = field(default_factory=dict)  # occasion -> days left
    pending: dict[str, int] = field(default_factory=dict)

    @property
    def env(self) -> str:
        return self.run.environment

    @property
    def start(self) -> date:
        return self.run.starts_on

    @property
    def end(self) -> date:
        return self.run.ends_on

    @property
    def includes_now(self) -> bool:
        """Sources that only know 'right now' must not fill a period that already ended."""
        return self.end >= utcnow().date() - timedelta(days=1)


def put(ctx: Ctx, *, source: str, keyword: str, metric: str, value: Any, detail: str, scope: str, nature: str, confidence: str,
        observed_on: date, country: str = "", period: str = "", expires_at: datetime | None = None) -> str:
    """-> new | duplicate | updated | rejected. Missing values are rejected, never stored as zero."""
    if value is None or isinstance(value, bool):
        return "rejected"
    try:
        v = Decimal(str(value))
    except ArithmeticError:
        return "rejected"
    kw = research.norm_kw(keyword)
    if not v.is_finite() or abs(v) >= Decimal("1e12") or (v < 0 and metric not in SIGNED) or not kw or metric not in research.METRICS:
        return "rejected"
    if observed_on > utcnow().date() + timedelta(days=1):
        return "rejected"
    fp = hashlib.sha256("|".join((source, metric, kw, country, period or observed_on.isoformat())).encode()).hexdigest()
    old = ctx.db.scalar(select(Observation).where(Observation.environment == ctx.env, Observation.fingerprint == fp))
    if old:
        same = old.value == v.quantize(Decimal("0.0001"))
        old.value, old.retrieved_at, old.expires_at, old.run_id = v, utcnow(), expires_at, ctx.run.id
        return "duplicate" if same else "updated"
    ctx.db.add(Observation(environment=ctx.env, keyword=kw, metric=metric, value=v, unit=research.METRICS[metric][1], period=period,
                           country=country, source=source, source_detail=detail[:500], retrieved_at=utcnow(), confidence=confidence, nature=nature,
                           scope=scope, observed_on=observed_on, expires_at=expires_at, run_id=ctx.run.id, fingerprint=fp))
    ctx.db.flush()
    return "new"


def tally(ctx: Ctx, key: str, result: str) -> None:
    s = dict(ctx.run.sources)
    e = dict(s.get(key) or {})
    name = {"new": "records", "updated": "records", "duplicate": "duplicates", "rejected": "rejected"}[result]
    e[name] = e.get(name, 0) + 1
    s[key] = e
    ctx.run.sources = s


# ---- budgets -------------------------------------------------------------------------------------
def spent(db: Session, source: str, since: datetime) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(SourceCall.cost), 0)).where(
        SourceCall.source == source, SourceCall.created_at >= since)) or Decimal(0)


def usage(db: Session, source: str) -> dict[str, Decimal]:
    d = day_start()
    return {"today": spent(db, source, d), "month": spent(db, source, d.replace(day=1))}


def reserve(db: Session, src: DataSource, unit: str, amount: Decimal, what: str, run_id: str | None) -> SourceCall:
    """Counts the cost before the request. A limit of zero means nothing may be spent."""
    db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": "source:" + src.key})
    u = usage(db, src.key)
    for label, have, limit in (("daily", u["today"], src.daily_limit), ("monthly", u["month"], src.monthly_limit)):
        if have + amount > limit:
            db.commit()
            raise Blocked("source_budget", f"Your {label} limit of {limit:g} {unit} would be exceeded ({have:g} already used).")
    if unit in finance.CURRENCIES and amount > 0:
        # Paid research is real money in every workspace: it also has to fit the capital authority (software and data budget).
        from .. import capital
        base = finance.convert(db, amount, unit, S.load(db, S.General).reporting_currency)
        if why := capital.check_spend(db, "live", "software", base):
            db.commit()
            raise Blocked("capital_policy", "Paid market data is blocked by your capital policy: " + "; ".join(why), {"reasons": why})
    row = SourceCall(source=src.key, run_id=run_id, what=what, cost=amount, unit=unit)
    db.add(row)
    db.commit()
    return row


# ---- licence expiry ------------------------------------------------------------------------------
def purge_expired(db: Session) -> int:
    """Deletes raw figures past their licence period and the copies quoted on opportunities.

    Scores stay: they are our own conclusions. Prices taken straight from the expired data go, so an idea must be
    refreshed before it can be approved.
    """
    ids = set(db.scalars(select(Observation.id).where(Observation.expires_at.is_not(None), Observation.expires_at <= utcnow())))
    if not ids:
        n = db.execute(delete(AiCache).where(AiCache.expires_at <= utcnow())).rowcount
        if n:
            db.commit()
        return 0
    for o in db.scalars(select(Opportunity)):
        quoted = [e for e in o.evidence if e.get("id") in ids]
        comps = [c for c in o.scoring.get("components", []) if ids & set(c.get("observation_ids", []))]
        if not quoted and not comps:
            continue
        priced = o.inputs.get("price_auto") and any(e["metric"].startswith("price_") for e in quoted)
        o.evidence = [{"id": e["id"], "metric": e["metric"], "keyword": e["keyword"], "source": e["source"], "retrieved_at": e["retrieved_at"],
                       "expired": True, "confidence": e["confidence"], "nature": e["nature"], "value": None, "unit": ""}
                      if e.get("id") in ids else e for e in o.evidence]
        o.scoring = {**o.scoring, "components": [
            {**c, "evidence": "Based on licensed data that had to be deleted after 24 hours. Fetch again to see the figures."}
            if ids & set(c.get("observation_ids", [])) or (c.get("key") == "margin" and priced) else c for c in o.scoring.get("components", [])]}
        if o.status in ("new", "saved"):
            o.data_expired, o.eligible = True, False
            if priced:
                o.inputs = {k: v for k, v in o.inputs.items() if k not in ("price", "price_source")}
                o.economics = {}
    n = db.execute(delete(Observation).where(Observation.id.in_(ids))).rowcount
    db.execute(delete(AiCache).where(AiCache.expires_at <= utcnow()))
    db.commit()
    return n
