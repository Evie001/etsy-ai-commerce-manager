"""Deterministic compliance rules plus an optional AI second look.

This is a screening aid. It never represents legal clearance, and the UI repeats that wherever a verdict is shown.
Policy basis (checked 2026-11-24): Etsy Creativity Standards, the Oct 22 2026 AI/listing-photo update and its
Nov 7 2026 revision. Etsy's own pages refuse automated reading, so the update was read through trade press;
see docs/RESEARCH.md for sources and confidence.
"""
import re
import unicodedata
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    ComplianceReport,
    Design,
    DesignVersion,
    DigitalFile,
    IpTerm,
    Listing,
    Product,
    ProductImage,
)
from .ai import router

DISCLAIMER = ("Automated screening only. It is not legal advice and does not establish that a design or listing is "
              "free of intellectual property claims.")
MIN_CONTRIBUTION = 40  # characters describing what the human actually contributed

PROHIBITED = [
    (r"\b(prompt (pack|bundle|collection)|ai prompts?|midjourney prompts?|chatgpt prompts?)\b", "block", "prompt_bundle",
     "Etsy prohibits selling AI prompt bundles."),
    (r"\b(resell rights|plr|private label rights|master resell)\b", "block", "reselling",
     "Resale-rights products are not original work and fall outside Etsy's creativity standards."),
    (r"\b(replica|dupe|knock ?off|inspired by (the )?(brand|designer))\b", "block", "counterfeit",
     "Language that suggests counterfeit or brand-derived goods."),
    (r"\b(cures?|heals?|treats? (anxiety|depression|cancer|pain)|fda approved|medical grade)\b", "review",
     "medical_claim", "Possible medical or regulated claim."),
    (r"\b(100% guaranteed|best on etsy|#1 (on etsy|seller)|bestseller|5[- ]star rated|thousands of happy customers)\b",
     "review", "unsupported_claim", "Claim that needs evidence you can show."),
    (r"\b(handmade|hand[- ]?drawn|hand[- ]?painted|handcrafted)\b", "review", "handmade_claim",
     "Only claim handmade or hand-drawn if that is literally how this item was made."),
]
INSTRUCTIONAL = re.compile(
    r"\b((knit(ting)?|crochet|sewing|embroidery|quilt(ing)?|cross[- ]?stitch|beading|amigurumi) pattern|recipe|"
    r"tutorial|how[- ]to guide|instruction manual|woodworking plan|building plan|step[- ]by[- ]step)\b", re.I)


def normalise(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9']+", " ", s).strip()


class Finding(BaseModel):
    severity: Literal["info", "review", "block"]
    code: str
    message: str
    evidence: str = ""
    source: Literal["rule", "ai"] = "rule"


def ip_scan(db: Session, *texts: str) -> list[Finding]:
    hay = f" {normalise(' '.join(t for t in texts if t))} "
    out = []
    for t in db.scalars(select(IpTerm)):
        term = normalise(t.term)
        if term and (f" {term} " in hay or f" {term}s " in hay or f" {term}'s " in hay):
            out.append(Finding(severity=t.severity, code="ip_" + t.kind, evidence=t.term,
                               message=f"Possible protected {t.kind}: “{t.term}”. Remove it or obtain a licence."))
    return out


def policy_scan(*texts: str, ai_used: bool = False, business_model: str = "pod") -> list[Finding]:
    hay = " ".join(t for t in texts if t)
    out = [Finding(severity=sev, code=code, message=msg, evidence=m.group(0))
           for pat, sev, code, msg in PROHIBITED if (m := re.search(pat, hay, re.I))]
    m = INSTRUCTIONAL.search(hay)
    if m and ai_used:
        out.append(Finding(severity="block", code="ai_instructions", evidence=m.group(0),
                           message="Etsy prohibits AI-generated patterns, recipes and instructions (Oct 2026). "
                                   "Instructional content must be your own original work."))
    elif m:
        out.append(Finding(severity="review", code="instructional", evidence=m.group(0),
                           message="Instructional products must be your own original work, not AI-generated."))
    if business_model == "craft_supply" and re.search(r"\b(finished|ready to wear|t-?shirt|mug|jewelry set)\b", hay, re.I):
        out.append(Finding(severity="block", code="dropship_finished_goods",
                           message="Only craft and party supplies may be sourced from others; finished goods may not."))
    return out


# ---- listing field rules (Open API v3 spec read 2026-11-24; the length limits are Etsy listing-form limits) -----------
TITLE_MAX, TAG_MAX, TAGS_MAX, IMAGES_MAX, ALT_MAX = 140, 20, 13, 20, 500
_SYM = set("™©®")


def _allowed(ch: str, cats: tuple[str, ...], extra: set[str]) -> bool:
    return ch in extra or unicodedata.category(ch).startswith(cats)


def field_rules(li: Listing, p: Product) -> list[Finding]:
    f: list[Finding] = []

    def bad(code, msg, ev="", sev="block"):
        f.append(Finding(severity=sev, code=code, message=msg, evidence=ev))
    t = li.title
    if not t.strip():
        bad("title_missing", "Title is empty.")
    if len(t) > TITLE_MAX:
        bad("title_length", f"Title is {len(t)} characters; the limit is {TITLE_MAX}.")
    for ch in "%:&+":
        if t.count(ch) > 1:
            bad("title_symbol", f"“{ch}” may appear only once in a title.")
    badc = {c for c in t if not _allowed(c, ("L", "Nd", "P", "Sm", "Zs"), _SYM)}
    if badc:
        bad("title_chars", "Title contains characters Etsy rejects.", " ".join(sorted(badc)))
    words = [w for w in normalise(t).split() if len(w) > 3]
    rep = sorted({w for w in words if words.count(w) > 2})
    if rep:
        bad("keyword_stuffing", "Words repeated more than twice in the title.", ", ".join(rep), "review")
    if len(li.tags) > TAGS_MAX:
        bad("tag_count", f"{len(li.tags)} tags; the limit is {TAGS_MAX}.")
    if len(li.tags) < TAGS_MAX:
        bad("tag_count_low", f"Only {len(li.tags)} of {TAGS_MAX} tags used.", sev="info")
    seen = set()
    for tag in li.tags:
        if len(tag) > TAG_MAX:
            bad("tag_length", f"Tag exceeds {TAG_MAX} characters.", tag)
        if any(not _allowed(c, ("L", "Nd", "Zs"), _SYM | {"-", "'"}) for c in tag):
            bad("tag_chars", "Tag contains characters Etsy rejects.", tag)
        if tag.lower() in seen:
            bad("tag_duplicate", "Duplicate tag.", tag)
        seen.add(tag.lower())
    for m in li.materials:
        if any(not _allowed(c, ("L", "Nd", "Zs"), set()) for c in m):
            bad("material_chars", "Materials may contain only letters, numbers and spaces.", m)
    if len(li.description.strip()) < 80:
        bad("description_short", "Description is too short to inform a buyer.")
    if li.price is None or li.price <= 0:
        bad("price_missing", "Price is not set.")
    if li.quantity < 1 or li.quantity > 999:
        bad("quantity", "Quantity must be between 1 and 999.")
    if len(li.personalization) > 5:
        bad("personalization_count", "Etsy allows at most 5 personalization questions.")
    for pq in li.personalization:
        txt, ins = str(pq.get("question_text", "")), str(pq.get("instructions") or "")
        if not 1 <= len(txt) <= 45:
            bad("personalization_text", "Personalization question must be 1-45 characters.", txt)
        if len(ins) > 120:
            bad("personalization_instructions", "Personalization instructions are limited to 120 characters.", ins[:60])
        if not 1 <= int(pq.get("max_allowed_characters") or 0) <= 1024:
            bad("personalization_chars", "Set a personalization character limit between 1 and 1024.", txt)
    if not li.taxonomy_id:
        bad("taxonomy_missing", "Etsy category (taxonomy id) is required before creating a draft on Etsy.", sev="review")
    digital = p.business_model == "digital"
    if digital != (li.listing_type == "download"):
        bad("listing_type", "Listing type does not match the product.")
    if p.business_model == "craft_supply" and not li.is_supply:
        bad("supply_flag", "Sourced craft supplies must be marked as supplies.")
    if p.business_model == "craft_supply" and li.who_made != "someone_else":
        bad("who_made", "A sourced supply must say it was made by someone else.")
    if p.business_model == "pod" and li.who_made == "someone_else":
        bad("who_made", "Print-on-demand items of your own design should not be listed as made by someone else.",
            sev="review")
    return f


def media_rules(db: Session, p: Product) -> tuple[list[Finding], bool]:
    f: list[Finding] = []
    images = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id,
                                                        ProductImage.status == "approved")))
    designs = list(db.scalars(select(Design).where(Design.product_id == p.id, Design.status == "approved")))
    ai_used = any(i.ai_used for i in images)
    versions = [v for d in designs if d.approved_version_id and (v := db.get(DesignVersion, d.approved_version_id))]
    ai_design = any(v.ai_used for v in versions)
    files = list(db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id)))

    def add(sev, code, msg, ev=""):
        f.append(Finding(severity=sev, code=code, message=msg, evidence=ev))

    if p.business_model == "pod" and not designs:
        add("block", "design_missing", "No approved design.")
    for d in designs:
        if len(d.human_contribution.strip()) < MIN_CONTRIBUTION:
            add("block", "human_contribution",
                "Record your creative contribution. Etsy prohibits fully automated AI listings.", d.name)
    for v in versions:
        if v.simulated:
            add("block", "simulated_design", "The approved design is a simulated placeholder.")
        if v.validation.get("status") == "fail":
            add("block", "print_quality", "The approved design fails print validation.", v.validation.get("summary", ""))
        elif v.validation.get("status") == "warn":
            add("review", "print_quality", "The approved design has print warnings.", v.validation.get("summary", ""))
    if p.business_model == "digital":
        if not files:
            add("block", "files_missing", "No deliverable files attached.")
        if len(files) > 5:
            add("block", "files_count", "Etsy accepts at most 5 files per digital listing. Combine them into a ZIP.")
        for x in files:
            if x.asset.size > 20 * 1024 * 1024:
                add("block", "file_size", "Etsy limits each digital file to 20 MB.", x.asset.filename)
        if len(str(p.meta.get("human_contribution", "")).strip()) < MIN_CONTRIBUTION and not designs:
            add("block", "human_contribution", "Record your creative contribution to this digital product.")
        ai_design = ai_design or bool(p.meta.get("ai_used"))
    if not images:
        add("block", "images_missing", "At least one approved image is required to publish.")
    if len(images) > IMAGES_MAX:
        add("block", "images_count", f"Etsy allows at most {IMAGES_MAX} images.")
    if any(i.simulated for i in images):
        add("block", "simulated_image", "An approved image is a simulated placeholder.")
    for i in images:
        if i.kind in ("supplier_mockup", "template_mockup", "photo") and not i.rights_confirmed:
            add("block", "image_rights", "Confirm you may use this image.", i.label)
        if min(i.asset.width or 0, i.asset.height or 0) < 1000:
            add("review", "image_small", "Image is under 1000 px on its short side.", i.label)
    kinds = {i.kind for i in images}
    if p.business_model == "pod":
        if kinds and not kinds & {"supplier_mockup", "photo", "template_mockup"}:
            add("review", "illustrative_only",
                "No supplier mockup or photo of the real item is attached; drawn or AI-made pictures alone may not show exactly what arrives. Add one if you can.")
        if "photo" not in kinds:
            add("info", "real_photo", "Etsy lets print-on-demand sellers use authorised stock mockups for standard "
                                      "products. A photo of a sample is still the safer choice.")
        for i in images:
            if i.design_version_id and versions and i.design_version_id not in {v.id for v in versions}:
                add("block", "stale_mockup", "This mockup shows a design version that is not the approved one.", i.label)
    if p.business_model == "craft_supply" and "photo" not in kinds:
        add("block", "real_photo", "Etsy requires at least one unedited photo of the actual item.")
    if p.business_model == "digital" and kinds and not kinds & {"preview", "flat", "photo", "illustration"}:
        add("review", "digital_preview", "Show buyers a preview of the files they will receive.")
    return f, ai_used or ai_design


def listing_text(li: Listing) -> list[str]:
    return [li.title, li.description, " ".join(li.tags), " ".join(li.materials),
            " ".join(f"{x.get('q', '')} {x.get('a', '')}" for x in li.faqs)]


class AiFinding(BaseModel):
    severity: Literal["info", "review", "block"]
    message: str
    evidence: str = ""


class AiFindings(BaseModel):
    findings: list[AiFinding] = Field(max_length=15)


def review(db: Session, p: Product, li: Listing | None, *, use_ai: bool = False, confirmed: bool = False) -> ComplianceReport:
    findings = collect(db, p, li, use_ai=use_ai, confirmed=confirmed)
    sev = {x.severity for x in findings}
    verdict = "fail" if "block" in sev else "review" if "review" in sev else "pass"
    rep = ComplianceReport(product_id=p.id, listing_id=li.id if li else None, verdict=verdict,
                           findings=[x.model_dump() for x in findings], content_hash=state_hash(db, p, li))
    db.add(rep)
    db.flush()
    return rep


def collect(db: Session, p: Product, li: Listing | None, *, use_ai: bool = False, confirmed: bool = False) -> list[Finding]:
    """Every rule finding, most severe first. Writes nothing, so it can run after every change."""
    media, ai_used = media_rules(db, p)
    findings = list(media)
    texts = [p.name] + (listing_text(li) if li else [])
    findings += ip_scan(db, *texts)
    designs = db.scalars(select(Design).where(Design.product_id == p.id))
    for d in designs:
        for x in ip_scan(db, d.name, d.creative_brief, *[str(v.params.get("prompt", "")) + " " +
                         str(v.params.get("text", "")) for v in d.versions if v.id == d.approved_version_id]):
            findings.append(x.model_copy(update={"message": "In the design: " + x.message}))
    findings += policy_scan(*texts, ai_used=ai_used, business_model=p.business_model)
    if li:
        findings += field_rules(li, p)
        if ai_used and not li.ai_disclosure.strip():
            findings.append(Finding(severity="block", code="ai_disclosure",
                                    message="AI was used to create this product, so the listing must disclose it."))
        if p.business_model == "pod" and not li.production_partner.get("name"):
            findings.append(Finding(severity="block", code="production_partner",
                                    message="Name the production partner. Etsy requires it for print-on-demand."))
    if use_ai and li:
        r = router.run(db, agent="compliance", task="compliance review", tier="standard", prompt="compliance_review",
                       variables={}, schema=AiFindings, untrusted={"listing": "\n".join(listing_text(li))},
                       simulate=lambda: AiFindings(findings=[]), confirmed=confirmed)
        # AI can raise concerns but never clear a rule finding, and its "block" only forces a human review.
        findings += [Finding(severity="review" if x.severity == "block" else x.severity, code="ai_review",
                             message=x.message, evidence=x.evidence, source="ai") for x in r.value.findings]
    order = {"block": 0, "review": 1, "info": 2}
    return sorted(findings, key=lambda x: order[x.severity])


def state_hash(db: Session, p: Product, li: Listing | None) -> str:
    """Fingerprint of everything a verdict depends on. A verdict or approval is void once this changes."""
    import hashlib
    import json
    imgs = [(i.id, i.asset_id, i.rank, i.rights_confirmed, i.alt_text) for i in db.scalars(
        select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status == "approved")
        .order_by(ProductImage.rank, ProductImage.id))]
    ds = [(d.id, d.approved_version_id, d.human_contribution) for d in db.scalars(
        select(Design).where(Design.product_id == p.id, Design.status == "approved").order_by(Design.id))]
    fs = sorted(x.asset_id for x in db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id)))
    body: list[Any] = [imgs, ds, fs, p.name, p.business_model, p.meta.get("human_contribution", "")]
    if li:
        body += [li.title, li.description, li.tags, li.materials, li.faqs, li.variations, li.personalization,
                 f"{li.price:.2f}" if li.price is not None else None, li.currency, li.quantity, li.taxonomy_id,
                 li.who_made, li.when_made, li.is_supply, li.listing_type, li.production_partner, li.ai_disclosure]
    return hashlib.sha256(json.dumps(body, default=str, sort_keys=True).encode()).hexdigest()
