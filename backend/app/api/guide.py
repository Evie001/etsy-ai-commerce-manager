"""Guidance: next steps, onboarding, search, previews, quick create and prepare-everything."""
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Query, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from ..models import Product
from ..services import finance, guide, jobs
from ..services import settings as S
from ..services.platform import audit
from .create import Typo
from .deps import Db, Operator, Owner, Viewer, get_or_404, row

api = APIRouter()


@api.get("/guide")
def home(db: Db, user: Viewer):
    return jsonable_encoder(guide.overview(db))


@api.get("/guide/ai")
def ai(db: Db, user: Viewer):
    return guide.ai_status(db)


class Exp(BaseModel):
    onboarded: bool | None = None
    simple: bool | None = None


@api.put("/guide/experience")
def experience(body: Exp, db: Db, user: Operator):
    e = S.load(db, S.Experience)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(e, k, v)
    S.save(db, e)
    db.commit()
    return e.model_dump()


@api.post("/guide/sample")
def sample(db: Db, user: Operator):
    r = guide.load_sample(db)
    db.commit()
    return r


@api.post("/guide/clear-practice")
def clear(db: Db, user: Owner):
    r = guide.clear_practice(db)
    db.commit()
    return r


@api.post("/finance/fx/auto")
def fx_auto(db: Db, user: Operator):
    n = len(finance.refresh_open_rates(db))
    audit(db, "finance", "fx_auto", actor=user.email, summary=f"{n} rates")
    db.commit()
    usd = finance.fx_rate(db, "USD", "MAD")
    return {"updated": n, "usd_mad": float(usd)}


@api.get("/search")
def search(db: Db, user: Viewer, q: str = Query(min_length=2, max_length=80)):
    return guide.search(db, q)


class Preview(Typo):
    text: str = Field("", max_length=160)
    product_type: str = "tshirt"
    product_color: str = Field("#f3efe6", pattern="^#[0-9a-fA-F]{6}$")
    mockup: bool = True


@api.post("/guide/preview")
def preview(body: Preview, user: Operator):
    prm = body.model_dump(exclude={"product_type", "product_color", "mockup"})
    data = guide.preview_mockup(body.product_type, prm, body.product_color) if body.mockup or not body.text.strip() else \
        guide.preview_typography(body.product_type, prm)
    return Response(data, media_type="image/jpeg" if body.mockup or not body.text.strip() else "image/png", headers={"Cache-Control": "no-store"})


class Quick(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    product_type: str
    concept: str = Field("", max_length=2000)
    keywords: list[str] = Field(default=[], max_length=10)
    price: Decimal | None = Field(None, gt=0, le=100000)
    production_cost: Decimal | None = Field(None, ge=0)
    shipping_cost: Decimal | None = Field(None, ge=0)
    typography: Typo | None = None
    color: str = Field("#f3efe6", pattern="^#[0-9a-fA-F]{6}$")
    supplier: str = Field("", max_length=40)


@api.post("/guide/quick-product")
def quick(body: Quick, db: Db, user: Operator):
    vals: dict[str, Any] = body.model_dump()
    p = guide.quick_create(db, **vals, actor=user.email)
    db.commit()
    return row(p)


class Prep(BaseModel):
    confirmed: bool = False


@api.post("/products/{pid}/prepare")
def prepare(pid: str, body: Prep, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    return row(jobs.enqueue(db, "product.prepare", body.model_dump(), entity=p, dedupe=f"prepare:{p.id}"))


@api.get("/products/{pid}/checklist")
def checklist(pid: str, db: Db, user: Viewer):
    return guide.checklist(db, get_or_404(db, Product, pid))


@api.post("/products/{pid}/images/approve-all")
def approve_all(pid: str, db: Db, user: Operator):
    from sqlalchemy import select

    from ..models import ProductImage
    from ..services import studio
    p = get_or_404(db, Product, pid)
    n = 0
    for i in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status == "draft")):
        if not i.simulated:
            i.status, n = "approved", n + 1
    db.flush()
    studio.refresh_stage(db, p)
    audit(db, "mockup", "approve_all", actor=user.email, entity=p, summary=f"{n} pictures")
    db.commit()
    return {"approved": n}
