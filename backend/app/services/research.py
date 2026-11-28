"""Market data ingestion. Every stored number keeps its source, date, confidence and nature. Nothing is inferred."""
import csv
import io
import re
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import Observation, ResearchImport, utcnow
from . import settings as S

# metric -> (header aliases, unit)
METRICS: dict[str, tuple[set[str], str]] = {
    "search_volume": ({"average searches", "avg searches", "searches", "search volume", "volume", "avg. searches",
                       "average searches (usa)", "monthly searches", "etsy searches"}, "per month"),
    "clicks": ({"average clicks", "avg clicks", "clicks", "avg. clicks"}, "per month"),
    "ctr": ({"average ctr", "avg ctr", "ctr", "avg. ctr"}, "percent"),
    "competition_listings": ({"etsy competition", "competition", "competing listings", "results", "listings",
                              "competition (listings)"}, "listings"),
    "google_searches": ({"google searches", "google search volume"}, "per month"),
    "price_median": ({"median price", "price median", "price"}, "USD"),
    "price_average": ({"average price", "avg price"}, "USD"),
    "etsy_change_3m": (set(), "percent"),
    "wikipedia_views": (set(), "views per day"),
    "wikipedia_share_monthly": (set(), "per million views"),
    "google_searches_monthly": (set(), "per month"),
    "google_trending_min": (set(), "searches, at least"),
    "trend_index": ({"trend index", "interest", "trend", "index"}, "index 0-100"),
    "pinterest_growth": ({"growth mom", "monthly change", "pct growth mom", "growth yoy", "yearly change"}, "percent"),
    "sales_estimate": (set(), "sales per month"),  # a third party's estimate of sales; Research Inbox only
}
KEYWORD_HEADERS = {"keyword", "keywords", "query", "search term", "term", "tag", "trend"}
# Provider presets fix what the numbers *are*. eRank volumes are the provider's own estimates.
PRESETS = {
    "erank": dict(nature="estimated", confidence="medium", label="eRank CSV export"),
    "google_trends": dict(nature="observed", confidence="high", label="Google Trends CSV export"),
    "pinterest": dict(nature="observed", confidence="medium", label="Pinterest Trends CSV"),
    "etsy_stats": dict(nature="observed", confidence="high", label="Etsy Shop Stats export"),
    "other": dict(nature="estimated", confidence="low", label="Other CSV"),
}
_ws = re.compile(r"\s+")


def norm_kw(s: str) -> str:
    return _ws.sub(" ", s.strip().lower())[:160]


def parse_number(raw: str) -> Decimal | None:
    s = raw.strip().replace(" ", "").replace(",", "").replace("%", "").replace("$", "").replace("+", "")
    if not s or s.lower() in ("n/a", "na", "-", "--", "unknown"):
        return None
    if s.startswith("<"):
        # "<1" is Google's display of "rounds to zero". Any larger bound ("<20") is not a value, so it is not stored.
        return Decimal(0) if s[1:].strip() == "1" else None
    mult = {"k": 1000, "m": 1_000_000}.get(s[-1:].lower())
    try:
        v = Decimal(s[:-1]) * mult if mult else Decimal(s)
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeError:
            continue
    raise AppError("bad_csv", "The file is not readable text")


def import_csv(db: Session, data: bytes, filename: str, source: str, *, country: str = "",
               retrieved_at: datetime | None = None) -> ResearchImport:
    if source not in PRESETS:
        raise AppError("bad_source", f"Choose one of: {', '.join(PRESETS)}")
    if len(data) > 5 * 1024 * 1024:
        raise AppError("file_too_large", "CSV files are limited to 5 MB", status=413)
    text = _decode(data)
    preset = PRESETS[source]
    imp = ResearchImport(source=source, filename=filename[:255])
    db.add(imp)
    db.flush()
    env = S.workspace(db)
    ctx = dict(import_id=imp.id, source=source, source_detail=f"{preset['label']}: {filename}"[:500], country=country,
               nature=preset["nature"], confidence=preset["confidence"], retrieved_at=retrieved_at or utcnow(),
               environment=env)
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if not rows:
        raise AppError("bad_csv", "The file is empty")
    ok, skipped = (_google_trends(db, rows, ctx) if source == "google_trends" else (0, 0))
    if not ok:
        ok, skipped = _table(db, rows, ctx)
    if not ok:
        raise AppError("bad_csv", "No usable rows. Expected a keyword column and at least one known metric column.",
                       {"known_metrics": {k: sorted(v[0]) for k, v in METRICS.items()}})
    imp.rows, imp.skipped = ok, skipped
    return imp


def _table(db: Session, rows: list[list[str]], ctx: dict) -> tuple[int, int]:
    for hi, row in enumerate(rows[:10]):
        heads = [norm_kw(c) for c in row]
        kw = next((i for i, h in enumerate(heads) if h in KEYWORD_HEADERS), None)
        cols = {i: m for i, h in enumerate(heads) for m, (al, _) in METRICS.items() if h in al}
        if kw is not None and cols:
            break
    else:
        return 0, 0
    ok = skipped = 0
    for row in rows[hi + 1:hi + 20001]:
        k = norm_kw(row[kw]) if kw < len(row) else ""
        wrote = False
        for i, m in cols.items():
            v = parse_number(row[i]) if k and i < len(row) else None
            if v is not None and abs(v) < Decimal("1e12"):
                db.add(Observation(keyword=k, metric=m, value=v, unit=METRICS[m][1], **ctx))
                wrote = True
        ok, skipped = ok + wrote, skipped + (not wrote)
    return ok, skipped


def _google_trends(db: Session, rows: list[list[str]], ctx: dict) -> tuple[int, int]:
    """'Category: ...' preamble, then Week|Month|Day,<kw>: (<region>),..."""
    for hi, row in enumerate(rows[:6]):
        if norm_kw(row[0]) in ("week", "month", "day", "time") and len(row) > 1:
            break
    else:
        return 0, 0
    kws = [norm_kw(re.sub(r":\s*\([^)]*\)\s*$", "", c)) for c in row[1:]]
    ok = skipped = 0
    for r in rows[hi + 1:]:
        period = r[0].strip()[:20]
        for k, c in zip(kws, r[1:], strict=False):
            v = parse_number(c)
            if v is None or not re.match(r"\d{4}-\d{2}", period):
                skipped += 1
                continue
            db.add(Observation(keyword=k, metric="trend_index", value=v, unit="index 0-100", period=period, **ctx))
            ok += 1
    return ok, skipped


def add_manual(db: Session, keyword: str, metric: str, value: Decimal, *, source_detail: str, nature: str,
               confidence: str, country: str = "", period: str = "") -> Observation:
    if metric not in METRICS and metric not in ("rating_average",):
        raise AppError("bad_metric", f"Unknown metric {metric}")
    if not source_detail.strip():
        raise AppError("source_required", "State where this number comes from")
    o = Observation(environment=S.workspace(db), keyword=norm_kw(keyword), metric=metric, value=value,
                    unit=METRICS.get(metric, (set(), ""))[1], source="manual", source_detail=source_detail,
                    nature=nature, confidence=confidence, country=country, period=period)
    db.add(o)
    db.flush()
    return o


def alive():
    """Figures whose licence no longer lets us keep them are invisible even before the purge removes them."""
    return or_(Observation.expires_at.is_(None), Observation.expires_at > utcnow())


def etsy_snapshot(db: Session, keyword: str, total: int, prices: list[Decimal], currency: str) -> list[Observation]:
    """Aggregate facts from the public Etsy search endpoint. Competitor listings themselves are never stored."""
    base = dict(environment=S.workspace(db), keyword=norm_kw(keyword), source="etsy_api", scope="etsy", observed_on=utcnow().date(), nature="observed", confidence="high",
                source_detail=f"Etsy Open API v3 findAllListingsActive, sample of {len(prices)} listings",
                retrieved_at=datetime.now(UTC))
    out = [Observation(metric="competition_listings", value=Decimal(total), unit="listings", **base)]
    if len(prices) >= 5:
        out.append(Observation(metric="price_median", value=statistics.median(prices), unit=currency, **base))
    db.add_all(out)
    db.flush()
    return out


# ---- analysis ------------------------------------------------------------------------------------
def latest(db: Session, env: str, keyword: str, metric: str, exclude_scopes: tuple[str, ...] = ()) -> Observation | None:
    st = select(Observation).where(Observation.environment == env, Observation.keyword == norm_kw(keyword), Observation.metric == metric,
                                   Observation.period == "", alive())
    if exclude_scopes:
        st = st.where(Observation.scope.not_in(exclude_scopes))
    return db.scalar(st.order_by(Observation.retrieved_at.desc()).limit(1))


def trend_series(db: Session, env: str, keyword: str, metric: str = "trend_index") -> list[tuple[str, float]]:
    """Most recent value per period, so a re-import refreshes rather than doubles the series."""
    rows = db.execute(select(Observation.period, Observation.value).where(
        Observation.environment == env, Observation.keyword == norm_kw(keyword), Observation.metric == metric,
        Observation.period != "", alive()).order_by(Observation.period, Observation.retrieved_at)).all()
    return sorted({p: float(v) for p, v in rows}.items())


# Best first. The label travels with every conclusion, so general interest is never presented as Etsy demand.
SERIES = [("trend_index", "Google Trends interest"), ("google_searches_monthly", "Google searches (not Etsy)"),
          ("wikipedia_share_monthly", "Wikipedia interest (not searches)")]


def best_series(db: Session, env: str, keywords: list[str]) -> tuple[str, str, list[tuple[str, float]]] | None:
    """-> (keyword, what it measures, series)"""
    for metric, label in SERIES:
        for k in keywords:
            if s := trend_series(db, env, k, metric):
                return k, label, s
    return None


def year_change(series: list[tuple[str, float]]) -> float | None:
    """Last three months against the same three a year earlier, so a season is not mistaken for a trend."""
    by = dict(series)
    last = [p for p, _ in series[-3:]]
    prev = [f"{int(p[:4]) - 1}{p[4:]}" for p in last]
    if len(last) < 3 or any(len(p) != 7 or p not in by for p in prev):
        return None
    base = sum(by[p] for p in prev)
    return round((sum(by[p] for p in last) - base) / base * 100, 1) if base else None


def wiki_change(series: list[tuple[str, float]]) -> float | None:
    """As year_change, but draws no conclusion from jumps that look like automated traffic or a news event."""
    by = dict(series)
    for p, v in series[-3:]:
        old = by.get(f"{int(p[:4]) - 1}{p[4:]}")
        if old and not 1 / 2.5 <= v / old <= 2.5:
            return None
    return year_change(series)


def change_of(measures: str, series: list[tuple[str, float]]) -> float | None:
    return wiki_change(series) if measures.startswith("Wikipedia") else year_change(series)


def seasonality(series: list[tuple[str, float]]) -> dict[str, Any] | None:
    months: dict[int, list[float]] = defaultdict(list)
    for p, v in series:
        months[int(p[5:7])].append(v)
    if len(months) < 10:
        return None  # not enough of a year to talk about seasons
    avg = {m: statistics.fmean(v) for m, v in months.items()}
    mean = statistics.fmean(avg.values())
    if mean <= 0:
        return None
    peak = max(avg, key=avg.get)
    return {"variation": round(statistics.pstdev(avg.values()) / mean, 3), "peak_month": peak,
            "peak_ratio": round(avg[peak] / mean, 2), "monthly": {m: round(v, 1) for m, v in sorted(avg.items())}}


def momentum(series: list[tuple[str, float]]) -> float | None:
    """Recent quarter versus the quarter before it."""
    n = len(series) // 4 if len(series) < 52 else 13
    if n < 3 or len(series) < 2 * n:
        return None
    a = statistics.fmean(v for _, v in series[-n:])
    b = statistics.fmean(v for _, v in series[-2 * n:-n])
    return round((a - b) / b * 100, 1) if b else None


def keyword_table(db: Session, env: str, search: str = "", limit: int = 200) -> list[dict]:
    stmt = select(Observation).where(Observation.environment == env, Observation.period == "", Observation.metric != "google_trending_min", alive())
    if search:
        stmt = stmt.where(Observation.keyword.contains(norm_kw(search), autoescape=True))
    rows: dict[str, dict] = {}
    for o in db.scalars(stmt.order_by(Observation.retrieved_at)):
        rows.setdefault(o.keyword, {"keyword": o.keyword, "metrics": {}})["metrics"][o.metric] = {
            "id": o.id, "value": o.value, "unit": o.unit, "source": o.source, "source_detail": o.source_detail,
            "retrieved_at": o.retrieved_at, "confidence": o.confidence, "nature": o.nature, "scope": o.scope,
            "observed_on": o.observed_on, "country": o.country, "expires_at": o.expires_at}
    tq = select(Observation.keyword).where(Observation.environment == env, Observation.period != "", alive())
    if search:
        tq = tq.where(Observation.keyword.contains(norm_kw(search), autoescape=True))
    for (k,) in db.execute(tq.distinct()):
        found = best_series(db, env, [k])
        if not found:
            continue
        _, label, s = found
        r = rows.setdefault(k, {"keyword": k, "metrics": {}})
        r["trend"] = {"points": len(s), "momentum_percent": momentum(s), "year_percent": change_of(label, s), "seasonality": seasonality(s), "measures": label,
                      "through": s[-1][0]}
    out = []
    for r in rows.values():
        m = r["metrics"]
        vol, comp = m.get("search_volume"), m.get("competition_listings")
        # A ratio of two sourced numbers; shown only when both exist.
        r["demand_supply_ratio"] = (round(float(vol["value"]) / float(comp["value"]), 4)
                                    if vol and comp and comp["value"] else None)
        r["saturated"] = bool(comp and comp["value"] >= 200_000 and (r["demand_supply_ratio"] or 0) < 0.02)
        out.append(r)
    out.sort(key=lambda r: (r["demand_supply_ratio"] or 0, float(r["metrics"].get("search_volume", {}).get("value", 0))),
             reverse=True)
    return out[:limit]


def summary(db: Session, env: str) -> dict:
    by = db.execute(select(Observation.source, Observation.nature, func.count(), func.max(Observation.retrieved_at))
                    .where(Observation.environment == env, alive()).group_by(Observation.source, Observation.nature)).all()
    return {"keywords": db.scalar(select(func.count(func.distinct(Observation.keyword)))
                                  .where(Observation.environment == env, alive())),
            "sources": [{"source": a, "nature": b, "observations": c, "latest": d} for a, b, c, d in by]}
