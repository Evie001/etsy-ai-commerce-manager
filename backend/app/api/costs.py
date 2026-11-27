"""Costs & Free Mode."""
from fastapi import APIRouter
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from ..core.errors import AppError
from ..services import costs
from ..services import settings as S
from ..services.ai import local
from ..services.platform import audit
from .deps import Db, Owner, Viewer

api = APIRouter(prefix="/costs")
PHRASE = "ALLOW COSTS"


@api.get("")
def overview(db: Db, user: Viewer):
    return jsonable_encoder(costs.overview(db))


@api.get("/local-ai")
def local_ai(user: Viewer):
    return jsonable_encoder(local.recommendation())


class Mode(BaseModel):
    enabled: bool
    phrase: str = Field("", max_length=40)


@api.put("/free-mode")
def set_mode(body: Mode, db: Db, user: Owner):
    fm = S.load(db, S.FreeMode)
    if not body.enabled and body.phrase.strip().upper() != PHRASE:
        raise AppError("phrase_required", f"Type {PHRASE} to switch Free Mode off. Paid services then run within your budgets.")
    fm.enabled = body.enabled
    S.save(db, fm)
    audit(db, "free_mode", "on" if body.enabled else "off", actor=user.email, summary="Free Mode switched " + ("on" if body.enabled else "off"))
    db.commit()
    return jsonable_encoder(costs.overview(db))


class Exception_(BaseModel):
    operation: str
    allow: bool
    phrase: str = Field("", max_length=40)


@api.put("/exceptions")
def set_exception(body: Exception_, db: Db, user: Owner):
    """A standing permission for one operation that may cost money. Never applies to scheduled jobs."""
    o = costs.OPS.get(body.operation)
    if o is None or o.cls in (costs.FREE, costs.QUOTA):
        raise AppError("bad_operation", "Only known operations that may cost money can be allowed")
    if o.confirmable:
        raise AppError("confirm_each_time", "This is confirmed one action at a time; a standing permission is not offered")
    if body.allow and body.phrase.strip().upper() != PHRASE:
        raise AppError("phrase_required", f"Type {PHRASE} to allow {o.label}")
    fm = S.load(db, S.FreeMode)
    fm.exceptions = sorted(set(fm.exceptions) | {o.key}) if body.allow else [x for x in fm.exceptions if x != o.key]
    S.save(db, fm)
    audit(db, "free_mode", "exception_" + ("on" if body.allow else "off"), actor=user.email, summary=o.label)
    db.commit()
    return jsonable_encoder(costs.overview(db))
