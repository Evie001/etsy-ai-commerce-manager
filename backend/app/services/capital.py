"""The single capital authority.

Every figure about how much money the business has, and every decision about whether money may be spent, comes from
here. `general.working_capital` no longer exists; the cash-flow forecast, supplier orders, publishing, experiments and
the Command Center all read `position()` and spend through `reserve()` / `check_spend()`.

Definitions (all in the reporting currency, Decimal throughout):
  planned capital     the policy's starting capital; a plan, not money, until a deposit is recorded
  recorded deposits   ledger category `capital` (owner's money put in); never profit
  withdrawals         ledger category `withdrawal` (owner's money taken out); never an expense
  revenue / expenses  ledger P&L categories; payouts and capital movements are excluded
  realized profit     revenue minus actual expenses (fees, suppliers, refunds, software, AI)
  pending payouts     money from recent orders Etsy has not paid out; never spendable
  committed           supplier orders in progress + commitments in state committed/unknown
  reserved            commitments in state reserved (approved, not yet charged)
  total capital       starting capital + realized profit - withdrawals
  available cash      total capital - pending payouts - committed - reserved
  spendable           available cash above the protected reserve
"""
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..core.errors import AppError, Blocked
from ..models import Commitment, LedgerEntry, Order, utcnow
from . import finance
from . import settings as S

D0 = Decimal(0)
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
OPEN = ("reserved", "committed", "unknown")
STATES = ("reserved", "committed", "settled", "released", "unknown")
MOVES = {"reserved": ("committed", "released", "unknown", "settled"), "committed": ("settled", "released", "unknown"),
         "unknown": ("settled", "released"), "released": ("reserved",), "settled": ()}

# Budget -> ledger categories that consume it. Expenses tied to an order are paid from that sale, not from the budgets.
BUDGETS: dict[str, dict[str, Any]] = {
    "listing": {"label": "Listing fees", "field": "listing_budget", "categories": ("fee_listing",), "order_linked": True},
    "experiment": {"label": "Experiments (samples, test materials)", "field": "experiment_budget",
                   "categories": ("production", "supplier_shipping", "other"), "order_linked": False},
    "advertising": {"label": "Advertising", "field": "advertising_budget", "categories": ("advertising", "fee_ads"), "order_linked": False},
    "software": {"label": "Software, data and AI", "field": "software_budget", "categories": ("software", "ai"), "order_linked": True},
    "contingency": {"label": "Fees and contingency", "field": "contingency_budget",
                    "categories": ("fee_other", "fee_conversion", "tax", "refund"), "order_linked": False},
}


def policy(db: Session) -> S.Capital:
    return S.load(db, S.Capital)


def _rows(db: Session, env: str) -> list[LedgerEntry]:
    return finance.entries(db, env, EPOCH, utcnow() + timedelta(days=1))


def _open_commitments(db: Session, env: str) -> list[Commitment]:
    return list(db.scalars(select(Commitment).where(Commitment.environment == env, Commitment.state.in_(OPEN))))


def _ai_spend(db: Session, env: str) -> Decimal:
    """Paid AI calls and paid market data (reserved or spent). Real money in every workspace, so counted in the real one."""
    if env != "live":
        return D0
    from ..models import AiCall, SourceCall
    base = S.load(db, S.General).reporting_currency
    usd = db.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0))) or D0
    total = finance.convert(db, usd, "USD", base) if usd else D0
    for unit, cost in db.execute(select(SourceCall.unit, func.sum(SourceCall.cost)).where(SourceCall.unit.in_(finance.CURRENCIES),
                                                                                         SourceCall.status != "error").group_by(SourceCall.unit)):
        if cost:
            total += finance.convert(db, cost, unit, base)
    return total


def budgets(db: Session, env: str, rows: list[LedgerEntry] | None = None, open_: list[Commitment] | None = None) -> list[dict[str, Any]]:
    pol = policy(db)
    rows = _rows(db, env) if rows is None else rows
    open_ = _open_commitments(db, env) if open_ is None else open_
    out = []
    for key, b in BUDGETS.items():
        spent = -sum((r.amount_base for r in rows if r.category in b["categories"] and r.amount_base < 0
                      and (b["order_linked"] or r.order_id is None)), D0)
        if key == "software":
            spent += _ai_spend(db, env)
        held = sum((c.amount for c in open_ if c.budget == key), D0)
        limit = getattr(pol, b["field"])
        used = spent + held
        out.append({"key": key, "label": b["label"], "limit": finance.q(limit), "spent": finance.q(spent), "held": finance.q(held),
                    "used": finance.q(used), "remaining": finance.q(limit - used), "over": used > limit,
                    "percent": None if not limit else float(round(used / limit * 100, 1))})
    return out


def position(db: Session, env: str | None = None) -> dict[str, Any]:
    """Where the money stands. Every figure says what it is; the starting capital says whether it is real."""
    env = env or S.workspace(db)
    pol, g = policy(db), S.load(db, S.General)
    rows = _rows(db, env)
    open_ = _open_commitments(db, env)
    by: dict[str, Decimal] = defaultdict(lambda: D0)
    for r in rows:
        by[r.category] += r.amount_base
    deposits, withdrawals = by["capital"], -by["withdrawal"]
    recorded = deposits != 0
    # Planned capital is never money. In the real workspace only recorded deposits can be spent; the practice
    # workspace uses the plan as simulated money so the whole lifecycle can be rehearsed.
    starting = deposits if recorded else (pol.starting_capital if env == "simulation" else D0)
    revenue = sum((by[c] for c in finance.INCOME), D0)
    expenses = -sum((v for c, v in by.items() if c in (*finance.VARIABLE, *finance.FIXED) and v < 0), D0) + _ai_spend(db, env)
    refunds_etc = sum((v for c, v in by.items() if c in (*finance.VARIABLE, *finance.FIXED) and v > 0), D0)  # rare credits
    realized = revenue - expenses + refunds_etc
    contribution = revenue + sum((by[c] for c in finance.VARIABLE), D0)
    pending = sum((p["amount"] for p in finance.outstanding_payouts(db, env)), D0)
    from .guard import open_exposure
    supplier = open_exposure(db, env)
    reserved = sum((c.amount for c in open_ if c.state == "reserved"), D0)
    held = sum((c.amount for c in open_ if c.state in ("committed", "unknown")), D0)
    committed = supplier + held
    total = starting + realized - withdrawals
    available = total - pending - committed - reserved
    spendable = max(D0, available - pol.reserve_minimum)
    budget_rows = budgets(db, env, rows, open_)
    reinvestable = max(D0, realized) * pol.max_reinvest_percent / 100
    reinvested = sum((max(D0, b["used"] - b["limit"]) for b in budget_rows), D0)
    alerts = []
    if not recorded and env == "live":
        alerts.append({"level": "info", "text": f"Your planned capital of {finance.q(pol.starting_capital)} {g.reporting_currency} is not money yet: nothing "
                       "can be spent in the real workspace until a deposit is recorded (after the readiness checks and the risk review)."})
    elif not recorded:
        alerts.append({"level": "info", "text": f"Practice workspace: your planned {finance.q(pol.starting_capital)} {g.reporting_currency} is simulated money for rehearsal. "
                       "No real deposit is recorded and no real money is spent."})
    if available < pol.reserve_minimum:
        alerts.append({"level": "bad", "text": f"Available cash is below your minimum reserve of {finance.q(pol.reserve_minimum)}. "
                       "Nothing new should be spent until it recovers."})
    for b in budget_rows:
        if b["over"]:
            alerts.append({"level": "bad", "text": f"{b['label']}: {b['used']} used against a budget of {b['limit']}."})
    if any(c.state == "unknown" for c in open_):
        alerts.append({"level": "bad", "text": "A charge has an unknown outcome. Check the provider and resolve it in Finance."})
    if realized < 0:
        alerts.append({"level": "warn", "text": f"Realized loss so far: {finance.q(realized)} {g.reporting_currency}."})
    return {
        "environment": env, "currency": g.reporting_currency,
        "capital_status": "recorded" if recorded else "planned",
        "nature": "simulated" if env == "simulation" else ("actual" if recorded else "planned"),
        "spendable_basis": "recorded deposits" if recorded else ("practice: planned capital used as simulated money" if env == "simulation" else "none: no deposit recorded"),
        "starting_capital": finance.q(starting), "planned_capital": finance.q(pol.starting_capital),
        "deposits": finance.q(deposits), "withdrawals": finance.q(withdrawals),
        "revenue": finance.q(revenue), "expenses": finance.q(expenses), "contribution": finance.q(contribution),
        "realized_profit": finance.q(realized), "pending_payouts": finance.q(pending),
        "committed": finance.q(committed), "committed_suppliers": finance.q(supplier), "reserved": finance.q(reserved),
        "total_capital": finance.q(total), "available_cash": finance.q(available),
        "reserve_minimum": finance.q(pol.reserve_minimum), "spendable": finance.q(spendable),
        "reinvestable_profit": finance.q(max(D0, reinvestable - reinvested)), "reinvested": finance.q(reinvested),
        "budgets": budget_rows, "alerts": alerts,
        "commitments": [commitment_view(c) for c in open_],
        "explain": {
            "available_cash": "Total capital minus Etsy payouts not received yet, money committed to suppliers or charges in progress, and money reserved for approved charges. Calculated from your ledger, not read from a bank.",
            "realized_profit": "Recorded revenue minus recorded expenses (fees, suppliers, refunds, software, AI). Capital deposits, withdrawals and payouts are never profit.",
            "spendable": "Available cash above your minimum reserve: the most any new expense may use.",
            "pending_payouts": "Money from recent orders that Etsy has not paid out yet. Not spendable."},
    }


def commitment_view(c: Commitment) -> dict[str, Any]:
    return {"id": c.id, "key": c.key, "budget": c.budget, "operation": c.operation, "amount": c.amount, "currency": c.currency,
            "state": c.state, "description": c.description, "entity_type": c.entity_type, "entity_id": c.entity_id,
            "created_at": c.created_at, "updated_at": c.updated_at, "history": c.history}


# ---- spending decisions ----------------------------------------------------------------------------
def check_spend(db: Session, env: str, budget: str, amount: Decimal, pos: dict[str, Any] | None = None) -> list[str]:
    """Reasons a planned expense breaks the policy; empty when it fits. Profits may be reinvested up to the policy share."""
    pos = pos or position(db, env)
    out = []
    if budget:
        b = next((x for x in pos["budgets"] if x["key"] == budget), None)
        if b is None:
            raise AppError("bad_budget", f"Unknown budget {budget}")
        room = b["remaining"] + pos["reinvestable_profit"]
        if amount > room:
            out.append(f"{b['label']}: {finance.q(amount)} needed but only {finance.q(max(room, D0))} {pos['currency']} is left in the budget"
                       + (" including reinvestable profit" if pos["reinvestable_profit"] else ""))
    if amount > pos["spendable"]:
        out.append(f"It would take available cash ({pos['available_cash']}) below your minimum reserve of {pos['reserve_minimum']} {pos['currency']}")
    return out


def _blocked(what: str, why: list[str]) -> Blocked:
    return Blocked("capital_policy", f"{what} is blocked by your capital policy: " + "; ".join(why)
                   + ". Change the limits in Settings > Capital policy if you really mean to spend more.", {"reasons": why})


def require_spend(db: Session, env: str, budget: str, amount: Decimal, what: str) -> None:
    if why := check_spend(db, env, budget, amount):
        raise _blocked(what, why)


def _lock(db: Session, env: str) -> None:
    """Serialises every spending decision in a workspace: two requests can never both pass the same remaining money."""
    db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": f"capital:{env}"})


def _move(c: Commitment, state: str, actor: str, note: str = "") -> None:
    if state not in MOVES[c.state]:
        raise AppError("bad_transition", f"A commitment in state '{c.state}' cannot become '{state}'")
    c.history = [*c.history, {"from": c.state, "to": state, "at": utcnow().isoformat(), "by": actor, "note": note[:300]}]
    c.state = state


def reserve(db: Session, env: str, *, key: str, budget: str, amount: Decimal, operation: str, what: str, actor: str,
            entity: Any = None) -> Commitment:
    """Holds money for an approved charge. Idempotent: the same key never holds money twice."""
    if amount < 0:
        raise AppError("bad_amount", "A commitment cannot be negative")
    _lock(db, env)
    c = db.scalar(select(Commitment).where(Commitment.environment == env, Commitment.key == key).with_for_update())
    if c is not None and c.state != "released":
        return c  # already held, committed, settled or awaiting resolution: never a second hold
    if why := check_spend(db, env, budget, amount):
        from .platform import audit
        audit(db, "capital", "reserve", actor=actor, summary=f"{what}: " + "; ".join(why), outcome="blocked")
        db.commit()
        raise _blocked(what, why)
    cur = S.load(db, S.General).reporting_currency
    if c is None:
        c = Commitment(environment=env, key=key, budget=budget, operation=operation, amount=amount, currency=cur, state="reserved",
                       description=what[:500], actor=actor, history=[{"to": "reserved", "at": utcnow().isoformat(), "by": actor}],
                       entity_type=getattr(entity, "__tablename__", "") if entity is not None else "", entity_id=getattr(entity, "id", "") or "")
        db.add(c)
    else:
        c.amount, c.budget, c.operation = amount, budget, operation
        _move(c, "reserved", actor, "reserved again")
    db.flush()
    return c


def mark(db: Session, env: str, key: str, state: str, actor: str = "system", note: str = "") -> Commitment | None:
    c = db.scalar(select(Commitment).where(Commitment.environment == env, Commitment.key == key).with_for_update())
    if c is None or c.state == state:
        return c
    _move(c, state, actor, note)
    db.flush()
    return c


def resolve(db: Session, cid: str, state: str, actor: str, note: str) -> Commitment:
    """A person checked the provider: the charge happened (settled) or did not (released)."""
    c = db.get(Commitment, cid)
    if c is None:
        raise AppError("not_found", "Unknown commitment", status=404)
    if state not in ("settled", "released"):
        raise AppError("bad_state", "Choose settled (it was charged) or released (it was not)")
    if c.state not in ("reserved", "unknown", "committed"):
        raise AppError("already_closed", f"This commitment is already {c.state}")
    if state == "settled" and c.state != "unknown":
        raise AppError("bad_state", "Only a charge with an unknown outcome can be settled by hand")
    _move(c, state, actor, note)
    from .platform import audit
    audit(db, "capital", f"commitment_{state}", actor=actor, summary=f"{c.description}: {note}"[:300])
    return c


# ---- helpers -----------------------------------------------------------------------------------------
def margin_floor(db: Session, business_model: str) -> Decimal:
    pol = policy(db)
    return pol.min_margin_digital if business_model == "digital" else pol.min_margin_pod


def series(db: Session, env: str, days: int = 90) -> list[dict[str, Any]]:
    """Capital over time: starting capital plus realized results, minus withdrawals, day by day. Pending payouts are not added."""
    recorded = any(r.category == "capital" for r in _rows(db, env))
    now = utcnow()
    start = now - timedelta(days=days - 1)
    before = D0
    by_day: dict[str, Decimal] = defaultdict(lambda: D0)
    for r in _rows(db, env):
        if r.category == "payout" or (r.category == "capital" and not recorded):
            continue
        if r.occurred_at < start:
            before += r.amount_base
        else:
            by_day[r.occurred_at.date().isoformat()] += r.amount_base
    bal = (D0 if recorded or env != "simulation" else policy(db).starting_capital) + before
    out = []
    for i in range(days):
        d = (start + timedelta(days=i)).date().isoformat()
        bal += by_day.get(d, D0)
        out.append({"date": d, "capital": finance.q(bal)})
    return out


def orders_count(db: Session, env: str) -> dict[str, int]:
    total = db.scalar(select(func.count()).select_from(Order).where(Order.environment == env, Order.status != "cancelled")) or 0
    open_ = db.scalar(select(func.count()).select_from(Order).where(
        Order.environment == env, Order.status.in_(("new", "ready", "submitting", "submitted", "in_production", "needs_attention", "unknown")))) or 0
    return {"total": total, "open": open_}


def json_position(db: Session, env: str | None = None) -> dict[str, Any]:
    return jsonable_encoder(position(db, env))
