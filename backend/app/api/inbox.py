"""Research Inbox and idea comparison."""
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from ..core.errors import AppError
from ..models import InboxItem, Opportunity
from ..services import ideas, inbox
from ..services import settings as S
from ..services.platform import audit
from .deps import Db, Operator, Viewer
from .shopdata import mine

api = APIRouter()


@api.get("/inbox")
def home(db: Db, user: Viewer):
    return jsonable_encoder({"items": inbox.recent(db, S.workspace(db)), "guide": inbox.guide()})


@api.post("/inbox/upload")
async def upload(db: Db, user: Operator, file: UploadFile = File(...), source: str = Form(..., max_length=160),
                 evidence_kind: Literal["etsy", "third_party", "indirect"] = Form(...), collected_on: date | None = Form(None),
                 country: str = Form("", max_length=8), currency: str = Form("", max_length=3), reference: str = Form("", max_length=2000)):
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise AppError("too_large", "Research files are limited to 5 MB", status=413)
    item = inbox.start(db, S.workspace(db), data=raw, filename=file.filename or "", source=source, evidence_kind=evidence_kind, collected_on=collected_on,
                       country=country, currency=currency.upper(), reference=reference, actor=user.email)
    db.commit()
    return jsonable_encoder(inbox.view(item))


@api.get("/inbox/{iid}")
def get_item(iid: str, db: Db, user: Viewer):
    return jsonable_encoder(inbox.view(mine(db, InboxItem, iid)))


class Mapping(BaseModel):
    mapping: dict[str, str] = Field(max_length=100)
    currency: str | None = Field(None, max_length=3)
    collected_on: date | None = None


@api.put("/inbox/{iid}/mapping")
def remap(iid: str, body: Mapping, db: Db, user: Operator):
    item = inbox.remap(db, mine(db, InboxItem, iid), body.mapping, currency=body.currency, collected_on=body.collected_on)
    db.commit()
    return jsonable_encoder(inbox.view(item))


class RowChange(BaseModel):
    phrase: str | None = Field(None, max_length=160)
    date: str | None = Field(None, max_length=20)
    market: str | None = Field(None, max_length=8)
    currency: str | None = Field(None, max_length=3)
    problem: str | None = Field(None, max_length=400)
    note: str | None = Field(None, max_length=400)
    values: dict[str, str] | None = None
    skip: bool | None = None


@api.patch("/inbox/{iid}/rows/{n}")
def correct(iid: str, n: int, body: RowChange, db: Db, user: Operator):
    item = inbox.correct(db, mine(db, InboxItem, iid), n, body.model_dump(exclude_none=True))
    db.commit()
    return jsonable_encoder(inbox.view(item))


@api.post("/inbox/{iid}/confirm")
def confirm(iid: str, db: Db, user: Operator):
    out = inbox.confirm(db, mine(db, InboxItem, iid), user.email)
    audit(db, "research", "inbox_confirm", actor=user.email, summary=f"{out['stored']} stored, {out['updated']} updated, {out['not_stored']} not stored")
    db.commit()
    return out


@api.post("/inbox/{iid}/discard")
def discard(iid: str, db: Db, user: Operator):
    item = mine(db, InboxItem, iid)
    if item.status == "verified":
        raise AppError("closed", "This import is finished; its figures are part of your research")
    item.status = "rejected"
    db.commit()
    return {"ok": True}


class ManualIn(BaseModel):
    phrase: str = Field(min_length=2, max_length=160)
    kind: Literal["etsy", "third_party", "indirect", "hypothesis", "customer"]
    metric: str | None = None
    value: str | None = Field(None, max_length=40)
    currency: str = Field("", max_length=3)
    observed_on: date | None = None
    market: str = Field("", max_length=8)
    source: str = Field("", max_length=160)
    reference: str = Field("", max_length=2000)
    text: str = Field("", max_length=2000)


@api.post("/inbox/manual")
def manual(body: ManualIn, db: Db, user: Operator):
    out = inbox.manual(db, S.workspace(db), actor=user.email, **body.model_dump())
    db.commit()
    return out


class Candidates(BaseModel):
    buyer: str = Field(min_length=3, max_length=400)
    problem: str = Field("", max_length=400)
    product_type: str = Field(max_length=40)
    phrases: str = Field(min_length=2, max_length=4000)


@api.post("/ideas/candidates")
def candidates(body: Candidates, db: Db, user: Operator):
    import re
    made = ideas.create_candidates(db, S.workspace(db), buyer=body.buyer, problem=body.problem, product_type=body.product_type,
                                   phrases=[x for x in re.split(r"[\n;,]+", body.phrases) if x.strip()], actor=user.email)
    audit(db, "research", "candidate_ideas", actor=user.email, summary=f"{len(made)} ideas for {body.buyer[:60]}")
    db.commit()
    return [{"id": o.id, "name": o.name, "keywords": o.keywords, "status": o.status} for o in made]


@api.get("/ideas/compare")
def compare(db: Db, user: Viewer, ids: str = Query(max_length=200)):
    return jsonable_encoder(ideas.compare(db, [x for x in ids.split(",") if x]))


@api.get("/ideas/{oid}/evidence")
def evidence(oid: str, db: Db, user: Viewer):
    o = mine(db, Opportunity, oid)
    return jsonable_encoder(ideas.evidence_for(db, o) | {"idea": {"id": o.id, "name": o.name, "buyer": o.audience, "problem": o.inputs.get("problem"),
                                                                    "phrases": o.keywords, "status": o.status}})


class LinkIn(BaseModel):
    observation_id: str | None = None
    need_id: str | None = None
    stance: Literal["supports", "conflicts", "context", "ignored"]
    note: str = Field("", max_length=1000)


@api.post("/ideas/{oid}/evidence")
def link(oid: str, body: LinkIn, db: Db, user: Operator) -> Any:
    o = mine(db, Opportunity, oid)
    x = ideas.link(db, o, observation_id=body.observation_id, need_id=body.need_id, stance=body.stance, note=body.note, actor=user.email)
    db.commit()
    return {"id": x.id, "stance": x.stance}
