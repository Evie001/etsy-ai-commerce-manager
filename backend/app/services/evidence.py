"""Evidence quality: how direct, reliable, fresh, relevant and consistent each figure is.

Plain categories and stated reasons, never a probability of commercial success. The categories:
  direct_marketplace   measured on Etsy (Etsy API, Etsy Marketplace Insights, Shop Stats)
  third_party_estimate an estimate of Etsy activity by a third party (eRank, Alura, EverBee...)
  general_trend        interest outside Etsy (Google, Pinterest, Wikipedia, holidays): context, not purchase intent
  own_business         the shop's own results (visits, orders, profit)
  ai_hypothesis        written by AI: an idea to verify
  unknown              not measured
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Observation, utcnow
from . import settings as S

LABEL = {"direct_marketplace": "Direct Etsy evidence", "third_party_estimate": "Third-party estimate of Etsy activity",
         "general_trend": "General trend signal (not Etsy demand)", "own_business": "Your own business results",
         "ai_hypothesis": "AI hypothesis", "unknown": "Unknown"}
# Days after which a figure of this kind should be refreshed before relying on it for a decision.
STALE_DAYS = {"sales_estimate": 90, "search_volume": 90, "clicks": 90, "ctr": 90, "competition_listings": 60, "price_median": 60, "price_average": 60,
              "trend_index": 180, "pinterest_growth": 90, "google_searches": 120, "google_trending_min": 14}
DEFAULT_STALE = 120
GENERAL_SCOPES = ("google_search", "google_trends", "pinterest", "wikipedia", "calendar", "indirect")
# What each metric can decide. Every stored figure must serve a decision.
USE = {"search_volume": "Is there Etsy demand? (demand score, Validated status)", "clicks": "Do searchers click? (demand quality)",
       "ctr": "Do searchers click? (demand quality)", "competition_listings": "How crowded is it? (competition score)",
       "price_median": "What price can it sell at? (profitability gate)", "price_average": "What price can it sell at? (profitability gate)",
       "trend_index": "Is interest rising or seasonal? (seasonality, timing)", "pinterest_growth": "Is interest rising? (timing)",
       "google_searches": "General interest (context only)", "google_trending_min": "Is something trending today? (candidate ideas only)",
       "wikipedia_views": "General curiosity (context only)", "wikipedia_share_monthly": "General curiosity (context only)",
       "rating_average": "Are buyers satisfied with existing products? (differentiation)"}


def directness(o: Observation) -> str:
    scope = (o.scope or "").lower()
    src = f"{o.source} {o.source_detail}".lower()
    if o.nature == "simulated":
        return "unknown"
    if scope in GENERAL_SCOPES:  # the owner said it is a signal outside Etsy, whatever the metric is called
        return "general_trend"
    if "etsy_stats" in src or "shop stats" in src or "etsy api" in src or "marketplace insights" in src or o.source in ("etsy", "etsy_market"):
        return "direct_marketplace" if o.nature == "observed" else "third_party_estimate"
    if scope == "etsy" or o.metric in ("search_volume", "competition_listings", "price_median", "price_average", "clicks", "ctr"):
        return "direct_marketplace" if o.nature == "observed" else "third_party_estimate"
    if scope in ("google_search", "google_trends", "pinterest", "wikipedia", "calendar") or o.metric in (
            "google_searches", "google_trending_min", "trend_index", "pinterest_growth", "wikipedia_views", "wikipedia_share_monthly"):
        return "general_trend"
    return "unknown"


def grade(o: Observation, targets: list[str] | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or utcnow().date()
    d = directness(o)
    described = o.observed_on or o.retrieved_at.date()
    age = (today - described).days
    limit = STALE_DAYS.get(o.metric, DEFAULT_STALE)
    reasons = []
    reliability = {"direct_marketplace": "high", "third_party_estimate": "medium", "general_trend": "low", "unknown": "low"}[d]
    if o.confidence == "low" and reliability != "low":
        reliability = "medium" if reliability == "high" else "low"
        reasons.append("the source marked it low confidence")
    if d == "general_trend":
        reasons.append("measures interest outside Etsy, not purchase intent")
    if d == "third_party_estimate":
        reasons.append("a third party's estimate of Etsy activity")
    fresh = age <= limit
    if not fresh:
        reasons.append(f"{age} days old; refresh after {limit} days for this kind of figure")
    geo = "unknown"
    if o.country:
        geo = "relevant" if not targets or o.country.upper()[:2] in [t.upper() for t in targets] else "other market"
        if geo == "other market":
            reasons.append(f"describes {o.country}, not your target countries")
    return {"id": o.id, "keyword": o.keyword, "metric": o.metric, "value": str(o.value), "unit": o.unit, "source": o.source_detail or o.source,
            "directness": d, "directness_label": LABEL[d], "reliability": reliability, "age_days": age, "fresh": fresh, "geo": geo,
            "nature": o.nature, "use": USE.get(o.metric, "Context"), "reasons": reasons}


def conflicts(db: Session, env: str, keywords: list[str]) -> list[dict[str, Any]]:
    """Same keyword and metric from different sources that disagree by more than half: shown, never averaged away."""
    if not keywords:
        return []
    by: dict[tuple[str, str], list[Observation]] = defaultdict(list)
    for o in db.scalars(select(Observation).where(Observation.environment == env, Observation.keyword.in_(keywords),
                                                  Observation.metric.in_(("search_volume", "competition_listings", "price_median", "price_average")))):
        by[(o.keyword, o.metric)].append(o)
    out = []
    for (k, m), rows in by.items():
        srcs = {}
        for o in rows:
            srcs.setdefault(o.source_detail or o.source, o.value)
        if len(srcs) < 2:
            continue
        lo, hi = min(srcs.values()), max(srcs.values())
        if hi > 0 and (hi - lo) / hi > Decimal("0.5"):
            out.append({"keyword": k, "metric": m, "values": {s: str(v) for s, v in srcs.items()},
                        "message": f"Sources disagree on {m.replace('_', ' ')} for “{k}”: " + ", ".join(f"{v} ({s})" for s, v in srcs.items())})
    return out


def summary(db: Session, env: str, keywords: list[str]) -> dict[str, Any]:
    targets = S.load(db, S.Preferences).target_countries
    rows = list(db.scalars(select(Observation).where(Observation.environment == env, Observation.keyword.in_(keywords)))) if keywords else []
    graded = [grade(o, targets) for o in rows]
    kinds = {g["directness"] for g in graded}
    return {"graded": graded[:40], "conflicts": conflicts(db, env, keywords),
            "has_direct_demand": any(g["directness"] == "direct_marketplace" and g["metric"] == "search_volume" for g in graded),
            "only_trends": bool(graded) and kinds <= {"general_trend", "unknown"},
            "stale": sum(not g["fresh"] for g in graded)}
