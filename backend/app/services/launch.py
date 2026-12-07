"""From a chosen idea to a published listing: automatic preparation, readiness checks, preview and one-click publish.

Coordinates existing services only (supplier ranking, finance, listings, compliance, studio, digital generators,
Etsy publishing). The owner's decisions stay explicit:

* choosing an idea starts preparation; nothing is approved by it;
* the owner supplies the pictures and describes their own creative contribution (never written by the app);
* publishing needs one confirmation of the exact content shown, bound to a fingerprint of that content.
"""
import hashlib
import json
import re
from decimal import Decimal
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import get_config
from ..core.errors import AppError, Blocked, ExternalError
from ..models import (
    Design,
    DesignVersion,
    DigitalFile,
    Listing,
    Opportunity,
    Product,
    ProductImage,
    Shop,
    SupplierItem,
    Workflow,
    utcnow,
)
from . import compliance, creative, finance, listings, opportunities, studio
from . import settings as S
from . import workflow as W
from .catalog import get_type
from .platform import audit, get_credential, notify

D = Decimal
LISTING_KINDS = ("main", "mockup", "lifestyle", "closeup", "feature", "contents", "personalization", "variation", "size_guide",
                 "illustration", "flat", "preview", "photo", "supplier_mockup", "template_mockup", "render")
CLOUD = ("anthropic", "openai", "gemini")


def main_listing(db: Session, p: Product) -> Listing | None:
    for st in (("published",), ("etsy_draft",), ("approved",), ("draft",)):
        li = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status.in_(st)).order_by(Listing.updated_at.desc()).limit(1))
        if li:
            return li
    return None


def artwork(db: Session, p: Product) -> DesignVersion | None:
    """The newest uploaded or generated artwork, approved or not."""
    return db.scalar(select(DesignVersion).join(Design, Design.id == DesignVersion.design_id).where(Design.product_id == p.id)
                     .order_by(DesignVersion.created_at.desc()).limit(1))


# ---- preparation steps ---------------------------------------------------------------------------
def _product(db: Session, wf: Workflow) -> Product:
    p = db.get(Product, wf.entity_id)
    if p is None:
        raise AppError("not_found", "The product no longer exists")
    return p


def _identity(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    o = db.get(Opportunity, p.opportunity_id) if p.opportunity_id else None
    t = get_type(p.product_type)
    meta = dict(p.meta)
    meta.setdefault("concept", o.concept if o else p.name)
    meta.setdefault("audience", o.audience if o else "")
    meta.setdefault("keywords", o.keywords if o else [])
    meta.setdefault("differentiation", o.differentiation if o else "")
    meta["positioning"] = meta.get("positioning") or (o.differentiation if o and o.differentiation else f"An original {t.label.lower()} built around one clear idea.")
    spec = {"type": t.label, "print_area_px": f"{t.width} × {t.height}" if t.width else "", "dpi": t.dpi, "transparent_background": t.transparent,
            "delivery": "Instant digital download" if p.business_model == "digital" else "Made to order by the print partner"}
    meta["specs"] = {**spec, **{k: v for k, v in (meta.get("specs") or {}).items() if k not in spec}}
    hay = f"{p.name} {meta.get('concept', '')} {' '.join(map(str, meta.get('keywords', [])))}".lower()
    if not p.personalization and re.search(r"personali[sz]|custom name|with name|\bname\b|monogram", hay):
        p.personalization = [{"question_text": "Name or text to print", "instructions": "Up to 20 characters, exactly as it should appear.",
                              "required": True, "max_allowed_characters": 20}]
        meta["personalization_suggested"] = True
    p.meta = meta
    return f"{t.label} for {meta.get('audience') or 'a general audience'}" + (", with personalization" if p.personalization else "")


def _supplier(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    if p.business_model == "digital":
        return "Skipped: digital products need no supplier"
    pref = S.load(db, S.Preferences)
    rows = opportunities.compare_suppliers(db, p.environment, p.product_type, pref.target_countries)
    if p.supplier_ref.get("offer_id") and not wf.params.get("reselect"):
        return f"Skipped: you already chose {p.supplier.title()}"
    usable = [r for r in rows if r["landed_cost"] is not None and r["in_stock"] is not False]
    if not usable:
        p.meta = {**p.meta, "supplier_choice": {"ok": False, "why": "No supplier offer with a known cost is saved for this product type. Connect "
                                                          "Printify or Printful in Settings, or add an offer on the Suppliers page."}}
        return "No supplier offer with a known cost was found"
    best = usable[0]
    item = db.get(SupplierItem, best["id"])
    p.supplier = item.provider
    p.supplier_ref = {**p.supplier_ref, "offer_id": item.id, "print_spec": item.specs.get("print_spec") or p.supplier_ref.get("print_spec")}
    p.production_cost = finance.convert(db, item.production_cost, item.currency, p.currency)
    p.shipping_cost = finance.convert(db, item.shipping_cost, item.currency, p.currency)
    p.cost_nature = "actual" if item.nature == "observed" else "estimated"
    p.cost_source = f"{item.provider} {item.print_provider} {item.title} {item.variant}".strip()[:200]
    why = [f"lowest landed cost {best['landed_cost']} {best['landed_currency']}" if best["parts"].get("cost") == 100 else f"landed cost {best['landed_cost']} {best['landed_currency']}"]
    if item.delivery_days_max:
        why.append(f"delivers in {item.delivery_days_min or '?'}-{item.delivery_days_max} days")
    if best["unknown"]:
        why.append("unknown: " + ", ".join(best["unknown"]))
    p.meta = {**p.meta, "supplier_choice": jsonable_encoder({"ok": True, "provider": item.provider, "title": item.title, "why": "; ".join(why),
                                            "alternatives": [{"id": r["id"], "provider": r["provider"], "title": r["title"], "landed_cost": r["landed_cost"],
                                                              "score": r["score"]} for r in rows[:5]], "nature": item.nature})}
    return f"{item.provider.title()}: {'; '.join(why)}"


def _pricing(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    o = db.get(Opportunity, p.opportunity_id) if p.opportunity_id else None
    basis = p.meta.get("price_basis", "")
    if p.price is None and o and o.inputs.get("price") and not o.inputs.get("price_circular"):
        p.price, basis = D(o.inputs["price"]), o.inputs.get("price_source", "Market price")
    rec = listings.price_recommendation(db, p)
    if p.price is None and rec.get("for_target_margin"):
        p.price, basis = rec["for_target_margin"], "Price for your target margin. No market price was available, so check it against similar items."
    p.meta = {**p.meta, "price_basis": basis or p.meta.get("price_basis") or "Set by you", "pricing": jsonable_encoder(listings.price_recommendation(db, p))}
    if p.price is None:
        return "No price could be worked out yet: costs are unknown"
    c = p.meta["pricing"].get("current") or {}
    return f"{p.price} {p.currency}, profit {c.get('contribution_profit', '?')} ({c.get('margin_percent', '?')}%)"


def _deliverable(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    if p.business_model != "digital":
        return "Skipped: printed products have no download file"
    if db.scalar(select(DigitalFile.id).where(DigitalFile.product_id == p.id).limit(1)):
        return "Skipped: files already attached"
    t = get_type(p.product_type)
    hay = f"{p.name} {' '.join(map(str, p.meta.get('keywords', [])))}".lower()
    if t.key == "planner" or "planner" in hay:
        fs = studio.generate_file(db, p, "planner", {"title": p.name[:60], "year": utcnow().year + (1 if utcnow().month >= 10 else 0)})
    elif "budget" in hay or "spreadsheet" in hay:
        fs = studio.generate_file(db, p, "budget", {"title": p.name[:60]})
    else:
        return "Skipped: made from your artwork once you upload it"
    return f"Made {', '.join(f.label for f in fs)}"


def _taxonomy(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    if p.meta.get("taxonomy_id"):
        return "Skipped: already set"
    if not get_credential(db, "etsy"):
        return "Skipped: chosen automatically once Etsy is connected"
    from .etsy.client import taxonomy
    path = get_type(p.product_type).etsy_category
    leaf = path.split(">")[-1].strip()
    hits = [h for h in taxonomy(db, leaf) if h["path"].lower().endswith(leaf.lower())] or taxonomy(db, leaf)
    if not hits:
        return f"No Etsy category matched “{leaf}”; choose it in the listing"
    p.meta = {**p.meta, "taxonomy_id": hits[0]["id"], "taxonomy_path": hits[0]["path"]}
    return hits[0]["path"]


def _listing(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    if main_listing(db, p):
        sync_listing(db, p)
        return "Skipped: listing already written"
    from .ai import router
    cloud = router.ai_on(db)
    note = ""
    try:
        made = listings.generate(db, p, 1, use_ai=cloud, confirmed=bool(wf.params.get("confirmed")))
    except AppError as e:
        if e.code == "draft_limit":
            raise
        if not cloud:
            raise
        made, note = listings.generate(db, p, 1, use_ai=False), f" (AI unavailable: {e.message})"
    li = made[0]
    li.faqs = li.faqs or default_faqs(p)
    listings.rescore(db, li, p)
    sync_listing(db, p)
    return f"“{li.title[:70]}” written {'by AI' if li.origin == 'ai' else 'from your facts'}{note}"


def default_faqs(p: Product) -> list[dict[str, str]]:
    """Only answers that follow from recorded facts."""
    out = []
    if p.business_model == "digital":
        out.append({"q": "Will I receive a physical item?", "a": "No. This is a digital download; nothing is shipped."})
        out.append({"q": "When can I download it?", "a": "The files are ready to download as soon as your payment is confirmed."})
    if p.personalization:
        out.append({"q": "How do I add my personalization?", "a": "Type it in the personalization box before adding the item to your basket."})
    out.append({"q": "Can I ask a question before ordering?", "a": "Yes, please send me a message and I will reply as soon as I can."})
    return out


def _prompts(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    if creative.current(db, p) and not wf.params.get("regenerate"):
        return "Skipped: prompts already made"
    ps = creative.generate(db, p, str(wf.params.get("direction", "")), wf.started_by)
    return f"{len(ps.prompts)} image prompts and a master prompt (version {ps.version})"


def _marketing(db: Session, wf: Workflow) -> str:
    from ..models import Campaign, ContentItem
    from . import engagement
    p = _product(db, wf)
    if db.scalar(select(ContentItem.id).where(ContentItem.product_id == p.id).limit(1)):
        return "Skipped: already made"
    c = Campaign(name=f"Launch: {p.name}"[:160], kind="launch", brief=f"Introduce {p.name}", metrics={}, status="draft")
    db.add(c)
    db.flush()
    from .ai import router
    cloud = router.ai_on(db)
    chans = ["pinterest", "instagram", "facebook", "tiktok", "video_script"]
    try:
        items = engagement.generate_content(db, c, [p.id], chans, use_ai=cloud)
    except AppError:
        items = engagement.generate_content(db, c, [p.id], chans, use_ai=False)
    for i in items:
        i.product_id = p.id
    p.meta = {**p.meta, "marketing_campaign": c.id, "hooks": hooks(p)}
    return f"{len(items)} posts and a video idea"


def hooks(p: Product) -> list[str]:
    a = str(p.meta.get("audience") or "").strip().rstrip(".")
    t = get_type(p.product_type).label.lower()
    out = [f"Made for {a.lower()}." if a else f"An original {t}.", f"The {t} you will not find everywhere.", "Designed by me, made to order."
           if p.business_model == "pod" else "Download it today, use it tonight."]
    return out


def _check(db: Session, wf: Workflow) -> str:
    p = _product(db, wf)
    r = readiness(db, p)
    wf.result = {**wf.result, "readiness": r["status"]}
    if r["status"] == "ready":
        notify(db, "Ready to publish", p.name, "success", f"/products/{p.id}?tab=publish", f"ready-{p.id}")
    return {"ready": "Ready to publish", "action": f"{r['counts']['action']} thing(s) need you", "blocked": "Blocked"}[r["status"]]


W.flow("prepare", [W.Step("identity", "Product details", _identity), W.Step("supplier", "Choosing the supplier", _supplier),
                   W.Step("pricing", "Working out price and profit", _pricing), W.Step("deliverable", "Making the download files", _deliverable),
                   W.Step("taxonomy", "Choosing the Etsy category", _taxonomy, optional=True), W.Step("listing", "Writing title, description and tags", _listing),
                   W.Step("prompts", "Writing the ChatGPT image prompts", _prompts), W.Step("marketing", "Preparing social media posts", _marketing, optional=True),
                   W.Step("check", "Checking everything", _check)])


def create_from_idea(db: Session, o: Opportunity, actor: str, reason: str = "", acknowledge_weak: bool = False) -> tuple[Product, Workflow]:
    """Create This Product: approves the idea (its gates still apply) and starts preparing everything."""
    if o.status == "approved":
        p = db.scalar(select(Product).where(Product.opportunity_id == o.id).limit(1))
        if p is None:
            raise AppError("already_approved", "This idea already became a product")
    else:
        p = opportunities.decide(db, o, "approved", actor, reason, acknowledge_weak=acknowledge_weak)
    db.commit()
    return p, W.start(db, "prepare", entity_id=p.id, entity_type="products", actor=actor, environment=p.environment)


def prepare(db: Session, p: Product, actor: str, **params: Any) -> Workflow:
    return W.start(db, "prepare", entity_id=p.id, entity_type="products", actor=actor, params=params, environment=p.environment)


def sync_listing(db: Session, p: Product) -> None:
    """Keeps an unapproved listing in step with the product: price, category, partner, disclosure. Facts only."""
    li = main_listing(db, p)
    if li is None or li.status not in ("draft", "rejected"):
        return
    _, ai_used = compliance.media_rules(db, p)
    if ai_used is False:
        ai_used = any(v.ai_used for d in db.scalars(select(Design).where(Design.product_id == p.id)) for v in d.versions)
    vals: dict[str, Any] = {}
    if p.price is not None and li.price != p.price:
        vals["price"] = p.price
    if p.meta.get("taxonomy_id") and not li.taxonomy_id:
        vals["taxonomy_id"] = p.meta["taxonomy_id"]
    if ai_used and not li.ai_disclosure.strip():
        vals["ai_disclosure"] = listings.AI_DISCLOSURE
    if p.business_model == "pod" and p.supplier and not li.production_partner.get("name"):
        vals["production_partner"] = p.meta.get("production_partner") or {"name": p.supplier.title(), "about": "Prints and ships my original designs to order."}
    if p.personalization != li.personalization:
        vals["personalization"] = p.personalization
    for k, v in vals.items():
        setattr(li, k, v)
    if vals:
        listings.rescore(db, li, p)


# ---- readiness -----------------------------------------------------------------------------------
def _item(key: str, label: str, status: str, message: str, fix: dict | None = None) -> dict[str, Any]:
    return {"key": key, "label": label, "status": status, "message": message, "fix": fix}


FIX = {  # rule code -> where the owner fixes it
    "title_missing": "info", "title_length": "info", "title_symbol": "info", "title_chars": "info", "keyword_stuffing": "info",
    "tag_count": "info", "tag_length": "info", "tag_chars": "info", "tag_duplicate": "info", "description_short": "info",
    "price_missing": "info", "images_missing": "upload", "image_rights": "upload", "image_small": "upload", "simulated_image": "upload",
    "illustrative_only": "upload", "files_missing": "upload", "print_quality": "upload", "simulated_design": "upload", "taxonomy_missing": "info",
    "production_partner": "info", "ai_disclosure": "info", "personalization_text": "info", "digital_preview": "upload"}


# Problems the owner cannot fix by supplying something: the content itself must change.
HARD = {code for _, _, code, _ in compliance.PROHIBITED} | {"ai_instructions", "dropship_finished_goods", "simulated_design", "simulated_image"}


def readiness(db: Session, p: Product) -> dict[str, Any]:
    """Every check in plain words: ready, action required or blocked, each with where to fix it."""
    items: list[dict[str, Any]] = []
    li = main_listing(db, p)
    art = artwork(db, p)
    t = get_type(p.product_type)
    pod, digital = p.business_model == "pod", p.business_model == "digital"
    needs_art = pod or t.key in ("wall_art", "invitation", "template")
    auto = S.load(db, S.Automation)
    if auto.emergency_stop:
        items.append(_item("stop", "Emergency stop", "blocked", "The emergency stop is on. Nothing can be sent to Etsy until you resume.",
                           {"label": "Open automations", "href": "/automations"}))
    if p.environment == "live" and (not get_config().allow_live_actions or not auto.live_actions_enabled):
        items.append(_item("live", "Real shop actions", "action", "Real Etsy actions are switched off. Turn them on in Automations when you are ready.",
                           {"label": "Open automations", "href": "/automations"}))
    if p.environment == "live" and not db.scalar(select(Shop.id).where(Shop.environment == "live").limit(1)):
        items.append(_item("shop", "Etsy shop", "action", "Connect your Etsy shop.", {"label": "Connect", "href": "/settings?tab=etsy"}))
    # pictures and files
    if needs_art:
        if art is None:
            items.append(_item("artwork", "Production artwork", "action", "Upload the artwork from ChatGPT (image 1 of the prompts).", {"label": "Upload", "tab": "upload"}))
        else:
            v = art.validation or {}
            st = v.get("status")
            msg = "Passes the print checks" if st == "pass" else v.get("summary", "")
            transparent_missing = any(c["name"] == "Transparency" and c["status"] != "pass" for c in v.get("checks", [])) and t.transparent
            items.append(_item("artwork", "Production artwork", "ok" if st == "pass" else "action" if st == "fail" or transparent_missing else "warn",
                               msg if st != "fail" else f"Not print-ready: {msg}. Upload a larger version; the app will not enlarge it for you.",
                               {"label": "Remove background", "action": "remove_background", "version_id": art.id} if transparent_missing else
                               {"label": "Upload a new version", "tab": "upload"} if st != "pass" else None))
            if art.simulated and p.environment == "live":
                items.append(_item("artwork_sim", "Production artwork", "blocked", "This artwork is a practice placeholder and cannot be sold."))
    if digital:
        n = db.scalar(select(func.count()).select_from(DigitalFile).where(DigitalFile.product_id == p.id)) or 0
        if n == 0:
            items.append(_item("files", "Files buyers download", "action", "Buyers must receive the real product, not only pictures. Upload the files or let the app "
                               "make them from your artwork.", {"label": "Make files from artwork", "action": "make_files"} if art else {"label": "Upload", "tab": "upload"}))
        else:
            items.append(_item("files", "Files buyers download", "ok", f"{n} file{'s' if n > 1 else ''} attached"))
    imgs = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status == "approved").order_by(ProductImage.rank)))
    listing_imgs = [i for i in imgs if i.kind in LISTING_KINDS]
    if not listing_imgs:
        items.append(_item("images", "Listing pictures", "action", "Upload at least the main listing picture.", {"label": "Upload", "tab": "upload"}))
    else:
        small = [i for i in listing_imgs if min(i.asset.width or 0, i.asset.height or 0) < 1000]
        items.append(_item("images", "Listing pictures", "warn" if small else "ok",
                           f"{len(listing_imgs)} picture{'s' if len(listing_imgs) > 1 else ''}" + (f"; {len(small)} under 1000 px" if small else "")))
    # supplier
    if pod:
        ch = p.meta.get("supplier_choice") or {}
        if not p.supplier or not p.supplier_ref.get("offer_id"):
            items.append(_item("supplier", "Who prints and ships it", "action", ch.get("why") or "Choose a supplier offer so the product can be made.",
                               {"label": "Open suppliers", "href": "/suppliers"}))
        elif p.environment == "live" and p.supplier in ("printful", "gelato") and not p.supplier_ref.get("product_id"):
            items.append(_item("supplier", "Who prints and ships it", "action", f"{p.supplier.title()} cannot receive artwork through its API from this app. Create the "
                               "product in its dashboard, then enter its product or sync variant id here.", {"label": "Enter the id", "action": "supplier_ref"}))
        elif p.environment == "live" and not get_credential(db, p.supplier):
            items.append(_item("supplier", "Who prints and ships it", "action", f"Connect {p.supplier.title()} so the product can be created there.",
                               {"label": "Connect", "href": "/settings?tab=suppliers"}))
        else:
            items.append(_item("supplier", "Who prints and ships it", "ok", f"{p.supplier.title()}" + (f": {ch['why']}" if ch.get("why") else "")))
    # money
    rec = None
    try:
        rec = listings.price_recommendation(db, p)
    except AppError as e:
        items.append(_item("profit", "Price and profit", "action", e.message, {"label": "Get exchange rate", "action": "fx"} if e.code.startswith("fx") else None))
    if rec is not None:
        pref = S.load(db, S.Preferences)
        cur = rec.get("current")
        if p.price is None or not cur:
            items.append(_item("profit", "Price and profit", "action", "No price yet. Production and shipping costs are needed first.", {"label": "Set price", "tab": "info"}))
        else:
            profit, margin = D(str(cur["contribution_profit"])), D(str(cur["margin_percent"]))
            ok = profit >= pref.min_profit and margin >= pref.min_margin_percent
            fix = {"label": f"Use {rec['for_minimum_margin']} {p.currency}", "action": "price", "price": str(rec["for_minimum_margin"])} if not ok and rec.get("for_minimum_margin") else None
            items.append(_item("profit", "Price and profit", "ok" if ok else "action",
                               f"{p.price:.2f} {p.currency}: about {profit:.2f} {p.currency} profit per sale ({margin:.1f}%)" + ("" if ok else
                               f", below your minimum of {pref.min_profit:.2f} {p.currency} and {pref.min_margin_percent}%"), fix))
            if p.cost_nature != "actual" and pod:
                items.append(_item("costs", "Supplier costs", "warn", f"Costs are estimates ({p.cost_source or 'source unknown'}). Check them with the supplier."))
    # listing rules
    if li is None:
        items.append(_item("listing", "Listing text", "action", "The listing has not been written yet.", {"label": "Prepare it", "action": "prepare"}))
    else:
        findings = compliance.collect(db, p, li)
        pending_contribution = False
        for f in findings:
            if f.code in ("design_missing", "human_contribution") and (art is not None or digital):
                pending_contribution = True
                continue
            if f.code in ("design_missing", "files_missing", "images_missing") or f.severity == "info":
                continue
            if f.code == "taxonomy_missing" and p.environment == "simulation":
                continue
            hard = f.code.startswith("ip_") or f.code in HARD
            status = "blocked" if f.severity == "block" and hard else "action" if f.severity == "block" else "warn"
            tab = FIX.get(f.code, "info")
            items.append(_item(f.code, "Etsy rules", status, f.message + (f" ({f.evidence})" if f.evidence else ""), {"label": "Fix it", "tab": tab}))
        if not any(i["label"] == "Etsy rules" and i["status"] != "warn" for i in items):
            items.append(_item("rules", "Etsy rules", "ok", f"Title, {len(li.tags)} tags, description, disclosures and policy checks pass"))
        approved = li.approved_hash and li.approved_hash == compliance.state_hash(db, p, li)
        if li.status == "published":
            items.append(_item("published", "On Etsy", "ok", "Published"))
        elif pending_contribution or not approved:
            items.append(_item("contribution", "Your confirmation", "confirm", "Describe what you decided or changed yourself, then confirm the final listing.",
                               {"label": "Review and publish", "tab": "publish"}))
    order = {"blocked": 0, "action": 1, "confirm": 2, "warn": 3, "ok": 4}
    items.sort(key=lambda x: order[x["status"]])
    counts = {k: sum(1 for i in items if i["status"] == k) for k in order}
    status = "blocked" if counts["blocked"] else "action" if counts["action"] else "ready"
    return {"status": status, "items": items, "counts": counts, "label": {"ready": "Ready to publish", "action": "Action required", "blocked": "Blocked"}[status]}


# ---- preview, confirmation, publishing -----------------------------------------------------------
def preview_hash(db: Session, p: Product, li: Listing) -> str:
    """Fingerprint of exactly what the owner sees in the final preview."""
    imgs = [(i.asset_id, i.rank, i.alt_text) for i in db.scalars(select(ProductImage).where(
        ProductImage.product_id == p.id, ProductImage.status == "approved").order_by(ProductImage.rank, ProductImage.id))]
    art = artwork(db, p)
    files = sorted(f.asset_id for f in db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id)))
    body = [li.title, listings.full_description(li), li.tags, li.materials, f"{li.price:.2f}" if li.price is not None else None, li.currency,
            li.quantity, li.taxonomy_id, li.personalization, li.variations, li.production_partner, li.ai_disclosure, li.shipping_info,
            imgs, art.id if art else None, files, p.supplier, p.supplier_ref.get("offer_id")]
    return hashlib.sha256(json.dumps(body, default=str, sort_keys=True).encode()).hexdigest()


def preview(db: Session, p: Product) -> dict[str, Any]:
    li = main_listing(db, p)
    if li is None:
        raise AppError("no_listing", "The listing has not been written yet")
    sync_listing(db, p)
    r = readiness(db, p)
    imgs = [{"id": i.id, "asset_id": i.asset_id, "kind": i.kind, "alt": i.alt_text, "rank": i.rank} for i in db.scalars(
        select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status == "approved").order_by(ProductImage.rank)) if i.kind in LISTING_KINDS]
    rec = None
    try:
        rec = listings.price_recommendation(db, p)
    except AppError:
        pass
    fee = None
    rule = finance.active_rules(db, S.load(db, S.General).seller_country, utcnow().date()).get("listing")
    if rule:
        try:
            fee = {"amount": finance.convert(db, rule.fixed_amount, rule.fixed_currency, p.currency).quantize(D("0.01")), "currency": p.currency, "label": rule.label}
        except AppError:
            fee = {"amount": rule.fixed_amount.quantize(D("0.01")), "currency": rule.fixed_currency, "label": rule.label}
    warnings = [f.model_dump() for f in compliance.collect(db, p, li) if f.severity == "review"
                and not (f.code == "taxonomy_missing" and p.environment == "simulation")]
    d = db.scalar(select(Design).where(Design.product_id == p.id).order_by(Design.created_at.desc()).limit(1))
    contribution = (d.human_contribution if d else "") or str(p.meta.get("human_contribution", ""))
    return jsonable_encoder({
        "environment": p.environment, "listing_id": li.id, "status": li.status, "title": li.title, "description": listings.full_description(li),
        "tags": li.tags, "materials": li.materials, "price": li.price, "currency": li.currency, "quantity": li.quantity, "category": li.category,
        "taxonomy_id": li.taxonomy_id, "personalization": li.personalization, "variations": li.variations, "shipping": li.shipping_info,
        "production_partner": li.production_partner, "ai_disclosure": li.ai_disclosure, "images": imgs,
        "files": [{"id": f.id, "name": f.asset.filename, "size": f.asset.size} for f in db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id))],
        "money": rec.get("current") if rec else None, "break_even": rec.get("break_even") if rec else None, "listing_fee": fee,
        "commitments": [x for x in [f"Etsy listing fee: {fee['amount']} {fee['currency']} (charged by Etsy when published)" if fee else None,
                                    f"{p.supplier.title()} product created, unpublished (no charge until an order)" if p.business_model == "pod" and p.supplier else None] if x],
        "publication_cost": {"amount": fee["amount"] if fee else None, "currency": fee["currency"] if fee else p.currency,
                             "items": [fee["label"]] if fee else [], "auto_renew": False,
                             "note": "Charged by Etsy when the listing goes live. Automatic renewal is off: an expired listing is renewed only if you choose to."},
        "after_sale": after_sale(db, p), "free_mode": _free(db), "capital_check": _capital_check(db, p),
        "readiness": r, "warnings": warnings, "contribution": contribution, "min_contribution": compliance.MIN_CONTRIBUTION,
        "hash": preview_hash(db, p, li), "etsy_listing_id": li.etsy_listing_id, "etsy_url": p.meta.get("etsy_url"),
        "disclaimer": compliance.DISCLAIMER})


def _capital_check(db: Session, p: Product) -> dict[str, Any]:
    from ..models import Commitment
    from . import business, capital
    fee = listing_fee_base(db)
    pos = capital.position(db, p.environment)
    li = main_listing(db, p)
    held = li is not None and db.scalar(select(Commitment.id).where(Commitment.environment == p.environment, Commitment.key == f"listing_fee:{li.id}",
                                                                     Commitment.state.in_(capital.OPEN))) is not None
    why = [] if held else capital.check_spend(db, p.environment, "listing", fee, pos) if fee is not None else ["The listing fee is unknown"]
    if p.environment == "live" and business.development(db):
        why = [business.REASON, *why]
    b = next(x for x in pos["budgets"] if x["key"] == "listing")
    return {"ok": not why, "reasons": why, "listing_budget_left": b["remaining"], "spendable": pos["spendable"], "currency": pos["currency"],
            "capital_status": pos["capital_status"], "fee_held": held, "mode": business.mode(db)}


def listing_fee_base(db: Session) -> D | None:
    """Etsy's listing fee in the reporting currency, or None when no fee rule is recorded."""
    g = S.load(db, S.General)
    rule = finance.active_rules(db, g.seller_country, utcnow().date()).get("listing")
    if not rule or not rule.fixed_amount:
        return None
    try:
        return finance.convert(db, rule.fixed_amount, rule.fixed_currency, g.reporting_currency)
    except AppError:
        return rule.fixed_amount if rule.fixed_currency == g.reporting_currency else None


def _free(db: Session) -> bool:
    from . import costs
    return costs.free_mode(db)


def after_sale(db: Session, p: Product) -> list[str]:
    """Charges that follow a sale. Shown so Free Mode never hides real business expenses."""
    g = S.load(db, S.General)
    out = []
    for r in finance.active_rules(db, g.seller_country, utcnow().date()).values():
        if r.code in ("listing",) or not r.enabled:
            continue
        part = " + ".join(x for x in (f"{r.percent}%" if r.percent else "", f"{r.fixed_amount} {r.fixed_currency}" if r.fixed_amount else "") if x)
        out.append(f"{r.label}: {part or 'see Etsy'}{'' if r.verification == 'official' else ' (not confirmed by Etsy)'}")
    out.append("Etsy Offsite Ads: 15% of an order Etsy attributes to its ads; you may opt out while your shop sells under US$10,000 a year.")
    if p.business_model == "pod":
        out.append(f"{(p.supplier or 'Supplier').title()}: production and shipping for each order, paid before Etsy pays you.")
    out.append("Refunds you choose to give, and any tax Etsy collects on its fees where that applies.")
    return out


def confirm(db: Session, p: Product, *, hash_: str, contribution: str, acknowledge: bool, actor: str) -> Workflow:
    """The owner confirms the exact content shown. Approves it, then publishes in the background."""
    li = main_listing(db, p)
    if li is None:
        raise AppError("no_listing", "The listing has not been written yet")
    if li.status == "published":
        raise AppError("already_published", "This product is already on Etsy")
    if wf := W.active(db, "publish", p.id):
        return wf
    sync_listing(db, p)
    if preview_hash(db, p, li) != hash_:
        raise Blocked("changed_since_preview", "Something changed after you opened the preview. Look at it again, then confirm.")
    r = readiness(db, p)
    stop = [i for i in r["items"] if i["status"] in ("blocked", "action")]
    if stop:
        raise Blocked("not_ready", "Not ready yet: " + "; ".join(i["message"] for i in stop[:3]), stop)
    from . import capital
    fee = listing_fee_base(db)
    if fee is None:  # an unknown fee is never treated as zero
        raise Blocked("fee_unknown", "Etsy's listing fee is not recorded for your country, so the cost of publishing is unknown. Add it in Finance & Risk > Fees.")
    # Holds the fee against the listing budget and the reserve until Etsy confirms the publication (idempotent per listing).
    capital.reserve(db, p.environment, key=f"listing_fee:{li.id}", budget="listing", amount=fee, operation="etsy.publish",
                    what=f"Listing fee for “{li.title[:80]}”", actor=actor, entity=li)
    contribution = contribution.strip()
    art = artwork(db, p)
    if li.approved_hash != compliance.state_hash(db, p, li) or li.status not in ("approved", "etsy_draft"):
        if len(contribution) < compliance.MIN_CONTRIBUTION:
            raise AppError("human_contribution", f"Describe your own creative contribution in at least {compliance.MIN_CONTRIBUTION} characters. "
                           "For example what you chose, changed or directed. The app never writes this for you.")
        if art is not None:
            d = db.get(Design, art.design_id)
            if d.status != "approved" or d.approved_version_id != art.id or d.human_contribution != contribution:
                studio.decide_design(db, d, "approved", art.id, contribution, actor)
        if p.business_model == "digital":
            p.meta = {**p.meta, "human_contribution": contribution}
        db.flush()
        sync_listing(db, p)
        listings.approve(db, li, actor, acknowledge)
    audit(db, "publish", "confirmed", actor=actor, entity=li, summary=li.title, details={"preview_hash": hash_, "environment": p.environment})
    db.commit()
    return W.start(db, "publish", entity_id=p.id, entity_type="products", actor=actor, environment=p.environment,
                   params={"listing_id": li.id, "approved_hash": li.approved_hash})


def _li(db: Session, wf: Workflow) -> tuple[Product, Listing]:
    p = _product(db, wf)
    li = db.get(Listing, wf.params["listing_id"])
    if li is None:
        raise AppError("not_found", "The listing no longer exists")
    return p, li


def _p_verify(db: Session, wf: Workflow) -> str:
    p, li = _li(db, wf)
    if li.status == "published":
        return "Skipped: already published"
    listings.assert_publishable(db, li)  # content changed after confirmation -> stops and asks again
    if li.approved_hash != wf.params.get("approved_hash"):
        raise Blocked("changed_since_approval", "The listing was approved again with different content. Review and confirm it again.")
    if p.environment == "live":
        from .etsy import publishing
        if problems := publishing.preflight(db, li, publishing.pick_shop(db, "live")):
            raise Blocked("preflight", "Etsy needs: " + "; ".join(problems), problems)
    return "Content matches what you confirmed"


def _p_supplier(db: Session, wf: Workflow) -> str:
    p, li = _li(db, wf)
    if p.business_model != "pod":
        return "Skipped: no supplier product needed"
    if p.supplier_ref.get("product_id"):
        return f"Skipped: {p.supplier.title()} product {p.supplier_ref['product_id']} already exists"
    item = db.get(SupplierItem, p.supplier_ref.get("offer_id") or "")
    if item is None:
        raise Blocked("supplier_missing", "Choose a supplier offer first. A printed product cannot be published without a way to make it.")
    from .suppliers.products import create_supplier_product
    try:
        p = create_supplier_product(db, p, item, [], wf.started_by)
    except AppError as e:
        if e.code == "manual_step":
            raise Blocked("manual_step", f"{item.provider.title()} needs one step by hand: {e.message}") from e
        raise
    return f"{p.supplier.title()} product {p.supplier_ref.get('product_id')} created (unpublished)"


def _p_draft(db: Session, wf: Workflow) -> str:
    from .etsy import publishing
    p, li = _li(db, wf)
    if li.status == "published" or (li.etsy_listing_id and li.etsy_state.get("complete")):
        return f"Skipped: Etsy draft {li.etsy_listing_id} already exists"
    li = publishing.create_draft(db, li, wf.started_by)  # resumes a half-finished draft instead of creating another
    return f"Etsy draft {li.etsy_listing_id} with pictures" + (" and files" if li.listing_type == "download" else "")


def _p_publish(db: Session, wf: Workflow) -> str:
    from . import capital
    from .etsy import publishing
    p, li = _li(db, wf)
    if li.status == "published":
        return "Skipped: already published"
    key, env = f"listing_fee:{li.id}", p.environment
    fee = listing_fee_base(db)
    if fee is None:
        raise Blocked("fee_unknown", "Etsy's listing fee is not recorded, so the cost of publishing is unknown.")
    c = capital.reserve(db, env, key=key, budget="listing", amount=fee, operation="etsy.publish", what=f"Listing fee for “{li.title[:80]}”",
                        actor=wf.started_by, entity=li)  # returns the hold made at confirmation; re-checks the policy after a release
    if c.state == "unknown":
        raise Blocked("charge_unknown", "A previous publication attempt has an unknown outcome. Check Etsy, then resolve it in Finance & Risk.")
    capital.mark(db, env, key, "committed", wf.started_by, "publishing")
    db.commit()
    lid = li.id
    try:
        publishing.publish(db, li, wf.started_by, confirm=True)
    except Exception as e:
        db.rollback()
        ambiguous = not isinstance(e, AppError) or (isinstance(e, ExternalError) and e.ambiguous) or (isinstance(e, Blocked) and e.code == "duplicate_operation")
        capital.mark(db, env, key, "unknown" if ambiguous else "released", wf.started_by, str(e)[:200])
        db.commit()
        raise
    li = db.get(Listing, lid)
    finance.post(db, environment=env, category="fee_listing", amount=-fee, currency=S.load(db, S.General).reporting_currency, occurred_at=utcnow(),
                 nature="simulated" if env == "simulation" else "estimated", source="fee_engine", external_ref=key, product_id=p.id,
                 description="Etsy listing fee (replaced by Etsy's statement when imported)")
    capital.mark(db, env, key, "settled", wf.started_by, "published")
    return "Published"


def _p_check(db: Session, wf: Workflow) -> str:
    from .etsy import publishing
    from .etsy.client import EtsyClient
    p, li = _li(db, wf)
    if p.environment == "simulation":
        p.meta = {**p.meta, "published_at": utcnow().isoformat(), "etsy_url": None}
        return "Practice mode: published on the local stand-in, not on Etsy"
    state = EtsyClient(db, publishing.pick_shop(db, "live")).get_listing(li.etsy_listing_id).get("state")
    li.etsy_state = {**li.etsy_state, "verified_state": state, "verified_at": utcnow().isoformat()}
    if state != "active":
        raise Blocked("not_active", f"Etsy reports this listing as “{state}”, not active. Open it in Shop Manager to see what Etsy still needs.")
    url = f"https://www.etsy.com/listing/{li.etsy_listing_id}"
    p.meta = {**p.meta, "published_at": utcnow().isoformat(), "etsy_url": url}
    return url


def _p_done(db: Session, wf: Workflow) -> str:
    p, li = _li(db, wf)
    studio.refresh_stage(db, p)
    wf.result = {**wf.result, "etsy_listing_id": li.etsy_listing_id, "etsy_url": p.meta.get("etsy_url")}
    audit(db, "publish", "finished", actor=wf.started_by, entity=li, summary=li.title, details={"etsy_listing_id": li.etsy_listing_id, "environment": p.environment})
    notify(db, "Published", p.name, "success", f"/products/{p.id}?tab=publish", f"published-{p.id}")
    return "Saved"


W.flow("publish", [W.Step("verify", "Checking it matches what you confirmed", _p_verify), W.Step("supplier", "Creating the product at the supplier", _p_supplier),
                   W.Step("draft", "Creating the Etsy draft and uploading pictures", _p_draft), W.Step("publish", "Publishing on Etsy", _p_publish),
                   W.Step("check", "Checking it is live", _p_check), W.Step("record", "Saving the result", _p_done)])
