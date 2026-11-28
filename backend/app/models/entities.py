"""Database schema.

Two conventions run through every table that can hold business numbers:
  environment  'live' | 'simulation'               - the two worlds are never aggregated together
  nature       'actual'/'observed' | 'estimated' | 'simulated'
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Row, utcnow

Money = Numeric(14, 4)


def env_check() -> CheckConstraint:
    return CheckConstraint("environment in ('live','simulation')", name="environment")


# ---- identity & platform -------------------------------------------------------------------------
class User(Row):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(255), unique=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="owner")  # owner | operator | viewer
    is_active: Mapped[bool] = mapped_column(default=True)


class AuthSession(Row):
    __tablename__ = "auth_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]
    user: Mapped[User] = relationship(lazy="joined")


class Setting(Row):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), unique=True)
    value: Mapped[dict[str, Any]]


class Credential(Row):
    __tablename__ = "credentials"
    provider: Mapped[str] = mapped_column(String(40), unique=True)
    secret: Mapped[str] = mapped_column(Text)  # Fernet token
    hint: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(20), default="untested")  # untested | ok | error
    status_message: Mapped[str] = mapped_column(Text, default="")
    last_tested_at: Mapped[datetime | None]


class AuditLog(Row):
    __tablename__ = "audit_logs"
    actor: Mapped[str] = mapped_column(String(255), default="system")
    category: Mapped[str] = mapped_column(String(40), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    outcome: Mapped[str] = mapped_column(String(16), default="ok")  # ok | blocked | error


class Notification(Row):
    __tablename__ = "notifications"
    level: Mapped[str] = mapped_column(String(16), default="info")
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(200), default="")
    dedupe_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    read_at: Mapped[datetime | None]


class Job(Row):
    __tablename__ = "jobs"
    kind: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    progress: Mapped[int] = mapped_column(default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)
    log: Mapped[list[Any]] = mapped_column(default=list)
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(32), default="", index=True)
    trigger: Mapped[str] = mapped_column(String(16), default="manual")  # manual | schedule
    dedupe_key: Mapped[str | None] = mapped_column(String(120), index=True)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class IdempotencyKey(Row):
    """One row per external side effect. The unique constraint is the duplicate-operation guarantee."""
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(160), unique=True)
    action: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | done | failed | unknown
    response: Mapped[dict[str, Any]] = mapped_column(default=dict)


# ---- AI ------------------------------------------------------------------------------------------
class AiModel(Row):
    __tablename__ = "ai_models"
    __table_args__ = (UniqueConstraint("provider", "model"),)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    tier: Mapped[str] = mapped_column(String(16))  # light | standard | complex | image | local
    input_per_mtok: Mapped[Decimal] = mapped_column(Money, default=0)
    output_per_mtok: Mapped[Decimal] = mapped_column(Money, default=0)
    per_image: Mapped[Decimal | None] = mapped_column(Money)  # planning estimate for image models
    enabled: Mapped[bool] = mapped_column(default=True)
    price_source: Mapped[str] = mapped_column(Text, default="")
    price_verified_on: Mapped[date | None]


class AiCall(Row):
    __tablename__ = "ai_calls"
    agent: Mapped[str] = mapped_column(String(40), index=True)
    task: Mapped[str] = mapped_column(String(60))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    prompt_key: Mapped[str] = mapped_column(String(60), default="")
    prompt_version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(16), default="ok")  # ok | error | cached | reserved
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    images: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Money, default=0)
    cost_nature: Mapped[str] = mapped_column(String(12), default="actual")  # actual (from usage) | estimated
    latency_ms: Mapped[int] = mapped_column(default=0)
    error: Mapped[str] = mapped_column(Text, default="")


class AiCache(Row):
    __tablename__ = "ai_cache"
    key: Mapped[str] = mapped_column(String(64), unique=True)
    response: Mapped[dict[str, Any]]
    expires_at: Mapped[datetime]


class PromptVersion(Row):
    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("key", "version"),)
    key: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int]
    body: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=False)
    author: Mapped[str] = mapped_column(String(255), default="system")


# ---- finance reference data ----------------------------------------------------------------------
class FeeRule(Row):
    """Versioned, sourced fee data. Never hardcode a marketplace fee in code; add a row here."""
    __tablename__ = "fee_rules"
    code: Mapped[str] = mapped_column(String(40), index=True)
    label: Mapped[str] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(2), default="MA")
    percent: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=0)
    fixed_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    fixed_currency: Mapped[str] = mapped_column(String(3), default="USD")
    base: Mapped[str] = mapped_column(String(24), default="item_and_shipping")
    threshold_amount: Mapped[Decimal | None] = mapped_column(Money)
    enabled: Mapped[bool] = mapped_column(default=True)
    effective_from: Mapped[date]
    effective_to: Mapped[date | None]
    source_url: Mapped[str] = mapped_column(Text, default="")
    verified_on: Mapped[date | None]
    verification: Mapped[str] = mapped_column(String(20), default="unverified")  # official|third_party|unverified|user
    notes: Mapped[str] = mapped_column(Text, default="")


class FxRate(Row):
    __tablename__ = "fx_rates"
    base: Mapped[str] = mapped_column(String(3))
    quote: Mapped[str] = mapped_column(String(3))
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    as_of: Mapped[date]
    source: Mapped[str] = mapped_column(String(120))


class LedgerEntry(Row):
    __tablename__ = "ledger_entries"
    __table_args__ = (env_check(), UniqueConstraint("environment", "external_ref", name="uq_ledger_external"))
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    nature: Mapped[str] = mapped_column(String(12), default="actual")
    occurred_at: Mapped[datetime] = mapped_column(index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)  # positive = in, negative = out, in `currency`
    currency: Mapped[str] = mapped_column(String(3))
    amount_base: Mapped[Decimal] = mapped_column(Money)  # converted to reporting currency when recorded
    base_currency: Mapped[str] = mapped_column(String(3), default="USD")
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(40), default="manual")
    external_ref: Mapped[str | None] = mapped_column(String(160))


# ---- research ------------------------------------------------------------------------------------
class ResearchImport(Row):
    __tablename__ = "research_imports"
    source: Mapped[str] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(255), default="")
    rows: Mapped[int] = mapped_column(default=0)
    skipped: Mapped[int] = mapped_column(default=0)
    notes: Mapped[str] = mapped_column(Text, default="")


class DataSource(Row):
    """Owner's choices and the last known health of one market data source. Definitions live in code."""
    __tablename__ = "data_sources"
    key: Mapped[str] = mapped_column(String(40), unique=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    daily_limit: Mapped[Decimal] = mapped_column(Money, default=0)  # in the source's own unit (credits, USD)
    monthly_limit: Mapped[Decimal] = mapped_column(Money, default=0)
    status: Mapped[str] = mapped_column(String(24), default="unknown")
    message: Mapped[str] = mapped_column(Text, default="")
    last_success_at: Mapped[datetime | None]
    last_attempt_at: Mapped[datetime | None]
    quota: Mapped[dict[str, Any]] = mapped_column(default=dict)
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)


class SourceCall(Row):
    """Every outside request that can cost something, reserved before it is made."""
    __tablename__ = "source_calls"
    source: Mapped[str] = mapped_column(String(40), index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), index=True)
    what: Mapped[str] = mapped_column(String(80), default="")
    cost: Mapped[Decimal] = mapped_column(Money, default=0)
    unit: Mapped[str] = mapped_column(String(12), default="")
    status: Mapped[str] = mapped_column(String(16), default="reserved")  # reserved | ok | error


class CollectionRun(Row):
    __tablename__ = "collection_runs"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    period: Mapped[str] = mapped_column(String(12))  # today | 7d | 30d | custom
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    trigger: Mapped[str] = mapped_column(String(16), default="manual")
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | succeeded | partial | failed | cancelled
    stages: Mapped[list[Any]] = mapped_column(default=list)
    sources: Mapped[dict[str, Any]] = mapped_column(default=dict)
    counts: Mapped[dict[str, Any]] = mapped_column(default=dict)
    summary: Mapped[dict[str, Any]] = mapped_column(default=dict)  # conclusions only, never licensed raw figures
    ai_cost_usd: Mapped[Decimal] = mapped_column(Money, default=0)
    job_id: Mapped[str | None] = mapped_column(String(32))
    started_by: Mapped[str] = mapped_column(String(255), default="")
    finished_at: Mapped[datetime | None]


class KeywordCandidate(Row):
    """Something worth checking. A candidate is never evidence, wherever it came from."""
    __tablename__ = "keyword_candidates"
    __table_args__ = (env_check(), UniqueConstraint("environment", "phrase", name="uq_candidate_phrase"))
    environment: Mapped[str] = mapped_column(String(12), default="live")
    run_id: Mapped[str | None] = mapped_column(String(32), index=True)
    phrase: Mapped[str] = mapped_column(String(160))
    topic: Mapped[str] = mapped_column(String(120), default="")
    origin: Mapped[str] = mapped_column(String(40))  # ai | calendar | alura | pinterest | rules
    origin_detail: Mapped[str] = mapped_column(Text, default="")
    theme: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(16), default="candidate")  # candidate | validated | topic_only | unverified | rejected
    reason: Mapped[str] = mapped_column(Text, default="")
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)


class Observation(Row):
    __tablename__ = "observations"
    __table_args__ = (Index("ix_obs_kw_metric", "keyword", "metric"), env_check(),
                      UniqueConstraint("environment", "fingerprint", name="uq_observation_fingerprint"))
    environment: Mapped[str] = mapped_column(String(12), default="live")
    import_id: Mapped[str | None] = mapped_column(ForeignKey("research_imports.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str] = mapped_column(String(160), index=True)
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    unit: Mapped[str] = mapped_column(String(20), default="")
    period: Mapped[str] = mapped_column(String(20), default="")  # e.g. 2026-10 or 2026-10-04
    country: Mapped[str] = mapped_column(String(8), default="")
    source: Mapped[str] = mapped_column(String(60))
    source_detail: Mapped[str] = mapped_column(Text, default="")
    retrieved_at: Mapped[datetime] = mapped_column(default=utcnow)
    confidence: Mapped[str] = mapped_column(String(8), default="medium")  # low | medium | high
    nature: Mapped[str] = mapped_column(String(12), default="observed")  # observed | estimated | simulated
    # What the number measures: etsy | google_search | google_trends | pinterest | wikipedia | calendar
    scope: Mapped[str] = mapped_column(String(20), default="", server_default="")
    observed_on: Mapped[date | None]  # the date the figure describes, which is not the date it was fetched
    expires_at: Mapped[datetime | None] = mapped_column(index=True)  # licence limit on keeping the raw figure
    run_id: Mapped[str | None] = mapped_column(String(32), index=True)
    fingerprint: Mapped[str | None] = mapped_column(String(64))


class ResearchDocument(Row):
    """Untrusted text (reviews, notes) supplied by the user for analysis."""
    __tablename__ = "research_documents"
    kind: Mapped[str] = mapped_column(String(20), default="reviews")
    topic: Mapped[str] = mapped_column(String(160))
    source: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    analysis: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Opportunity(Row):
    __tablename__ = "opportunities"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live")
    name: Mapped[str] = mapped_column(String(200))
    business_model: Mapped[str] = mapped_column(String(20))  # pod | digital | craft_supply
    product_type: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(120), default="")
    audience: Mapped[str] = mapped_column(Text, default="")
    keywords: Mapped[list[Any]] = mapped_column(default=list)
    concept: Mapped[str] = mapped_column(Text, default="")
    differentiation: Mapped[str] = mapped_column(Text, default="")
    risks: Mapped[list[Any]] = mapped_column(default=list)
    evidence: Mapped[list[Any]] = mapped_column(default=list)
    inputs: Mapped[dict[str, Any]] = mapped_column(default=dict)     # price/cost inputs with provenance
    economics: Mapped[dict[str, Any]] = mapped_column(default=dict)  # profitability engine output
    scoring: Mapped[dict[str, Any]] = mapped_column(default=dict)
    score: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0, index=True)
    filters: Mapped[list[Any]] = mapped_column(default=list)
    eligible: Mapped[bool] = mapped_column(default=False)
    supplier: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)  # new|saved|approved|rejected
    origin: Mapped[str] = mapped_column(String(20), default="manual")  # manual | ai
    decided_by: Mapped[str] = mapped_column(String(255), default="")
    decided_at: Mapped[datetime | None]
    run_id: Mapped[str | None] = mapped_column(String(32), index=True)
    data_expired: Mapped[bool] = mapped_column(default=False, server_default="false")


# ---- product creation ----------------------------------------------------------------------------
class Product(Row):
    __tablename__ = "products"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live")
    opportunity_id: Mapped[str | None] = mapped_column(ForeignKey("opportunities.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200))
    business_model: Mapped[str] = mapped_column(String(20))
    product_type: Mapped[str] = mapped_column(String(40))
    sku: Mapped[str] = mapped_column(String(40), unique=True)
    stage: Mapped[str] = mapped_column(String(20), default="design", index=True)
    price: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    production_cost: Mapped[Decimal | None] = mapped_column(Money)
    shipping_cost: Mapped[Decimal | None] = mapped_column(Money)
    shipping_price: Mapped[Decimal] = mapped_column(Money, default=0)
    cost_nature: Mapped[str] = mapped_column(String(12), default="estimated")
    cost_source: Mapped[str] = mapped_column(String(200), default="")
    supplier: Mapped[str] = mapped_column(String(40), default="")
    supplier_ref: Mapped[dict[str, Any]] = mapped_column(default=dict)
    personalization: Mapped[list[Any]] = mapped_column(default=list)
    etsy_listing_id: Mapped[str | None] = mapped_column(String(40), index=True)
    meta: Mapped[dict[str, Any]] = mapped_column(default=dict)
    archived: Mapped[bool] = mapped_column(default=False)


class Asset(Row):
    __tablename__ = "assets"
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(80))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    width: Mapped[int | None]
    height: Mapped[int | None]
    meta: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Design(Row):
    __tablename__ = "designs"
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | approved | rejected
    creative_brief: Mapped[str] = mapped_column(Text, default="")
    human_contribution: Mapped[str] = mapped_column(Text, default="")
    approved_version_id: Mapped[str | None] = mapped_column(String(32))
    versions: Mapped[list["DesignVersion"]] = relationship(order_by="DesignVersion.number",
                                                           cascade="all, delete-orphan")


class DesignVersion(Row):
    __tablename__ = "design_versions"
    __table_args__ = (UniqueConstraint("design_id", "number"),)
    design_id: Mapped[str] = mapped_column(ForeignKey("designs.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    parent_id: Mapped[str | None] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(24))  # ai | typography | upload | edit
    ai_used: Mapped[bool] = mapped_column(default=False)
    simulated: Mapped[bool] = mapped_column(default=False)
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    validation: Mapped[dict[str, Any]] = mapped_column(default=dict)
    note: Mapped[str] = mapped_column(Text, default="")
    asset: Mapped[Asset] = relationship(lazy="joined")


class ProductImage(Row):
    """Listing images: mockups, photos, guides."""
    __tablename__ = "product_images"
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    design_version_id: Mapped[str | None] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(160), default="")
    alt_text: Mapped[str] = mapped_column(String(500), default="")
    rank: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | approved | rejected
    ai_used: Mapped[bool] = mapped_column(default=False)
    simulated: Mapped[bool] = mapped_column(default=False)
    rights_confirmed: Mapped[bool] = mapped_column(default=False)
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    asset: Mapped[Asset] = relationship(lazy="joined")


class DigitalFile(Row):
    """Files delivered to the buyer of a digital product."""
    __tablename__ = "digital_files"
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    label: Mapped[str] = mapped_column(String(160), default="")
    generator: Mapped[str] = mapped_column(String(40), default="upload")
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    asset: Mapped[Asset] = relationship(lazy="joined")


class Listing(Row):
    __tablename__ = "listings"
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    variant: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft|approved|rejected|etsy_draft|published
    title: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[Any]] = mapped_column(default=list)
    materials: Mapped[list[Any]] = mapped_column(default=list)
    attributes: Mapped[dict[str, Any]] = mapped_column(default=dict)
    faqs: Mapped[list[Any]] = mapped_column(default=list)
    variations: Mapped[list[Any]] = mapped_column(default=list)
    personalization: Mapped[list[Any]] = mapped_column(default=list)
    price: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    quantity: Mapped[int] = mapped_column(default=1)
    taxonomy_id: Mapped[int | None]
    category: Mapped[str] = mapped_column(String(160), default="")
    who_made: Mapped[str] = mapped_column(String(20), default="i_did")
    when_made: Mapped[str] = mapped_column(String(20), default="made_to_order")
    is_supply: Mapped[bool] = mapped_column(default=False)
    listing_type: Mapped[str] = mapped_column(String(12), default="physical")
    shipping_info: Mapped[str] = mapped_column(Text, default="")
    production_partner: Mapped[dict[str, Any]] = mapped_column(default=dict)
    ai_disclosure: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(12), default="template")  # ai | template | manual
    simulated: Mapped[bool] = mapped_column(default=False)
    quality: Mapped[dict[str, Any]] = mapped_column(default=dict)
    validation: Mapped[list[Any]] = mapped_column(default=list)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    approved_hash: Mapped[str] = mapped_column(String(64), default="")
    approved_by: Mapped[str] = mapped_column(String(255), default="")
    approved_at: Mapped[datetime | None]
    etsy_listing_id: Mapped[str | None] = mapped_column(String(40))
    etsy_state: Mapped[dict[str, Any]] = mapped_column(default=dict)


class ComplianceReport(Row):
    __tablename__ = "compliance_reports"
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    listing_id: Mapped[str | None] = mapped_column(String(32))
    verdict: Mapped[str] = mapped_column(String(16))  # pass | review | fail
    findings: Mapped[list[Any]] = mapped_column(default=list)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    acknowledged_by: Mapped[str] = mapped_column(String(255), default="")
    acknowledged_at: Mapped[datetime | None]


class IpTerm(Row):
    __tablename__ = "ip_terms"
    term: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="brand")  # brand | character | phrase | person
    severity: Mapped[str] = mapped_column(String(8), default="block")  # block | review


# ---- integrations --------------------------------------------------------------------------------
class Shop(Row):
    __tablename__ = "shops"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live")
    etsy_shop_id: Mapped[str] = mapped_column(String(40), unique=True)
    etsy_user_id: Mapped[str] = mapped_column(String(40), default="")
    name: Mapped[str] = mapped_column(String(120), default="")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    scopes: Mapped[str] = mapped_column(Text, default="")
    token: Mapped[str] = mapped_column(Text, default="")  # Fernet token
    token_expires_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(16), default="connected")
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)  # shipping profile, readiness state, partners
    last_sync_at: Mapped[datetime | None]


class SupplierItem(Row):
    """Supplier catalogue offer. Costs may come from an API or be entered by hand; provenance is recorded."""
    __tablename__ = "supplier_items"
    __table_args__ = (env_check(),
                      UniqueConstraint("environment", "provider", "external_id", "variant", name="uq_supplier_item"))
    environment: Mapped[str] = mapped_column(String(12), default="live")
    provider: Mapped[str] = mapped_column(String(40), index=True)
    external_id: Mapped[str] = mapped_column(String(120))
    variant: Mapped[str] = mapped_column(String(120), default="")
    product_type: Mapped[str] = mapped_column(String(40), default="", index=True)
    title: Mapped[str] = mapped_column(String(255))
    print_provider: Mapped[str] = mapped_column(String(120), default="")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    production_cost: Mapped[Decimal | None] = mapped_column(Money)
    shipping_cost: Mapped[Decimal | None] = mapped_column(Money)
    regions: Mapped[list[Any]] = mapped_column(default=list)
    delivery_days_min: Mapped[int | None]
    delivery_days_max: Mapped[int | None]
    in_stock: Mapped[bool | None]
    reliability: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))  # 0-100, documented only
    reliability_source: Mapped[str] = mapped_column(String(200), default="")
    nature: Mapped[str] = mapped_column(String(12), default="observed")
    source: Mapped[str] = mapped_column(String(120), default="")
    specs: Mapped[dict[str, Any]] = mapped_column(default=dict)
    retrieved_at: Mapped[datetime] = mapped_column(default=utcnow)


# ---- orders --------------------------------------------------------------------------------------
class Order(Row):
    __tablename__ = "orders"
    __table_args__ = (env_check(), UniqueConstraint("environment", "external_id", name="uq_order_external"))
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    shop_id: Mapped[str | None] = mapped_column(ForeignKey("shops.id", ondelete="SET NULL"))
    external_id: Mapped[str] = mapped_column(String(60))
    ordered_at: Mapped[datetime] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(24), default="new", index=True)
    issues: Mapped[list[Any]] = mapped_column(default=list)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    subtotal: Mapped[Decimal] = mapped_column(Money, default=0)
    shipping_charged: Mapped[Decimal] = mapped_column(Money, default=0)
    tax: Mapped[Decimal] = mapped_column(Money, default=0)
    discount: Mapped[Decimal] = mapped_column(Money, default=0)
    total: Mapped[Decimal] = mapped_column(Money, default=0)
    refunded: Mapped[Decimal] = mapped_column(Money, default=0)
    buyer: Mapped[str] = mapped_column(Text, default="")  # encrypted name/address (personal data)
    country: Mapped[str] = mapped_column(String(2), default="")
    buyer_message: Mapped[str] = mapped_column(Text, default="")
    ship_by: Mapped[datetime | None]
    shipped_at: Mapped[datetime | None]
    tracking_code: Mapped[str] = mapped_column(String(80), default="")
    tracking_carrier: Mapped[str] = mapped_column(String(60), default="")
    tracking_synced: Mapped[bool] = mapped_column(default=False)
    profit: Mapped[dict[str, Any]] = mapped_column(default=dict)
    source: Mapped[str] = mapped_column(String(30), default="etsy")
    items: Mapped[list["OrderItem"]] = relationship(cascade="all, delete-orphan")


class OrderItem(Row):
    __tablename__ = "order_items"
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), index=True)
    external_listing_id: Mapped[str] = mapped_column(String(40), default="")
    sku: Mapped[str] = mapped_column(String(60), default="")
    title: Mapped[str] = mapped_column(Text, default="")
    quantity: Mapped[int] = mapped_column(default=1)
    price: Mapped[Decimal] = mapped_column(Money, default=0)
    variations: Mapped[list[Any]] = mapped_column(default=list)
    personalization: Mapped[str] = mapped_column(Text, default="")
    is_digital: Mapped[bool] = mapped_column(default=False)


class Fulfillment(Row):
    __tablename__ = "fulfillments"
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)
    provider: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24), default="prepared", index=True)
    payload: Mapped[str] = mapped_column(Text, default="")  # encrypted: contains the shipping address
    cost: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    cost_nature: Mapped[str] = mapped_column(String(12), default="estimated")
    external_id: Mapped[str] = mapped_column(String(80), default="")
    approved_by: Mapped[str] = mapped_column(String(255), default="")
    submitted_at: Mapped[datetime | None]
    error: Mapped[str] = mapped_column(Text, default="")


# ---- engagement ----------------------------------------------------------------------------------
class CustomerCase(Row):
    __tablename__ = "customer_cases"
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    category: Mapped[str] = mapped_column(String(40))
    customer_message: Mapped[str] = mapped_column(Text)
    draft: Mapped[str] = mapped_column(Text, default="")
    facts_used: Mapped[list[Any]] = mapped_column(default=list)
    warnings: Mapped[list[Any]] = mapped_column(default=list)
    origin: Mapped[str] = mapped_column(String(12), default="")
    needs_approval: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|drafted|approved|sent_manually|closed
    approved_by: Mapped[str] = mapped_column(String(255), default="")


class Campaign(Row):
    __tablename__ = "campaigns"
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(40))
    starts_on: Mapped[date | None]
    ends_on: Mapped[date | None]
    budget: Mapped[Decimal] = mapped_column(Money, default=0)
    brief: Mapped[str] = mapped_column(Text, default="")
    metrics: Mapped[dict[str, Any]] = mapped_column(default=dict)  # entered manually, labelled as such
    status: Mapped[str] = mapped_column(String(16), default="draft")


class ContentItem(Row):
    __tablename__ = "content_items"
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(255), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list[Any]] = mapped_column(default=list)
    asset_id: Mapped[str | None] = mapped_column(String(32))
    scheduled_for: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|approved|published_manually|rejected
    warnings: Mapped[list[Any]] = mapped_column(default=list)


class Recommendation(Row):
    __tablename__ = "recommendations"
    environment: Mapped[str] = mapped_column(String(12), default="live")
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    supporting_data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    reasoning: Mapped[str] = mapped_column(Text)
    expected_benefit: Mapped[str] = mapped_column(Text)
    risks: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String(8))
    action: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(10), default="rules")  # rules | ai
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|accepted|dismissed|done
    dedupe_key: Mapped[str] = mapped_column(String(120), index=True)
    product_id: Mapped[str | None] = mapped_column(String(32))


class ListingStat(Row):
    """Visit snapshots per product and day; imported or synchronised, never invented."""
    __tablename__ = "listing_stats"
    __table_args__ = (env_check(), UniqueConstraint("environment", "product_id", "day", name="uq_listing_stat"))
    environment: Mapped[str] = mapped_column(String(12), default="live")
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    day: Mapped[date]
    impressions: Mapped[int | None]  # not offered by the Etsy API: entered from Etsy's Stats page, or unknown
    views: Mapped[int | None]  # page views (the Etsy API's cumulative `views` counter); not the same as visits
    visits: Mapped[int | None]  # visits from Shop Manager; unknown when only views were synchronised
    favorites: Mapped[int] = mapped_column(default=0)
    ad_spend: Mapped[Decimal] = mapped_column(Money, default=0)
    source: Mapped[str] = mapped_column(String(60), default="manual")
    nature: Mapped[str] = mapped_column(String(12), default="actual")


# ---- simplified workflow -------------------------------------------------------------------------
class Workflow(Row):
    """A durable, resumable sequence of steps that coordinates existing services.

    Each step records its own status, so a restart continues from the first unfinished step. Steps that write to
    Etsy or a supplier are protected by `guard.once`, so resuming them can never repeat a side effect.
    """
    __tablename__ = "workflows"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    kind: Mapped[str] = mapped_column(String(24), index=True)  # discover | prepare | publish
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(32), default="", index=True)
    # queued | running | succeeded | partial | blocked | failed | cancelled | review
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    steps: Mapped[list[Any]] = mapped_column(default=list)
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)
    message: Mapped[str] = mapped_column(Text, default="")
    job_id: Mapped[str | None] = mapped_column(String(32))
    started_by: Mapped[str] = mapped_column(String(255), default="")
    finished_at: Mapped[datetime | None]


class PromptSet(Row):
    """One version of the creative brief and the ready-to-copy image prompts for a product. Old versions are kept."""
    __tablename__ = "prompt_sets"
    __table_args__ = (UniqueConstraint("product_id", "version"),)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    version: Mapped[int]
    direction: Mapped[str] = mapped_column(Text, default="")  # the owner's requested creative direction, if any
    brief: Mapped[dict[str, Any]] = mapped_column(default=dict)
    master: Mapped[str] = mapped_column(Text, default="")
    prompts: Mapped[list[Any]] = mapped_column(default=list)  # [{key, role, title, production, transparent, size, prompt}]
    checklist: Mapped[list[Any]] = mapped_column(default=list)
    origin: Mapped[str] = mapped_column(String(12), default="rules")  # rules | ai
    active: Mapped[bool] = mapped_column(default=True)
    author: Mapped[str] = mapped_column(String(255), default="system")


# ---- learning ------------------------------------------------------------------------------------
class Decision(Row):
    """Every business decision with its reason and the evidence seen at the time, so outcomes can be compared later."""
    __tablename__ = "decisions"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    entity_type: Mapped[str] = mapped_column(String(24), index=True)  # opportunity | product | experiment
    entity_id: Mapped[str] = mapped_column(String(32), index=True)
    entity_name: Mapped[str] = mapped_column(String(200), default="")
    decision: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[dict[str, Any]] = mapped_column(default=dict)
    actor: Mapped[str] = mapped_column(String(255), default="system")


class Experiment(Row):
    """A controlled change with a hypothesis, measured against the period before it started."""
    __tablename__ = "experiments"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    hypothesis: Mapped[str] = mapped_column(Text)
    change: Mapped[str] = mapped_column(Text, default="")
    metric: Mapped[str] = mapped_column(String(20), default="orders")  # visits | favorites | orders | conversion | revenue | profit
    target: Mapped[str] = mapped_column(Text, default="")
    budget: Mapped[Decimal] = mapped_column(Money, default=0)
    time_minutes: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(16), default="planned", index=True)  # planned | running | concluded | abandoned
    started_at: Mapped[datetime | None]
    review_on: Mapped[date | None]
    ended_at: Mapped[datetime | None]
    baseline: Mapped[dict[str, Any]] = mapped_column(default=dict)
    observed: Mapped[dict[str, Any]] = mapped_column(default=dict)
    verdict: Mapped[str] = mapped_column(String(20), default="")  # improve | maintain | reprice | expand | pause | discontinue | collect_more
    outcome: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(255), default="")


class Commitment(Row):
    """A planned or running expense held against the capital policy: reserved -> committed -> settled, or released / unknown.

    One row per idempotency key, so a retry or a second click can never hold the same money twice. 'unknown' means the
    provider may have charged: it keeps holding the money until a person resolves it.
    """
    __tablename__ = "commitments"
    __table_args__ = (env_check(), UniqueConstraint("environment", "key", name="uq_commitment_key"))
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    key: Mapped[str] = mapped_column(String(160))
    budget: Mapped[str] = mapped_column(String(20), default="")  # listing | experiment | advertising | software | contingency | '' (reserve only)
    operation: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Money)  # in the reporting currency
    currency: Mapped[str] = mapped_column(String(3))
    state: Mapped[str] = mapped_column(String(12), default="reserved", index=True)  # reserved | committed | settled | released | unknown
    description: Mapped[str] = mapped_column(Text, default="")
    entity_type: Mapped[str] = mapped_column(String(24), default="")
    entity_id: Mapped[str] = mapped_column(String(32), default="")
    actor: Mapped[str] = mapped_column(String(255), default="system")
    history: Mapped[list[Any]] = mapped_column(default=list)


# ---- research inbox (Phase C) ---------------------------------------------------------------------
class InboxItem(Row):
    """One piece of research the owner brought in. Nothing becomes evidence until the owner verifies it."""
    __tablename__ = "research_inbox"
    __table_args__ = (env_check(), UniqueConstraint("environment", "sha256", name="uq_inbox_sha"))
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    kind: Mapped[str] = mapped_column(String(16))  # csv | xlsx | screenshot | document | keywords | reviews | manual
    filename: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64))
    asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), default="needs_review", index=True)  # needs_review | verified | rejected
    source: Mapped[str] = mapped_column(String(160), default="")  # e.g. Etsy Marketplace Insights, eRank, my shop reviews
    reference: Mapped[str] = mapped_column(Text, default="")  # URL or how to find the original again
    collected_on: Mapped[date | None]
    period: Mapped[str] = mapped_column(String(40), default="")  # what the figures describe, e.g. 2026-10 or last 30 days
    country: Mapped[str] = mapped_column(String(8), default="")
    scope: Mapped[str] = mapped_column(String(20), default="")  # etsy | google_search | google_trends | pinterest | wikipedia | other
    nature: Mapped[str] = mapped_column(String(12), default="observed")  # observed | estimated
    limitations: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")  # document text, OCR text or pasted reviews
    rows: Mapped[list[Any]] = mapped_column(default=list)  # proposed observations with issues
    needs: Mapped[list[Any]] = mapped_column(default=list)  # proposed customer needs with quotes
    notes: Mapped[list[Any]] = mapped_column(default=list)  # extraction notes shown to the owner
    import_id: Mapped[str | None] = mapped_column(String(32))
    verified_by: Mapped[str] = mapped_column(String(255), default="")
    verified_at: Mapped[datetime | None]


class CustomerNeed(Row):
    """A customer problem or unmet need, always with the quote it came from. Supplied by the owner, never invented."""
    __tablename__ = "customer_needs"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    inbox_id: Mapped[str | None] = mapped_column(ForeignKey("research_inbox.id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String(160), index=True)  # keyword or product topic it concerns
    kind: Mapped[str] = mapped_column(String(16), default="complaint")  # complaint | request | unmet
    need: Mapped[str] = mapped_column(Text)
    quote: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(160), default="")
    collected_on: Mapped[date | None]


# ---- shop data (first real shop workflow) ---------------------------------------------------------------
class TrafficPeriod(Row):
    """Shop Manager figures for a clearly defined period, as the owner (or a file) reported them.

    Every figure is nullable: a box left empty is unknown, never zero. `kind='snapshot'` rows hold an all-time
    (cumulative) counter read on one day; only the difference between two snapshots becomes a period, so a counter
    entered twice can never inflate a total.
    """
    __tablename__ = "traffic_periods"
    __table_args__ = (env_check(), UniqueConstraint("environment", "fingerprint", name="uq_traffic_fingerprint"),
                      CheckConstraint("ends_on >= starts_on", name="period_order"))
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(10), default="listing")  # listing | shop
    kind: Mapped[str] = mapped_column(String(10), default="period")  # period | snapshot | derived
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    impressions: Mapped[int | None]
    views: Mapped[int | None]
    visits: Mapped[int | None]
    favorites: Mapped[int | None]
    orders: Mapped[int | None]
    units: Mapped[int | None]
    revenue: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | file | etsy_api
    source_detail: Mapped[str] = mapped_column(Text, default="")
    nature: Mapped[str] = mapped_column(String(12), default="actual")
    fingerprint: Mapped[str] = mapped_column(String(64))
    entered_by: Mapped[str] = mapped_column(String(255), default="")


class StatementImport(Row):
    """One Etsy statement file: previewed row by row, then committed with the owner's resolutions."""
    __tablename__ = "statement_imports"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    filename: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    period_start: Mapped[date | None]
    period_end: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(12), default="preview", index=True)  # preview | committed
    rows: Mapped[list[Any]] = mapped_column(default=list)
    resolutions: Mapped[dict[str, Any]] = mapped_column(default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(default=dict)
    actor: Mapped[str] = mapped_column(String(255), default="")
    committed_at: Mapped[datetime | None]


class IdeaEvidence(Row):
    """The owner's link between an idea and one piece of evidence, with its stance. A snapshot keeps what was seen,
    so a decision stays understandable after a licensed figure expires and is deleted."""
    __tablename__ = "idea_evidence"
    __table_args__ = (env_check(),)
    environment: Mapped[str] = mapped_column(String(12), default="live", index=True)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    observation_id: Mapped[str | None] = mapped_column(ForeignKey("observations.id", ondelete="SET NULL"), index=True)
    need_id: Mapped[str | None] = mapped_column(ForeignKey("customer_needs.id", ondelete="CASCADE"), index=True)
    stance: Mapped[str] = mapped_column(String(12), default="supports")  # supports | conflicts | context | ignored
    note: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict[str, Any]] = mapped_column(default=dict)
    actor: Mapped[str] = mapped_column(String(255), default="")
