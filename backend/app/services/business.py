"""Global business activation policy: Development Mode (default) and Commercial Mode.

Development Mode outranks every other switch: automation settings, Free Mode exceptions, Free Mode being off, the live
latch and the per-action confirmations. While it is on:
  - no write reaches a real marketplace or supplier (guard.authorize refuses every live action);
  - no operation that can cost money runs (costs.allowed refuses paid, chargeable and unknown operations; a paid
    action is allowed only in the practice workspace, where nothing is charged);
  - non-GET requests to marketplace and supplier hosts are refused at the HTTP layer as a last line of defence;
  - every refusal is written to the audit log.
Read-only free integrations, local AI and the practice workspace keep working.

Commercial Mode can only be switched on by the owner, after the readiness checks pass, the disclosed risks are
acknowledged, the fees are reviewed and a real capital deposit is recorded. Switching it on publishes nothing and
spends nothing; every charge keeps its own confirmation. Returning to Development Mode is immediate and needs no checks.
"""
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError, Blocked
from ..models import LedgerEntry, utcnow
from . import settings as S
from .platform import audit

PHRASE = "ACTIVATE COMMERCIAL MODE"
REASON = "Development Mode is on: nothing real is published, ordered or charged until you activate Commercial Mode in Settings."


def mode(db: Session) -> str:
    return S.load(db, S.Business).mode


def development(db: Session) -> bool:
    return mode(db) == "development"


def deny_live(db: Session, action: str, actor: str) -> None:
    """Called by guard.authorize for every live external action."""
    if development(db):
        audit(db, "development_mode", action, actor=actor, summary=REASON, outcome="blocked")
        db.commit()
        raise Blocked("development_mode", REASON, {"action": action})


def recorded_capital(db: Session) -> bool:
    return db.scalar(select(LedgerEntry.id).where(LedgerEntry.environment == "live", LedgerEntry.category == "capital",
                                                  LedgerEntry.nature == "actual").limit(1)) is not None


def status(db: Session) -> dict[str, Any]:
    from . import readiness
    b = S.load(db, S.Business)
    r = readiness.report(db)
    return {"mode": b.mode, "activated_at": b.activated_at or None, "activated_by": b.activated_by or None,
            "capital_recorded": recorded_capital(db), "readiness": r["summary"], "risks": r["risks"],
            "can_activate": not activation_blockers(db, r), "blockers": activation_blockers(db, r), "phrase": PHRASE}


def technical_blockers(db: Session, report: dict[str, Any] | None = None) -> list[str]:
    """Critical readiness items still open, apart from the capital deposit itself (which comes after them)."""
    from . import readiness
    r = report or readiness.report(db)
    return [f"{i['label']}: {i['status_label']}" for c in r["categories"] for i in c["items"]
            if i["critical"] and i["status"] not in readiness.ACCEPTABLE and i["key"] != "capital_recorded"]


def activation_blockers(db: Session, report: dict[str, Any] | None = None) -> list[str]:
    out = technical_blockers(db, report)
    if not recorded_capital(db):
        out.append("Record the real starting capital (Finance & Risk > Capital & budgets, in the real workspace)")
    return out


def activate(db: Session, *, actor: str, phrase: str, acknowledged: list[str], fees_reviewed: bool) -> dict[str, Any]:
    from . import readiness
    if phrase.strip().upper() != PHRASE:
        raise AppError("phrase_required", f"Type {PHRASE} to activate Commercial Mode.")
    r = readiness.report(db)
    if blockers := activation_blockers(db, r):
        audit(db, "business", "activate", actor=actor, summary="; ".join(blockers)[:500], outcome="blocked")
        db.commit()
        raise Blocked("not_ready", "Commercial Mode stays locked: " + "; ".join(blockers), {"blockers": blockers})
    missing = [x["key"] for x in r["risks"] if x["key"] not in acknowledged]
    if missing:
        raise AppError("risks_not_acknowledged", "Read and acknowledge every disclosed production risk first.", details={"missing": missing})
    if not fees_reviewed:
        raise AppError("fees_not_reviewed", "Review the fee rules and your financial conditions (Finance & Risk > Fees) first.")
    b = S.load(db, S.Business)
    now = utcnow().isoformat()
    b.mode, b.activated_at, b.activated_by, b.risks_acknowledged, b.fees_reviewed_at = "commercial", now, actor, acknowledged, now
    S.save(db, b)
    # Activation changes the policy only. It does not open the live latch, publish, order or spend anything.
    audit(db, "business", "activate", actor=actor, summary="Commercial Mode activated", details={"risks": acknowledged})
    db.commit()
    return status(db)


def lock(db: Session, actor: str) -> dict[str, Any]:
    b = S.load(db, S.Business)
    b.mode = "development"
    S.save(db, b)
    audit(db, "business", "lock", actor=actor, summary="Returned to Development Mode")
    db.commit()
    return status(db)
