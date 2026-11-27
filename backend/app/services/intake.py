"""Drag-and-drop uploads: recognise what each file is, check it, and put it in the right place.

Each upload is first stored unchanged (the original is always kept). Its role is suggested from the file name the image
prompts asked for, then from its properties (size, transparency, type). A suggestion the app is sure about is applied at
once; anything uncertain waits for the owner to confirm. Nothing is enlarged or altered to pass a check.
"""
import hashlib
import io
import re
from typing import Any

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import Asset, Design, DesignVersion, DigitalFile, Product, ProductImage
from . import creative, imaging, studio
from .catalog import get_type
from .platform import audit, read_asset, save_asset, validate_upload_file, validate_upload_image

ROLES = ("artwork", "main", "mockup", "lifestyle", "closeup", "feature", "contents", "personalization", "variation", "size_guide",
         "social", "file", "ignore")
LABEL = {"artwork": "Production artwork", "main": "Main listing image", "mockup": "Product mockup", "lifestyle": "Lifestyle picture",
         "closeup": "Close-up", "feature": "Feature picture", "contents": "What is included", "personalization": "Personalization example",
         "variation": "Colour or option preview", "size_guide": "Size guide", "social": "Social media picture", "file": "File buyers download",
         "ignore": "Do not use"}
WORDS = [("artwork", r"artwork|print[-_ ]?file|production|design[-_ ]?file|\bprint\b|master"), ("main", r"\bmain|hero|cover|listing[-_ ]?1|thumbnail"),
         ("mockup", r"mock[-_ ]?up|front"), ("lifestyle", r"lifestyle|scene|room|in[-_ ]?use|model"), ("closeup", r"close[-_ ]?up|detail|zoom"),
         ("contents", r"contents|included|inside|pages|preview"), ("personalization", r"personali[sz]|custom[-_ ]?name|name[-_ ]?example"),
         ("variation", r"colou?rs?|variation|variant|options"), ("size_guide", r"size|dimension|measure"), ("feature", r"feature|benefit"),
         ("social", r"social|pin(terest)?|insta|story|promo|facebook")]
LISTING_ROLES = {"main", "mockup", "lifestyle", "closeup", "feature", "contents", "personalization", "variation", "size_guide"}


def _alpha(im: Image.Image) -> bool:
    if im.mode not in ("RGBA", "LA", "PA"):
        return False
    return im.getchannel("A").getextrema()[0] < 250


def suggest(p: Product, filename: str, mime: str, data: bytes, taken: set[str]) -> dict[str, Any]:
    """-> {role, confidence (high|medium|low), why}"""
    name = filename.lower()
    if not mime.startswith("image/"):
        if p.business_model == "digital":
            return {"role": "file", "confidence": "high", "why": f"{mime.split('/')[-1].upper()} files are what buyers download"}
        return {"role": "ignore", "confidence": "low", "why": "Printed products need pictures, not documents"}
    for role, pat in WORDS:
        if re.search(pat, name):
            if role == "artwork" and p.business_model == "digital" and get_type(p.product_type).key == "planner":
                break
            return {"role": role, "confidence": "high", "why": f"The file name suggests a {LABEL[role].lower()}"}
    im = Image.open(io.BytesIO(data))
    t = get_type(p.product_type)
    big = min(im.size) >= 0.6 * min(t.width or 3000, t.height or 3000)
    needs_art = p.business_model == "pod" or t.key in ("wall_art", "invitation", "template")
    if needs_art and "artwork" not in taken and (_alpha(im) and t.transparent or big):
        return {"role": "artwork", "confidence": "medium", "why": "Large" + (" with a transparent background" if _alpha(im) else "") + ": probably the print file"}
    if im.height > im.width * 1.3:
        return {"role": "social", "confidence": "medium", "why": "Tall picture: suits Pinterest"}
    if "main" not in taken:
        return {"role": "main", "confidence": "medium", "why": "First picture without a clear name"}
    return {"role": "lifestyle", "confidence": "low", "why": "Could not tell what this picture shows"}


def _checks(p: Product, role: str, data: bytes, mime: str) -> list[dict[str, str]]:
    """Plain-language problems with one file for one role. Never alters the file."""
    out: list[dict[str, str]] = []
    if not mime.startswith("image/"):
        if len(data) > 20 * 1024 * 1024:
            out.append({"status": "fail", "message": "Etsy limits each download file to 20 MB."})
        return out
    im = Image.open(io.BytesIO(data))
    w, h = im.size
    if role == "artwork":
        t = get_type(p.product_type)
        v = imaging.validate_print(data, t, p.supplier_ref.get("print_spec"))
        for c in v["checks"]:
            if c["status"] != "pass":
                out.append({"status": c["status"], "message": f"{c['name']}: {c['message']}"})
        if v["status"] == "fail":
            out.append({"status": "fail", "message": f"Too small to print well. It needs {v['target'][0]} × {v['target'][1]} px. Ask ChatGPT for a larger "
                        "version or use an upscaler you trust; the app will not enlarge it and call it print-ready."})
    elif role in LISTING_ROLES:
        if min(w, h) < 1000:
            out.append({"status": "warn", "message": f"{w} × {h} px is small. Etsy recommends at least 2000 px on the shortest side."})
        elif min(w, h) < 2000:
            out.append({"status": "info", "message": f"{w} × {h} px. Etsy recommends 2000 px on the shortest side for zoom."})
    return out


def _pending(db: Session, p: Product) -> list[Asset]:
    return list(db.scalars(select(Asset).where(Asset.meta["pending_for"].astext == p.id).order_by(Asset.created_at)))


def _known_hashes(db: Session, p: Product) -> set[str]:
    rows = [i.asset.sha256 for i in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id))]
    rows += [f.asset.sha256 for f in db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id))]
    rows += [v.asset.sha256 for d in db.scalars(select(Design).where(Design.product_id == p.id)) for v in d.versions]
    rows += [a.sha256 for a in _pending(db, p)]
    return set(rows)


def _taken(db: Session, p: Product) -> set[str]:
    roles = {i.kind for i in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id))}
    if db.scalar(select(DesignVersion.id).join(Design, Design.id == DesignVersion.design_id).where(Design.product_id == p.id).limit(1)):
        roles.add("artwork")
    return roles | {a.meta.get("suggestion", {}).get("role") for a in _pending(db, p)}


def receive(db: Session, p: Product, files: list[tuple[str, bytes]], actor: str, ai_made: bool, rights: bool) -> dict[str, Any]:
    """Stores the originals, suggests a role for each, applies the certain ones."""
    if not rights:
        raise AppError("rights_required", "Confirm that you made these files (for example with ChatGPT) or may use them commercially")
    seen = _known_hashes(db, p)
    results: list[dict[str, Any]] = []
    for name, data in files:
        try:
            ext = name.lower().rsplit(".", 1)[-1]
            mime = validate_upload_image(data)[0] if ext in ("png", "jpg", "jpeg", "webp") or p.business_model != "digital" else validate_upload_file(data, name)
        except AppError as e:
            results.append({"filename": name, "status": "rejected", "message": e.message})
            continue
        sha = hashlib.sha256(data).hexdigest()
        if sha in seen:
            results.append({"filename": name, "status": "duplicate", "message": "This exact file is already uploaded"})
            continue
        seen.add(sha)
        s = suggest(p, name, mime, data, _taken(db, p))
        a = save_asset(db, data, name, mime, {"pending_for": p.id, "suggestion": s, "ai_made": ai_made, "rights_confirmed_by": actor, "original": True})
        problems = _checks(p, s["role"], data, mime)
        results.append({"filename": name, "asset_id": a.id, "status": "pending", **s, "problems": problems})
    audit(db, "intake", "upload", actor=actor, entity=p, summary=f"{len(files)} files", details={"ai_made": ai_made})
    applied = [r for r in results if r.get("status") == "pending" and r["confidence"] == "high"]
    for r in applied:
        r.update(apply(db, p, r["asset_id"], r["role"], actor))
    db.flush()
    return {"files": results, "pending": pending(db, p)}


def pending(db: Session, p: Product) -> list[dict[str, Any]]:
    out = []
    for a in _pending(db, p):
        s = a.meta.get("suggestion", {})
        out.append({"asset_id": a.id, "filename": a.filename, "mime": a.mime, "width": a.width, "height": a.height, **s,
                    "problems": _checks(p, s.get("role", ""), read_asset(a), a.mime)})
    return out


def apply(db: Session, p: Product, asset_id: str, role: str, actor: str) -> dict[str, Any]:
    """Turns one pending upload into artwork, a listing picture or a download file."""
    a = db.get(Asset, asset_id)
    if a is None or a.meta.get("pending_for") != p.id:
        raise AppError("not_pending", "This upload is not waiting for a decision")
    if role not in ROLES:
        raise AppError("bad_role", "Unknown file role")
    data, ai_made = read_asset(a), bool(a.meta.get("ai_made"))
    meta = {k: v for k, v in a.meta.items() if k != "pending_for"}
    a.meta = {**meta, "used_as": role}
    out: dict[str, Any] = {"status": "applied", "role": role, "label": LABEL[role]}
    if role == "ignore":
        out["status"] = "ignored"
    elif role == "artwork":
        d = db.scalar(select(Design).where(Design.product_id == p.id).order_by(Design.created_at.desc()).limit(1))
        if d is None:
            ps = creative.current(db, p)
            d = studio.create_design(db, p, "Production artwork", str(ps.brief.get("visual_concept", "")) if ps else "")
        if d.status == "approved":  # a new artwork replaces the approved one only after a new confirmation
            d.status, d.approved_version_id = "draft", None
        v = studio.upload_version(db, d, data, ai_made, f"Uploaded {a.filename}")
        v.params = {**v.params, "original_asset_id": a.id}
        out |= {"version": v.number, "print": v.validation.get("status"), "summary": v.validation.get("summary")}
    elif role == "file":
        if p.business_model != "digital":
            raise AppError("not_digital", "Only digital products have files buyers download")
        mime = validate_upload_file(data, a.filename)
        f = DigitalFile(product_id=p.id, asset_id=a.id, asset=a, label=a.filename, generator="upload", params={})
        a.mime = mime
        db.add(f)
    else:
        mime = a.mime
        if mime == "image/webp":  # Etsy listing photos: JPG, PNG or GIF. The original stays stored unchanged.
            im = imaging.open_image(data)
            data, mime = imaging.to_jpeg(im.convert("RGB"), 92), "image/jpeg"
        i = studio.add_image(db, p, data, role, LABEL[role], mime=mime, ai_used=ai_made, rights=True,
                             params={"original_asset_id": a.id, "uploaded": True})
        i.status = "draft" if role == "social" else "approved"  # social pictures are never sent to Etsy
        i.alt_text = alt_text(p, role)
        if role == "main":
            others = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.id != i.id).order_by(ProductImage.rank)))
            i.rank = 1
            for n, o in enumerate(others, 2):
                o.rank = n
        out["image_id"] = i.id
    audit(db, "intake", f"apply_{role}", actor=actor, entity=p, summary=a.filename)
    db.flush()
    studio.refresh_stage(db, p)
    return out


def alt_text(p: Product, role: str) -> str:
    t = get_type(p.product_type).label.lower()
    words = {"main": f"{p.name}, {t}", "mockup": f"Front view of the {p.name} {t}", "lifestyle": f"The {p.name} {t} in use",
             "closeup": f"Close-up of the {p.name} design", "contents": f"Pages and files included with {p.name}",
             "personalization": f"Personalization example for {p.name}", "variation": f"Available options for {p.name}",
             "size_guide": f"Size guide for {p.name}", "feature": f"Features of {p.name}", "social": p.name}
    return words.get(role, p.name)[:500]
