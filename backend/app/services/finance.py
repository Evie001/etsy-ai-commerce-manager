"""Deterministic money maths. No AI, no floats, no hardcoded fees."""
import xml.etree.ElementTree as ET  # noqa: S405 - single trusted HTTPS source, size-capped below
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError, ExternalError
from ..models import AiCall, FeeRule, Fulfillment, FxRate, LedgerEntry, Order, Shop, utcnow
from . import settings as S

CURRENCIES = ("USD", "EUR", "GBP", "MAD")
CENT = Decimal("0.01")
D0 = Decimal(0)


def q(x: Decimal) -> Decimal:
    return x.quantize(CENT, ROUND_HALF_UP)


# ---- FX ------------------------------------------------------------------------------------------
def _direct(db: Session, a: str, b: str) -> tuple[Decimal, FxRate] | None:
    for base, quote, inv in ((a, b, False), (b, a, True)):
        r = db.scalar(select(FxRate).where(FxRate.base == base, FxRate.quote == quote)
                      .order_by(FxRate.as_of.desc(), FxRate.created_at.desc()).limit(1))
        if r:
            return (1 / r.rate if inv else r.rate), r
    return None


def fx_rate(db: Session, a: str, b: str) -> Decimal:
    if a == b:
        return Decimal(1)
    if r := _direct(db, a, b):
        return r[0]
    for via in CURRENCIES:
        if via not in (a, b) and (x := _direct(db, a, via)) and (y := _direct(db, via, b)):
            return x[0] * y[0]
    raise AppError("fx_missing", f"No exchange rate for {a} to {b}. Add one in Finance > Exchange rates.",
                   {"base": a, "quote": b}, status=409)


def convert(db: Session, amount: Decimal, a: str, b: str) -> Decimal:
    return amount * fx_rate(db, a, b)


def set_fx(db: Session, base: str, quote: str, rate: Decimal, source: str, as_of: date) -> FxRate:
    if base not in CURRENCIES or quote not in CURRENCIES or base == quote or rate <= 0:
        raise AppError("bad_rate", "Invalid currency pair or rate")
    r = FxRate(base=base, quote=quote, rate=rate, source=source, as_of=as_of)
    db.add(r)
    db.flush()
    return r


def refresh_ecb(db: Session) -> list[FxRate]:
    """European Central Bank reference rates. The ECB does not publish MAD, which stays a manual entry."""
    url = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
    try:
        resp = httpx.get(url, timeout=15)
        resp.raise_for_status()
        if len(resp.content) > 200_000 or b"<!ENTITY" in resp.content or b"<!DOCTYPE" in resp.content:
            raise ValueError("unexpected document")
        root = ET.fromstring(resp.content)  # noqa: S314
    except Exception as e:
        raise ExternalError("ECB", "Could not fetch reference rates", retryable=True) from e
    day, out = None, []
    for el in root.iter():
        if "time" in el.attrib:
            day = date.fromisoformat(el.attrib["time"])
        if el.attrib.get("currency") in CURRENCIES and day:
            out.append(set_fx(db, "EUR", el.attrib["currency"], Decimal(el.attrib["rate"]), "ECB reference rate", day))
    return out


def refresh_open_rates(db: Session) -> list[FxRate]:
    """Daily rates including MAD from ExchangeRate-API's open endpoint (attribution is shown wherever rates appear).
    Stored with source and date like any other rate; a fetch is skipped when today's rates are already on record."""
    source = "ExchangeRate-API (open access)"
    latest = db.scalar(select(FxRate).where(FxRate.source == source).order_by(FxRate.created_at.desc()).limit(1))
    if latest and latest.created_at > utcnow() - timedelta(hours=12):
        return []
    try:
        resp = httpx.get("https://open.er-api.com/v6/latest/USD", timeout=15)
        resp.raise_for_status()
        d = resp.json()
        if d.get("result") != "success":
            raise ValueError("provider error")
        day = datetime.fromtimestamp(int(d["time_last_update_unix"]), UTC).date()
        rates = {c: Decimal(str(d["rates"][c])) for c in CURRENCIES if c != "USD"}
        # Guards against a corrupted feed: no major pair has been near these bounds.
        if not (Decimal(3) < rates["MAD"] < Decimal(30) and all(Decimal("0.2") < rates[c] < 5 for c in ("EUR", "GBP"))):
            raise ValueError("implausible rates")
    except Exception as e:
        raise ExternalError("Exchange rates", "Could not fetch today's rates. You can type one in Finance.", retryable=True) from e
    return [set_fx(db, "USD", c, r, source, day) for c, r in rates.items()]


# ---- fees ----------------------------------------------------------------------------------------
class FeeLine(BaseModel):
    code: str
    label: str
    amount: Decimal
    percent: Decimal
    fixed: Decimal
    verification: str
    source_url: str


def active_rules(db: Session, country: str, on: date) -> dict[str, FeeRule]:
    """Version in force on the date. Before the first recorded version, the earliest one is assumed: a fee that is
    merely undocumented for an old date must never be treated as zero."""
    out: dict[str, FeeRule] = {}
    first: dict[str, FeeRule] = {}
    for r in db.scalars(select(FeeRule).where(FeeRule.country == country).order_by(FeeRule.effective_from,
                                                                                   FeeRule.created_at)):
        first.setdefault(r.code, r)
        if r.effective_from <= on and (r.effective_to is None or r.effective_to >= on):
            out[r.code] = r
    for code, r in first.items():
        if code not in out and on < r.effective_from:
            out[code] = r
    return {c: r for c, r in out.items() if r.enabled}


class Economics(BaseModel):
    """Inputs for one unit sold, all in `currency`."""
    currency: str = "USD"
    price: Decimal = Field(ge=0)
    shipping_charged: Decimal = Field(D0, ge=0)
    production_cost: Decimal = Field(D0, ge=0)
    shipping_cost: Decimal = Field(D0, ge=0)
    discount_percent: Decimal = Field(D0, ge=0, le=100)
    ad_cost_percent: Decimal = Field(D0, ge=0, le=90)
    tax_collected: Decimal = Field(D0, ge=0)
    other_cost: Decimal = Field(D0, ge=0)
    offsite_ad_sale: bool = False
    quantity: int = Field(1, ge=1, le=1000)
    cost_nature: str = "estimated"


def _rates(db: Session, e: Economics, g: S.General, on: date) -> list[tuple[FeeRule, Decimal, Decimal, str]]:
    """-> (rule, percent as fraction, fixed in e.currency, base name)"""
    out = []
    for code, r in active_rules(db, g.seller_country, on).items():
        if code == "deposit" or r.base in ("per_deposit",):
            continue
        if code == "offsite_ads" and not e.offsite_ad_sale:
            continue
        if r.base == "conversion" and e.currency == g.payout_currency:
            continue
        fixed = convert(db, r.fixed_amount, r.fixed_currency, e.currency) if r.fixed_amount else D0
        out.append((r, r.percent / 100, fixed, r.base))
    return out


def compute(db: Session, e: Economics, on: date | None = None) -> dict[str, Any]:
    on = on or utcnow().date()
    g = S.load(db, S.General)
    n = e.quantity
    item = e.price * (1 - e.discount_percent / 100) * n
    ship = e.shipping_charged
    revenue = item + ship
    total = revenue + e.tax_collected
    bases = {"item_and_shipping": revenue, "order_total": total, "conversion": revenue, "per_listing": D0,
             "seller_fees": D0}
    lines: list[FeeLine] = []
    rules = _rates(db, e, g, on)
    for r, pct, fixed, base in rules:
        if base == "seller_fees":
            continue
        amt = bases.get(base, revenue) * pct + (fixed * n if base == "per_listing" else fixed)
        lines.append(FeeLine(code=r.code, label=r.label, amount=amt, percent=r.percent, fixed=fixed,
                             verification=r.verification, source_url=r.source_url))
    for r, pct, fixed, base in rules:
        if base == "seller_fees":
            lines.append(FeeLine(code=r.code, label=r.label, amount=sum((x.amount for x in lines), D0) * pct + fixed,
                                 percent=r.percent, fixed=fixed, verification=r.verification, source_url=r.source_url))
    fees = sum((x.amount for x in lines), D0)
    ads = revenue * e.ad_cost_percent / 100
    cogs = e.production_cost * n + e.shipping_cost + e.other_cost
    contribution = revenue - fees - ads - cogs
    out = {
        "currency": e.currency, "quantity": n, "item_revenue": q(item), "shipping_revenue": q(ship),
        "revenue": q(revenue), "production_cost": q(e.production_cost * n), "shipping_cost": q(e.shipping_cost),
        "other_cost": q(e.other_cost), "fees_total": q(fees), "advertising": q(ads),
        "contribution_profit": q(contribution),
        "margin_percent": q(contribution / revenue * 100) if revenue else D0,
        "fees": [{**x.model_dump(), "amount": q(x.amount), "fixed": q(x.fixed)} for x in lines],
        "nature": "estimated", "cost_nature": e.cost_nature,
        "unverified_fees": [x.label for x in lines if x.verification in ("unverified", "third_party")],
    }
    out["break_even_price"] = break_even(db, e, on)
    return out


def price_for_margin(db: Session, e: Economics, margin_percent: Decimal, on: date | None = None) -> Decimal | None:
    """Unit list price that yields the margin. Closed form: contribution is linear in revenue."""
    on = on or utcnow().date()
    g = S.load(db, S.General)
    n = Decimal(e.quantity)
    pct, fixed, tax_mult, seller_pct_fix = D0, D0, Decimal(1), D0
    for r, p, f, base in _rates(db, e, g, on):
        if base == "seller_fees":
            tax_mult, seller_pct_fix = tax_mult * (1 + p), seller_pct_fix + f
            continue
        pct += p if base != "per_listing" else D0
        fixed += f * n if base == "per_listing" else f
        if base == "order_total":
            fixed += e.tax_collected * p
    keep = 1 - pct * tax_mult - e.ad_cost_percent / 100 - margin_percent / 100
    if keep <= 0 or e.discount_percent >= 100:
        return None
    need = (fixed * tax_mult + seller_pct_fix + e.production_cost * n + e.shipping_cost + e.other_cost) / keep
    price = (need - e.shipping_charged) / (n * (1 - e.discount_percent / 100))
    return max(D0, price.quantize(CENT, "ROUND_CEILING"))


def break_even(db: Session, e: Economics, on: date | None = None) -> Decimal | None:
    return price_for_margin(db, e, D0, on)


def simulate(db: Session, e: Economics, prices: list[Decimal], volumes: list[int], monthly_fixed: Decimal) -> dict:
    rows = []
    for p in prices:
        unit = compute(db, e.model_copy(update={"price": p}))
        c = unit["contribution_profit"] / e.quantity
        rows.append({
            "price": p, "unit_contribution": q(c), "margin_percent": unit["margin_percent"],
            "break_even_units": int((monthly_fixed / c).to_integral_value("ROUND_CEILING")) if c > 0 else None,
            "scenarios": [{"units": v, "revenue": q((unit["revenue"] / e.quantity) * v),
                           "net_profit": q(c * v - monthly_fixed),
                           "supplier_capital": q((e.production_cost + e.shipping_cost) * v)} for v in volumes]})
    return {"currency": e.currency, "monthly_fixed": monthly_fixed, "rows": rows, "nature": "simulated",
            "note": "Scenario volumes are your assumptions, not forecasts."}


# ---- ledger --------------------------------------------------------------------------------------
INCOME = ("revenue", "shipping_revenue")
FEES_CAT = ("fee_listing", "fee_transaction", "fee_processing", "fee_conversion", "fee_ads", "fee_other")
VARIABLE = (*FEES_CAT, "production", "supplier_shipping", "advertising", "refund")
FIXED = ("software", "ai", "tax", "other")
NON_PNL = ("payout", "capital", "withdrawal")
CATEGORIES = (*INCOME, *VARIABLE, *FIXED, *NON_PNL)
FEE_TO_CATEGORY = {"listing": "fee_listing", "transaction": "fee_transaction", "payment_processing": "fee_processing",
                   "currency_conversion": "fee_conversion", "offsite_ads": "fee_ads"}


def post(db: Session, *, environment: str, category: str, amount: Decimal, currency: str, occurred_at: datetime,
         nature: str = "actual", source: str = "manual", external_ref: str | None = None, order_id: str | None = None,
         product_id: str | None = None, description: str = "") -> LedgerEntry | None:
    if category not in CATEGORIES:
        raise AppError("bad_category", f"Unknown category {category}")
    if external_ref:
        dup = db.scalar(select(LedgerEntry).where(LedgerEntry.environment == environment,
                                                  LedgerEntry.external_ref == external_ref))
        if dup:
            return None
    base = S.load(db, S.General).reporting_currency
    le = LedgerEntry(environment=environment, category=category, amount=amount, currency=currency,
                     amount_base=convert(db, amount, currency, base), base_currency=base, occurred_at=occurred_at,
                     nature=nature, source=source, external_ref=external_ref, order_id=order_id,
                     product_id=product_id, description=description)
    db.add(le)
    db.flush()
    return le


def rebase_ledger(db: Session, new_base: str) -> None:
    """Re-express history when the reporting currency changes so totals never mix currencies."""
    for le in db.scalars(select(LedgerEntry).where(LedgerEntry.base_currency != new_base)):
        le.amount_base = convert(db, le.amount, le.currency, new_base)
        le.base_currency = new_base


def _statement_windows(db: Session, env: str) -> list[tuple[datetime, datetime]]:
    from .statements import windows
    out = windows(db, env)  # imported statement CSVs
    for s in db.scalars(select(Shop).where(Shop.environment == env)):
        w = s.config.get("ledger_window")
        if w:
            out.append((datetime.fromisoformat(w[0]), datetime.fromisoformat(w[1])))
    return out


def entries(db: Session, env: str, start: datetime, end: datetime) -> list[LedgerEntry]:
    """Ledger rows for a period. Fee estimates are dropped where Etsy's own statement covers the date."""
    rows = list(db.scalars(select(LedgerEntry).where(
        LedgerEntry.environment == env, LedgerEntry.occurred_at >= start, LedgerEntry.occurred_at < end)))
    windows = _statement_windows(db, env)
    return [r for r in rows if not (r.source == "fee_engine" and any(a <= r.occurred_at <= b for a, b in windows))]


def pnl(db: Session, env: str, start: datetime, end: datetime) -> dict[str, Any]:
    by: dict[str, Decimal] = defaultdict(lambda: D0)
    natures: dict[str, set] = defaultdict(set)
    for r in entries(db, env, start, end):
        by[r.category] += r.amount_base
        natures[r.category].add(r.nature)
    if env == "live":  # AI spend is real money regardless of which workspace triggered it
        usd = db.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(
            AiCall.created_at >= start, AiCall.created_at < end)) or D0
        if usd:
            by["ai"] -= convert(db, usd, "USD", S.load(db, S.General).reporting_currency)
            natures["ai"].add("actual")
    revenue = sum((by[c] for c in INCOME), D0)
    variable = sum((by[c] for c in VARIABLE), D0)
    contribution = revenue + variable
    net = contribution + sum((by[c] for c in FIXED), D0)
    orders = db.scalar(select(func.count()).select_from(Order).where(
        Order.environment == env, Order.ordered_at >= start, Order.ordered_at < end,
        Order.status != "cancelled")) or 0
    ad = -(by["advertising"] + by["fee_ads"])
    all_n = {n for s in natures.values() for n in s}
    return {
        "currency": S.load(db, S.General).reporting_currency, "revenue": q(revenue), "refunds": q(-by["refund"]),
        "contribution_profit": q(contribution), "net_profit": q(net), "orders": orders,
        "advertising": q(ad), "supplier_expenses": q(-(by["production"] + by["supplier_shipping"])),
        "fees": q(-sum((by[c] for c in FEES_CAT), D0)), "ai": q(-by["ai"]), "software": q(-by["software"]),
        "roas": q(revenue / ad) if ad > 0 else None, "cac": q(ad / orders) if ad > 0 and orders else None,
        "payouts_received": q(by["payout"]),
        "lines": [{"category": c, "amount": q(by[c]),
                   "nature": "mixed" if len(natures[c]) > 1 else next(iter(natures[c]))} for c in CATEGORIES if by[c]],
        "nature": "simulated" if env == "simulation" else ("mixed" if len(all_n) > 1 else next(iter(all_n), "actual")),
    }


def daily_series(db: Session, env: str, start: datetime, end: datetime) -> list[dict]:
    days: dict[date, dict[str, Decimal]] = {}
    d = start.date()
    while d < end.date() or (d == end.date() and end.time().isoformat() != "00:00:00"):
        days[d] = {"revenue": D0, "profit": D0, "orders": D0}
        d += timedelta(days=1)
    for r in entries(db, env, start, end):
        b = days.get(r.occurred_at.date())
        if b is None or r.category in NON_PNL:
            continue
        if r.category in INCOME:
            b["revenue"] += r.amount_base
        b["profit"] += r.amount_base
    for (o,) in db.execute(select(Order.ordered_at).where(Order.environment == env, Order.ordered_at >= start,
                                                          Order.ordered_at < end, Order.status != "cancelled")):
        if o.date() in days:
            days[o.date()]["orders"] += 1
    return [{"date": k.isoformat(), "revenue": q(v["revenue"]), "profit": q(v["profit"]), "orders": int(v["orders"])}
            for k, v in sorted(days.items())]


# ---- working capital & cash flow -----------------------------------------------------------------
def available_capital(db: Session, env: str) -> Decimal:
    """Available cash from the single capital authority (services/capital.py)."""
    from .capital import position
    return position(db, env)["available_cash"]


def outstanding_payouts(db: Session, env: str) -> list[dict]:
    g = S.load(db, S.General)
    now = utcnow()
    out = []
    for o in db.scalars(select(Order).where(Order.environment == env, Order.status != "cancelled",
                                            Order.ordered_at >= now - timedelta(days=max(g.payout_delay_days, 1)))):
        due = o.ordered_at + timedelta(days=g.payout_delay_days)
        if due > now:
            fees = Decimal(str(o.profit.get("fees_total", 0)))
            net = convert(db, (o.total - o.tax - o.refunded) - fees, o.currency, g.reporting_currency)
            out.append({"order_id": o.id, "due": due, "amount": q(net * (1 - g.payout_reserve_percent / 100))})
    return out


def cash_flow(db: Session, env: str, days: int = 30) -> dict[str, Any]:
    g = S.load(db, S.General)
    now = utcnow()
    today = now.date()
    flows: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: D0))
    for p in outstanding_payouts(db, env):
        flows[p["due"].date()]["payouts"] += p["amount"]
    dep = active_rules(db, g.seller_country, today).get("deposit")
    if dep and dep.threshold_amount:  # small deposits are charged a flat fee
        for f in flows.values():
            if f["payouts"] > 0 and convert(db, f["payouts"], g.reporting_currency,
                                            dep.fixed_currency) < dep.threshold_amount:
                f["deposit_fee"] -= convert(db, dep.fixed_amount, dep.fixed_currency, g.reporting_currency)
    # Every open order must be paid for before its payout arrives, whether or not it has been prepared yet.
    for o, f in db.execute(select(Order, Fulfillment).join(Fulfillment, Fulfillment.order_id == Order.id, isouter=True)
                           .where(Order.environment == env,
                                  Order.status.in_(("new", "ready", "needs_attention")))).all():
        if f is not None and f.status not in ("prepared", "failed", "cancelled"):
            continue  # already committed: part of open exposure
        if f is not None and f.cost is not None:
            cost, cur = f.cost, f.currency
        else:
            cost = Decimal(o.profit.get("production_cost", "0")) + Decimal(o.profit.get("shipping_cost", "0"))
            cur = o.currency
        flows[today]["supplier_pending"] -= convert(db, cost, cur, g.reporting_currency)
    # Run-rate from the last 30 days: a projection, labelled as such.
    past = pnl(db, env, now - timedelta(days=30), now)
    daily_in = (past["revenue"] - past["fees"] - past["refunds"]) / 30
    daily_supplier = past["supplier_expenses"] / 30
    daily_fixed = (past["software"] + past["ai"] + past["advertising"]) / 30
    from .capital import position
    pos = position(db, env)
    opening = pos["available_cash"]  # pending payouts are added below on the day they arrive
    series, bal, low, low_day = [], opening, opening, today
    for i in range(days + 1):
        d = today + timedelta(days=i)
        f = flows.get(d, {})
        proj_in = daily_in if i >= g.payout_delay_days and i > 0 else D0
        proj_out = (daily_supplier + daily_fixed) if i > 0 else D0
        bal += sum(f.values(), D0) + proj_in - proj_out
        if bal < low:
            low, low_day = bal, d
        series.append({"date": d.isoformat(), "balance": q(bal), "known_in": q(f.get("payouts", D0)),
                       "known_out": q(-f.get("supplier_pending", D0) - f.get("deposit_fee", D0)), "projected_in": q(proj_in),
                       "projected_out": q(proj_out)})
    return {
        "currency": g.reporting_currency, "series": series, "opening_balance": q(opening), "capital_status": pos["capital_status"],
        "lowest_balance": q(low), "lowest_on": low_day.isoformat(), "shortfall": low < 0,
        "available_capital": q(opening),
        "outstanding_payouts": q(sum((p["amount"] for p in outstanding_payouts(db, env)), D0)),
        "nature": "simulated" if env == "simulation" else "estimated",
        "assumptions": ["Open orders are paid for today; small deposits carry the recorded deposit fee",
                        f"Payouts arrive {g.payout_delay_days} days after the order",
                        "Daily projections repeat the last 30 days' average",
                        "Opening balance is today's available cash from your capital position" + (" (planned capital: no deposit recorded)" if pos["capital_status"] == "planned" else "")]}
