"""Reference data inserted once on first start. Every figure carries a source and a verification status.

Nothing here is treated as truth by the engines: they read rows from the database, which the user can edit.
Deliberately absent: FX rates (no rate is invented; the user enters or refreshes them).
"""
from datetime import date
from decimal import Decimal as D

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AiModel, FeeRule, IpTerm

VERIFIED = date(2026, 11, 24)
HELP_PROC = "https://help.etsy.com/hc/en-us/articles/115015628847"
HELP_DEPOSIT = "https://help.etsy.com/hc/en-us/articles/360046998234"
HELP_FEES = "https://help.etsy.com/hc/en-us/articles/115014483627"
POLICY = "https://www.etsy.com/legal/fees"

FEES = [
    dict(code="listing", label="Etsy listing fee (per listing, 4 months)", fixed_amount=D("0.20"), base="per_listing",
         source_url=POLICY, verification="official", notes="Also charged again when a sold unit auto-renews."),
    dict(code="transaction", label="Etsy transaction fee", percent=D("6.5"), base="item_and_shipping",
         source_url=POLICY, verification="third_party",
         notes="Item price plus shipping and gift wrap. Policy page blocks automated reading; confirm before live use."),
    dict(code="payment_processing", label="Etsy Payments processing - Morocco", percent=D("4.5"), fixed_amount=D("5"),
         fixed_currency="MAD", base="order_total", source_url=HELP_PROC, verification="official",
         notes="Charged on the order total including shipping and any tax."),
    dict(code="currency_conversion", label="Etsy currency conversion", percent=D("2.5"), base="conversion",
         source_url=HELP_FEES, verification="official",
         notes="Applies only when the listing currency differs from the payout currency."),
    dict(code="deposit", label="Deposit fee below threshold - Morocco", fixed_amount=D("20"), fixed_currency="MAD",
         base="per_deposit", threshold_amount=D("1000"), source_url=HELP_DEPOSIT, verification="official",
         notes="20 MAD when a deposit is under 1,000 MAD. Used in cash-flow forecasting, not per-order profit."),
    dict(code="offsite_ads", label="Etsy Offsite Ads (attributed orders only)", percent=D("15"),
         base="order_total", enabled=False, source_url="https://www.etsy.com/legal/fees", verification="unverified",
         notes="The percentage was NOT confirmed. Verify it in Shop Manager before enabling."),
    dict(code="regulatory_operating", label="Regulatory operating fee", base="item_and_shipping", enabled=False,
         source_url=POLICY, verification="unverified",
         notes="Third-party 2026 lists do not include Morocco. Verify, then enable only if it applies."),
    dict(code="seller_fee_tax", label="Tax on Etsy seller fees", base="seller_fees", enabled=False,
         verification="unverified", notes="Ask your accountant whether Moroccan VAT applies to Etsy's service fees."),
]

ANTH, OAI, GEM = ("https://platform.claude.com/docs/en/about-claude/pricing",
                  "https://developers.openai.com/api/docs/pricing", "https://ai.google.dev/gemini-api/docs/pricing")
MODELS = [
    ("anthropic", "claude-haiku-5-5", "light", "0.10", "0.50", None, ANTH),
    ("anthropic", "claude-sonnet-5-5", "standard", "2", "10", None, ANTH),
    ("anthropic", "claude-opus-5-5", "complex", "4", "20", None, ANTH),
    ("openai", "gpt-6-luna", "light", "0.10", "0.50", None, OAI),
    ("openai", "gpt-6.2-sol", "standard", "2", "10", None, OAI),
    ("openai", "gpt-6.2-astra", "complex", "8", "40", None, OAI),
    # Image output is billed per token; per_image is a conservative planning figure replaced by real usage after a call.
    ("openai", "gpt-image-2.6-flare", "image", "5", "30", "0.20", OAI),
    ("openai", "gpt-image-2.6-sunburst", "image", "5", "30", "0.25", OAI),
    ("gemini", "gemini-3.5-flash-lite", "light", "0.30", "2.50", None, GEM),
    # Introductory $0.75/$3.75 ends 2026-12-31; the later price is stored so budgets never under-count.
    ("gemini", "gemini-3.8-flash", "standard", "1.50", "7.50", None, GEM),
    ("gemini", "gemini-4-neon", "complex", "3", "15", None, GEM),
    ("gemini", "gemini-3.1-flash-image", "image", "0.50", "60", "0.101", GEM),
    ("ollama", "qwen2.5:7b", "local", "0", "0", None, "Runs locally; electricity not counted"),
]

# A small starter list. It catches obvious mistakes only and is not a trademark search.
IP_BLOCK = {
    "brand": "disney marvel nike adidas gucci chanel louis vuitton prada coca-cola pepsi starbucks lego nintendo "
             "pokemon playstation xbox harley-davidson ferrari porsche nfl nba mlb fifa barbie hello kitty sanrio "
             "stanley cup lululemon crocs yeti jeep tesla iphone google etsy",
    "character": "mickey mouse|minnie mouse|harry potter|hogwarts|star wars|baby yoda|grogu|spider-man|spiderman|"
                 "batman|superman|wonder woman|pikachu|bluey|peppa pig|paw patrol|spongebob|elsa frozen|winnie the pooh|"
                 "snoopy|peanuts gang|grinch|shrek|minions|naruto|totoro|studio ghibli|dragon ball|lord of the rings|"
                 "game of thrones|stranger things|rick and morty|the simpsons",
    "person": "taylor swift|swiftie|beyonce|bad bunny|elvis presley|marilyn monroe|frida kahlo|travis kelce",
}
MULTI_BRAND = ["louis vuitton", "hello kitty", "stanley cup"]
IP_REVIEW = ["let's go brandon", "rosebud", "olympics", "super bowl", "boy mom club", "mama bear", "realtor",
             "onesie", "jiu jitsu gracie", "just do it", "i'm lovin' it", "girl dad", "dilly dilly", "velcro"]


def seed(db: Session) -> None:
    if not db.scalar(select(func.count()).select_from(FeeRule)):
        for f in FEES:
            db.add(FeeRule(effective_from=VERIFIED, verified_on=None if f["verification"] == "unverified" else VERIFIED,
                           **f))
    have = {tuple(r) for r in db.execute(select(AiModel.provider, AiModel.model))}
    for p, m, tier, i, o, img, src in MODELS:
        if (p, m) not in have:
            db.add(AiModel(provider=p, model=m, tier=tier, input_per_mtok=D(i), output_per_mtok=D(o),
                           per_image=D(img) if img else None, price_source=src, price_verified_on=VERIFIED))
    if not db.scalar(select(func.count()).select_from(IpTerm)):
        brands = IP_BLOCK["brand"]
        for mb in MULTI_BRAND:
            brands = brands.replace(mb, "")
        for t in [*brands.split(), *MULTI_BRAND]:
            db.add(IpTerm(term=t, kind="brand", severity="block"))
        for kind in ("character", "person"):
            for t in IP_BLOCK[kind].split("|"):
                db.add(IpTerm(term=t, kind=kind, severity="block"))
        for t in IP_REVIEW:
            db.add(IpTerm(term=t, kind="phrase", severity="review"))
    db.flush()
