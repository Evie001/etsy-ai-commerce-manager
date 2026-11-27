"""Business settings: typed, validated, stored in the database."""
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Setting


class General(BaseModel):
    workspace: Literal["simulation", "live"] = "simulation"
    reporting_currency: Literal["USD", "EUR", "GBP", "MAD"] = "USD"
    seller_country: str = "MA"
    payout_currency: Literal["USD", "EUR", "GBP", "MAD"] = "MAD"
    listing_currency: Literal["USD", "EUR", "GBP", "MAD"] = "USD"
    brand_voice: str = "Warm, clear and specific. No hype."
    shop_policies: str = ""
    payout_delay_days: int = Field(7, ge=0, le=90)
    payout_reserve_percent: Decimal = Field(Decimal("0"), ge=0, le=100)
    buyer_data_retention_days: int = Field(90, ge=14, le=730)


class Scoring(BaseModel):
    demand: int = 25
    margin: int = 25
    competition: int = 20
    differentiation: int = 15
    reliability: int = 10
    seasonality: int = 5
    demand_volume_cap: int = Field(20000, ge=10)  # volume that earns 100/100
    competition_listing_cap: int = Field(500000, ge=10)  # competing listings that earn 0/100
    target_margin_percent: Decimal = Field(Decimal("45"), gt=0, le=100)

    @model_validator(mode="after")
    def _sum(self):
        if sum((self.demand, self.margin, self.competition, self.differentiation, self.reliability,
                self.seasonality)) != 100:
            raise ValueError("Scoring weights must add up to 100")
        return self


class Preferences(BaseModel):
    min_margin_percent: Decimal = Field(Decimal("20"), ge=0, le=95)
    min_profit: Decimal = Field(Decimal("3"), ge=0)
    max_production_cost: Decimal = Field(Decimal("30"), gt=0)
    target_countries: list[str] = ["US", "GB"]
    niches: list[str] = []
    business_models: list[Literal["pod", "digital", "craft_supply"]] = ["pod", "digital"]
    risk_tolerance: Literal["low", "medium", "high"] = "low"
    expected_ad_cost_percent: Decimal = Field(Decimal("5"), ge=0, le=60)


class Automation(BaseModel):
    mode: Literal["manual", "semi", "autonomous"] = "semi"
    emergency_stop: bool = False
    live_actions_enabled: bool = False
    research_interval_hours: int = Field(24, ge=1, le=720)
    opportunities_per_run: int = Field(5, ge=1, le=20)
    max_daily_designs: int = Field(10, ge=0, le=200)
    max_daily_drafts: int = Field(5, ge=0, le=100)
    # Publishing always needs an approved listing. This adds a second confirmation at publish time.
    require_publish_confirmation: bool = True
    auto_prepare_fulfillment: bool = True
    auto_submit_fulfillment: bool = False
    auto_sync_tracking: bool = False
    max_order_cost: Decimal = Field(Decimal("60"), ge=0)
    daily_supplier_limit: Decimal = Field(Decimal("150"), ge=0)
    max_financial_exposure: Decimal = Field(Decimal("500"), ge=0)
    ai_daily_limit: Decimal = Field(Decimal("2"), ge=0)
    ai_monthly_limit: Decimal = Field(Decimal("30"), ge=0)
    ai_confirm_above: Decimal = Field(Decimal("0.25"), ge=0)
    ad_monthly_limit: Decimal = Field(Decimal("0"), ge=0)
    max_refund_without_approval: Decimal = Field(Decimal("0"), ge=0)


class AiRouting(BaseModel):
    """tier -> ordered fallback chain of 'provider/model'; agent overrides win over tiers."""
    tiers: dict[str, list[str]] = {
        "light": ["anthropic/claude-haiku-5-5", "openai/gpt-6-luna", "gemini/gemini-3.5-flash-lite",
                  "ollama/qwen2.5:7b"],
        "standard": ["anthropic/claude-sonnet-5-5", "openai/gpt-6.2-sol", "gemini/gemini-3.8-flash",
                     "ollama/qwen2.5:7b"],
        "complex": ["anthropic/claude-opus-5-5", "openai/gpt-6.2-astra", "gemini/gemini-4-neon",
                    "ollama/qwen2.5:7b"],
        "image": ["openai/gpt-image-2.6-flare", "gemini/gemini-3.1-flash-image"],
    }
    agents: dict[str, str] = {}
    cache_hours: int = Field(24, ge=0, le=720)
    allow_simulated: bool = False  # only honoured in the simulation workspace


class Market(BaseModel):
    """One-click and scheduled market data collection."""
    schedule_enabled: bool = False
    every_hours: int = Field(24, ge=1, le=720)
    schedule_period: Literal["today", "7d", "30d"] = "today"
    max_keywords: int = Field(20, ge=5, le=60)
    use_ai: bool = True
    # Generate Product Ideas reuses data newer than this; older data is refreshed first (within budgets).
    stale_after_hours: int = Field(24, ge=1, le=720)


class FreeMode(BaseModel):
    """On by default: nothing that can cost money runs without the owner's explicit permission (services/costs.py)."""
    enabled: bool = True
    exceptions: list[str] = []  # operations the owner allowed despite a possible cost (never for scheduled jobs)
    quota_warn_percent: int = Field(80, ge=10, le=100)


class Capital(BaseModel):
    """Capital policy for a small, cautious start. Amounts are in the reporting currency.

    The starting capital is a planned allocation until a capital deposit is recorded in the ledger.
    """
    starting_capital: Decimal = Field(Decimal("100"), ge=0)
    reserve_minimum: Decimal = Field(Decimal("80"), ge=0)
    listing_budget: Decimal = Field(Decimal("5"), ge=0)
    experiment_budget: Decimal = Field(Decimal("5"), ge=0)
    contingency_budget: Decimal = Field(Decimal("10"), ge=0)
    advertising_budget: Decimal = Field(Decimal("0"), ge=0)
    software_budget: Decimal = Field(Decimal("0"), ge=0)
    min_margin_digital: Decimal = Field(Decimal("60"), ge=0, le=95)
    min_margin_pod: Decimal = Field(Decimal("25"), ge=0, le=95)
    min_contribution: Decimal = Field(Decimal("3"), ge=0)
    max_reinvest_percent: Decimal = Field(Decimal("50"), ge=0, le=100)
    # Learning: no strong conclusion about a product before it has this much evidence.
    min_visits_for_decision: int = Field(100, ge=1, le=100000)
    min_days_for_decision: int = Field(30, ge=1, le=365)

    @model_validator(mode="after")
    def _fits(self):
        planned = (self.reserve_minimum + self.listing_budget + self.experiment_budget + self.contingency_budget
                   + self.advertising_budget + self.software_budget)
        if planned > self.starting_capital:
            raise ValueError(f"Reserve and budgets ({planned}) are more than the starting capital ({self.starting_capital})")
        return self


class Business(BaseModel):
    """Global activation policy (services/business.py). Development is the default and outranks every other switch."""
    mode: Literal["development", "commercial"] = "development"
    activated_at: str = ""
    activated_by: str = ""
    risks_acknowledged: list[str] = []
    fees_reviewed_at: str = ""


class Experience(BaseModel):
    onboarded: bool = False
    simple: bool = True  # hides rarely used controls until asked for


SECTIONS: dict[str, type[BaseModel]] = {
    "business": Business, "capital": Capital, "free": FreeMode, "experience": Experience, "market": Market, "general": General, "scoring": Scoring, "preferences": Preferences, "automation": Automation, "ai": AiRouting}


def load[T: BaseModel](db: Session, cls: type[T]) -> T:
    key = next(k for k, v in SECTIONS.items() if v is cls)
    row = db.scalar(select(Setting).where(Setting.key == key).execution_options(populate_existing=True))
    out = cls.model_validate(row.value if row else {})
    if cls in (Automation, Preferences) and (fm := load(db, FreeMode)).enabled:
        out = free_limits(out, fm)
    return out


def free_limits[T: BaseModel](m: T, fm: FreeMode) -> T:
    """Free Mode budgets: no AI or advertising spend, no automatic supplier spending, no assumed advertising cost.

    An AI provider the owner explicitly allowed keeps the owner's own AI limits; nothing else changes.
    """
    if isinstance(m, Automation):
        ai = {} if any(x.startswith("ai.") for x in fm.exceptions) else {"ai_daily_limit": Decimal(0), "ai_monthly_limit": Decimal(0)}
        return m.model_copy(update={**ai, "ad_monthly_limit": Decimal(0), "auto_submit_fulfillment": False, "require_publish_confirmation": True})
    if isinstance(m, Preferences):
        return m.model_copy(update={"expected_ad_cost_percent": Decimal(0)})
    return m


def save(db: Session, model: BaseModel) -> None:
    key = next(k for k, v in SECTIONS.items() if v is type(model))
    row = db.scalar(select(Setting).where(Setting.key == key))
    value = model.model_dump(mode="json")
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    db.flush()


def workspace(db: Session) -> str:
    return load(db, General).workspace
