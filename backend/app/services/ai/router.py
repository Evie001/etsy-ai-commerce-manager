"""Central AI model router: selection, budgets, caching, duplicate suppression, fallback, validation, cost tracking."""
import hashlib
import json
import secrets
import time
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from string import Formatter
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ...core.errors import AppError, Blocked, ExternalError
from ...core.logging import redact
from ...models import AiCache, AiCall, AiModel, utcnow
from .. import costs
from .. import settings as S
from ..guard import day_start
from ..platform import get_credential
from . import local
from .prompts import SAFETY, get_prompt
from .providers import PROVIDERS, ImageResult, TextResult, extract_json

EFFORT = {"light": "low", "standard": "medium", "complex": "high"}
MAX_TOKENS = {"light": 4000, "standard": 12000, "complex": 24000}
# Planning figure for output length; budgets are enforced on this estimate, then corrected with real usage.
EXPECTED_OUTPUT = {"light": 800, "standard": 3500, "complex": 6000}
D0 = Decimal(0)
MILLION = Decimal(1_000_000)


def fence(label: str, content: str) -> str:
    """Wrap outside content so it cannot impersonate instructions. The tag is unguessable, so it cannot be closed."""
    tag = f"untrusted-{label}-{secrets.token_hex(6)}"
    return f"<{tag}>\n{content}\n</{tag}>"


def render(template: str, variables: dict[str, Any]) -> str:
    """Substitutes plain {name} fields only: no attribute access, no format specs from user-edited prompts."""
    out = []
    for lit, name, spec, conv in Formatter().parse(template):
        out.append(lit)
        if name is not None:
            if not name.isidentifier() or spec or conv:
                raise AppError("bad_prompt", f"Prompt placeholder '{{{name}}}' is not allowed")
            if name not in variables:
                raise AppError("bad_prompt", f"Prompt uses unknown placeholder '{{{name}}}'")
            out.append(str(variables[name]))
    return "".join(out)


# ---- model selection -----------------------------------------------------------------------------
def available_providers(db: Session) -> set[str]:
    return {p for p in ("anthropic", "openai", "gemini") if get_credential(db, p)} | {"ollama"}


def chain(db: Session, agent: str, tier: str) -> list[AiModel]:
    out = _configured_chain(db, agent, tier)
    if not costs.free_mode(db):
        return out
    # Free Mode: installed local models first; a paid provider only if the owner made a standing exception, never for
    # scheduled work. There is no silent fallback to anything that costs money.
    if tier == "image":
        return [m for m in out if costs.allowed(db, "ai.image")[0]]
    paid = [m for m in out if m.provider != "ollama" and costs.allowed(db, costs.AI_OPS.get(m.provider, "unknown"))[0]]
    return [*local.models_for(tier), *paid]


def usable(db: Session, tier: str = "standard") -> bool:
    """Is any model this request may use available right now (without spending)?"""
    return bool(chain(db, "", tier)) or _simulation_allowed(db)


def ai_on(db: Session) -> bool:
    """Should AI be tried at all? Free Mode: a local model (or practice AI) is available. Otherwise: a cloud key exists."""
    if costs.free_mode(db):
        return usable(db)
    return any(get_credential(db, p) for p in ("anthropic", "openai", "gemini"))


def _configured_chain(db: Session, agent: str, tier: str) -> list[AiModel]:
    r = S.load(db, S.AiRouting)
    names = ([r.agents[agent]] if r.agents.get(agent) and tier != "image" else []) + r.tiers.get(tier, [])
    have = available_providers(db)
    models = {f"{m.provider}/{m.model}": m for m in db.scalars(select(AiModel).where(AiModel.enabled))}
    out, seen = [], set()
    for n in names:
        m = models.get(n)
        if m and n not in seen and m.provider in have:
            seen.add(n)
            out.append(m)
    return out


def cost_of(m: AiModel, tin: int, tout: int) -> Decimal:
    return (m.input_per_mtok * tin + m.output_per_mtok * tout) / MILLION


def estimate_tokens(s: str) -> int:
    return max(1, len(s) // 3)  # deliberately pessimistic


# ---- budgets -------------------------------------------------------------------------------------
def spend_since(db: Session, since) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(AiCall.created_at >= since)) or D0


def budget_status(db: Session) -> dict[str, Any]:
    a = S.load(db, S.Automation)
    d = day_start()
    return {"today": spend_since(db, d), "daily_limit": a.ai_daily_limit,
            "month": spend_since(db, d.replace(day=1)), "monthly_limit": a.ai_monthly_limit}


def _reserve(db: Session, est: Decimal, **call: Any) -> AiCall:
    """Reserve the estimate before spending. The lock makes concurrent reservations add up correctly."""
    if est == 0:  # free local model: nothing to reserve, and a zero budget must not stop it
        row = AiCall(status="reserved", cost_usd=est, cost_nature="estimated", **call)
        db.add(row)
        db.commit()
        return row
    db.execute(text("select pg_advisory_xact_lock(hashtext('ai-budget'))"))
    # Paid AI is real money in every workspace: it must also fit the capital authority's software budget and reserve.
    from .. import capital, finance
    amount = finance.convert(db, est, "USD", S.load(db, S.General).reporting_currency)
    if why := capital.check_spend(db, "live", "software", amount):
        db.rollback()
        raise Blocked("capital_policy", "Paid AI is blocked by your capital policy: " + "; ".join(why)
                      + ". The free local model and the built-in rules still work.", {"reasons": why})
    b = budget_status(db)
    if b["today"] + est > b["daily_limit"]:
        db.rollback()
        raise Blocked("ai_daily_limit", f"AI daily limit reached (${b['today']:.2f} of ${b['daily_limit']:.2f}).")
    if b["month"] + est > b["monthly_limit"]:
        db.rollback()
        raise Blocked("ai_monthly_limit", f"AI monthly limit reached (${b['month']:.2f} of ${b['monthly_limit']:.2f}).")
    row = AiCall(status="reserved", cost_usd=est, cost_nature="estimated", **call)
    db.add(row)
    db.commit()
    return row


def _confirm_or_block(db: Session, est: Decimal, confirmed: bool, what: str) -> None:
    limit = S.load(db, S.Automation).ai_confirm_above
    if est > limit and not confirmed:
        raise Blocked("cost_confirmation", f"{what} is estimated at ${est:.3f}. Confirm to continue.",
                      {"estimate_usd": str(est.quantize(Decimal("0.0001")))})


def _simulation_allowed(db: Session) -> bool:
    return S.load(db, S.AiRouting).allow_simulated and S.workspace(db) == "simulation"


def no_provider(db: Session | None = None) -> AppError:
    if db is not None and costs.free_mode(db):
        return AppError("ai_not_configured", "No local AI model is available. Start Ollama and install a model (Costs & Free Mode shows which one suits "
                        "this computer). Free Mode never switches to a paid AI; the app uses its built-in rules meanwhile.", status=409)
    return AppError("ai_not_configured", "No AI provider is available for this task. Add an API key or start Ollama in "
                    "Settings > AI providers. ChatGPT Plus and Claude subscriptions do not include API access.",
                    status=409)


class Result[T: BaseModel](BaseModel):
    value: T
    provider: str
    model: str
    cost_usd: Decimal
    cached: bool = False
    simulated: bool = False


# ---- text ----------------------------------------------------------------------------------------
def run[T: BaseModel](db: Session, *, agent: str, task: str, tier: str, prompt: str, variables: dict[str, Any],
                      schema: type[T], data: str = "", untrusted: dict[str, str] | None = None,
                      simulate: Callable[[], T] | None = None, confirmed: bool = False) -> Result[T]:
    version, body = get_prompt(db, prompt)
    system = SAFETY + "\n\n" + render(body, variables)
    # Cache identity ignores the random fence tags.
    identity = json.dumps([system, data, untrusted or {}, schema.model_json_schema(), task], sort_keys=True, default=str)
    user = "\n\n".join([data] + [fence(k, v) for k, v in (untrusted or {}).items()]).strip() or "Proceed."
    routing = S.load(db, S.AiRouting)
    models = chain(db, agent, tier)

    if _simulation_allowed(db) and simulate and not [m for m in models if m.provider != "ollama"]:
        return Result(value=simulate(), provider="simulated", model="simulated", cost_usd=D0, simulated=True)
    if not models:
        raise no_provider(db)

    est = cost_of(models[0], estimate_tokens(system + user), EXPECTED_OUTPUT[tier])
    _confirm_or_block(db, est, confirmed, task.capitalize())
    db.commit()  # never hold a transaction open across a model call

    errors = []
    for m in models:
        key = hashlib.sha256(f"{m.provider}/{m.model}|{identity}".encode()).hexdigest()
        base = dict(agent=agent, task=task, provider=m.provider, model=m.model, prompt_key=prompt,
                    prompt_version=version)
        # Identical concurrent requests queue here; the second one then hits the cache.
        lock_id = int(key[:15], 16)
        with db.get_bind().connect() as lock:
            lock.execute(text("select pg_advisory_lock(:k)"), {"k": lock_id})
            try:
                if routing.cache_hours:
                    hit = db.scalar(select(AiCache).where(AiCache.key == key, AiCache.expires_at > utcnow()))
                    if hit:
                        db.add(AiCall(status="cached", **base))
                        db.commit()
                        return Result(value=schema.model_validate(hit.response), provider=m.provider, model=m.model,
                                      cost_usd=D0, cached=True)
                try:
                    value, cost = _call(db, m, base, system, user, schema, tier)
                except (ExternalError, AppError) as e:
                    if isinstance(e, Blocked):
                        raise
                    errors.append(f"{m.provider}/{m.model}: {e.message}")
                    continue
                if routing.cache_hours:
                    old = db.scalar(select(AiCache).where(AiCache.key == key))
                    exp = utcnow() + timedelta(hours=routing.cache_hours)
                    if old:
                        old.response, old.expires_at = value.model_dump(mode="json"), exp
                    else:
                        db.add(AiCache(key=key, response=value.model_dump(mode="json"), expires_at=exp))
                    db.commit()
                return Result(value=value, provider=m.provider, model=m.model, cost_usd=cost)
            finally:
                lock.execute(text("select pg_advisory_unlock(:k)"), {"k": lock_id})
                lock.commit()
    raise ExternalError("AI", "All configured models failed", errors)


def _call[T: BaseModel](db: Session, m: AiModel, base: dict, system: str, user: str, schema: type[T],
                        tier: str) -> tuple[T, Decimal]:
    total = D0
    attempt_user = user
    costs.check(db, costs.AI_OPS.get(m.provider, "unknown"))  # second line of defence behind chain()
    cred = get_credential(db, m.provider) or {}
    provider = PROVIDERS[m.provider](cred.get("api_key", ""))
    for attempt in (1, 2):
        est = cost_of(m, estimate_tokens(system + attempt_user), EXPECTED_OUTPUT[tier])
        row = _reserve(db, est, **base)
        t0 = time.monotonic()
        try:
            r: TextResult = provider.complete(m.model, system, attempt_user, schema.model_json_schema(),
                                              MAX_TOKENS[tier], EFFORT[tier])
        except ExternalError as e:
            row.status, row.error = "error", redact(e.message)
            row.latency_ms = int((time.monotonic() - t0) * 1000)
            row.cost_usd = est if any(x in e.message for x in ("cut off", "declined")) else D0  # these are billed
            db.commit()
            raise
        row.input_tokens, row.output_tokens = r.input_tokens, r.output_tokens
        row.latency_ms = int((time.monotonic() - t0) * 1000)
        row.cost_usd, row.cost_nature, row.status = cost_of(m, r.input_tokens, r.output_tokens), "actual", "ok"
        total += row.cost_usd
        try:
            value = schema.model_validate(extract_json(r.text))
            db.commit()
            return value, total
        except (ValidationError, ValueError) as e:
            row.status, row.error = "error", "Invalid structured output"
            db.commit()
            detail = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:8]) \
                if isinstance(e, ValidationError) else "not valid JSON"
            attempt_user = f"{user}\n\nYour previous answer was rejected: {detail}. Return corrected JSON only."
            if attempt == 2:
                raise ExternalError(m.provider, f"Output failed validation: {detail}", retryable=True) from e
    raise AssertionError("unreachable")


# ---- images --------------------------------------------------------------------------------------
def image_estimate(db: Session, count: int) -> dict[str, Any]:
    models = chain(db, "design_generation", "image")
    if not models:
        return {"available": False, "simulated": _simulation_allowed(db), "estimate_usd": D0}
    m = models[0]
    return {"available": True, "simulated": False, "provider": m.provider, "model": m.model,
            "estimate_usd": (m.per_image or D0) * count}


def generate_image(db: Session, *, prompt: str, size: str, transparent: bool, quality: str,
                   simulate: Callable[[], bytes] | None = None, confirmed: bool = False) -> tuple[ImageResult, str, bool]:
    """-> (image, 'provider/model', simulated)"""
    models = chain(db, "design_generation", "image")
    if not models:
        if simulate and _simulation_allowed(db):
            return ImageResult(simulate(), "image/png"), "simulated", True
        if costs.free_mode(db):
            raise Blocked("free_mode", "Image generation APIs cost money, so Free Mode does not use them. Copy the prepared prompts into ChatGPT instead.")
        raise no_provider(db)
    _confirm_or_block(db, models[0].per_image or D0, confirmed, "Image generation")
    db.commit()
    errors = []
    for m in models:
        costs.check(db, "ai.image")
        row = _reserve(db, m.per_image or D0, agent="design_generation", task="image", provider=m.provider,
                       model=m.model, images=1)
        t0 = time.monotonic()
        try:
            p = PROVIDERS[m.provider](get_credential(db, m.provider)["api_key"])
            r = p.image(m.model, prompt, size, transparent, quality)
        except ExternalError as e:
            row.status, row.error = "error", redact(e.message)
            row.cost_usd = D0
            db.commit()
            errors.append(e.message)
            continue
        row.status, row.latency_ms = "ok", int((time.monotonic() - t0) * 1000)
        row.input_tokens, row.output_tokens = r.input_tokens, r.output_tokens
        if r.output_tokens:
            row.cost_usd, row.cost_nature = cost_of(m, r.input_tokens, r.output_tokens), "actual"
        db.commit()
        return r, f"{m.provider}/{m.model}", False
    raise ExternalError("AI", "All image models failed", errors)


def test_provider(db: Session, name: str) -> str:
    if name not in PROVIDERS:
        raise AppError("unknown_provider", f"Unknown AI provider {name}")
    cred = get_credential(db, name) or {}
    if name != "ollama" and not cred:
        raise AppError("not_configured", f"{name.title()} is not configured", status=409)
    return PROVIDERS[name](cred.get("api_key", "")).test()
