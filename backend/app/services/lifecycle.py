"""One lifecycle from opportunity to profit.

Opportunities and products keep their own detailed states (Opportunity.status, Product.stage derived by
studio.refresh_stage). This module maps them onto a single business lifecycle, and records every decision with its
reason and the evidence seen at the time (`Decision`), so later results can be compared with what was decided.
"""
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Decision, Opportunity, Product

# key, label, meaning
STAGES: list[tuple[str, str, str]] = [
    ("discovered", "Discovered", "Found by research, not reviewed yet"),
    ("investigating", "Under investigation", "You asked for a closer look"),
    ("monitoring", "Monitoring", "Kept in view; no work started"),
    ("insufficient_evidence", "Insufficient evidence", "Not enough reliable data to decide"),
    ("validated", "Validated", "Passes every check and has measured demand evidence"),
    ("approved", "Approved", "You approved it for development"),
    ("in_development", "In development", "Files, pictures or listing still being made"),
    ("quality_review", "Quality review", "Checks to pass or a listing to approve"),
    ("ready_to_publish", "Ready to publish", "Approved; publishing waits for your confirmation"),
    ("published", "Published", "Live on Etsy"),
    ("under_evaluation", "Under evaluation", "Live, collecting evidence"),
    ("profitable", "Profitable", "Sales with a positive contribution after all costs"),
    ("paused", "Paused", "Kept but not promoted or renewed"),
    ("rejected", "Rejected", "Decided against"),
    ("discontinued", "Discontinued", "Stopped for good"),
]
LABEL = {k: label for k, label, _ in STAGES}
MEANING = {k: m for k, _, m in STAGES}

OPP_STATUS = {"new": "discovered", "saved": "investigating", "monitoring": "monitoring", "insufficient": "insufficient_evidence",
              "approved": "approved", "rejected": "rejected"}
PRODUCT_STAGE = {"design": "in_development", "mockups": "in_development", "listing": "in_development", "compliance": "quality_review",
                 "approval": "quality_review", "ready": "ready_to_publish", "etsy_draft": "ready_to_publish", "published": "published"}
# Opportunity decisions offered to the owner -> stored status
DECISIONS = {"investigate": "saved", "approve": "approved", "reject": "rejected", "monitor": "monitoring", "insufficient": "insufficient"}


def has_measured_demand(o: Opportunity) -> bool:
    comps = {c["key"]: c for c in (o.scoring or {}).get("components", [])}
    d = comps.get("demand") or {}
    return d.get("value") is not None and "searches/month" in d.get("evidence", "") and "Google" not in d.get("evidence", "")


def opportunity_stage(o: Opportunity) -> str:
    if o.status == "new" and o.eligible and has_measured_demand(o):
        return "validated"
    return OPP_STATUS.get(o.status, "discovered")


def product_stage(p: Product, performance: dict[str, Any] | None = None) -> str:
    """`performance` (from learning.metrics) turns 'published' into 'under evaluation' or 'profitable'."""
    if p.archived or p.meta.get("lifecycle") == "discontinued":
        return "discontinued"
    if p.meta.get("lifecycle") == "paused":
        return "paused"
    s = PRODUCT_STAGE.get(p.stage, "in_development")
    if s == "published" and performance is not None:
        return "profitable" if performance.get("orders", 0) > 0 and (performance.get("profit") or 0) > 0 else "under_evaluation"
    return s


def view(key: str) -> dict[str, str]:
    return {"key": key, "label": LABEL[key], "meaning": MEANING[key]}


def record(db: Session, *, env: str, entity_type: str, entity_id: str, name: str, decision: str, reason: str = "",
           evidence: dict | None = None, actor: str = "system") -> Decision:
    d = Decision(environment=env, entity_type=entity_type, entity_id=entity_id, entity_name=name[:200], decision=decision,
                 reason=reason[:2000], evidence=jsonable_encoder(evidence or {}), actor=actor)
    db.add(d)
    db.flush()
    return d


def history(db: Session, env: str, entity_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    st = select(Decision).where(Decision.environment == env)
    if entity_id:
        st = st.where(Decision.entity_id == entity_id)
    return [{"id": d.id, "at": d.created_at, "entity_type": d.entity_type, "entity_id": d.entity_id, "name": d.entity_name,
             "decision": d.decision, "reason": d.reason, "evidence": d.evidence, "actor": d.actor}
            for d in db.scalars(st.order_by(Decision.created_at.desc()).limit(limit))]
