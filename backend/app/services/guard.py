"""The single choke point for side effects outside this process.

Every external write calls `authorize()` and then runs inside `once()`. Order of checks is deliberate: the emergency
stop wins over everything, then Development Mode, then the two-key live latch, then the operating mode, then money.
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.config import get_config
from ..core.errors import AppError, Blocked, ExternalError
from ..models import Fulfillment, IdempotencyKey, Order, new_id, utcnow
from . import settings as S
from .platform import audit

# Actions an autonomous/scheduled run may take without a human click, and the setting that permits each.
AUTO_PERMISSION = {"supplier.submit_order": "auto_submit_fulfillment", "etsy.sync_tracking": "auto_sync_tracking"}
# Never automatic, in any mode. Etsy prohibits fully automated AI listings (Seller Policy, Oct 2026).
ALWAYS_HUMAN = {"etsy.publish", "etsy.create_draft", "etsy.update_listing", "etsy.update_price", "order.refund",
                "supplier.create_product"}


COST_OP = {"etsy.create_draft": "etsy.create_draft", "etsy.publish": "etsy.publish", "etsy.update_price": "etsy.update_listing",
           "etsy.update_listing": "etsy.update_listing", "etsy.sync_tracking": "etsy.sync_tracking", "etsy.renew": "etsy.renew",
           "supplier.create_product": "supplier.create_product", "supplier.submit_order": "supplier.submit_order", "order.refund": "unknown"}


def check_not_stopped(db: Session) -> None:
    if S.load(db, S.Automation).emergency_stop:
        raise Blocked("emergency_stop", "Emergency stop is active. No external actions or scheduled jobs can run.")


def authorize(db: Session, action: str, *, environment: str, actor: str, automatic: bool = False) -> None:
    def deny(code: str, msg: str):
        audit(db, "guard", action, actor=actor, summary=msg, outcome="blocked")
        db.commit()
        raise Blocked(code, msg)

    auto = S.load(db, S.Automation)
    if auto.emergency_stop:
        deny("emergency_stop", "Emergency stop is active. No external actions can run.")
    if environment == "live":
        from . import business
        business.deny_live(db, action, actor)  # Development Mode outranks every switch below
        if not get_config().allow_live_actions:
            deny("live_locked", "Live actions are locked by the server (ACM_ALLOW_LIVE_ACTIONS=false).")
        if not auto.live_actions_enabled:
            deny("live_disabled", "Live actions are disabled. Enable them in Automations before continuing.")
    if automatic:
        if action in ALWAYS_HUMAN:
            deny("human_required", "This action always requires a person to approve it.")
        perm = AUTO_PERMISSION.get(action)
        if auto.mode != "autonomous" or not perm or not getattr(auto, perm):
            deny("not_permitted", f"Automation is not authorised to perform '{action}' in {auto.mode} mode.")
    # Free Mode: a paid action runs only when a person confirmed this very action (the callers ask for that confirmation).
    from . import costs
    costs.check(db, COST_OP.get(action, "unknown"), authorized=not automatic, automatic=automatic, actor=actor, environment=environment)


# ---- supplier spend ------------------------------------------------------------------------------
COMMITTED = ("submitting", "submitted", "in_production", "shipped", "delivered", "unknown")


def supplier_spend(db: Session, environment: str, since: datetime) -> Decimal:
    from .finance import convert
    base = S.load(db, S.General).reporting_currency
    rows = db.execute(select(Fulfillment.currency, func.sum(Fulfillment.cost)).join(Order, Order.id == Fulfillment.order_id)
                      .where(Order.environment == environment, Fulfillment.status.in_(COMMITTED), Fulfillment.cost.is_not(None),
                             Fulfillment.submitted_at >= since).group_by(Fulfillment.currency)).all()
    return sum((convert(db, total, cur, base) for cur, total in rows), Decimal(0))


def open_exposure(db: Session, environment: str) -> Decimal:
    """Supplier money committed whose Etsy payout is probably still pending."""
    days = S.load(db, S.General).payout_delay_days
    return supplier_spend(db, environment, utcnow() - timedelta(days=max(days, 1)))


def check_supplier_budget(db: Session, environment: str, cost: Decimal) -> None:
    """Supplier limits plus the capital authority: an order may not take available cash below the protected reserve."""
    from . import capital
    a = S.load(db, S.Automation)
    # Serialises every spending decision in this workspace (publishing, experiments, supplier orders).
    db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": f"capital:{environment}"})
    today = utcnow().astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    spent = supplier_spend(db, environment, today)
    if cost > a.max_order_cost:
        raise Blocked("max_order_cost", f"Order cost {cost:.2f} exceeds the per-order limit of {a.max_order_cost:.2f}.")
    if spent + cost > a.daily_supplier_limit:
        raise Blocked("daily_supplier_limit",
                      f"Today's supplier spend would reach {spent + cost:.2f}, above {a.daily_supplier_limit:.2f}.")
    exposure = open_exposure(db, environment)
    if exposure + cost > a.max_financial_exposure:
        raise Blocked("max_exposure",
                      f"Open exposure would reach {exposure + cost:.2f}, above {a.max_financial_exposure:.2f}.")
    pos = capital.position(db, environment)
    if pos["spendable"] is not None and cost > pos["spendable"]:
        raise Blocked("insufficient_capital",
                      f"This order costs {cost:.2f} but only {pos['spendable']:.2f} {pos['currency']} is available above your minimum "
                      f"reserve of {pos['reserve_minimum'] or 0:.2f} (available cash {pos['available_cash']:.2f}).")


# ---- idempotency ---------------------------------------------------------------------------------
def once(db: Session, key: str, action: str, fn) -> dict[str, Any]:
    """Run `fn` at most once per key.

    The key is committed *before* the call. If the process dies or the network fails ambiguously mid-call the key
    stays 'pending'/'unknown' and further attempts are refused until a person checks the provider.
    """
    db.flush()
    res = db.execute(insert(IdempotencyKey).values(
        id=new_id(), key=key, action=action, status="pending", response={}, created_at=utcnow(),
        updated_at=utcnow()).on_conflict_do_nothing(index_elements=["key"]).returning(IdempotencyKey.id)).scalar()
    if res is None:
        row = db.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key).with_for_update()
                        .execution_options(populate_existing=True))
        if row.status == "done":
            return row.response
        if row.status in ("pending", "unknown"):
            raise Blocked("duplicate_operation",
                          f"'{action}' was already started and its outcome is not confirmed. Check the provider, then "
                          "resolve it in Activity Logs before retrying.", {"key": key, "status": row.status})
        row.status = "pending"  # previous attempt failed cleanly
    db.commit()
    try:
        out = fn()
    except Exception as e:
        # Only a definite remote refusal is safe to retry.
        clean = isinstance(e, AppError) and not (isinstance(e, ExternalError) and e.ambiguous)
        db.rollback()
        row = db.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key))
        row.status = "failed" if clean else "unknown"
        row.response = {"error": str(e)[:500]}
        db.commit()
        raise
    row = db.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key))
    row.status, row.response = "done", out
    db.commit()
    return out


def resolve_key(db: Session, key: str, outcome: str, actor: str, response: dict | None = None) -> IdempotencyKey:
    row = db.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key).with_for_update())
    if not row:
        raise AppError("not_found", "Unknown operation key", status=404)
    if row.status not in ("pending", "unknown"):
        raise AppError("already_resolved", f"This operation is already '{row.status}'.")
    row.status = outcome
    if outcome == "done":
        if not response:
            raise AppError("response_required", "Enter the id shown by the provider so later steps can continue")
        row.response = response
    audit(db, "guard", "resolve_operation", actor=actor, summary=f"{key} marked {outcome}")
    return row


def day_start() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
