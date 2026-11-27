"""Customer service drafts and marketing content. Nothing here sends or posts anything."""
import json
import re
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.security import decrypt_json
from ..models import Campaign, ContentItem, CustomerCase, Fulfillment, Listing, Order, Product
from . import compliance
from . import settings as S
from .ai import router
from .platform import audit

CS_CATEGORIES = ("product_question", "personalization", "shipping_question", "delayed_delivery", "refund_request",
                 "damaged_product", "order_modification", "general")
SENSITIVE = {"refund_request", "damaged_product", "order_modification"}


# ---- customer service ----------------------------------------------------------------------------
def case_facts(db: Session, c: CustomerCase) -> dict[str, Any]:
    g = S.load(db, S.General)
    f: dict[str, Any] = {"shop_policies": g.shop_policies or "not recorded"}
    if c.order_id and (o := db.get(Order, c.order_id)):
        f["order"] = {"number": o.external_id, "status": o.status, "ordered_on": o.ordered_at.date().isoformat(),
                      "items": [{"title": i.title, "quantity": i.quantity, "personalization": i.personalization,
                                 "digital": i.is_digital} for i in o.items], "destination_country": o.country}
        if o.buyer:
            f["order"]["buyer_first_name"] = decrypt_json(o.buyer).get("name", "").split(" ")[0]
        f["tracking"] = {"code": o.tracking_code, "carrier": o.tracking_carrier} if o.tracking_code else "none yet"
        ful = db.scalar(select(Fulfillment).where(Fulfillment.order_id == o.id))
        f["production"] = ful.status if ful else "not sent to production yet"
        if o.ship_by:
            f["expected_ship_by"] = o.ship_by.date().isoformat()
    return f


class CsReply(BaseModel):
    reply: str = Field(min_length=20, max_length=3000)
    facts_used: list[str] = Field(max_length=20)
    missing_facts: list[str] = Field(max_length=10)
    suggested_commitments: list[str] = Field(max_length=5)


TEMPLATES = {
    "shipping_question": "Thank you for your message. {status}{tracking} Please let me know if there is anything else I can help with.",
    "delayed_delivery": "I'm sorry your order is taking longer than you hoped. {status}{tracking} I will look into this and reply with "
                        "what I find.",
    "refund_request": "Thank you for telling me about this. I'm sorry the order did not work out as you expected. I will review your "
                      "request and reply shortly. Could you share a little more about what went wrong?",
    "damaged_product": "I'm sorry your item arrived like this. Could you please send a photo of the item and its packaging? I will "
                       "review it as soon as I have it.",
    "order_modification": "Thank you for letting me know. I will check whether your order can still be changed and reply shortly. {status}",
    "personalization": "Thank you for reaching out. Could you confirm the exact text you would like, including capital letters and spacing?",
    "product_question": "Thank you for your interest. I want to give you an accurate answer, so I will check the details and reply shortly.",
    "general": "Thank you for your message. I will look into this and get back to you shortly.",
}


def _template(c: CustomerCase, f: dict) -> str:
    o = f.get("order")
    labels = {"new": "Your order has been received.", "ready": "Your order is being prepared.", "in_production": "Your order is in "
              "production.", "shipped": "Your order has shipped.", "delivered": "Your order is marked as delivered.",
              "needs_attention": "Your order is being reviewed."}
    status = labels.get(o["status"], "") + " " if o else ""
    tr = f.get("tracking")
    t = f"The tracking number is {tr['code']}" + (f" with {tr['carrier']}." if tr["carrier"] else ".") if isinstance(tr, dict) else ""
    hello = f"Hello {o['buyer_first_name']}," if o and o.get("buyer_first_name") else "Hello,"
    return f"{hello}\n\n{TEMPLATES[c.category].format(status=status, tracking=t).strip()}\n\nKind regards"


_PROMISE = re.compile(r"\b(i('ll| will) (refund|replace|send (you )?a (new|replacement))|full refund|guarantee|will arrive (by|on)|"
                      r"has been refunded|i have (refunded|cancelled|canceled))\b", re.I)
_TRACKISH = re.compile(r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{10,30}\b")


def check_reply(text: str, facts: dict) -> list[str]:
    """Deterministic post-checks: invented tracking numbers, dates and commitments are caught whoever wrote the text."""
    blob = json.dumps(facts, default=str)
    w = []
    for m in set(_TRACKISH.findall(text)):
        if m not in blob:
            w.append(f"“{m}” looks like a tracking or order number that is not in the records")
    if m := _PROMISE.search(text):
        w.append(f"Contains a commitment: “{m.group(0)}”. This needs your decision.")
    for m in set(re.findall(r"\b\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December)\b"
                            r"|\b20\d\d-\d\d-\d\d\b|\b(?:in|within) \d+(?:-\d+)? (?:business )?days\b", text)):
        if m not in blob:
            w.append(f"Mentions a date or timeframe that is not in the records: “{m}”")
    if re.search(r"https?://|www\.|@\w+\.\w", text):
        w.append("Contains a link or email address; Etsy restricts moving conversations off Etsy")
    return w


def draft_reply(db: Session, c: CustomerCase, use_ai: bool = True, confirmed: bool = False) -> CustomerCase:
    f = case_facts(db, c)
    warnings: list[str] = []
    if use_ai:
        g = S.load(db, S.General)
        r = router.run(db, agent="customer_service", task="customer reply", tier="light", prompt="customer_reply",
                       variables=dict(voice=g.brand_voice, category=c.category.replace("_", " ")), schema=CsReply,
                       data="FACTS\n" + json.dumps(f, indent=1, default=str), untrusted={"customer-message": c.customer_message},
                       simulate=lambda: CsReply(reply="[Simulated]\n" + _template(c, f), facts_used=[], missing_facts=[],
                                                suggested_commitments=[]), confirmed=confirmed)
        c.draft, c.facts_used, c.origin = r.value.reply, r.value.facts_used, "simulated" if r.simulated else "ai"
        warnings += [f"Missing information: {x}" for x in r.value.missing_facts]
        warnings += [f"Suggested commitment for you to decide: {x}" for x in r.value.suggested_commitments]
    else:
        c.draft, c.facts_used, c.origin = _template(c, f), [k for k in f if k != "shop_policies"], "template"
    warnings += check_reply(c.draft, f)
    c.warnings, c.needs_approval, c.status = warnings, True, "drafted"
    if c.category in SENSITIVE:
        c.warnings = [*warnings, "Refunds, cancellations and replacements always need your decision."]
    audit(db, "customer_service", "draft", entity=c, summary=c.category)
    return c


# ---- marketing -----------------------------------------------------------------------------------
CHANNELS = ("pinterest", "instagram", "facebook", "tiktok", "video_script", "ad_copy", "email")


class Content(BaseModel):
    channel: Literal["pinterest", "instagram", "facebook", "tiktok", "video_script", "ad_copy", "email"]
    title: str = Field(max_length=200)
    body: str = Field(min_length=10, max_length=3000)
    hashtags: list[str] = Field(max_length=15)


class ContentSet(BaseModel):
    items: list[Content] = Field(min_length=1, max_length=20)


def _product_facts(db: Session, ids: list[str]) -> list[dict]:
    out = []
    for p in db.scalars(select(Product).where(Product.id.in_(ids))):
        li = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status.in_(("approved", "etsy_draft", "published")))
                       .limit(1))
        out.append({"id": p.id, "name": p.name, "type": p.product_type, "title": li.title if li else p.name,
                    "description": (li.description[:600] if li else p.meta.get("concept", "")),
                    "price": f"{p.price} {p.currency}" if p.price else "not set", "audience": p.meta.get("audience", "")})
    return out


def generate_content(db: Session, c: Campaign, product_ids: list[str], channels: list[str], use_ai: bool = True,
                     confirmed: bool = False) -> list[ContentItem]:
    bad = set(channels) - set(CHANNELS)
    if bad or not channels:
        raise AppError("bad_channel", f"Choose channels from: {', '.join(CHANNELS)}")
    facts = _product_facts(db, product_ids)
    if not facts:
        raise AppError("no_products", "Select at least one product")

    def tmpl() -> ContentSet:
        p = facts[0]
        tags = [re.sub(r"\W", "", w).lower() for w in p["name"].split() if len(w) > 3][:6]
        return ContentSet(items=[Content(channel=ch, title=p["title"][:100], hashtags=tags, body=(
            f"Shot 1: close-up of the design (3s)\nShot 2: the {p['type']} in use (8s)\nShot 3: detail of the finish (6s)\n"
            f"On-screen text: {p['name']}" if ch == "video_script" else f"{p['name']}. {p['description'][:240]}".strip()))
            for ch in channels])
    if use_ai:
        g = S.load(db, S.General)
        r = router.run(db, agent="marketing", task="marketing content", tier="standard", prompt="marketing",
                       variables=dict(channels=", ".join(channels), voice=g.brand_voice), schema=ContentSet,
                       data=json.dumps({"campaign": c.name, "kind": c.kind, "brief": c.brief, "starts": str(c.starts_on),
                                        "ends": str(c.ends_on)}),
                       untrusted={"product-facts": json.dumps(facts, ensure_ascii=False)}, simulate=tmpl, confirmed=confirmed)
        items = [i for i in r.value.items if i.channel in channels]
    else:
        items = tmpl().items
    start = c.starts_on or date.today()
    end = c.ends_on if c.ends_on and c.ends_on > start else start + timedelta(days=14)
    step = max(1, (end - start).days // max(1, len(items)))
    out = []
    for n, i in enumerate(items):
        w = [x.message for x in compliance.ip_scan(db, i.title, i.body)] + [x.message for x in compliance.policy_scan(i.title, i.body)]
        if re.search(r"\b\d{1,2}% off\b|\bdiscount code\b", i.body, re.I) and "discount" not in c.kind:
            w.append("Mentions a discount that is not part of this campaign")
        if i.channel == "pinterest" and (len(i.title) > 100 or len(i.body) > 500):
            w.append("Exceeds Pinterest's 100/500 character guidance")
        it = ContentItem(campaign_id=c.id, product_id=facts[0]["id"] if len(facts) == 1 else None, channel=i.channel,
                         title=i.title, body=i.body, hashtags=[h.lstrip("#") for h in i.hashtags], warnings=w,
                         scheduled_for=start + timedelta(days=n * step))
        db.add(it)
        out.append(it)
    audit(db, "marketing", "generate", entity=c, summary=f"{len(out)} items")
    db.flush()
    return out


def campaign_performance(c: Campaign) -> dict[str, Any]:
    """Derived only from metrics the owner typed in."""
    m = {k: float(v) for k, v in c.metrics.items() if isinstance(v, int | float | str) and str(v).replace(".", "", 1).isdigit()}
    out: dict[str, Any] = {"nature": "actual (entered by you)" if m else "none"}
    if m.get("impressions") and "clicks" in m:
        out["ctr_percent"] = round(m["clicks"] / m["impressions"] * 100, 2)
    if m.get("clicks") and "orders" in m:
        out["conversion_percent"] = round(m["orders"] / m["clicks"] * 100, 2)
    if m.get("spend") and "revenue" in m:
        out["roas"] = round(m["revenue"] / m["spend"], 2)
    if m.get("spend") and m.get("orders"):
        out["cost_per_order"] = round(m["spend"] / m["orders"], 2)
    return out


def seasonal_calendar(today: date, months: int = 6) -> list[dict]:
    """Fixed and computable retail dates; lead time reflects typical Etsy gift shopping, shown as guidance."""
    def nth(y, m, weekday, n):
        d = date(y, m, 1)
        return d + timedelta(days=(weekday - d.weekday()) % 7 + 7 * (n - 1))

    def last(y, m, weekday):
        d = date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)
        return d - timedelta(days=(d.weekday() - weekday) % 7)
    ev = []
    for y in (today.year, today.year + 1):
        ev += [("New Year planning", date(y, 1, 1)), ("Valentine's Day", date(y, 2, 14)), ("Mother's Day (US)", nth(y, 5, 6, 2)),
               ("Father's Day (US, UK)", nth(y, 6, 6, 3)), ("Back to school", date(y, 8, 25)), ("Halloween", date(y, 10, 31)),
               ("Black Friday", nth(y, 11, 3, 4) + timedelta(days=1)), ("Cyber Monday", nth(y, 11, 3, 4) + timedelta(days=4)),
               ("Christmas", date(y, 12, 25)), ("Memorial Day (US)", last(y, 5, 0))]
    horizon = today + timedelta(days=months * 31)
    return [{"name": n, "date": d.isoformat(), "days_away": (d - today).days, "prepare_by": (d - timedelta(days=45)).isoformat()}
            for n, d in sorted(ev, key=lambda x: x[1]) if today <= d <= horizon]
