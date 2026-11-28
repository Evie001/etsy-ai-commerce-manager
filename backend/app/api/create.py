"""Research, opportunities, design studio, mockups, digital files, listings and export."""
import io
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import get_config
from ..core.errors import AppError
from ..models import (
    Asset,
    CollectionRun,
    ComplianceReport,
    Design,
    DesignVersion,
    DigitalFile,
    Job,
    Listing,
    Observation,
    Opportunity,
    Product,
    ProductImage,
    ResearchDocument,
    ResearchImport,
    new_id,
)
from ..services import compliance, finance, imaging, jobs, listings, opportunities, research, studio
from ..services import settings as S
from ..services.ai import router as ai
from ..services.catalog import TYPES, get_type
from ..services.etsy import client as etsy
from ..services.etsy import publishing
from ..services.platform import audit, read_asset, save_asset, validate_upload_image
from .deps import Db, Operator, Viewer, get_or_404, row

api = APIRouter()


async def _read(f: UploadFile) -> bytes:
    lim = get_config().max_upload_mb * 1024 * 1024
    data = await f.read(lim + 1)
    if len(data) > lim:
        raise AppError("file_too_large", f"Maximum upload size is {get_config().max_upload_mb} MB", status=413)
    return data


# ---- assets --------------------------------------------------------------------------------------
@api.get("/assets/{aid}")
def asset(aid: str, db: Db, user: Viewer, w: int = Query(0, ge=0, le=2000), download: bool = False):
    a = get_or_404(db, Asset, aid)
    data, mime = read_asset(a), a.mime
    if w and mime in ("image/png", "image/jpeg", "image/webp") and not download:
        im = Image.open(io.BytesIO(data))
        im.thumbnail((w, w * 2))
        b = io.BytesIO()
        im.convert("RGBA").save(b, "WEBP", quality=82)
        data, mime = b.getvalue(), "image/webp"
    inline = mime.startswith("image/") and mime != "image/svg+xml" and not download
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(a.filename)}",
        "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cache-Control": "private, max-age=86400"})


@api.get("/product-types")
def product_types(user: Viewer):
    return [{"key": t.key, "label": t.label, "model": t.model, "width": t.width, "height": t.height, "dpi": t.dpi,
             "transparent": t.transparent, "mockup": t.mockup, "category": t.etsy_category} for t in TYPES.values()]


# ---- research ------------------------------------------------------------------------------------
@api.get("/research")
def research_home(db: Db, user: Viewer, q: str = ""):
    env = S.workspace(db)
    return jsonable_encoder({"summary": research.summary(db, env), "keywords": research.keyword_table(db, env, q),
                             "presets": {k: v for k, v in research.PRESETS.items()}, "metrics": list(research.METRICS),
                             "imports": [row(i) for i in db.scalars(select(ResearchImport).order_by(ResearchImport.created_at.desc()).limit(15))]})


@api.get("/research/trend")
def research_trend(db: Db, user: Viewer, keyword: str):
    _, measures, s = research.best_series(db, S.workspace(db), [keyword]) or (keyword, "", [])
    return {"measures": measures, "series": [{"period": p, "value": v} for p, v in s], "seasonality": research.seasonality(s), "momentum_percent": research.momentum(s)}


@api.post("/research/import")
async def research_import(db: Db, user: Operator, file: UploadFile = File(), source: str = Form(), country: str = Form("")):
    data = await _read(file)
    imp = research.import_csv(db, data, file.filename or "upload.csv", source, country=country[:8])
    audit(db, "research", "import", actor=user.email, entity=imp, summary=f"{imp.filename}: {imp.rows} rows from {source}")
    db.commit()
    return row(imp)


@api.delete("/research/import/{iid}")
def delete_import(iid: str, db: Db, user: Operator):
    i = get_or_404(db, ResearchImport, iid)
    audit(db, "research", "delete_import", actor=user.email, entity=i, summary=i.filename)
    db.delete(i)
    db.commit()
    return {"ok": True}


class ManualObs(BaseModel):
    keyword: str = Field(min_length=2, max_length=160)
    metric: str
    value: Decimal = Field(ge=-1000, le=10**12)
    source_detail: str = Field(min_length=3, max_length=400)
    nature: str = Field("observed", pattern="^(observed|estimated)$")
    confidence: str = Field("medium", pattern="^(low|medium|high)$")
    country: str = Field("", max_length=8)


@api.post("/research/manual")
def research_manual(body: ManualObs, db: Db, user: Operator):
    o = research.add_manual(db, **body.model_dump())
    audit(db, "research", "manual", actor=user.email, entity=o, summary=f"{o.keyword} {o.metric}={o.value}")
    db.commit()
    return row(o)


@api.delete("/research/observation/{oid}")
def del_obs(oid: str, db: Db, user: Operator):
    db.delete(get_or_404(db, Observation, oid))
    db.commit()
    return {"ok": True}


class Keywords(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=20)


@api.post("/research/etsy")
def research_etsy(body: Keywords, db: Db, user: Operator):
    from ..services.market.sources import require_etsy_permission
    from ..services.platform import require_credential
    require_etsy_permission(db)
    require_credential(db, "etsy")
    return row(jobs.enqueue(db, "research.etsy_snapshot", body.model_dump()))


class DocIn(BaseModel):
    topic: str = Field(min_length=2, max_length=160)
    source: str = Field(min_length=3, max_length=160)
    body: str = Field(min_length=20, max_length=40_000)
    confirmed: bool = False


@api.get("/research/documents")
def docs(db: Db, user: Viewer):
    return [row(d) for d in db.scalars(select(ResearchDocument).order_by(ResearchDocument.created_at.desc()).limit(50))]


@api.post("/research/documents")
def add_doc(body: DocIn, db: Db, user: Operator):
    d = ResearchDocument(topic=body.topic, source=body.source, body=body.body)
    db.add(d)
    db.flush()
    j = jobs.enqueue(db, "research.reviews", {"confirmed": body.confirmed}, entity=d)
    return {"document": row(d), "job": row(j)}


# ---- opportunities -------------------------------------------------------------------------------
class OppIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    product_type: str
    audience: str = Field("", max_length=600)
    keywords: list[str] = Field(default=[], max_length=10)
    concept: str = Field("", max_length=2000)
    differentiation: str = Field("", max_length=1000)
    risks: list[str] = Field(default=[], max_length=8)
    price: Decimal | None = Field(None, gt=0, le=100000)
    shipping_charged: Decimal | None = Field(None, ge=0)
    production_cost: Decimal | None = Field(None, ge=0)
    shipping_cost: Decimal | None = Field(None, ge=0)
    cost_detail: str = Field("", max_length=200)
    differentiation_rating: int | None = Field(None, ge=0, le=100)


def _apply(o: Opportunity, b: OppIn) -> None:
    if b.product_type not in TYPES:
        raise AppError("bad_type", "Unknown product type")
    t = TYPES[b.product_type]
    o.name, o.product_type, o.business_model, o.category = b.name, t.key, t.model, t.etsy_category
    o.audience, o.concept, o.differentiation, o.risks = b.audience, b.concept, b.differentiation, b.risks
    o.keywords = [research.norm_kw(k) for k in b.keywords if k.strip()]
    i = dict(o.inputs or {})
    if b.price is not None and (b.price != Decimal(i.get("price") or -1) or i.get("price_auto")):
        i |= {"price": str(b.price), "price_source": "Entered by you", "price_nature": "estimated", "price_auto": False}
        i.pop("price_circular", None)
    if b.production_cost is not None and b.shipping_cost is not None and (
            i.get("cost_source") != "supplier" or b.production_cost != Decimal(i.get("production_cost") or -1)
            or b.shipping_cost != Decimal(i.get("shipping_cost") or -1)):
        i |= {"production_cost": str(b.production_cost), "shipping_cost": str(b.shipping_cost), "cost_source": "manual",
              "cost_nature": "estimated", "cost_detail": b.cost_detail or "Entered by you"}
    if b.shipping_charged is not None:
        i["shipping_charged"] = str(b.shipping_charged)
    if b.differentiation_rating is not None:
        i["differentiation_rating"] = b.differentiation_rating
    o.inputs = i


@api.get("/opportunities")
def list_opps(db: Db, user: Viewer, status: str = "", model: str = "", eligible: bool | None = None, q: str = "", run: str = ""):
    st = select(Opportunity).where(Opportunity.environment == S.workspace(db))
    if status:
        st = st.where(Opportunity.status == status)
    if model:
        st = st.where(Opportunity.business_model == model)
    if eligible is not None:
        st = st.where(Opportunity.eligible == eligible)
    if q:
        st = st.where(Opportunity.name.icontains(q, autoescape=True))
    if run:
        r = db.get(CollectionRun, run)
        st = st.where(Opportunity.id.in_([x["id"] for x in (r.summary if r else {}).get("opportunities", [])]))
    return [row(o, type_label=get_type(o.product_type).label) for o in db.scalars(st.order_by(Opportunity.eligible.desc(), Opportunity.score.desc()).limit(200))]


@api.post("/opportunities")
def add_opp(body: OppIn, db: Db, user: Operator):
    o = Opportunity(environment=S.workspace(db), origin="manual", inputs={}, scoring={}, economics={}, filters=[], evidence=[])
    _apply(o, body)
    db.add(o)
    db.flush()
    opportunities.evaluate(db, o)
    audit(db, "opportunity", "create", actor=user.email, entity=o, summary=o.name)
    db.commit()
    return row(o)


@api.put("/opportunities/{oid}")
def edit_opp(oid: str, body: OppIn, db: Db, user: Operator):
    o = get_or_404(db, Opportunity, oid)
    if o.status == "approved":
        raise AppError("approved", "Approved opportunities are managed as products")
    _apply(o, body)
    opportunities.evaluate(db, o)
    db.commit()
    return row(o)


class Gen(BaseModel):
    count: int = Field(5, ge=1, le=20)
    niche: str = Field("", max_length=160)
    confirmed: bool = False


@api.post("/opportunities/generate")
def gen_opps(body: Gen, db: Db, user: Operator):
    return row(jobs.enqueue(db, "research.opportunities", body.model_dump(), dedupe="manual:opportunities"))


@api.post("/opportunities/rescore")
def rescore(db: Db, user: Operator):
    n = 0
    for o in db.scalars(select(Opportunity).where(Opportunity.environment == S.workspace(db), Opportunity.status.in_(("new", "saved")))):
        opportunities.evaluate(db, o)
        n += 1
    db.commit()
    return {"rescored": n}


class AckIn(BaseModel):
    acknowledge_weak: bool = False  # sent back by the confirmation dialog after the owner read why the evidence is weak


@api.post("/opportunities/{oid}/decide")
def decide_opp(oid: str, db: Db, user: Operator, status: str, acknowledge_weak: bool = False, body: AckIn | None = None):
    o = get_or_404(db, Opportunity, oid)
    p = opportunities.decide(db, o, status, user.email, acknowledge_weak=acknowledge_weak or bool(body and body.acknowledge_weak))
    db.commit()
    return {"opportunity": row(o), "product": row(p) if p else None}


# ---- profitability -------------------------------------------------------------------------------
@api.post("/profitability")
def profitability(body: finance.Economics, db: Db, user: Viewer):
    r = finance.compute(db, body)
    pref, sc = S.load(db, S.Preferences), S.load(db, S.Scoring)
    r["price_for_minimum_margin"] = finance.price_for_margin(db, body, pref.min_margin_percent)
    r["price_for_target_margin"] = finance.price_for_margin(db, body, sc.target_margin_percent)
    return jsonable_encoder(r)


class Sim(BaseModel):
    economics: finance.Economics
    prices: list[Decimal] = Field(min_length=1, max_length=12)
    volumes: list[int] = Field(min_length=1, max_length=8)
    monthly_fixed: Decimal = Field(Decimal(0), ge=0)


@api.post("/profitability/simulate")
def simulate(body: Sim, db: Db, user: Viewer):
    return jsonable_encoder(finance.simulate(db, body.economics, body.prices, body.volumes, body.monthly_fixed))


# ---- products & pipeline -------------------------------------------------------------------------
def product_view(db: Session, p: Product, full: bool = False) -> dict:
    imgs = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id).order_by(ProductImage.rank, ProductImage.created_at)))
    v = studio.approved_version(db, p)
    thumb = next((i.asset_id for i in imgs if i.status == "approved"), None) or (v.asset_id if v else None) or (
        imgs[0].asset_id if imgs else None)
    d = row(p, thumb=thumb, type_label=get_type(p.product_type).label)
    if not full:
        li = db.scalar(select(Listing).where(Listing.product_id == p.id).order_by(Listing.updated_at.desc()).limit(1))
        d["counts"] = {"images": len(imgs), "listing": li.status if li else None, "quality": li.quality.get("score") if li else None}
        return d
    rep = db.scalar(select(ComplianceReport).where(ComplianceReport.product_id == p.id).order_by(ComplianceReport.created_at.desc()).limit(1))
    t = get_type(p.product_type)
    d |= {"type": {"key": t.key, "width": t.width, "height": t.height, "dpi": t.dpi, "transparent": t.transparent, "mockup": t.mockup},
          "designs": [row(x, versions=[row(v, asset=row(v.asset)) for v in x.versions]) for x in db.scalars(
              select(Design).where(Design.product_id == p.id).order_by(Design.created_at))],
          "images": [row(i, asset=row(i.asset)) for i in imgs],
          "files": [row(f, asset=row(f.asset)) for f in db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id))],
          "listings": [row(x) for x in db.scalars(select(Listing).where(Listing.product_id == p.id).order_by(Listing.variant))],
          "compliance": row(rep, current=rep.content_hash == compliance.state_hash(db, p, db.get(Listing, rep.listing_id) if rep.listing_id
                                                                                 else None)) if rep else None,
          "disclaimer": compliance.DISCLAIMER, "min_contribution": compliance.MIN_CONTRIBUTION,
          "jobs": [row(j) for j in db.scalars(select(Job).where(Job.entity_id.in_([p.id, *[x for (x,) in db.execute(
              select(Design.id).where(Design.product_id == p.id))]])).order_by(Job.created_at.desc()).limit(10))]}
    return d


@api.get("/products")
def products(db: Db, user: Viewer, stage: str = "", q: str = "", archived: bool = False):
    st = select(Product).where(Product.environment == S.workspace(db), Product.archived == archived)
    if stage:
        st = st.where(Product.stage == stage)
    if q:
        st = st.where(Product.name.icontains(q, autoescape=True) | Product.sku.icontains(q, autoescape=True))
    return [product_view(db, p) for p in db.scalars(st.order_by(Product.updated_at.desc()).limit(300))]


class ProductIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    product_type: str


@api.post("/products")
def add_product(body: ProductIn, db: Db, user: Operator):
    if body.product_type not in TYPES:
        raise AppError("bad_type", "Unknown product type")
    g = S.load(db, S.General)
    p = Product(environment=g.workspace, name=body.name, product_type=body.product_type, business_model=TYPES[body.product_type].model,
                sku=f"ACM-{new_id()[:8].upper()}", currency=g.listing_currency, meta={}, supplier_ref={}, personalization=[])
    db.add(p)
    db.flush()
    audit(db, "product", "created", actor=user.email, entity=p, summary=p.name)
    db.commit()
    return row(p)


@api.get("/products/{pid}")
def product(pid: str, db: Db, user: Viewer):
    p = get_or_404(db, Product, pid)
    studio.refresh_stage(db, p)
    d = product_view(db, p, full=True)
    try:
        d["pricing"] = jsonable_encoder(listings.price_recommendation(db, p))
    except AppError as e:
        d["pricing"] = {"error": e.message}
    db.commit()
    return d


class ProductEdit(BaseModel):
    name: str | None = Field(None, min_length=3, max_length=200)
    price: Decimal | None = Field(None, gt=0)
    production_cost: Decimal | None = Field(None, ge=0)
    shipping_cost: Decimal | None = Field(None, ge=0)
    shipping_price: Decimal | None = Field(None, ge=0)
    cost_source: str | None = Field(None, max_length=200)
    supplier: str | None = Field(None, max_length=40)
    supplier_ref: dict[str, Any] | None = None
    personalization: list[dict[str, Any]] | None = Field(None, max_length=5)
    meta: dict[str, Any] | None = None
    archived: bool | None = None


@api.patch("/products/{pid}")
def edit_product(pid: str, body: ProductEdit, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    vals = body.model_dump(exclude_unset=True)
    if "meta" in vals:
        vals["meta"] = {**p.meta, **(vals["meta"] or {})}
    if "supplier_ref" in vals:
        vals["supplier_ref"] = {**p.supplier_ref, **(vals["supplier_ref"] or {})}
    if vals.keys() & {"production_cost", "shipping_cost"}:
        p.cost_nature = "estimated"
        vals.setdefault("cost_source", "Entered by you")
    for k, v in vals.items():
        if v is not None:
            setattr(p, k, v)
    for li in db.scalars(select(Listing).where(Listing.product_id == p.id, Listing.status.in_(("draft", "rejected")))):
        if "price" in vals:
            li.price = p.price
        if "personalization" in vals:
            li.personalization = p.personalization
        listings.rescore(db, li, p)
    studio.refresh_stage(db, p)
    audit(db, "product", "edit", actor=user.email, entity=p, summary=", ".join(vals))
    db.commit()
    return row(p)


# ---- designs -------------------------------------------------------------------------------------
class DesignIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    brief: str = Field("", max_length=4000)
    contribution: str = Field("", max_length=4000)


@api.post("/products/{pid}/designs")
def add_design(pid: str, body: DesignIn, db: Db, user: Operator):
    d = studio.create_design(db, get_or_404(db, Product, pid), body.name, body.brief, body.contribution)
    audit(db, "design", "create", actor=user.email, entity=d, summary=d.name)
    db.commit()
    return row(d)


class PromptReq(BaseModel):
    direction: str = Field("", max_length=1500)
    palette: str = Field("", max_length=200)
    count: int = Field(3, ge=1, le=6)
    confirmed: bool = False


@api.post("/products/{pid}/design-prompts")
def design_prompts(pid: str, body: PromptReq, db: Db, user: Operator):
    r = studio.suggest_prompts(db, get_or_404(db, Product, pid), body.direction, body.palette, body.count, body.confirmed)
    db.commit()
    return {"prompts": r.value.prompts, "model": f"{r.provider}/{r.model}", "cost_usd": float(r.cost_usd), "simulated": r.simulated}


@api.get("/ai/image-estimate")
def image_estimate(db: Db, user: Viewer, count: int = Query(1, ge=1, le=10)):
    return jsonable_encoder(ai.image_estimate(db, count))


class GenDesign(BaseModel):
    prompts: list[str] = Field(min_length=1, max_length=6)
    quality: str = Field("medium", pattern="^(low|medium|high)$")
    confirmed: bool = False


@api.post("/designs/{did}/generate")
def gen_design(did: str, body: GenDesign, db: Db, user: Operator):
    d = get_or_404(db, Design, did)
    est = ai.image_estimate(db, len(body.prompts))
    if not est["available"] and not est["simulated"]:
        raise ai.no_provider()
    if not body.confirmed and est["estimate_usd"]:
        raise AppError("cost_confirmation", f"{len(body.prompts)} image(s) are estimated at ${est['estimate_usd']:.2f}. Confirm to continue.",
                       jsonable_encoder(est), status=409)
    return row(jobs.enqueue(db, "design.generate", body.model_dump(), entity=d, dedupe=f"design:{d.id}"))


class Typo(BaseModel):
    text: str = Field(min_length=1, max_length=160)
    subtext: str = Field("", max_length=120)
    layout: str = "stacked"
    font: str = "bebas"
    font2: str = "poppins"
    color: str = Field("#1f2937", pattern="^#[0-9a-fA-F]{6}$")
    color2: str = Field("#b45309", pattern="^#[0-9a-fA-F]{6}$")
    background: str = Field("#faf7f2", pattern="^#[0-9a-fA-F]{6}$")


@api.get("/design-options")
def design_options(user: Viewer):
    return {"fonts": list(imaging.FONTS), "layouts": list(imaging.LAYOUTS)}


@api.post("/designs/{did}/typography")
def typo(did: str, body: Typo, db: Db, user: Operator):
    v = studio.typography_version(db, get_or_404(db, Design, did), body.model_dump())
    db.commit()
    return row(v, asset=row(v.asset))


@api.post("/designs/{did}/upload")
async def upload_design(did: str, db: Db, user: Operator, file: UploadFile = File(), ai_used: bool = Form(False), note: str = Form("")):
    data = await _read(file)
    v = studio.upload_version(db, get_or_404(db, Design, did), data, ai_used, note[:500])
    audit(db, "design", "upload", actor=user.email, entity=v, summary=file.filename or "")
    db.commit()
    return row(v, asset=row(v.asset))


class Edit(BaseModel):
    op: str
    params: dict[str, Any] = {}


@api.post("/design-versions/{vid}/edit")
def edit_version(vid: str, body: Edit, db: Db, user: Operator):
    v = get_or_404(db, DesignVersion, vid)
    d = db.get(Design, v.design_id)
    return row(jobs.enqueue(db, "design.edit", {"version_id": vid, **body.model_dump()}, entity=d))


class DesignDecision(BaseModel):
    status: str
    version_id: str | None = None
    contribution: str = Field("", max_length=4000)


@api.post("/designs/{did}/decide")
def decide_design(did: str, body: DesignDecision, db: Db, user: Operator):
    d = studio.decide_design(db, get_or_404(db, Design, did), body.status, body.version_id, body.contribution, user.email)
    db.commit()
    return row(d)


# ---- images --------------------------------------------------------------------------------------
class MockIn(BaseModel):
    kind: str
    params: dict[str, Any] = {}


@api.post("/products/{pid}/mockups")
def mockup(pid: str, body: MockIn, db: Db, user: Operator):
    i = studio.make_mockup(db, get_or_404(db, Product, pid), body.kind, body.params)
    audit(db, "mockup", body.kind, actor=user.email, entity=i, summary=i.label)
    db.commit()
    return row(i, asset=row(i.asset))


@api.post("/products/{pid}/images")
async def upload_image(pid: str, db: Db, user: Operator, file: UploadFile = File(), kind: str = Form(), label: str = Form(""),
                       rights_confirmed: bool = Form(False), ai_used: bool = Form(False)):
    data = await _read(file)
    i = studio.upload_image(db, get_or_404(db, Product, pid), data, kind, label, rights_confirmed, ai_used)
    audit(db, "mockup", "upload", actor=user.email, entity=i, summary=f"{kind}: {i.label}", details={"rights_confirmed": rights_confirmed})
    db.commit()
    return row(i, asset=row(i.asset))


@api.get("/mockup-templates")
def templates(db: Db, user: Viewer):
    return [row(a) for a in db.scalars(select(Asset).where(Asset.meta["mockup_template"].as_boolean()).order_by(Asset.created_at.desc()))]


@api.post("/mockup-templates")
async def add_template(db: Db, user: Operator, file: UploadFile = File(), rights_confirmed: bool = Form(False)):
    if not rights_confirmed:
        raise AppError("rights_required", "Confirm that you own this photo or are licensed to use it commercially")
    mime, data = validate_upload_image(await _read(file))
    a = save_asset(db, data, file.filename or "template", mime, {"mockup_template": True, "rights_confirmed_by": user.email})
    db.commit()
    return row(a)


class ImageEdit(BaseModel):
    status: str | None = Field(None, pattern="^(draft|approved|rejected)$")
    alt_text: str | None = Field(None, max_length=500)
    label: str | None = Field(None, max_length=160)


@api.patch("/images/{iid}")
def edit_image(iid: str, body: ImageEdit, db: Db, user: Operator):
    i = get_or_404(db, ProductImage, iid)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(i, k, v)
    p = db.get(Product, i.product_id)
    db.flush()
    for li in db.scalars(select(Listing).where(Listing.product_id == p.id, Listing.status == "draft")):
        listings.rescore(db, li, p)
    studio.refresh_stage(db, p)
    audit(db, "mockup", f"image_{body.status or 'edit'}", actor=user.email, entity=i, summary=i.label)
    db.commit()
    return row(i)


@api.delete("/images/{iid}")
def del_image(iid: str, db: Db, user: Operator):
    i = get_or_404(db, ProductImage, iid)
    p = db.get(Product, i.product_id)
    db.delete(i)
    db.flush()
    studio.refresh_stage(db, p)
    db.commit()
    return {"ok": True}


class Order_(BaseModel):
    ids: list[str]


@api.post("/products/{pid}/images/order")
def order_images(pid: str, body: Order_, db: Db, user: Operator):
    studio.reorder_images(db, get_or_404(db, Product, pid), body.ids)
    db.commit()
    return {"ok": True}


# ---- digital files -------------------------------------------------------------------------------
@api.post("/products/{pid}/files/generate")
def gen_file(pid: str, body: MockIn, db: Db, user: Operator):
    fs = studio.generate_file(db, get_or_404(db, Product, pid), body.kind, body.params)
    audit(db, "digital", body.kind, actor=user.email, summary=", ".join(f.asset.filename for f in fs))
    db.commit()
    return [row(f, asset=row(f.asset)) for f in fs]


@api.post("/products/{pid}/files")
async def up_file(pid: str, db: Db, user: Operator, file: UploadFile = File(), label: str = Form("")):
    f = studio.upload_file(db, get_or_404(db, Product, pid), await _read(file), file.filename or "file", label[:160])
    db.commit()
    return row(f, asset=row(f.asset))


@api.delete("/files/{fid}")
def del_file(fid: str, db: Db, user: Operator):
    db.delete(get_or_404(db, DigitalFile, fid))
    db.commit()
    return {"ok": True}


# ---- listings ------------------------------------------------------------------------------------
class GenListing(BaseModel):
    count: int = Field(2, ge=1, le=4)
    use_ai: bool = True
    confirmed: bool = False


@api.get("/listings")
def all_listings(db: Db, user: Viewer, status: str = "", q: str = ""):
    st = select(Listing, Product).join(Product, Product.id == Listing.product_id).where(Product.environment == S.workspace(db))
    if status:
        st = st.where(Listing.status == status)
    if q:
        st = st.where(Listing.title.icontains(q, autoescape=True))
    return [row(li, product_name=p.name, sku=p.sku, product_type=p.product_type, environment=p.environment, thumb=product_view(db, p)["thumb"]) for li, p in
            db.execute(st.order_by(Listing.updated_at.desc()).limit(200)).all()]


@api.post("/products/{pid}/listings/generate")
def gen_listing(pid: str, body: GenListing, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    return row(jobs.enqueue(db, "listing.generate", body.model_dump(), entity=p, dedupe=f"listing:{p.id}"))


class ListingEdit(BaseModel):
    title: str | None = Field(None, max_length=400)
    description: str | None = Field(None, max_length=20000)
    tags: list[str] | None = Field(None, max_length=30)
    materials: list[str] | None = Field(None, max_length=13)
    faqs: list[listings.Faq] | None = None
    variations: list[dict[str, Any]] | None = Field(None, max_length=1)
    personalization: list[dict[str, Any]] | None = Field(None, max_length=5)
    price: Decimal | None = Field(None, gt=0)
    quantity: int | None = Field(None, ge=1, le=999)
    taxonomy_id: int | None = None
    category: str | None = Field(None, max_length=160)
    who_made: str | None = Field(None, pattern="^(i_did|someone_else|collective)$")
    when_made: str | None = Field(None, max_length=20)
    is_supply: bool | None = None
    shipping_info: str | None = None
    production_partner: dict[str, str] | None = None
    ai_disclosure: str | None = Field(None, max_length=1500)


@api.patch("/listings/{lid}")
def edit_listing(lid: str, body: ListingEdit, db: Db, user: Operator):
    li = listings.update(db, get_or_404(db, Listing, lid), body.model_dump(exclude_unset=True), user.email)
    db.commit()
    return row(li)


class Review(BaseModel):
    use_ai: bool = False
    confirmed: bool = False


@api.post("/listings/{lid}/review")
def review(lid: str, body: Review, db: Db, user: Operator):
    li = get_or_404(db, Listing, lid)
    p = db.get(Product, li.product_id)
    rep = compliance.review(db, p, li, use_ai=body.use_ai, confirmed=body.confirmed)
    studio.refresh_stage(db, p)
    audit(db, "compliance", "review", actor=user.email, entity=li, summary=rep.verdict)
    db.commit()
    return row(rep, disclaimer=compliance.DISCLAIMER)


class Approve(BaseModel):
    acknowledge: bool = False


@api.post("/listings/{lid}/approve")
def approve(lid: str, body: Approve, db: Db, user: Operator):
    li = listings.approve(db, get_or_404(db, Listing, lid), user.email, body.acknowledge)
    db.commit()
    return row(li)


@api.post("/listings/{lid}/reject")
def reject(lid: str, db: Db, user: Operator):
    li = get_or_404(db, Listing, lid)
    if li.status not in ("draft", "approved"):
        raise AppError("bad_status", f"Listing is {li.status}")
    li.status, li.approved_hash = "rejected", ""
    audit(db, "listing", "reject", actor=user.email, entity=li, summary=li.title)
    studio.refresh_stage(db, db.get(Product, li.product_id))
    db.commit()
    return row(li)


@api.get("/listings/{lid}/preflight")
def preflight(lid: str, db: Db, user: Viewer):
    li = get_or_404(db, Listing, lid)
    p = db.get(Product, li.product_id)
    shop = publishing.pick_shop(db, p.environment)
    try:
        payload = publishing.payload_preview(db, li, shop)
    except (AppError, TypeError) as e:
        payload = f"Not available: {getattr(e, 'message', 'set a price first')}"
    return {"environment": p.environment, "problems": [] if p.environment == "simulation" else publishing.preflight(db, li, shop),
            "payload": payload}


@api.post("/listings/{lid}/etsy-draft")
def etsy_draft(lid: str, db: Db, user: Operator):
    return row(publishing.create_draft(db, get_or_404(db, Listing, lid), user.email))


class Publish(BaseModel):
    confirm: bool = False


@api.post("/listings/{lid}/publish")
def publish(lid: str, body: Publish, db: Db, user: Operator):
    return row(publishing.publish(db, get_or_404(db, Listing, lid), user.email, body.confirm))


class Price(BaseModel):
    price: Decimal = Field(gt=0, le=50000, decimal_places=2)


@api.post("/listings/{lid}/price")
def set_price(lid: str, body: Price, db: Db, user: Operator):
    return row(publishing.update_price(db, get_or_404(db, Listing, lid), body.price, user.email))


@api.get("/listings/{lid}/export")
def export(lid: str, db: Db, user: Viewer):
    li = get_or_404(db, Listing, lid)
    name, data = listings.export_zip(db, db.get(Product, li.product_id), li)
    audit(db, "listing", "export", actor=user.email, entity=li, summary=name)
    db.commit()
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@api.get("/taxonomy")
def taxonomy(db: Db, user: Viewer, q: str = Query(min_length=2)):
    return etsy.taxonomy(db, q)


@api.get("/pipeline")
def pipeline(db: Db, user: Viewer):
    env = S.workspace(db)
    for p in db.scalars(select(Product).where(Product.environment == env, ~Product.archived)):
        studio.refresh_stage(db, p)
    db.commit()
    by: dict[str, list] = {s: [] for s in studio.STAGES}
    for p in db.scalars(select(Product).where(Product.environment == env, ~Product.archived).order_by(Product.updated_at.desc())):
        by.setdefault(p.stage, []).append(product_view(db, p))
    return {"stages": by, "awaiting_decision": db.scalar(select(func.count()).select_from(Opportunity).where(
        Opportunity.environment == env, Opportunity.status.in_(("new", "saved"))))}
