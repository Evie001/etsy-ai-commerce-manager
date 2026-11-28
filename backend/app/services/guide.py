"""What should the owner do next? Turns recorded facts into a short, ordered, plain-language list.

Also: sample data for practice, one-step product creation and "prepare everything". None of these approve anything.
"""
from dataclasses import replace
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import (
    CollectionRun,
    ContentItem,
    CustomerCase,
    Design,
    IdempotencyKey,
    Job,
    KeywordCandidate,
    Listing,
    Observation,
    Opportunity,
    Order,
    Product,
    ProductImage,
    Recommendation,
    ResearchImport,
    Shop,
    SupplierItem,
    new_id,
    utcnow,
)
from . import compliance, finance, imaging, listings, opportunities, research, studio
from . import settings as S
from .ai import router
from .catalog import TYPES, get_type
from .platform import audit, get_credential

D = Decimal

# stage -> (what is missing, button, tab)
STAGE_STEP = {
    "design": ("Create and approve the design", "Continue design", "design"),
    "mockups": ("Add a picture buyers will see", "Add pictures", "images"),
    "listing": ("Write the title, description and tags", "Write listing", "listing"),
    "compliance": ("Check it against Etsy's rules", "Check rules", "listing"),
    "approval": ("Read it once more and approve it", "Review and approve", "listing"),
    "ready": ("Send it to Etsy as a draft, or download it", "Finish", "listing"),
    "etsy_draft": ("Look at the draft on Etsy, then publish", "Publish", "listing"),
}


def fx_ready(db: Session) -> bool:
    g = S.load(db, S.General)
    try:
        for r in finance.active_rules(db, g.seller_country, utcnow().date()).values():
            if r.fixed_amount:
                finance.fx_rate(db, r.fixed_currency, g.listing_currency)
        finance.fx_rate(db, g.listing_currency, g.reporting_currency)
        return True
    except AppError:
        return False


def next_steps(db: Session) -> list[dict[str, Any]]:
    """Most urgent first. Each entry is one decision with one button."""
    env = S.workspace(db)
    out: list[dict[str, Any]] = []

    def add(kind: str, title: str, why: str, button: str, href: str, urgent: bool = False, count: int = 1):
        out.append({"kind": kind, "title": title, "why": why, "button": button, "href": href, "urgent": urgent, "count": count})

    def n(stmt) -> int:
        return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    unknown = n(select(IdempotencyKey.id).where(IdempotencyKey.status.in_(("pending", "unknown")),
                                                IdempotencyKey.created_at < utcnow().replace(microsecond=0)))
    if unknown and not db.scalar(select(Job.id).where(Job.status == "running").limit(1)):
        add("check", "Confirm what happened with an unfinished action", "A connection dropped while talking to Etsy or a supplier, so "
            "the app will not repeat it until you check.", "Check now", "/activity?tab=ops", True, unknown)
    bad = n(select(Order.id).where(Order.environment == env, Order.status == "needs_attention"))
    if bad:
        add("orders", f"{bad} order{'s need' if bad > 1 else ' needs'} your help", "Something is missing or went wrong. Buyers are waiting.",
            "Fix orders", "/orders?status=needs_attention", True, bad)
    new = n(select(Order.id).where(Order.environment == env, Order.status.in_(("new", "ready"))))
    if new:
        add("orders", f"Send {new} order{'s' if new > 1 else ''} to production", "Open each order, check the details and send it to the "
            "supplier.", "See orders", "/orders?status=open", True, new)
    if finance.available_capital(db, env) < 0:
        add("money", "You may not have enough cash for your open orders", "More is committed to suppliers than the working capital you "
            "entered.", "See cash flow", "/finance?tab=cash", True)
    cases = n(select(CustomerCase.id).where(CustomerCase.status.in_(("open", "drafted", "approved"))))
    if cases:
        add("messages", f"Reply to {cases} customer message{'s' if cases > 1 else ''}", "Quick replies help your shop's reputation.",
            "Reply", "/customer-service", False, cases)
    if not fx_ready(db):
        add("setup", "Get today's exchange rate", "Etsy charges part of its fee in dirhams. Without a rate the app cannot work out your profit.",
            "Get rate", "action:fx", True)
    order = {s: i for i, s in enumerate(reversed(studio.STAGES))}
    prods = list(db.scalars(select(Product).where(Product.environment == env, ~Product.archived, Product.stage.in_(STAGE_STEP))))
    for p in sorted(prods, key=lambda p: (order.get(p.stage, 9), -p.updated_at.timestamp()))[:4]:  # closest to done first
        what, button, tab = STAGE_STEP[p.stage]
        add("product", p.name, what, button, f"/products/{p.id}?tab={tab}")
    ideas = n(select(Opportunity.id).where(Opportunity.environment == env, Opportunity.status == "new", Opportunity.eligible))
    if ideas:
        add("ideas", f"Choose from {ideas} promising idea{'s' if ideas > 1 else ''}", "They passed every check. Pick the ones you like.",
            "See ideas", "/opportunities", False, ideas)
    recs = n(select(Recommendation.id).where(Recommendation.environment == env, Recommendation.status == "open"))
    if recs:
        add("advice", f"{recs} suggestion{'s' if recs > 1 else ''} to improve your shop", "Based on your own sales and costs.", "Read",
            "/analyst", False, recs)
    has_data = db.scalar(select(Observation.id).where(Observation.environment == env).limit(1)) is not None
    if not prods and not ideas:
        if has_data:
            add("ideas", "Find product ideas", "You have market data. Let the app turn it into ideas.", "Find ideas", "/opportunities")
        else:
            add("research", "Let the app research the market", "One click collects data, checks it and suggests products. Nothing to look up yourself.",
                "Fetch market data", "/research")
        add("product", "Create your first product", "Follow five short steps. Nothing is published until you say so.", "Start", "/create")
    if env == "live" and not db.scalar(select(Shop.id).where(Shop.environment == "live").limit(1)):
        add("setup", "Connect your Etsy shop", "Needed to create drafts and receive orders.", "Connect", "/settings?tab=etsy")
    return out[:8]


def journey(db: Session) -> list[dict[str, Any]]:
    """Five milestones from nothing to a first sale."""
    env = S.workspace(db)

    def some(stmt) -> bool:
        return db.scalar(stmt.limit(1)) is not None
    return [
        {"key": "setup", "label": "Set up", "done": S.load(db, S.Experience).onboarded, "href": "/welcome"},
        {"key": "idea", "label": "Pick an idea", "done": some(select(Product.id).where(Product.environment == env)), "href": "/opportunities"},
        {"key": "design", "label": "Make a design", "done": some(select(Design.id).join(Product, Product.id == Design.product_id).where(
            Product.environment == env, Design.status == "approved")) or some(select(Product.id).where(
                Product.environment == env, Product.stage.not_in(("design",)))), "href": "/pipeline"},
        {"key": "publish", "label": "Publish it", "done": some(select(Listing.id).join(Product, Product.id == Listing.product_id).where(
            Product.environment == env, Listing.status == "published")), "href": "/pipeline"},
        {"key": "sale", "label": "First sale", "done": some(select(Order.id).where(Order.environment == env)), "href": "/orders"}]


def overview(db: Session) -> dict[str, Any]:
    return {"steps": next_steps(db), "journey": journey(db), "fx_ready": fx_ready(db),
            "has_sample": db.scalar(select(ResearchImport.id).where(ResearchImport.source == "sample").limit(1)) is not None,
            "ai_ready": router.ai_on(db)}


# ---- search --------------------------------------------------------------------------------------
def search(db: Session, q: str) -> list[dict[str, str]]:
    env, out = S.workspace(db), []
    for p in db.scalars(select(Product).where(Product.environment == env, Product.name.icontains(q, autoescape=True) |
                                              Product.sku.icontains(q, autoescape=True)).limit(6)):
        out.append({"group": "Products", "label": p.name, "hint": p.stage.replace("_", " "), "href": f"/products/{p.id}"})
    for o in db.scalars(select(Opportunity).where(Opportunity.environment == env, Opportunity.status != "approved",
                                                  Opportunity.name.icontains(q, autoescape=True)).limit(4)):
        out.append({"group": "Ideas", "label": o.name, "hint": f"score {o.score:.0f}", "href": f"/opportunities?open={o.id}"})
    for o in db.scalars(select(Order).where(Order.environment == env, Order.external_id.contains(q, autoescape=True)).limit(4)):
        out.append({"group": "Orders", "label": f"Order {o.external_id}", "hint": o.status.replace("_", " "), "href": f"/orders?open={o.id}"})
    return out


# ---- sample data ---------------------------------------------------------------------------------
SAMPLE_KEYWORDS = [("teacher appreciation shirt", 3200, 21000, 24), ("plant mom tote bag", 900, 2600, 22), ("daily planner printable", 2700, 38000, 8),
                   ("dog dad mug", 1500, 9800, 19), ("boho wall art print", 4100, 160000, 12)]
SAMPLE_OFFERS = [("tshirt", "Sample unisex tee", "8.40", "4.60"), ("tote", "Sample canvas tote", "9.10", "5.20"), ("mug", "Sample 11oz mug", "6.20", "5.50")]
SAMPLE_IDEAS = [("Retro teacher badge tee", "tshirt", "teacher appreciation shirt", "29", "A warm retro badge for end-of-year teacher gifts."),
                ("Plant mom canvas tote", "tote", "plant mom tote bag", "27", "Simple hand-lettered style tote for houseplant lovers."),
                ("Calm daily planner", "planner", "daily planner printable", "9", "An uncluttered dated planner with soft colours."),
                ("Dog dad coffee mug", "mug", "dog dad mug", "24", "A friendly typographic mug for dog owners.")]


def load_sample(db: Session) -> dict[str, int]:
    """Practice data for the simulation workspace only. Every row is marked simulated."""
    if S.workspace(db) != "simulation":
        raise AppError("not_simulation", "Sample data is only available in practice mode")
    if db.scalar(select(ResearchImport.id).where(ResearchImport.source == "sample").limit(1)):
        raise AppError("already_loaded", "The sample data is already loaded")
    if not fx_ready(db):
        raise AppError("fx_missing", "Get the exchange rate first, then load the sample data.", status=409)
    imp = ResearchImport(source="sample", filename="Sample data (made up for practice)", rows=len(SAMPLE_KEYWORDS))
    db.add(imp)
    db.flush()
    for kw, vol, comp, price in SAMPLE_KEYWORDS:
        for metric, v, unit in (("search_volume", vol, "per month"), ("competition_listings", comp, "listings"), ("price_median", price, "USD")):
            db.add(Observation(environment="simulation", import_id=imp.id, keyword=kw, metric=metric, value=D(v), unit=unit, source="sample",
                               source_detail="Made up for practice", nature="simulated", confidence="low"))
    for t, title, prod, ship in SAMPLE_OFFERS:
        db.add(SupplierItem(environment="simulation", provider="sample supplier", external_id=f"sample-{t}", product_type=t, title=title,
                            production_cost=D(prod), shipping_cost=D(ship), regions=["US", "GB"], delivery_days_min=4, delivery_days_max=9,
                            in_stock=True, nature="simulated", source="Made up for practice"))
    db.flush()
    for name, t, kw, price, concept in SAMPLE_IDEAS:
        o = Opportunity(environment="simulation", name=name, product_type=t, business_model=TYPES[t].model, category=TYPES[t].etsy_category,
                        keywords=[research.norm_kw(kw)], concept=concept, audience="Sample audience", differentiation="Sample idea",
                        risks=["Sample idea made up for practice"], inputs={"price": price, "price_source": "Sample price", "simulated": True,
                                                                           "differentiation_rating": 55}, scoring={}, economics={}, filters=[], evidence=[])
        db.add(o)
        db.flush()
        opportunities.evaluate(db, o)
    audit(db, "guide", "load_sample", summary="Sample data loaded")
    return {"keywords": len(SAMPLE_KEYWORDS), "ideas": len(SAMPLE_IDEAS), "offers": len(SAMPLE_OFFERS)}


def clear_practice(db: Session) -> dict[str, int]:
    """Empties the simulation workspace. Live rows cannot match any of these conditions."""
    if S.workspace(db) != "simulation":
        raise AppError("not_simulation", "Switch to practice mode first")
    from ..models import (
        Commitment,
        CustomerNeed,
        Decision,
        Experiment,
        InboxItem,
        LedgerEntry,
        Setting,
        StatementImport,
        TrafficPeriod,
    )
    n: dict[str, int] = {}
    for m in (TrafficPeriod, StatementImport, CustomerNeed, InboxItem, Experiment, Decision, Commitment):
        n[m.__tablename__] = db.execute(m.__table__.delete().where(m.environment == "simulation")).rowcount
    db.execute(Setting.__table__.delete().where(Setting.key.in_(("manual_shop:simulation", "statement_windows:simulation", "statement_import:simulation",
                                                                  "active_shop:simulation"))))
    prods = select(Product.id).where(Product.environment == "simulation")
    db.execute(ContentItem.__table__.delete().where(ContentItem.product_id.in_(prods)))
    db.execute(CustomerCase.__table__.delete().where(CustomerCase.order_id.in_(select(Order.id).where(Order.environment == "simulation"))))
    for m in (LedgerEntry, Order, Product, Opportunity, SupplierItem, Observation, Recommendation, KeywordCandidate, CollectionRun):
        n[m.__tablename__] = db.execute(m.__table__.delete().where(m.environment == "simulation")).rowcount
    db.execute(ResearchImport.__table__.delete().where(ResearchImport.source == "sample"))
    audit(db, "guide", "clear_practice", summary="Practice workspace emptied", details=n)
    return n


# ---- quick create --------------------------------------------------------------------------------
def preview_typography(product_type: str, params: dict[str, Any], width: int = 700) -> bytes:
    """Same renderer as the print file, drawn small so it can follow typing."""
    t = get_type(product_type)
    k = max(1, (t.width or 3000) // width)
    small = replace(t, width=(t.width or 3000) // k, height=(t.height or 3000) // k)
    return imaging.compose_typography(small, params)


def preview_mockup(product_type: str, params: dict[str, Any], color: str) -> bytes:
    from PIL import Image
    t = get_type(product_type)
    art = preview_typography(product_type, params) if str(params.get("text", "")).strip() else None
    im = imaging.open_image(imaging.illustrate(t.mockup, art, color))
    im = im.resize((720, 720), Image.Resampling.BILINEAR)
    return imaging.to_jpeg(im, 85)


def quick_create(db: Session, *, name: str, product_type: str, concept: str, keywords: list[str], price: Decimal | None, typography: dict | None,
                 production_cost: Decimal | None, shipping_cost: Decimal | None, color: str, actor: str, supplier: str = "") -> Product:
    if product_type not in TYPES:
        raise AppError("bad_type", "Choose a product type")
    t, g = TYPES[product_type], S.load(db, S.General)
    p = Product(environment=g.workspace, name=name, product_type=t.key, business_model=t.model, sku=f"ACM-{new_id()[:8].upper()}", price=price,
                currency=g.listing_currency, supplier_ref={}, personalization=[], meta={
                    "concept": concept, "keywords": [research.norm_kw(k) for k in keywords if k.strip()][:8], "mockup_color": color})
    if t.model != "digital":
        s = opportunities.best_supplier(db, g.workspace, t.key, S.load(db, S.Preferences).target_countries)
        if production_cost is not None and shipping_cost is not None:
            p.production_cost, p.shipping_cost, p.cost_source = production_cost, shipping_cost, "Entered by you"
        elif s:
            p.production_cost = finance.convert(db, s.production_cost, s.currency, p.currency)
            p.shipping_cost = finance.convert(db, s.shipping_cost, s.currency, p.currency)
            p.cost_source, p.cost_nature = f"{s.provider} {s.title}"[:200], "actual" if s.nature == "observed" else "estimated"
        p.supplier = supplier.strip().lower()[:40] or (s.provider if s else "")
    db.add(p)
    db.flush()
    if typography and str(typography.get("text", "")).strip():
        d = studio.create_design(db, p, name[:160], concept)
        studio.typography_version(db, d, typography)
    audit(db, "product", "quick_create", actor=actor, entity=p, summary=p.name)
    studio.refresh_stage(db, p)
    return p


def prepare(db: Session, p: Product, step=lambda pct, msg: None, confirmed: bool = False) -> dict[str, Any]:
    """Pictures, listing text and a rules check in one go. Approves nothing: every result waits for the owner."""
    made: dict[str, Any] = {"images": 0, "listings": 0, "notes": []}
    v = studio.approved_version(db, p)
    if p.business_model == "pod" and v is None:
        raise AppError("design_required", "Approve a design first, then everything else can be prepared for you.")
    have = {i.kind for i in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.design_version_id ==
                                                                  (v.id if v else None)))}
    if v:
        step(15, "Drawing pictures")
        color = str(p.meta.get("mockup_color") or "#f3efe6")
        for kind, prm in (("illustration", {"color": color}), ("closeup", {"color": "#ffffff"}), ("flat", {})):
            if kind not in have:
                studio.make_mockup(db, p, kind, prm)
                made["images"] += 1
    if p.business_model == "digital" and not v:
        from ..models import DigitalFile
        if not db.scalar(select(DigitalFile.id).where(DigitalFile.product_id == p.id).limit(1)):
            raise AppError("files_missing", "Add or generate the files buyers will download first.")
    step(50, "Writing the listing")
    if not db.scalar(select(Listing.id).where(Listing.product_id == p.id, Listing.status.in_(("draft", "approved", "etsy_draft", "published")))
                     .limit(1)):
        cloud = router.ai_on(db)
        try:
            made["listings"] = len(listings.generate(db, p, 2, use_ai=cloud, confirmed=confirmed))
        except AppError as e:
            if not cloud or e.code in ("draft_limit", "cost_confirmation"):
                raise
            made["notes"].append(f"AI was not available ({e.message}) so the text was built from your own facts.")
            made["listings"] = len(listings.generate(db, p, 2, use_ai=False))
        if not cloud:
            made["notes"].append("No cloud AI is connected, so the text was built from your own facts.")
    step(85, "Checking Etsy's rules")
    li = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status == "draft").order_by(Listing.variant.desc()).limit(1))
    if li:
        made["verdict"] = compliance.review(db, p, li).verdict
    studio.refresh_stage(db, p)
    audit(db, "product", "prepare", entity=p, summary=f"{made['images']} pictures, {made['listings']} listings")
    return made


def checklist(db: Session, p: Product) -> list[dict[str, Any]]:
    """Everything between now and publishing, in buyer-facing language."""
    v = studio.approved_version(db, p)
    imgs = db.execute(select(ProductImage.kind, ProductImage.status).where(ProductImage.product_id == p.id)).all()
    ok = [k for k, s in imgs if s == "approved"]
    li = db.scalar(select(Listing).where(Listing.product_id == p.id).order_by(Listing.updated_at.desc()).limit(1))
    live = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status.in_(("approved", "etsy_draft", "published"))).limit(1))
    approved = bool(live and live.approved_hash == compliance.state_hash(db, p, live)) or bool(live and live.status == "published")
    out = []
    if p.business_model == "digital":
        from ..models import DigitalFile
        n = db.scalar(select(func.count()).select_from(DigitalFile).where(DigitalFile.product_id == p.id))
        out.append({"label": "Files buyers download", "done": bool(n), "tab": "files", "hint": f"{n} added" if n else "Generate or upload them"})
    if p.business_model == "pod" or v:
        out.append({"label": "Design approved", "done": v is not None, "tab": "design", "hint": "Ready to print" if v else "Choose the version you like"})
    out.append({"label": "Pictures approved", "done": bool(ok), "tab": "images", "hint": f"{len(ok)} of {len(imgs)} approved" if imgs else "None yet"})
    if p.business_model == "pod":
        real = bool({"photo", "supplier_mockup", "template_mockup"} & set(ok))
        out.append({"label": "A realistic picture", "done": real, "tab": "images", "optional": True,
                    "hint": "Supplier mockup or photo" if real else "Drawings alone look less convincing to buyers"})
    if p.business_model == "pod":
        out.append({"label": "Who prints it", "done": bool(p.supplier), "tab": "costs", "hint": p.supplier.title() if p.supplier else "Etsy requires the name"})
    out.append({"label": "Price set", "done": p.price is not None, "tab": "costs", "hint": f"{p.price:.2f} {p.currency}" if p.price else "Needed for profit"})
    out.append({"label": "Listing written", "done": li is not None, "tab": "listing", "hint": li.title[:60] if li else "Title, description, tags"})
    out.append({"label": "You approved it", "done": approved, "tab": "listing", "hint": "Nothing is published without this"})
    out.append({"label": "On Etsy", "done": p.stage == "published", "tab": "listing", "hint": "Live" if p.stage == "published" else "Private draft" if p.stage == "etsy_draft" else "After you approve it"})
    return out


def ai_status(db: Session) -> dict[str, Any]:
    """Which AI the owner can use right now, without spending anything."""
    out: dict[str, Any] = {"cloud": [p for p in ("anthropic", "openai", "gemini") if get_credential(db, p)], "ollama": False, "ollama_note": ""}
    try:
        msg = router.test_provider(db, "ollama")
        out["ollama"], out["ollama_note"] = "none" not in msg, msg
    except AppError as e:
        out["ollama_note"] = e.message
    out["images"] = bool({"openai", "gemini"} & set(out["cloud"]))
    return out
