"""Design studio, mockups and digital files for a product."""
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError, Blocked, NotFound
from ..models import Asset, Design, DesignVersion, DigitalFile, Product, ProductImage
from . import compliance, digital, imaging
from . import settings as S
from .ai import router
from .catalog import get_type
from .guard import day_start
from .platform import audit, read_asset, save_asset, validate_upload_file, validate_upload_image


def get_or_404(db: Session, cls, id_: str):
    row = db.get(cls, id_)
    if row is None:
        raise NotFound(cls.__name__)
    return row


# ---- designs -------------------------------------------------------------------------------------
def create_design(db: Session, p: Product, name: str, brief: str, contribution: str = "") -> Design:
    d = Design(product_id=p.id, name=name[:160], creative_brief=brief, human_contribution=contribution, versions=[])
    db.add(d)
    db.flush()
    return d


def add_version(db: Session, d: Design, data: bytes, origin: str, *, params: dict | None = None, ai_used: bool = False,
                simulated: bool = False, parent: DesignVersion | None = None, note: str = "") -> DesignVersion:
    p = db.get(Product, d.product_id)
    t = get_type(p.product_type)
    n = (db.scalar(select(func.max(DesignVersion.number)).where(DesignVersion.design_id == d.id)) or 0) + 1
    asset = save_asset(db, data, f"{d.name}-v{n}.png", "image/png", {"design": d.id})
    v = DesignVersion(design_id=d.id, number=n, asset_id=asset.id, asset=asset, origin=origin, ai_used=ai_used,
                      simulated=simulated, params=params or {}, parent_id=parent.id if parent else None, note=note,
                      validation=imaging.validate_print(data, t, p.supplier_ref.get("print_spec")))
    db.add(v)
    db.flush()
    db.refresh(d, ["versions"])
    return v


class DesignPrompts(BaseModel):
    prompts: list[str] = Field(min_length=1, max_length=6)


def suggest_prompts(db: Session, p: Product, direction: str, palette: str, count: int, confirmed: bool = False):
    t = get_type(p.product_type)
    concept = p.meta.get("concept") or p.name
    return router.run(
        db, agent="design_generation", task="design prompts", tier="standard", prompt="design_prompts",
        variables=dict(count=count, product=t.label, concept=concept, audience=p.meta.get("audience") or "general buyers",
                       direction=direction or "none given", palette=palette or "designer's choice",
                       background="a fully transparent background" if t.transparent else "an edge-to-edge composition"),
        schema=DesignPrompts, confirmed=confirmed,
        simulate=lambda: DesignPrompts(prompts=[f"[Simulated] {concept[:80]} variation {i + 1}" for i in range(count)]))


def generate_ai_version(db: Session, d: Design, prompt: str, quality: str = "medium", confirmed: bool = False) -> DesignVersion:
    p = db.get(Product, d.product_id)
    t = get_type(p.product_type)
    bad = [f for f in compliance.ip_scan(db, prompt) if f.severity == "block"]
    if bad:
        raise Blocked("ip_prompt", "; ".join(f.message for f in bad))
    limit = S.load(db, S.Automation).max_daily_designs
    used = db.scalar(select(func.count()).select_from(DesignVersion).where(DesignVersion.origin == "ai",
                                                                           DesignVersion.created_at >= day_start()))
    if used >= limit:
        raise Blocked("design_limit", f"Daily design generation limit of {limit} reached.")
    ratio = (t.width or 1) / (t.height or 1)
    size = "1536x1024" if ratio > 1.2 else "1024x1536" if ratio < 0.83 else "1024x1024"
    r, model, sim = router.generate_image(
        db, prompt=prompt + (" Isolated on a fully transparent background, no shadow." if t.transparent else ""),
        size=size, transparent=t.transparent, quality=quality, confirmed=confirmed,
        simulate=lambda: imaging.simulated_artwork(prompt, t))
    _, data = validate_upload_image(r.data)
    data = imaging.to_png(imaging.open_image(data))
    v = add_version(db, d, data, "ai", ai_used=True, simulated=sim, params={"prompt": prompt, "model": model, "size": size})
    audit(db, "design", "generate", entity=d, summary=f"v{v.number} by {model}")
    return v


def typography_version(db: Session, d: Design, params: dict[str, Any]) -> DesignVersion:
    p = db.get(Product, d.product_id)
    data = imaging.compose_typography(get_type(p.product_type), params)
    return add_version(db, d, data, "typography", params=params)


def edit_version(db: Session, v: DesignVersion, op: str, params: dict[str, Any]) -> DesignVersion:
    d = db.get(Design, v.design_id)
    p = db.get(Product, d.product_id)
    t = get_type(p.product_type)
    src = read_asset(v.asset)
    spec = p.supplier_ref.get("print_spec")
    if op == "remove_background":
        out = imaging.remove_background(src, max(0, min(200, int(params.get("tolerance", 32)))))
    elif op == "fit_print":
        out = imaging.fit_to_print(src, t, spec, "cover" if params.get("mode") == "cover" else "contain")
    elif op == "recolor":
        out = imaging.recolor(src, str(params.get("color", "#000000")))
    else:
        raise AppError("bad_op", "Unknown edit")
    nv = add_version(db, d, out, "edit", params={"op": op, **params, "text": v.params.get("text", ""),
                                                 "prompt": v.params.get("prompt", "")},
                     ai_used=v.ai_used, simulated=v.simulated, parent=v, note=op.replace("_", " "))
    if op == "fit_print" and nv.validation["status"] != "fail":
        # Upscaling adds pixels, not detail: keep the source's verdict visible.
        src_val = v.validation.get("status")
        if src_val in ("warn", "fail") and v.asset.width and v.asset.width < (nv.asset.width or 0):
            val = dict(nv.validation)
            val["status"] = "warn"
            msg = (f"Enlarged {nv.asset.width / v.asset.width:.1f}× from {v.asset.width}px. Detail is limited by the "
                   "source; inspect a printed sample.")
            val["checks"] = [*val["checks"], {"name": "Upscaled", "status": "warn", "message": msg}]
            val["summary"] = msg
            nv.validation = val
    return nv


def upload_version(db: Session, d: Design, data: bytes, ai_used: bool, note: str) -> DesignVersion:
    validate_upload_image(data)
    im = imaging.open_image(data)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA")
    return add_version(db, d, imaging.to_png(im), "upload", ai_used=ai_used, note=note)


def decide_design(db: Session, d: Design, status: str, version_id: str | None, contribution: str, actor: str) -> Design:
    if status == "approved":
        v = db.get(DesignVersion, version_id or "")
        if v is None or v.design_id != d.id:
            raise AppError("version_required", "Choose the version to approve")
        contribution = contribution.strip() or d.human_contribution
        if len(contribution) < compliance.MIN_CONTRIBUTION:
            raise AppError("human_contribution",
                           f"Describe your creative contribution in at least {compliance.MIN_CONTRIBUTION} characters. "
                           "Etsy prohibits fully automated AI listings.")
        if v.validation.get("status") == "fail":
            raise Blocked("print_quality", f"Print validation failed: {v.validation.get('summary')}")
        d.approved_version_id, d.human_contribution = v.id, contribution
    elif status not in ("rejected", "draft"):
        raise AppError("bad_status", "Unknown decision")
    d.status = status
    if status != "approved":
        d.approved_version_id = None
    audit(db, "design", status, actor=actor, entity=d, summary=d.name)
    refresh_stage(db, db.get(Product, d.product_id))
    return d


def approved_version(db: Session, p: Product) -> DesignVersion | None:
    d = db.scalar(select(Design).where(Design.product_id == p.id, Design.status == "approved")
                  .order_by(Design.updated_at.desc()))
    return db.get(DesignVersion, d.approved_version_id) if d and d.approved_version_id else None


# ---- mockups & images ----------------------------------------------------------------------------
IMAGE_KINDS = ("illustration", "flat", "closeup", "feature", "size_guide", "preview", "template_mockup",
               "supplier_mockup", "photo", "personalization", "render")


def _next_rank(db: Session, p: Product) -> int:
    return (db.scalar(select(func.max(ProductImage.rank)).where(ProductImage.product_id == p.id)) or 0) + 1


def add_image(db: Session, p: Product, data: bytes, kind: str, label: str, *, version: DesignVersion | None = None,
              mime: str = "image/jpeg", params: dict | None = None, ai_used: bool = False, rights: bool = False,
              simulated: bool = False) -> ProductImage:
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
    a = save_asset(db, data, f"{p.sku}-{kind}.{ext}", mime, {"product": p.id})
    i = ProductImage(product_id=p.id, asset_id=a.id, asset=a, kind=kind, label=label[:160], rank=_next_rank(db, p),
                     design_version_id=version.id if version else None, params=params or {},
                     ai_used=ai_used or bool(version and version.ai_used), rights_confirmed=rights,
                     simulated=simulated or bool(version and version.simulated),
                     alt_text=f"{p.name} - {label}"[:500])
    db.add(i)
    db.flush()
    return i


def make_mockup(db: Session, p: Product, kind: str, params: dict[str, Any]) -> ProductImage:
    t = get_type(p.product_type)
    v = approved_version(db, p)
    need_art = kind in ("illustration", "flat", "closeup", "personalization", "template_mockup")
    if need_art and v is None:
        raise AppError("design_required", "Approve a design first")
    art = read_asset(v.asset) if v else None
    if kind == "illustration":
        c = str(params.get("color", "#ffffff"))
        data = imaging.illustrate(t.mockup, art, c, str(params.get("backdrop", "#e9ecef")))
        label = "Shown on the product"
    elif kind == "flat":
        data, label = imaging.illustrate("flat", art, backdrop=str(params.get("backdrop", "#ffffff"))), "Design preview"
    elif kind == "closeup":
        data, label = imaging.closeup(art, str(params.get("color", "#ffffff"))), "Design close-up"
    elif kind == "feature":
        pts = [str(x) for x in params.get("points", []) if str(x).strip()]
        if not pts:
            raise AppError("points_required", "List at least one feature")
        data, label = imaging.feature_graphic(str(params.get("title") or p.name), pts), "Feature graphic"
        v = None
    elif kind == "size_guide":
        data, label = imaging.size_guide(str(params.get("title") or "Size guide"), params.get("rows") or [],
                                         str(params.get("note", ""))), "Size guide"
        v = None
    elif kind == "personalization":
        text = str(params.get("example", "")).strip()
        if not text:
            raise AppError("example_required", "Enter the example personalization text")
        ver = v.params if v.origin == "typography" else {}
        new = imaging.compose_typography(t, {**ver, "text": text}) if ver else None
        if new is None:
            raise AppError("not_supported", "Personalization previews need a typography design")
        data, label = imaging.illustrate(t.mockup, new, str(params.get("color", "#ffffff"))), f"Example: {text}"
    elif kind == "template_mockup":
        tpl = db.get(Asset, str(params.get("template_asset_id", "")))
        if tpl is None or not tpl.meta.get("mockup_template"):
            raise AppError("template_required", "Upload a template photo first")
        data = imaging.composite_quad(read_asset(tpl), art, params.get("quad") or [], bool(params.get("multiply", True)))
        i = add_image(db, p, data, kind, str(params.get("label") or "Template mockup"), version=v, params=params,
                      rights=True)
        return i
    else:
        raise AppError("bad_kind", "Unknown mockup type")
    return add_image(db, p, data, kind, str(params.get("label") or label), version=v, params=params)


def upload_image(db: Session, p: Product, data: bytes, kind: str, label: str, rights: bool, ai_used: bool) -> ProductImage:
    if kind not in ("photo", "supplier_mockup", "template_mockup", "preview", "render"):
        raise AppError("bad_kind", "Uploads must be a photo, supplier mockup, template mockup, preview or 3D render")
    if kind == "photo" and ai_used:
        raise AppError("photo_not_ai", "An image made or altered with AI cannot be labelled as an unedited photo")
    if not rights:
        raise AppError("rights_required", "Confirm that you own this image or are licensed to use it commercially")
    mime, data = validate_upload_image(data)
    v = approved_version(db, p) if kind in ("supplier_mockup", "template_mockup") else None
    if kind == "render":
        # A 3D render made in the mockup bench shows the product's newest artwork, as the bench does: it is never a
        # photograph, it says so in its label, and it inherits the artwork's AI and practice flags so disclosures and
        # stale-mockup checks still apply.
        v = db.scalar(select(DesignVersion).join(Design, Design.id == DesignVersion.design_id)
                      .where(Design.product_id == p.id).order_by(DesignVersion.created_at.desc()).limit(1))
        if v is None:
            raise AppError("design_required", "Upload the product's artwork first: the 3D render shows it")
        label = f"3D render: {label}" if label and not label.startswith("3D render") else label or "3D render"
    return add_image(db, p, data, kind, label or kind.replace("_", " ").title(), mime=mime, rights=rights,
                     ai_used=ai_used, version=v)


def reorder_images(db: Session, p: Product, ids: list[str]) -> None:
    rows = {i.id: i for i in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id))}
    if set(ids) != set(rows):
        raise AppError("bad_order", "The order must list every image exactly once")
    for n, i in enumerate(ids, 1):
        rows[i].rank = n


# ---- digital files -------------------------------------------------------------------------------
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def generate_file(db: Session, p: Product, kind: str, params: dict[str, Any], version: DesignVersion | None = None) -> list[DigitalFile]:
    if p.business_model != "digital":
        raise AppError("not_digital", "Only digital products have deliverable files")
    made: list[tuple[str, bytes, str, str, dict]] = []
    stem = p.sku.lower()
    if kind == "planner":
        made.append((f"{stem}-planner.pdf", digital.planner_pdf(params), "application/pdf", "Planner PDF", params))
    elif kind == "budget":
        made.append((f"{stem}-budget.xlsx", digital.budget_xlsx(params), XLSX, "Budget workbook", params))
    elif kind in ("wall_art", "design_pdf", "design_png", "svg"):
        v = version or approved_version(db, p)
        if v is None:
            raise AppError("design_required", "Approve a design first")
        art = read_asset(v.asset)
        params = {**params, "from_version": v.id}
        bg = str(params.get("background", "#ffffff"))
        if kind == "wall_art":
            parts = digital.wall_art_set(art, bg)
            made.append((f"{stem}-print-set.zip", digital.bundle([(n, b) for n, b, _ in parts]), "application/zip",
                         "Print ratio set", {"ratios": [m for _, _, m in parts]}))
        elif kind == "design_pdf":
            made.append((f"{stem}.pdf", digital.image_pdf(art, str(params.get("paper", "a4")), bg), "application/pdf",
                         "Print PDF", params))
        elif kind == "design_png":
            made.append((f"{stem}.png", art, "image/png", "High-resolution PNG", {}))
        else:
            if v.origin != "typography":
                raise AppError("not_vector", "SVG export needs a typography design; pixel artwork cannot become vector")
            made.append((f"{stem}.svg", imaging.typography_svg(get_type(p.product_type), v.params), "image/svg+xml",
                         "Editable SVG", {}))
    elif kind == "bundle":
        files = list(db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id)))
        if len(files) < 2:
            raise AppError("too_few", "Add at least two files before bundling")
        data = digital.bundle([(f.asset.filename, read_asset(f.asset)) for f in files])
        for f in files:
            db.delete(f)
        made.append((f"{stem}-bundle.zip", data, "application/zip", "ZIP bundle", {}))
    else:
        raise AppError("bad_kind", "Unknown file type")
    out = []
    for name, data, mime, label, prm in made:
        a = save_asset(db, data, name, mime, {"product": p.id})
        f = DigitalFile(product_id=p.id, asset_id=a.id, asset=a, label=label, generator=kind, params=prm)
        db.add(f)
        out.append(f)
    if kind in ("planner", "budget") and not db.scalar(select(func.count()).select_from(ProductImage).where(
            ProductImage.product_id == p.id)):
        add_image(db, p, digital.pdf_preview(kind, params), "preview", "What is included")
    db.flush()
    refresh_stage(db, p)
    return out


def upload_file(db: Session, p: Product, data: bytes, filename: str, label: str) -> DigitalFile:
    if p.business_model != "digital":
        raise AppError("not_digital", "Only digital products have deliverable files")
    mime = validate_upload_file(data, filename)
    a = save_asset(db, data, filename, mime, {"product": p.id})
    f = DigitalFile(product_id=p.id, asset_id=a.id, asset=a, label=label or a.filename, generator="upload")
    db.add(f)
    db.flush()
    return f


# ---- pipeline stage ------------------------------------------------------------------------------
STAGES = ("design", "mockups", "listing", "compliance", "approval", "ready", "etsy_draft", "published")


def refresh_stage(db: Session, p: Product) -> str:
    """Derived from facts, never set by hand."""
    from ..models import ComplianceReport, Listing
    li = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status.in_(
        ("published", "etsy_draft", "approved"))).order_by(Listing.updated_at.desc()))
    any_li = li or db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status == "draft").limit(1))
    has_creative = approved_version(db, p) is not None or (
        p.business_model == "digital" and db.scalar(select(func.count()).select_from(DigitalFile).where(
            DigitalFile.product_id == p.id))) or p.business_model == "craft_supply"
    has_img = db.scalar(select(func.count()).select_from(ProductImage).where(
        ProductImage.product_id == p.id, ProductImage.status == "approved"))
    rep = db.scalar(select(ComplianceReport).where(ComplianceReport.product_id == p.id)
                    .order_by(ComplianceReport.created_at.desc()).limit(1))
    if li and li.status in ("published", "etsy_draft"):
        s = li.status
    elif not has_creative:
        s = "design"
    elif not has_img:
        s = "mockups"
    elif not any_li:
        s = "listing"
    elif li and li.approved_hash == compliance.state_hash(db, p, li):
        s = "ready"
    elif rep is None or rep.verdict == "fail" or rep.content_hash != compliance.state_hash(
            db, p, db.get(Listing, rep.listing_id) if rep.listing_id else None):
        s = "compliance"
    else:
        s = "approval"
    p.stage = s
    db.flush()
    return s
