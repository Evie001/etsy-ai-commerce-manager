"""Shop traffic: what shoppers did, per listing and period, without inflating anything.

Sources, in the order they are trusted for a day: a period the owner entered from Shop Manager (or a file), then the
daily figures synchronised from the Etsy API or typed in per day. Rules:

* Impressions, views, visits, favourites, orders and units are separate figures. A box left empty is unknown (None),
  never zero, and an unknown figure is never filled in from another one.
* Periods only count inside a window they fit in completely. A period that sticks out of the window is not split
  (that would invent a daily pattern); it is listed as a gap instead.
* Overlapping periods are never added together. The longest one is used and the others are listed as excluded.
* An all-time counter (Etsy's "views" on a listing, for example) is stored as a snapshot. Only the difference between
  two snapshots becomes a period, so typing the same counter twice adds nothing.
"""
import hashlib
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import ListingStat, Product, TrafficPeriod

FIGURES = ("impressions", "views", "visits", "favorites", "orders", "units")
WHERE = {
    "impressions": "Shop Manager > Stats: “Search impressions” (or Etsy Ads > the listing) for the dates you chose. Often not shown: leave it empty.",
    "views": "Shop Manager > Stats > choose the listing: “Views” (page views; one visitor can view several times).",
    "visits": "Shop Manager > Stats > choose the listing: “Visits” for the same dates.",
    "favorites": "Shop Manager > Stats > the listing: “Favorites” for the dates you chose.",
    "orders": "Shop Manager > Stats > the listing: “Orders” for the same dates (Etsy counts orders, not items).",
    "units": "Shop Manager > Orders & Shipping: number of items sold. Leave it empty if you do not know it.",
    "revenue": "Shop Manager > Stats: “Revenue” for the dates. Optional: the statement import gives the exact money.",
}


def _fp(env: str, product_id: str | None, scope: str, kind: str, a: date, b: date) -> str:
    return hashlib.sha256(f"{env}|{product_id or '-'}|{scope}|{kind}|{a}|{b}".encode()).hexdigest()


def record(db: Session, env: str, *, product_id: str | None, starts_on: date, ends_on: date, figures: dict[str, Any], source: str = "manual",
           source_detail: str = "", actor: str = "", currency: str = "USD") -> tuple[TrafficPeriod, str]:
    """Saves the figures for one period. Entering the same period again replaces it (-> 'updated'), it never adds."""
    if ends_on < starts_on:
        raise AppError("bad_period", "The end date is before the start date")
    if ends_on > date.today() + timedelta(days=1):
        raise AppError("bad_period", "The period ends in the future. Enter figures for days that have passed.")
    if (ends_on - starts_on).days > 400:
        raise AppError("bad_period", "Enter at most about a year at a time")
    vals = {k: figures.get(k) for k in FIGURES}
    for k, v in vals.items():
        if v is not None and (not isinstance(v, int) or v < 0):
            raise AppError("bad_figure", f"{k.title()} must be a whole number of zero or more, or left empty")
    if all(v is None for v in vals.values()) and figures.get("revenue") is None:
        raise AppError("nothing_entered", "Enter at least one figure. Leave the others empty if Etsy does not show them.")
    if vals["orders"] is not None and vals["visits"] is not None and vals["orders"] > vals["visits"]:
        raise AppError("bad_figure", "More orders than visits for the same period: check that both cover the same dates and listing.")
    if vals["visits"] is not None and vals["views"] is not None and vals["visits"] > vals["views"]:
        raise AppError("bad_figure", "More visits than views: Etsy counts every visit as at least one view. Check the two boxes.")
    scope = "listing" if product_id else "shop"
    if product_id and not (p := db.get(Product, product_id)) or (product_id and p.environment != env):
        raise AppError("bad_product", "Choose one of your listings")
    fp = _fp(env, product_id, scope, "period", starts_on, ends_on)
    row = db.scalar(select(TrafficPeriod).where(TrafficPeriod.environment == env, TrafficPeriod.fingerprint == fp))
    outcome = "updated" if row else "added"
    if row is None:
        row = TrafficPeriod(environment=env, product_id=product_id, scope=scope, kind="period", starts_on=starts_on, ends_on=ends_on, fingerprint=fp)
        db.add(row)
    for k, v in vals.items():
        setattr(row, k, v)
    rev = figures.get("revenue")
    row.revenue = Decimal(str(rev)) if rev not in (None, "") else None
    row.currency, row.source, row.source_detail, row.entered_by = currency, source, source_detail[:500], actor
    row.nature = "actual" if env == "live" else "simulated"
    db.flush()
    return row, outcome


def record_counter(db: Session, env: str, *, product_id: str, as_of: date, views: int | None = None, favorites: int | None = None,
                   source_detail: str = "", actor: str = "") -> dict[str, Any]:
    """An all-time counter read on `as_of`. With an earlier reading, the difference becomes a period (the day after the
    earlier reading through `as_of`). Without one, it only sets the starting point."""
    if views is None and favorites is None:
        raise AppError("nothing_entered", "Enter the all-time views or favourites shown for the listing")
    fp = _fp(env, product_id, "listing", "snapshot", as_of, as_of)
    snap = db.scalar(select(TrafficPeriod).where(TrafficPeriod.environment == env, TrafficPeriod.fingerprint == fp))
    if snap is None:
        snap = TrafficPeriod(environment=env, product_id=product_id, scope="listing", kind="snapshot", starts_on=as_of, ends_on=as_of, fingerprint=fp)
        db.add(snap)
    snap.views, snap.favorites, snap.source, snap.source_detail, snap.entered_by = views, favorites, "manual", source_detail[:500], actor
    snap.nature = "actual" if env == "live" else "simulated"
    db.flush()
    prev = db.scalar(select(TrafficPeriod).where(TrafficPeriod.environment == env, TrafficPeriod.product_id == product_id,
                                                 TrafficPeriod.kind == "snapshot", TrafficPeriod.ends_on < as_of)
                     .order_by(TrafficPeriod.ends_on.desc()).limit(1))
    if prev is None:
        return {"outcome": "baseline", "message": "Starting point saved. Enter the counter again on a later day and the difference becomes that period's figure."}

    def diff(a: int | None, b: int | None) -> int | None:
        return None if a is None or b is None else b - a
    dv, df = diff(prev.views, views), diff(prev.favorites, favorites)
    if (dv is not None and dv < 0) or (df is not None and df < 0):
        raise AppError("counter_decreased", f"The all-time counter is lower than on {prev.ends_on}. Check the number (all-time totals never go down).")
    a = prev.ends_on + timedelta(days=1)
    dfp = _fp(env, product_id, "listing", "derived", a, as_of)
    row = db.scalar(select(TrafficPeriod).where(TrafficPeriod.environment == env, TrafficPeriod.fingerprint == dfp))
    if row is None:
        row = TrafficPeriod(environment=env, product_id=product_id, scope="listing", kind="derived", starts_on=a, ends_on=as_of, fingerprint=dfp)
        db.add(row)
    row.views, row.favorites, row.source, row.entered_by = dv, df, "manual", actor
    row.source_detail = f"Difference of all-time counters read on {prev.ends_on} and {as_of}"
    row.nature = snap.nature
    db.flush()
    return {"outcome": "period", "period": [a.isoformat(), as_of.isoformat()], "views": dv, "favorites": df,
            "message": f"{dv if dv is not None else 'unknown'} views from {a} to {as_of} (the difference between the two readings)."}


def window(db: Session, env: str, product_id: str | None, start: date, end: date) -> dict[str, Any]:
    """Figures for [start, end] inclusive, with how much of the window each figure covers."""
    days = (end - start).days + 1
    q = select(TrafficPeriod).where(TrafficPeriod.environment == env, TrafficPeriod.kind.in_(("period", "derived")),
                                    TrafficPeriod.ends_on >= start, TrafficPeriod.starts_on <= end)
    q = q.where(TrafficPeriod.product_id == product_id) if product_id else q.where(TrafficPeriod.scope == "shop")
    periods = list(db.scalars(q))
    inside = [p for p in periods if p.starts_on >= start and p.ends_on <= end]
    sticking_out = [p for p in periods if p not in inside]
    chosen: list[TrafficPeriod] = []
    excluded = []
    for p in sorted(inside, key=lambda x: (-(x.ends_on - x.starts_on).days, -x.updated_at.timestamp())):
        if any(p.starts_on <= c.ends_on and c.starts_on <= p.ends_on for c in chosen):
            excluded.append(p)
        else:
            chosen.append(p)
    covered: set[date] = set()
    for p in chosen:
        covered |= {p.starts_on + timedelta(days=i) for i in range((p.ends_on - p.starts_on).days + 1)}
    daily = list(db.scalars(select(ListingStat).where(ListingStat.environment == env, ListingStat.product_id == product_id,
                                                      ListingStat.day >= start, ListingStat.day <= end))) if product_id else []
    daily = [d for d in daily if d.day not in covered]
    out: dict[str, Any] = {}
    known_days: dict[str, set[date]] = {k: set() for k in FIGURES}
    for k in FIGURES:
        total, seen = 0, False
        for p in chosen:
            v = getattr(p, k)
            if v is not None:
                total, seen = total + v, True
                known_days[k] |= {p.starts_on + timedelta(days=i) for i in range((p.ends_on - p.starts_on).days + 1)}
        if k in ("impressions", "views", "visits", "favorites"):
            for d in daily:
                v = getattr(d, k)
                if v is not None:
                    total, seen = total + v, True
                    known_days[k].add(d.day)
        out[k] = total if seen else None
    sources = sorted({f"{p.source_detail or p.source} ({p.starts_on} to {p.ends_on})" for p in chosen} | {d.source for d in daily})
    coverage = {k: len(known_days[k]) for k in FIGURES}
    gaps = []
    if not coverage["visits"]:
        gaps.append("No visits entered for these dates")
    elif coverage["visits"] < days:
        gaps.append(f"Visits cover {coverage['visits']} of {days} days")
    if out["impressions"] is None:
        gaps.append("Impressions unknown: Etsy does not always show them, so search visibility cannot be judged")
    for p in sticking_out:
        gaps.append(f"A period from {p.starts_on} to {p.ends_on} is only partly inside these dates and is not counted (it is never split up)")
    for p in excluded:
        gaps.append(f"The period {p.starts_on} to {p.ends_on} overlaps a longer one and is not added again")
    return {"from": start.isoformat(), "to": end.isoformat(), "days": days, **out, "coverage_days": coverage, "full_visits": coverage["visits"] == days,
            "periods": [period_view(p) for p in chosen], "excluded": [period_view(p) for p in excluded],
            "partial": [period_view(p) for p in sticking_out], "sources": sources, "gaps": gaps}


def period_view(p: TrafficPeriod) -> dict[str, Any]:
    return {"id": p.id, "product_id": p.product_id, "scope": p.scope, "kind": p.kind, "from": p.starts_on, "to": p.ends_on,
            **{k: getattr(p, k) for k in FIGURES}, "revenue": p.revenue, "currency": p.currency, "source": p.source,
            "source_detail": p.source_detail, "entered_at": p.updated_at, "entered_by": p.entered_by}


def conversion(w: dict[str, Any], recorded_orders: int | None) -> dict[str, Any]:
    """Orders divided by visits, only when both describe the same listing and the same days."""
    if w["visits"] and w["full_visits"] and recorded_orders is not None:
        return {"value": round(recorded_orders / w["visits"] * 100, 2), "orders": recorded_orders, "visits": w["visits"],
                "basis": f"{recorded_orders} recorded orders ÷ {w['visits']} visits, {w['from']} to {w['to']}"}
    both = [p for p in w["periods"] if p["visits"] and p["orders"] is not None]
    if both and len(both) == len(w["periods"]):
        o, v = sum(p["orders"] for p in both), sum(p["visits"] for p in both)
        return {"value": round(o / v * 100, 2), "orders": o, "visits": v, "basis": f"{o} orders ÷ {v} visits as Shop Manager reported them for the same dates"}
    if not w["visits"]:
        why = "No visits for these dates, so conversion cannot be calculated."
    else:
        why = f"Visits cover only {w['coverage_days']['visits']} of {w['days']} days, so dividing all orders by them would overstate conversion."
    return {"value": None, "basis": why}


def recent(db: Session, env: str, limit: int = 30) -> list[dict[str, Any]]:
    rows = db.scalars(select(TrafficPeriod).where(TrafficPeriod.environment == env).order_by(TrafficPeriod.updated_at.desc()).limit(limit))
    names = {p.id: p.name for p in db.scalars(select(Product).where(Product.environment == env))}
    return [period_view(p) | {"product": names.get(p.product_id or "", "Whole shop")} for p in rows]
