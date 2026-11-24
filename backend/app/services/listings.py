"""Listing generation, scoring, approval and export."""
import csv
import io
import json
import re
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError, Blocked
from ..models import (
    ComplianceReport,
    Design,
    DesignVersion,
    DigitalFile,
    Listing,
    Opportunity,
    Product,
    ProductImage,
    utcnow,
)
from . import compliance, digital, finance, research
from . import settings as S
from .ai import router
from .catalog import get_type
from .platform import audit, read_asset, safe_filename
from .studio import refresh_stage


class Faq(BaseModel):
    q: str = Field(max_length=200)
    a: str = Field(max_length=600)


class ListingVariant(BaseModel):
    title: str = Field(min_length=10, max_length=140)
    description: str = Field(min_length=80, max_length=6000)
    tags: list[str] = Field(min_length=5, max_length=20)
    faqs: list[Faq] = Field(max_length=6)


class ListingVariants(BaseModel):
    variants: list[ListingVariant] = Field(min_length=1, max_length=4)


AI_DISCLOSURE = ("This design was created by me with the help of artificial intelligence tools. I directed the concept, "
                 "selected and refined the artwork, and checked it before listing.")


def clean_tag(t: str) -> str:
    t = re.sub(r"[^\w\s\-'™©®]|_", " ", t, flags=re.U)
    t = re.sub(r"\s+", " ", t).strip().lower()
    while len(t) > compliance.TAG_MAX and " " in t:
        t = t.rsplit(" ", 1)[0]
    return t if len(t) <= compliance.TAG_MAX else ""


def clean_tags(tags: list[str], extra: list[str] = ()) -> list[str]:
    out: list[str] = []
    for t in [*tags, *extra]:
        c = clean_tag(t)
        if c and c not in out:
            out.append(c)
    return out[:compliance.TAGS_MAX]


def facts(db: Session, p: Product) -> dict[str, Any]:
    """Only facts on record. Anything absent here must not appear in a listing."""
    t = get_type(p.product_type)
    f: dict[str, Any] = {"product": p.name, "type": t.label, "business_model": p.business_model,
                         "concept": p.meta.get("concept", ""), "audience": p.meta.get("audience", ""),
                         "differentiation": p.meta.get("differentiation", ""), "keywords": p.meta.get("keywords", []),
                         "facts_from_owner": p.meta.get("facts", "")}
    if p.personalization:
        f["personalization"] = [x.get("question_text") for x in p.personalization]
    if p.business_model == "digital":
        f["files"] = [f"{x.label} ({x.asset.filename.rsplit('.', 1)[-1].upper()})" for x in db.scalars(
            select(DigitalFile).where(DigitalFile.product_id == p.id))]
        f["delivery"] = "Digital download. No physical item is shipped."
    d = db.scalar(select(Design).where(Design.product_id == p.id, Design.status == "approved"))
    if d and d.approved_version_id and (v := db.get(DesignVersion, d.approved_version_id)) and v.params.get("text"):
        f["text_on_design"] = v.params["text"]
    return f


def template_variant(db: Session, p: Product, n: int) -> ListingVariant:
    """Rule-based listing from recorded facts: works with no AI provider."""
    f, t = facts(db, p), get_type(p.product_type)
    kws = [str(k).title() for k in f["keywords"]]
    parts = [p.name] if n % 2 == 0 else [kws[0] if kws else p.name, t.label]
    for k in kws:
        if k.lower() not in " ".join(parts).lower() and len(", ".join([*parts, k])) <= 110:
            parts.append(k)
    title = ", ".join(dict.fromkeys(parts))[:140].rstrip(", ")
    if len(title) < 10:
        title = f"{title} {t.label}"
    body = [f"{p.name} – {t.label.lower()}." if t.label.lower() not in p.name.lower() else f"{p.name}."]
    if f["concept"]:
        body.append(f["concept"])
    if f["audience"]:
        body.append(f"Made for: {f['audience']}")
    if f.get("text_on_design"):
        body.append(f"The design reads: “{f['text_on_design']}”.")
    if f.get("files"):
        body.append("You will receive:\n" + "\n".join(f"• {x}" for x in f["files"]))
        body.append(f["delivery"])
    if f.get("personalization"):
        body.append("Personalization:\n" + "\n".join(f"• {x}" for x in f["personalization"]))
    if f["facts_from_owner"]:
        body.append(str(f["facts_from_owner"]))
    body.append("Please message me before ordering if you have any questions.")
    desc = "\n\n".join(body)
    base = [*f["keywords"], p.name, t.label, f"{t.label} gift"]
    words = [w for k in f["keywords"] for w in (f"{k} {t.label}", f"{k} gift", f"gift for {k}")]
    tags = clean_tags([str(x) for x in base], words)
    return ListingVariant(title=title, description=desc if len(desc) >= 80 else desc + " " * (80 - len(desc)),
                          tags=tags + ["gift idea", "original design", "gift for her", "gift for him", "unique gift"]
                          [:max(0, 5 - len(tags))], faqs=[])


def generate(db: Session, p: Product, count: int = 2, use_ai: bool = True, confirmed: bool = False) -> list[Listing]:
    limit = S.load(db, S.Automation).max_daily_drafts
    from .guard import day_start
    made_today = db.scalar(select(func.count(func.distinct(Listing.product_id))).where(
        Listing.created_at >= day_start(), Listing.product_id != p.id)) or 0
    if made_today >= limit:
        raise Blocked("draft_limit", f"Daily draft listing limit of {limit} products reached.")
    g, t = S.load(db, S.General), get_type(p.product_type)
    origin, sim, used = "template", False, "rules"
    if use_ai:
        r = router.run(db, agent="seo", task="listing copy", tier="standard", prompt="listing",
                       variables=dict(count=count, voice=g.brand_voice), schema=ListingVariants,
                       untrusted={"product-facts": json.dumps(facts(db, p), ensure_ascii=False, default=str)},
                       simulate=lambda: ListingVariants(variants=[template_variant(db, p, i) for i in range(count)]),
                       confirmed=confirmed)
        variants, origin, sim, used = r.value.variants[:count], "ai", r.simulated, f"{r.provider}/{r.model}"
    else:
        variants = [template_variant(db, p, i) for i in range(count)]
    start = db.scalar(select(func.max(Listing.variant)).where(Listing.product_id == p.id)) or 0
    _, ai_used = compliance.media_rules(db, p)
    partner = p.meta.get("production_partner") or (
        {"name": p.supplier.title(), "about": "Prints and ships my original designs to order."}
        if p.supplier and p.business_model == "pod" else {})
    out = []
    for n, v in enumerate(variants, 1):
        li = Listing(product_id=p.id, variant=start + n, title=v.title.strip(), description=v.description.strip(),
                     tags=clean_tags(v.tags, [str(k) for k in p.meta.get("keywords", [])]), materials=list(t.materials) if
                     p.business_model == "pod" and p.meta.get("materials_confirmed") else [],
                     faqs=[x.model_dump() for x in v.faqs], price=p.price, currency=p.currency,
                     quantity=999 if p.business_model != "craft_supply" else 1, category=t.etsy_category,
                     taxonomy_id=p.meta.get("taxonomy_id"), personalization=p.personalization, variations=p.meta.get("variations", []),
                     listing_type="download" if p.business_model == "digital" else "physical",
                     is_supply=p.business_model == "craft_supply",
                     who_made="someone_else" if p.business_model == "craft_supply" else "i_did",
                     when_made="made_to_order" if p.business_model != "craft_supply" else "2020_2026",
                     production_partner=partner, ai_disclosure=AI_DISCLOSURE if ai_used else "",
                     shipping_info="Instant digital download" if p.business_model == "digital" else "",
                     origin=origin, simulated=sim, attributes={}, quality={}, validation=[], etsy_state={})
        db.add(li)
        db.flush()
        rescore(db, li, p)
        out.append(li)
    audit(db, "listing", "generate", entity=p, summary=f"{len(out)} variants ({used})")
    refresh_stage(db, p)
    return out


# ---- quality score -------------------------------------------------------------------------------
def rescore(db: Session, li: Listing, p: Product) -> None:
    rules = compliance.field_rules(li, p)
    findings = rules + compliance.ip_scan(db, *compliance.listing_text(li)) + compliance.policy_scan(
        *compliance.listing_text(li), ai_used=bool(li.ai_disclosure), business_model=p.business_model)
    li.validation = [f.model_dump() for f in findings]
    li.content_hash = compliance.state_hash(db, p, li)
    kws = [research.norm_kw(str(k)) for k in p.meta.get("keywords", [])]
    title, desc = compliance.normalise(li.title), compliance.normalise(li.description)
    tags = [compliance.normalise(t) for t in li.tags]
    parts: dict[str, dict] = {}

    def part(key, label, weight, score, note):
        parts[key] = {"label": label, "weight": weight, "score": None if score is None else round(max(0, min(100, score))),
                      "note": note}
    if kws:
        def hit(k, hay):
            ws = compliance.normalise(k).split()
            return bool(ws) and all(w in hay.split() for w in ws)
        t_hit = sum(hit(k, title) for k in kws) / len(kws)
        g_hit = sum(any(hit(k, t) for t in tags) for k in kws) / len(kws)
        part("keywords", "Keyword relevance", 20, 100 * (0.5 * t_hit + 0.5 * g_hit),
             f"{t_hit:.0%} of target keywords in the title, {g_hit:.0%} in tags")
        part("intent", "Search intent", 10, 100 if hit(kws[0], " ".join(title.split()[:10])) else 40,
             "Primary keyword appears early in the title" if hit(kws[0], " ".join(title.split()[:10]))
             else "Primary keyword is not near the start of the title")
    else:
        part("keywords", "Keyword relevance", 20, None, "No target keywords recorded")
        part("intent", "Search intent", 10, None, "No target keywords recorded")
    wc = len(desc.split())
    part("completeness", "Description completeness", 15,
         min(100, wc / 1.5) * 0.7 + (15 if li.faqs else 0) + (15 if len(li.tags) == 13 else 0),
         f"{wc} words, {len(li.faqs)} FAQs, {len(li.tags)} of 13 tags")
    sents = [s for s in re.split(r"[.!?\n]+", li.description) if s.strip()]
    avg = wc / max(1, len(sents))
    part("readability", "Readability", 10, 100 - abs(avg - 13) * 4, f"{avg:.0f} words per sentence")
    others = [x for x in db.scalars(select(Listing).join(Product, Product.id == Listing.product_id).where(
        Listing.product_id != p.id, Product.environment == p.environment))]
    tw = set(title.split())
    sim = max((len(tw & set(compliance.normalise(o.title).split())) / max(1, len(tw | set(compliance.normalise(o.title)
              .split()))) for o in others), default=0)
    part("differentiation", "Product differentiation", 10, 100 - sim * 100,
         f"{sim:.0%} title overlap with your closest other listing" if others else "No other listings to compare")
    imgs = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status == "approved")))
    big = sum(min(i.asset.width or 0, i.asset.height or 0) >= 2000 for i in imgs)
    part("images", "Image quality", 15, min(100, len(imgs) * 12 + big * 4 + (15 if any(
        i.kind in ("photo", "supplier_mockup") for i in imgs) else 0)), f"{len(imgs)} approved images, {big} at 2000px or more")
    blocks = sum(f.severity == "block" for f in findings)
    revs = sum(f.severity == "review" for f in findings)
    part("compliance", "Policy compliance", 10, 0 if blocks else 100 - revs * 20, f"{blocks} blocking, {revs} to review")
    med = None
    for k in kws:
        if o := research.latest(db, p.environment, k, "price_median"):
            med = o
            break
    if med and li.price and med.unit in finance.CURRENCIES:
        try:
            ref = finance.convert(db, med.value, med.unit, li.currency)
            diff = float((li.price - ref) / ref * 100) if ref else 0
            part("price", "Pricing competitiveness", 10, 100 - max(0, diff) * 1.5 - max(0, -diff - 30),
                 f"{diff:+.0f}% against the observed median ({med.source_detail})")
        except AppError:
            part("price", "Pricing competitiveness", 10, None, "Exchange rate missing")
    else:
        part("price", "Pricing competitiveness", 10, None, "No observed market price")
    known = [x for x in parts.values() if x["score"] is not None]
    w = sum(x["weight"] for x in known)
    li.quality = {"score": round(sum(x["score"] * x["weight"] for x in known) / w) if w else 0,
                  "coverage_percent": w, "parts": parts}
    db.flush()


EDITABLE = {"title", "description", "tags", "materials", "faqs", "variations", "personalization", "price", "quantity",
            "taxonomy_id", "category", "who_made", "when_made", "is_supply", "shipping_info", "production_partner",
            "ai_disclosure", "attributes"}


def update(db: Session, li: Listing, values: dict[str, Any], actor: str) -> Listing:
    if li.status == "published":
        raise AppError("published", "Published listings are changed through Etsy synchronisation, not here")
    p = db.get(Product, li.product_id)
    for k, v in values.items():
        if k in EDITABLE:
            setattr(li, k, v)
    if "ai_disclosure" in values and not str(values["ai_disclosure"]).strip() and compliance.media_rules(db, p)[1]:
        raise AppError("ai_disclosure", "AI was used for this product; the disclosure cannot be removed")
    if li.status in ("approved", "rejected"):
        li.status, li.approved_hash = "draft", ""
    if li.origin == "ai" and values.keys() & {"title", "description"}:
        li.attributes = {**li.attributes, "human_edited": True}
    rescore(db, li, p)
    audit(db, "listing", "edit", actor=actor, entity=li, summary=", ".join(sorted(values)))
    refresh_stage(db, p)
    return li


def approve(db: Session, li: Listing, actor: str, acknowledge: bool) -> Listing:
    p = db.get(Product, li.product_id)
    rep = compliance.review(db, p, li)
    if rep.verdict == "fail":
        db.commit()
        raise Blocked("compliance_failed", "Compliance blocks this listing.",
                      [f for f in rep.findings if f["severity"] == "block"])
    if li.simulated and p.environment == "live":
        raise Blocked("simulated", "Simulated copy cannot be approved for live use")
    if rep.verdict == "review" and not acknowledge:
        db.commit()
        raise Blocked("acknowledge_required", "Review the warnings and acknowledge them to approve.", rep.findings)
    if rep.verdict == "review":
        rep.acknowledged_by, rep.acknowledged_at = actor, utcnow()
    for o in db.scalars(select(Listing).where(Listing.product_id == p.id, Listing.id != li.id, Listing.status == "approved")):
        o.status, o.approved_hash = "draft", ""
    li.status, li.approved_by, li.approved_at = "approved", actor, utcnow()
    li.approved_hash = li.content_hash = compliance.state_hash(db, p, li)
    audit(db, "listing", "approve", actor=actor, entity=li, summary=li.title, details={"verdict": rep.verdict})
    refresh_stage(db, p)
    return li


def assert_publishable(db: Session, li: Listing) -> Product:
    p = db.get(Product, li.product_id)
    if li.status not in ("approved", "etsy_draft") or not li.approved_hash:
        raise Blocked("not_approved", "Approve this listing first")
    if li.approved_hash != compliance.state_hash(db, p, li):
        raise Blocked("changed_since_approval", "The product changed after approval. Review and approve it again.")
    return p


# ---- export --------------------------------------------------------------------------------------
def full_description(li: Listing) -> str:
    parts = [li.description.strip()]
    if li.faqs:
        parts.append("FREQUENTLY ASKED QUESTIONS\n" + "\n\n".join(f"{x['q']}\n{x['a']}" for x in li.faqs))
    if li.production_partner.get("name"):
        parts.append(f"PRODUCTION PARTNER\n{li.production_partner.get('about', '')}".strip())
    if li.ai_disclosure:
        parts.append("ABOUT THE DESIGN\n" + li.ai_disclosure)
    return "\n\n".join(parts)


def listing_json(db: Session, p: Product, li: Listing) -> dict[str, Any]:
    return {"sku": p.sku, "environment": p.environment, "title": li.title, "description": full_description(li),
            "tags": li.tags, "materials": li.materials, "category": li.category, "taxonomy_id": li.taxonomy_id,
            "price": str(li.price) if li.price is not None else None, "currency": li.currency, "quantity": li.quantity,
            "type": li.listing_type, "who_made": li.who_made, "when_made": li.when_made, "is_supply": li.is_supply,
            "personalization": li.personalization, "variations": li.variations, "shipping": li.shipping_info,
            "production_partner": li.production_partner, "ai_disclosure": li.ai_disclosure, "faqs": li.faqs,
            "quality": li.quality, "status": li.status, "approved_by": li.approved_by,
            "approved_at": li.approved_at.isoformat() if li.approved_at else None}


def export_zip(db: Session, p: Product, li: Listing) -> tuple[str, bytes]:
    files: list[tuple[str, bytes]] = []
    data = listing_json(db, p, li)
    files.append(("listing.json", json.dumps(data, indent=2, ensure_ascii=False).encode()))
    files.append(("listing.txt", (f"TITLE\n{li.title}\n\nPRICE\n{li.price} {li.currency}\n\nTAGS\n{', '.join(li.tags)}\n\n"
                                  f"DESCRIPTION\n{full_description(li)}\n").encode()))
    b = io.StringIO()
    w = csv.writer(b)
    w.writerow(["sku", "title", "price", "currency", "tags"])
    w.writerow([_csv_safe(x) for x in (p.sku, li.title, str(li.price), li.currency, ",".join(li.tags))])
    files.append(("listing.csv", b.getvalue().encode("utf-8-sig")))
    rep = db.scalar(select(ComplianceReport).where(ComplianceReport.product_id == p.id)
                    .order_by(ComplianceReport.created_at.desc()).limit(1))
    if rep:
        files.append(("compliance.json", json.dumps({"verdict": rep.verdict, "findings": rep.findings,
                                                     "disclaimer": compliance.DISCLAIMER}, indent=2).encode()))
    for i in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status == "approved")
                        .order_by(ProductImage.rank)):
        files.append((f"images/{i.rank:02d}-{i.kind}.{i.asset.filename.rsplit('.', 1)[-1]}", read_asset(i.asset)))
    for d in db.scalars(select(Design).where(Design.product_id == p.id, Design.status == "approved")):
        v = db.get(DesignVersion, d.approved_version_id) if d.approved_version_id else None
        if v:
            files.append((f"print/{safe_filename(d.name)}-v{v.number}.png", read_asset(v.asset)))
    for f in db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id)):
        files.append((f"deliverables/{f.asset.filename}", read_asset(f.asset)))
    return f"{p.sku}.zip", digital.bundle(files)


def _csv_safe(v: str) -> str:
    """Neutralise spreadsheet formula injection."""
    return "'" + v if v[:1] in "=+-@\t\r" else v


def price_recommendation(db: Session, p: Product) -> dict[str, Any]:
    sc, pref = S.load(db, S.Scoring), S.load(db, S.Preferences)
    e = finance.Economics(currency=p.currency, price=p.price or Decimal(0), shipping_charged=p.shipping_price,
                          production_cost=p.production_cost or Decimal(0), shipping_cost=p.shipping_cost or Decimal(0),
                          ad_cost_percent=pref.expected_ad_cost_percent, cost_nature=p.cost_nature)
    out: dict[str, Any] = {"currency": p.currency, "current": finance.compute(db, e) if p.price else None,
                           "break_even": finance.break_even(db, e),
                           "for_minimum_margin": finance.price_for_margin(db, e, pref.min_margin_percent),
                           "for_target_margin": finance.price_for_margin(db, e, sc.target_margin_percent)}
    o = db.get(Opportunity, p.opportunity_id) if p.opportunity_id else None
    for k in (o.keywords if o else p.meta.get("keywords", [])):
        if m := research.latest(db, p.environment, k, "price_median"):
            out["market_median"] = {"value": m.value, "currency": m.unit, "source": m.source_detail, "nature": m.nature}
            break
    return out
