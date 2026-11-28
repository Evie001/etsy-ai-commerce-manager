"""My shop data: shop choice, manual listings, traffic periods, statement preview and commit, traceable profit."""
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from ..core.errors import AppError, NotFound
from ..models import Product, StatementImport, TrafficPeriod
from ..services import settings as S
from ..services import shopdata, statements, traffic
from ..services.platform import audit
from .deps import Db, Operator, Owner, Viewer

api = APIRouter()


def mine(db, cls, id_: str):
    """Rows of the other workspace are invisible here, so practice and real data can never be mixed by an id."""
    o = db.get(cls, id_)
    if o is None or getattr(o, "environment", None) != S.workspace(db):
        raise NotFound(cls.__name__)
    return o


@api.get("/shopdata")
def overview(db: Db, user: Viewer):
    return jsonable_encoder(shopdata.overview(db, S.workspace(db)))


class ShopIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    url: str = Field("", max_length=300)


@api.put("/shopdata/shop")
def set_shop(body: ShopIn, db: Db, user: Owner):
    v = shopdata.set_manual_shop(db, S.workspace(db), body.name, body.url, user.email)
    db.commit()
    return v


class ListingIn(BaseModel):
    listing_id: str = Field("", max_length=300)
    url: str = Field("", max_length=300)
    title: str = Field("", max_length=200)
    price: Decimal | None = Field(None, ge=0, le=100000)
    currency: Literal["USD", "EUR", "GBP", "MAD"] = "USD"
    digital: bool = True
    cost_per_sale: Decimal = Field(ge=0, le=100000)
    product_id: str | None = None
    live_since: date | None = None


@api.post("/shopdata/listings")
def add_listing(body: ListingIn, db: Db, user: Operator):
    env = S.workspace(db)
    if body.product_id:
        mine(db, Product, body.product_id)
    p = shopdata.identify_listing(db, env, actor=user.email, listing_id=body.listing_id or body.url, url=body.url, title=body.title, price=body.price,
                                  currency=body.currency, digital=body.digital, cost_per_sale=body.cost_per_sale, product_id=body.product_id,
                                  live_since=body.live_since)
    db.commit()
    return {"id": p.id, "name": p.name, "etsy_listing_id": p.etsy_listing_id}


class CostIn(BaseModel):
    cost_per_sale: Decimal = Field(ge=0, le=100000)


@api.put("/shopdata/listings/{pid}/cost")
def set_cost(pid: str, body: CostIn, db: Db, user: Operator):
    shopdata.set_cost(db, mine(db, Product, pid), body.cost_per_sale, user.email)
    db.commit()
    return {"ok": True}


class TrafficIn(BaseModel):
    product_id: str | None = None
    starts_on: date
    ends_on: date
    impressions: int | None = Field(None, ge=0)
    views: int | None = Field(None, ge=0)
    visits: int | None = Field(None, ge=0)
    favorites: int | None = Field(None, ge=0)
    orders: int | None = Field(None, ge=0)
    units: int | None = Field(None, ge=0)
    revenue: Decimal | None = Field(None, ge=0)
    source_detail: str = Field("Shop Manager > Stats", max_length=300)


@api.post("/shopdata/traffic")
def add_traffic(body: TrafficIn, db: Db, user: Operator):
    env = S.workspace(db)
    if body.product_id:
        mine(db, Product, body.product_id)
    row, outcome = traffic.record(db, env, product_id=body.product_id, starts_on=body.starts_on, ends_on=body.ends_on,
                                  figures=body.model_dump(include={*traffic.FIGURES, "revenue"}), source_detail=body.source_detail, actor=user.email,
                                  currency=S.load(db, S.General).reporting_currency)
    audit(db, "shopdata", f"traffic_{outcome}", actor=user.email, summary=f"{body.starts_on} to {body.ends_on}")
    db.commit()
    return jsonable_encoder({"outcome": outcome, "period": traffic.period_view(row),
                             "message": "Saved." if outcome == "added" else "This period was already entered: its figures were replaced, not added."})


class CounterIn(BaseModel):
    product_id: str
    as_of: date
    views: int | None = Field(None, ge=0)
    favorites: int | None = Field(None, ge=0)


@api.post("/shopdata/traffic/counter")
def add_counter(body: CounterIn, db: Db, user: Operator):
    mine(db, Product, body.product_id)
    out = traffic.record_counter(db, S.workspace(db), product_id=body.product_id, as_of=body.as_of, views=body.views, favorites=body.favorites,
                                 source_detail="All-time counter on the listing", actor=user.email)
    db.commit()
    return out


@api.delete("/shopdata/traffic/{tid}")
def delete_traffic(tid: str, db: Db, user: Operator):
    t = mine(db, TrafficPeriod, tid)
    audit(db, "shopdata", "traffic_deleted", actor=user.email, summary=f"{t.starts_on} to {t.ends_on}")
    db.delete(t)
    db.commit()
    return {"ok": True}


@api.post("/shopdata/statements/preview")
async def preview(db: Db, user: Operator, file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".csv"):
        raise AppError("bad_file", "Upload the CSV file from Shop Manager > Finances > Monthly statements > Download CSV")
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise AppError("too_large", "The statement file is larger than 5 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise AppError("bad_encoding", "The file is not UTF-8 text. Download it again from Etsy without opening it in a spreadsheet first.") from e
    imp = statements.preview(db, S.workspace(db), text, file.filename or "", user.email)
    db.commit()
    return jsonable_encoder(statements.preview_view(imp))


@api.get("/shopdata/statements/{sid}")
def get_statement(sid: str, db: Db, user: Viewer):
    return jsonable_encoder(statements.preview_view(mine(db, StatementImport, sid)))


class Choice(BaseModel):
    action: Literal["product", "shop", "skip"]
    product_id: str | None = None


class CommitIn(BaseModel):
    resolutions: dict[str, Choice] = Field(default_factory=dict, max_length=2000)


@api.post("/shopdata/statements/{sid}/commit")
def commit(sid: str, body: CommitIn, db: Db, user: Operator):
    imp = mine(db, StatementImport, sid)
    for c in body.resolutions.values():
        if c.action == "product":
            if not c.product_id:
                raise AppError("bad_choice", "Choose a listing")
            mine(db, Product, c.product_id)
    out = statements.commit(db, imp, {k: v.model_dump() for k, v in body.resolutions.items()}, user.email)
    audit(db, "finance", "import_statement", actor=user.email, summary=f"{out['posted']} rows booked, {out['duplicates']} already known, {out['skipped']} skipped")
    db.commit()
    return jsonable_encoder(out)


@api.get("/shopdata/profit")
def profit(db: Db, user: Viewer, days: int = Query(90, ge=1, le=730), until: date | None = None):
    start, end = shopdata.window_from(days, until)
    return jsonable_encoder(shopdata.profit(db, S.workspace(db), start, end))
