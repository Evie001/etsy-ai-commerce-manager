"""Auth, settings, AI configuration, jobs, logs, dashboard, assistant and automation control."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from ..agents.registry import AGENTS
from ..core.config import get_config
from ..core.errors import AppError
from ..core.security import hash_password, new_token, token_digest, verify_password
from ..models import (
    AiCall,
    AiModel,
    AuditLog,
    AuthSession,
    Credential,
    FxRate,
    IdempotencyKey,
    IpTerm,
    Job,
    Notification,
    Observation,
    PromptVersion,
    Shop,
    SupplierItem,
    User,
    utcnow,
)
from ..services import analyst, finance, guard, jobs, tasks
from ..services import settings as S
from ..services.ai import prompts, router
from ..services.business import recorded_capital
from ..services.etsy import client as etsy
from ..services.platform import CREDENTIAL_FIELDS, audit, get_credential, set_credential
from ..services.suppliers.adapters import REGISTRY, get_adapter
from .deps import COOKIE, Db, Operator, Owner, Viewer, client_ip, get_or_404, limiter, row

api = APIRouter()


# ---- auth ----------------------------------------------------------------------------------------
class Login(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=1, max_length=200)


class Setup(Login):
    password: str = Field(min_length=12, max_length=200)
    name: str = Field("", max_length=120)


def _open_session(db: Session, user: User, response: Response) -> dict:
    cfg = get_config()
    tok, csrf = new_token(), new_token()
    db.add(AuthSession(user_id=user.id, token_digest=token_digest(tok), csrf_digest=token_digest(csrf),
                       expires_at=utcnow() + timedelta(hours=cfg.session_hours)))
    db.execute(AuthSession.__table__.delete().where(AuthSession.expires_at < utcnow()))
    db.commit()
    age = cfg.session_hours * 3600
    kw = dict(max_age=age, secure=cfg.cookie_secure, samesite="strict", path="/")
    response.set_cookie(COOKIE, tok, httponly=True, **kw)
    response.set_cookie("acm_csrf", csrf, httponly=False, **kw)  # read by our own frontend, echoed in a header
    return {"user": row(user)}


@api.get("/auth/status")
def auth_status(db: Db):
    return {"needs_setup": not db.scalar(select(func.count()).select_from(User))}


@api.post("/auth/setup")
def auth_setup(body: Setup, request: Request, response: Response, db: Db):
    limiter.check(f"setup:{client_ip(request)}", 5)
    db.execute(text("select pg_advisory_xact_lock(hashtext('setup'))"))
    if db.scalar(select(func.count()).select_from(User)):
        raise AppError("already_setup", "An owner account already exists", status=409)
    u = User(email=body.email.lower().strip(), name=body.name, password_hash=hash_password(body.password), role="owner")
    db.add(u)
    db.flush()
    audit(db, "auth", "setup", actor=u.email, entity=u, summary="Owner account created")
    return _open_session(db, u, response)


@api.post("/auth/login")
def login(body: Login, request: Request, response: Response, db: Db):
    email = body.email.lower().strip()
    lim = get_config().login_rate_limit_per_minute
    limiter.check(f"login:{email}", lim)
    limiter.check(f"login-ip:{client_ip(request)}", lim * 4)
    u = db.scalar(select(User).where(User.email == email))
    if not verify_password(u.password_hash if u and u.is_active else None, body.password):
        audit(db, "auth", "login", actor=email, summary="Failed sign-in", outcome="blocked")
        db.commit()
        raise AppError("bad_login", "Email or password is incorrect", status=401)
    audit(db, "auth", "login", actor=email, summary="Signed in")
    return _open_session(db, u, response)


@api.post("/auth/logout")
def logout(request: Request, response: Response, db: Db, user: Viewer):
    db.execute(AuthSession.__table__.delete().where(AuthSession.token_digest == token_digest(request.cookies[COOKIE])))
    db.commit()
    response.delete_cookie(COOKIE)
    response.delete_cookie("acm_csrf")
    return {"ok": True}


@api.get("/auth/me")
def me(db: Db, user: Viewer):
    g, a, x = S.load(db, S.General), S.load(db, S.Automation), S.load(db, S.Experience)
    return {"user": row(user), "onboarded": x.onboarded, "simple": x.simple, "workspace": g.workspace, "currency": g.reporting_currency, "mode": a.mode,
            "emergency_stop": a.emergency_stop, "live_actions_enabled": a.live_actions_enabled,
            "live_latch": get_config().allow_live_actions, "free_mode": S.load(db, S.FreeMode).enabled,
            "business_mode": S.load(db, S.Business).mode}


class PasswordChange(BaseModel):
    current: str
    new: str = Field(min_length=12, max_length=200)


@api.post("/auth/password")
def change_password(body: PasswordChange, request: Request, db: Db, user: Viewer):
    limiter.check(f"pw:{user.id}", 5)
    if not verify_password(user.password_hash, body.current):
        raise AppError("bad_password", "Current password is incorrect")
    user.password_hash = hash_password(body.new)
    db.execute(AuthSession.__table__.delete().where(AuthSession.user_id == user.id,
                                                    AuthSession.token_digest != token_digest(request.cookies[COOKIE])))
    audit(db, "auth", "change_password", actor=user.email)
    db.commit()
    return {"ok": True}


class NewUser(Setup):
    role: str = Field(pattern="^(operator|viewer|owner)$")


@api.get("/users")
def users(db: Db, user: Owner):
    return [row(u) for u in db.scalars(select(User).order_by(User.created_at))]


@api.post("/users")
def add_user(body: NewUser, db: Db, user: Owner):
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise AppError("exists", "That email already has an account")
    u = User(email=body.email.lower(), name=body.name, role=body.role, password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit(db, "auth", "add_user", actor=user.email, entity=u, summary=f"{u.email} as {u.role}")
    db.commit()
    return row(u)


@api.post("/users/{uid}/active")
def set_active(uid: str, db: Db, user: Owner, active: bool):
    u = get_or_404(db, User, uid)
    if u.id == user.id:
        raise AppError("self", "You cannot deactivate yourself")
    u.is_active = active
    if not active:
        db.execute(AuthSession.__table__.delete().where(AuthSession.user_id == u.id))
    audit(db, "auth", "set_active", actor=user.email, entity=u, summary=str(active))
    db.commit()
    return row(u)


# ---- settings ------------------------------------------------------------------------------------
@api.get("/settings")
def get_settings(db: Db, user: Viewer):
    return {k: S.load(db, c).model_dump(mode="json") for k, c in S.SECTIONS.items()}


@api.put("/settings/{section}")
def put_settings(section: str, body: dict[str, Any], db: Db, user: Owner):
    cls = S.SECTIONS.get(section)
    if not cls:
        raise AppError("not_found", "Unknown settings section", status=404)
    old = S.load(db, cls)
    try:
        new = cls.model_validate({**old.model_dump(mode="json"), **body})
    except ValidationError as e:
        raise AppError("validation", "; ".join(f"{'.'.join(map(str, x['loc'])) or section}: {x['msg']}" for x in e.errors()),
                       status=422) from e
    if section == "automation":
        # These two have dedicated endpoints with their own checks.
        new.emergency_stop, new.live_actions_enabled = old.emergency_stop, old.live_actions_enabled
        if new.mode == "autonomous" and old.mode != "autonomous" and (new.max_order_cost > new.daily_supplier_limit or
                                                                      new.daily_supplier_limit > new.max_financial_exposure):
            raise AppError("limits", "Limits must nest: order ≤ daily ≤ total exposure")
    if section == "general" and new.reporting_currency != old.reporting_currency:
        S.save(db, new)
        finance.rebase_ledger(db, new.reporting_currency)
    S.save(db, new)
    changed = {k: v for k, v in new.model_dump(mode="json").items() if old.model_dump(mode="json").get(k) != v}
    audit(db, "settings", f"update_{section}", actor=user.email, summary=", ".join(changed) or "no change", details=changed)
    db.commit()
    return new.model_dump(mode="json")


# ---- credentials ---------------------------------------------------------------------------------
@api.get("/credentials")
def list_credentials(db: Db, user: Viewer):
    rows = {c.provider: c for c in db.scalars(select(Credential))}
    return [{"provider": p, "fields": f, "configured": p in rows,
             **({"hint": rows[p].hint, "status": rows[p].status, "status_message": rows[p].status_message,
                 "last_tested_at": rows[p].last_tested_at} if p in rows else {}),
             "verification": REGISTRY[p].verification if p in REGISTRY else "",
             "manual_steps": REGISTRY[p].manual_steps if p in REGISTRY else []} for p, f in CREDENTIAL_FIELDS.items()]


@api.put("/credentials/{provider}")
def put_credential(provider: str, body: dict[str, str], db: Db, user: Owner):
    c = set_credential(db, provider, body)
    audit(db, "credentials", "set", actor=user.email, summary=provider)
    db.commit()
    return row(c)


@api.delete("/credentials/{provider}")
def del_credential(provider: str, db: Db, user: Owner):
    db.execute(Credential.__table__.delete().where(Credential.provider == provider))
    audit(db, "credentials", "delete", actor=user.email, summary=provider)
    db.commit()
    return {"ok": True}


@api.post("/credentials/{provider}/test")
def test_credential(provider: str, db: Db, user: Owner):
    """Read-only calls; never generates content or modifies anything."""
    c = db.scalar(select(Credential).where(Credential.provider == provider))
    try:
        if provider in ("alura", "dataforseo", "pinterest"):
            from ..services.market.sources import test as test_market
            msg = test_market(db, provider)
        elif provider in ("openai", "anthropic", "gemini", "ollama"):
            msg = router.test_provider(db, provider)
        elif provider == "etsy":
            msg = etsy.test_key(db)
        else:
            msg = get_adapter(db, provider, "live").test()
        ok = True
    except AppError as e:
        ok, msg = False, e.message
    if c:
        c.status, c.status_message, c.last_tested_at = "ok" if ok else "error", msg, utcnow()
    from ..services.integrations import CATALOG, record_verification
    if any(x["key"] == provider for x in CATALOG):  # a real read-only call: recorded as the live verification status
        record_verification(db, provider, "Credential test", ok, msg)
    db.commit()
    return {"ok": ok, "message": msg}


# ---- AI ------------------------------------------------------------------------------------------
@api.get("/ai")
def ai_overview(db: Db, user: Viewer, days: int = Query(30, ge=1, le=365)):
    since = utcnow() - timedelta(days=days)
    by_agent = db.execute(select(AiCall.agent, func.count(), func.sum(AiCall.input_tokens), func.sum(AiCall.output_tokens),
                                 func.sum(AiCall.cost_usd)).where(AiCall.created_at >= since).group_by(AiCall.agent)).all()
    by_day = db.execute(select(func.date(AiCall.created_at), func.sum(AiCall.cost_usd)).where(AiCall.created_at >= since)
                        .group_by(func.date(AiCall.created_at)).order_by(func.date(AiCall.created_at))).all()
    return jsonable_encoder({
        "budget": router.budget_status(db), "models": [row(m) for m in db.scalars(select(AiModel).order_by(AiModel.provider, AiModel.tier))],
        "agents": [a.__dict__ for a in AGENTS], "providers": sorted(router.available_providers(db)),
        "by_agent": [{"agent": a, "calls": c, "input_tokens": i or 0, "output_tokens": o or 0, "cost_usd": s or 0} for a, c, i, o, s in by_agent],
        "by_day": [{"date": str(d), "cost_usd": s} for d, s in by_day],
        "cached": db.scalar(select(func.count()).select_from(AiCall).where(AiCall.status == "cached", AiCall.created_at >= since))})


@api.get("/ai/calls")
def ai_calls(db: Db, user: Viewer, limit: int = Query(100, le=500)):
    return [row(c) for c in db.scalars(select(AiCall).order_by(AiCall.created_at.desc()).limit(limit))]


class ModelIn(BaseModel):
    provider: str = Field(pattern="^(openai|anthropic|gemini|ollama)$")
    model: str = Field(min_length=2, max_length=80)
    tier: str = Field(pattern="^(light|standard|complex|image|local)$")
    input_per_mtok: Decimal = Field(ge=0)
    output_per_mtok: Decimal = Field(ge=0)
    per_image: Decimal | None = Field(None, ge=0)
    enabled: bool = True


@api.put("/ai/models")
def put_model(body: ModelIn, db: Db, user: Owner):
    m = db.scalar(select(AiModel).where(AiModel.provider == body.provider, AiModel.model == body.model))
    if m is None:
        m = AiModel(provider=body.provider, model=body.model)
        db.add(m)
    prices = (m.input_per_mtok, m.output_per_mtok, m.per_image)
    for k, v in body.model_dump().items():
        setattr(m, k, v)
    if prices != (m.input_per_mtok, m.output_per_mtok, m.per_image):
        m.price_source, m.price_verified_on = f"Entered by {user.email}", date.today()
    audit(db, "settings", "ai_model", actor=user.email, summary=f"{m.provider}/{m.model}")
    db.commit()
    return row(m)


@api.get("/ai/prompts")
def list_prompts(db: Db, user: Viewer):
    out = []
    for k, body in prompts.PROMPTS.items():
        v, cur = prompts.get_prompt(db, k)
        hist = db.scalars(select(PromptVersion).where(PromptVersion.key == k).order_by(PromptVersion.version.desc()))
        out.append({"key": k, "label": prompts.LABELS[k], "active_version": v, "body": cur, "default": body,
                    "versions": [row(x) for x in hist]})
    return out


class PromptIn(BaseModel):
    body: str = Field(min_length=20, max_length=8000)


@api.post("/ai/prompts/{key}")
def save_prompt(key: str, body: PromptIn, db: Db, user: Owner):
    if key not in prompts.PROMPTS:
        raise AppError("not_found", "Unknown prompt", status=404)
    from string import Formatter
    allowed = {n for _, n, _, _ in Formatter().parse(prompts.PROMPTS[key]) if n}
    try:
        router.render(body.body, dict.fromkeys(allowed, ""))
    except ValueError as e:
        raise AppError("bad_prompt", "Unbalanced braces in the prompt") from e
    n = (db.scalar(select(func.max(PromptVersion.version)).where(PromptVersion.key == key)) or 0) + 1
    db.execute(update(PromptVersion).where(PromptVersion.key == key).values(active=False))
    db.add(PromptVersion(key=key, version=n, body=body.body, active=True, author=user.email))
    audit(db, "settings", "prompt", actor=user.email, summary=f"{key} v{n}")
    db.commit()
    return {"version": n}


@api.post("/ai/prompts/{key}/activate")
def activate_prompt(key: str, db: Db, user: Owner, version: int):
    db.execute(update(PromptVersion).where(PromptVersion.key == key).values(active=False))
    if version:
        if not db.execute(update(PromptVersion).where(PromptVersion.key == key, PromptVersion.version == version)
                          .values(active=True)).rowcount:
            raise AppError("not_found", "Unknown version", status=404)
    audit(db, "settings", "prompt", actor=user.email, summary=f"{key} activated v{version}")
    db.commit()
    return {"version": version}


# ---- dashboard & setup ---------------------------------------------------------------------------
@api.get("/dashboard")
def dashboard(db: Db, user: Viewer, start: date | None = None, end: date | None = None):
    e = datetime.combine(end or utcnow().date(), datetime.min.time(), utcnow().tzinfo) + timedelta(days=1)
    s = datetime.combine(start, datetime.min.time(), utcnow().tzinfo) if start else e - timedelta(days=30)
    if s >= e or e - s > timedelta(days=800):
        raise AppError("bad_range", "Choose a valid date range of up to 800 days")
    return jsonable_encoder(analyst.dashboard(db, S.workspace(db), s, e))


@api.get("/setup")
def setup_checklist(db: Db, user: Viewer):
    g = S.load(db, S.General)
    ai = any(get_credential(db, p) for p in ("anthropic", "openai", "gemini"))
    pairs = {(r.base, r.quote) for r in db.scalars(select(FxRate))}
    need_mad = any(r.fixed_currency != g.listing_currency and r.fixed_amount for r in finance.active_rules(
        db, g.seller_country, utcnow().date()).values())
    try:
        finance.fx_rate(db, "MAD", g.listing_currency)
        fx = True
    except AppError:
        fx = not need_mad
    return {"items": [
        {"key": "ai", "label": "Connect an AI provider", "done": ai, "link": "/settings?tab=ai",
         "note": "Optional if Ollama runs locally. Image generation needs OpenAI or Gemini."},
        {"key": "fx", "label": "Enter the MAD exchange rate", "done": fx, "link": "/finance?tab=fx",
         "note": "Needed because Etsy's Moroccan fixed fee is in MAD."},
        {"key": "capital", "label": "Record money you put into the business (optional)", "done": recorded_capital(db),
         "link": "/finance?tab=capital", "note": "No starting amount is assumed; figures come from what you record."},
        {"key": "research", "label": "Import market research", "done": bool(db.scalar(select(Observation.id).limit(1))),
         "link": "/research", "note": ""},
        {"key": "supplier", "label": "Add supplier prices", "done": bool(db.scalar(select(SupplierItem.id).limit(1))),
         "link": "/suppliers", "note": "Not needed for digital products."},
        {"key": "etsy", "label": "Connect your Etsy shop", "done": bool(db.scalar(select(Shop.id).where(Shop.environment == "live").limit(1))),
         "link": "/settings?tab=etsy", "note": "Only needed for the live workspace."}], "fx_pairs": len(pairs)}


# ---- jobs, logs, notifications --------------------------------------------------------------------
@api.get("/jobs")
def list_jobs(db: Db, user: Viewer, limit: int = Query(50, le=200), entity_id: str = "", active: bool = False):
    st = select(Job).order_by(Job.created_at.desc()).limit(limit)
    if entity_id:
        st = st.where(Job.entity_id == entity_id)
    if active:
        st = st.where(Job.status.in_(("queued", "running", "cancelling")))
    return [row(j) for j in db.scalars(st)]


@api.get("/jobs/{jid}")
def get_job(jid: str, db: Db, user: Viewer):
    return row(get_or_404(db, Job, jid))


@api.post("/jobs/{jid}/cancel")
def cancel_job(jid: str, db: Db, user: Operator):
    j = get_or_404(db, Job, jid)
    if j.status == "queued":
        j.status, j.finished_at = "cancelled", utcnow()
    elif j.status == "running":
        j.status = "cancelling"
    audit(db, "job", "cancel", actor=user.email, entity=j, summary=j.kind)
    db.commit()
    return row(j)


@api.get("/audit")
def audit_log(db: Db, user: Viewer, category: str = "", outcome: str = "", q: str = "", entity_id: str = "",
              limit: int = Query(100, le=500), offset: int = 0):
    st = select(AuditLog).order_by(AuditLog.created_at.desc())
    if category:
        st = st.where(AuditLog.category == category)
    if outcome:
        st = st.where(AuditLog.outcome == outcome)
    if entity_id:
        st = st.where(AuditLog.entity_id == entity_id)
    if q:
        st = st.where(AuditLog.summary.icontains(q, autoescape=True) | AuditLog.action.icontains(q, autoescape=True))
    total = db.scalar(select(func.count()).select_from(st.subquery()))
    return {"total": total, "rows": [row(a) for a in db.scalars(st.limit(limit).offset(offset))]}


@api.get("/operations")
def operations(db: Db, user: Viewer):
    return [row(k) for k in db.scalars(select(IdempotencyKey).order_by(
        IdempotencyKey.status.in_(("pending", "unknown")).desc(), IdempotencyKey.created_at.desc()).limit(100))]


class Resolve(BaseModel):
    key: str
    outcome: str = Field(pattern="^(done|failed)$")
    provider_id: str = Field("", max_length=80)


@api.post("/operations/resolve")
def resolve(body: Resolve, db: Db, user: Owner):
    resp = {"id": body.provider_id, "listing_id": body.provider_id} if body.provider_id else None
    r = guard.resolve_key(db, body.key, body.outcome, user.email, resp)
    db.commit()
    return row(r)


@api.get("/notifications")
def notifications(db: Db, user: Viewer):
    rows = list(db.scalars(select(Notification).order_by(Notification.created_at.desc()).limit(40)))
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.read_at.is_(None)))
    return {"unread": unread, "rows": [row(n) for n in rows]}


@api.post("/notifications/read")
def read_notifications(db: Db, user: Viewer):
    db.execute(update(Notification).where(Notification.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()
    return {"ok": True}


# ---- automation ----------------------------------------------------------------------------------
@api.get("/automation")
def automation(db: Db, user: Viewer):
    a, env = S.load(db, S.Automation), S.workspace(db)
    g = S.load(db, S.General)
    return jsonable_encoder({
        "settings": a.model_dump(mode="json"), "workspace": env, "live_latch": get_config().allow_live_actions,
        "schedule": tasks.schedule(db), "ai_budget": router.budget_status(db), "currency": g.reporting_currency,
        "supplier_today": guard.supplier_spend(db, env, guard.day_start()), "exposure": guard.open_exposure(db, env),
        "available_capital": finance.available_capital(db, env), "always_human": sorted(guard.ALWAYS_HUMAN),
        "agents": [x.__dict__ for x in AGENTS]})


@api.post("/automation/stop")
def stop(db: Db, user: Operator):
    n = tasks.emergency_stop(db, user.email)
    db.commit()
    return {"stopped_jobs": n}


@api.post("/automation/resume")
def resume(db: Db, user: Owner):
    a = S.load(db, S.Automation)
    a.emergency_stop = False
    S.save(db, a)
    audit(db, "automation", "resume", actor=user.email, summary="Emergency stop released")
    db.commit()
    return {"ok": True}


class LiveToggle(BaseModel):
    enabled: bool
    confirm: str = ""


@api.post("/automation/live")
def live_toggle(body: LiveToggle, db: Db, user: Owner):
    if body.enabled:
        if not get_config().allow_live_actions:
            raise AppError("live_locked", "Set ACM_ALLOW_LIVE_ACTIONS=true on the server first", status=409)
        if body.confirm != "ENABLE LIVE":
            raise AppError("confirm", "Type ENABLE LIVE to confirm")
    a = S.load(db, S.Automation)
    a.live_actions_enabled = body.enabled
    S.save(db, a)
    audit(db, "automation", "live_actions", actor=user.email, summary="enabled" if body.enabled else "disabled")
    db.commit()
    return {"enabled": body.enabled}


class RunJob(BaseModel):
    kind: str
    confirmed: bool = False
    params: dict[str, Any] = {}


RUNNABLE = {"orders.sync", "orders.ledger", "orders.process", "orders.tracking", "analyst.run", "research.opportunities", "research.collect"}


@api.post("/automation/run")
def run_now(body: RunJob, db: Db, user: Operator):
    if body.kind not in RUNNABLE:
        raise AppError("not_runnable", "This job cannot be started here")
    return row(jobs.enqueue(db, body.kind, {**body.params, "confirmed": body.confirmed}, dedupe=f"manual:{body.kind}"))


# ---- assistant -----------------------------------------------------------------------------------
class Ask(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    history: list[dict[str, str]] = Field(default=[], max_length=20)
    confirmed: bool = False


@api.post("/assistant")
def assistant(body: Ask, db: Db, user: Operator):  # viewers cannot spend AI capacity
    hist = [{"role": h.get("role") if h.get("role") in ("user", "assistant") else "user", "text": h.get("text", "")} for h in body.history]
    r = analyst.ask(db, body.question, hist, body.confirmed)
    db.commit()
    return {"answer": r.value.answer, "data_used": r.value.data_used, "model": f"{r.provider}/{r.model}", "cost_usd": float(r.cost_usd),
            "cached": r.cached, "simulated": r.simulated}


# ---- IP terms ------------------------------------------------------------------------------------
class TermIn(BaseModel):
    term: str = Field(min_length=2, max_length=120)
    kind: str = Field("brand", pattern="^(brand|character|phrase|person)$")
    severity: str = Field("block", pattern="^(block|review)$")


@api.get("/ip-terms")
def ip_terms(db: Db, user: Viewer):
    return [row(t) for t in db.scalars(select(IpTerm).order_by(IpTerm.term))]


@api.post("/ip-terms")
def add_term(body: TermIn, db: Db, user: Operator):
    t = db.scalar(select(IpTerm).where(IpTerm.term == body.term.lower().strip()))
    if t:
        t.kind, t.severity = body.kind, body.severity
    else:
        t = IpTerm(term=body.term.lower().strip(), kind=body.kind, severity=body.severity)
        db.add(t)
    audit(db, "compliance", "ip_term", actor=user.email, summary=t.term)
    db.commit()
    return row(t)


@api.delete("/ip-terms/{tid}")
def del_term(tid: str, db: Db, user: Owner):
    t = get_or_404(db, IpTerm, tid)
    audit(db, "compliance", "ip_term_removed", actor=user.email, summary=t.term)
    db.delete(t)
    db.commit()
    return {"ok": True}
