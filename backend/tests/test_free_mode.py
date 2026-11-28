"""Free Mode: nothing that can cost money runs without the owner's explicit permission, on any path."""
import json
from decimal import Decimal

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.core.errors import AppError, Blocked, ExternalError
from app.models import AiCall, AuditLog, Job, Listing, Notification, Product, Setting
from app.services import costs, guard, http, jobs, launch
from app.services import settings as S
from app.services.ai import local, providers, router
from app.services.etsy import client as etsy
from app.services.jobs import handler
from app.services.market import collect, sources
from app.services.platform import set_credential

from .conftest import set_live
from .test_ai_router import Fake, Out
from .test_market import add_alura, web  # noqa: F401  (fixture)
from .test_operations import live_shop


@pytest.fixture
def free(db, monkeypatch):
    S.save(db, S.FreeMode(enabled=True))
    db.commit()
    return db


@pytest.fixture
def paid_ai(db, monkeypatch):
    """Paid providers are configured and would answer: Free Mode must still never call them."""
    Fake.calls, Fake.script = [], []
    for n in ("anthropic", "openai", "gemini", "ollama"):
        monkeypatch.setitem(providers.PROVIDERS, n, type(n, (Fake,), {"name": n}))
    for n in ("anthropic", "openai", "gemini"):
        set_credential(db, n, {"api_key": f"sk-test-{n}-1234567890"})
    db.commit()
    return Fake


@pytest.fixture
def ollama_model(monkeypatch):
    monkeypatch.setattr(local, "installed", lambda force=False: [{"name": "qwen2.5:7b", "size_gb": 4.7}])
    monkeypatch.setattr(local, "hardware", lambda: {"model_budget_gb": 8.0})


def ask(db, **k):
    return router.run(db, agent="assistant", task="t", tier="standard", prompt="assistant", variables={}, schema=Out, data="hi", **k)


def test_free_mode_is_the_default_and_forces_zero_budgets(db):
    db.execute(Setting.__table__.delete().where(Setting.key == "free"))
    db.commit()
    assert S.load(db, S.FreeMode).enabled
    a, p = S.load(db, S.Automation), S.load(db, S.Preferences)
    assert a.ai_monthly_limit == a.ai_daily_limit == a.ad_monthly_limit == 0 and not a.auto_submit_fulfillment and a.require_publish_confirmation
    assert p.expected_ad_cost_percent == 0


def test_local_model_runs_at_zero_cost_even_with_a_zero_budget(free, paid_ai, ollama_model):
    db = free
    db.add(AiCall(agent="x", task="old paid call", provider="anthropic", model="m", cost_usd=Decimal("1.50")))  # earlier spend this month
    db.commit()
    r = ask(db)
    assert (r.provider, r.model, r.cost_usd) == ("ollama", "qwen2.5:7b", 0)
    assert [c[0] for c in paid_ai.calls] == ["ollama"]


def test_failing_local_model_never_falls_back_to_a_paid_one(free, paid_ai, ollama_model):
    paid_ai.script = [ExternalError("ollama", "Ollama is not reachable", retryable=True)]
    with pytest.raises(ExternalError):
        ask(free)
    assert [c[0] for c in paid_ai.calls] == ["ollama"]  # anthropic, openai and gemini were available and never called


def test_no_local_model_explains_instead_of_paying(free, paid_ai):
    with pytest.raises(AppError) as e:
        ask(free)
    assert e.value.code == "ai_not_configured" and "never switches to a paid AI" in e.value.message and paid_ai.calls == []


def test_paid_ai_only_with_a_standing_exception_and_never_from_a_schedule(client, free, paid_ai):
    db = free
    assert client.put("/api/costs/exceptions", json={"operation": "ai.anthropic", "allow": True}).json()["error"]["code"] == "phrase_required"
    assert client.put("/api/costs/exceptions", json={"operation": "ai.anthropic", "allow": True, "phrase": "allow costs"}).status_code == 200
    assert ask(db).provider == "anthropic"
    token = costs.AUTOMATIC.set(True)
    try:
        assert not costs.allowed(db, "ai.anthropic")[0]
        with pytest.raises(AppError):
            ask(db)  # scheduled work sees no model at all rather than a paid one
    finally:
        costs.AUTOMATIC.reset(token)


def test_image_api_is_refused(free, paid_ai):
    with pytest.raises(Blocked) as e:
        router.generate_image(free, prompt="x", size="1024x1024", transparent=False, quality="low")
    assert e.value.code == "free_mode" and "ChatGPT" in e.value.message


@respx.mock
def test_paid_and_unknown_hosts_are_refused_before_sending(free):
    paid = respx.post("https://api.dataforseo.com/v3/x").mock(return_value=httpx.Response(200, json={}))
    other = respx.get("https://example.org/api").mock(return_value=httpx.Response(200, json={}))
    for method, url in (("POST", "https://api.dataforseo.com/v3/x"), ("GET", "https://example.org/api")):
        with pytest.raises(Blocked) as e:
            http.request("X", method, url)
        assert e.value.code == "free_mode"
    assert paid.call_count == 0 and other.call_count == 0
    assert free.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.category == "free_mode")) == 2


def test_paid_research_source_is_off_and_collection_still_runs(client, free, web, fx):  # noqa: F811
    db = free
    set_credential(db, "dataforseo", {"login": "a@b.c", "password": "pw-123456789"})
    rows = sources.ensure_rows(db)
    rows["dataforseo"].enabled = True
    db.commit()
    assert sources.readiness(db, "dataforseo", rows["dataforseo"])[0] == "free_mode"
    run, _ = collect.start(db, "today", "owner@example.com")
    db.expire_all()
    run = db.get(type(run), run.id)
    assert run.sources["dataforseo"]["status"] == "free_mode" and run.sources["wikimedia"]["status"] == "ok"
    assert not any("dataforseo" in str(c.request.url) for c in web.calls)


def test_free_source_that_starts_charging_is_switched_off(client, free, web, fx):  # noqa: F811
    db = free
    add_alura(db, web)
    web.get("https://api.alura.io/v1/usage").mock(return_value=httpx.Response(402, json={"error": "Upgrade your plan"}))
    run, _ = collect.start(db, "today", "owner@example.com")
    db.expire_all()
    run = db.get(type(run), run.id)
    assert run.sources["alura"]["status"] == "payment" and run.status in ("partial", "succeeded")
    assert run.sources["wikimedia"]["status"] == "ok"  # the free sources carried on
    assert not sources.ensure_rows(db)["alura"].enabled
    assert db.scalar(select(Notification).where(Notification.title.contains("asks for payment")))


def test_free_quota_warning(free):
    costs.quota_warnings(free, "alura", {"used": 85, "allowance": 100, "period_end": "2026-12-01"})
    costs.quota_warnings(free, "alura", {"used": 90, "allowance": 100, "period_end": "2026-12-01"})  # one notice per period
    free.commit()
    assert free.scalar(select(func.count()).select_from(Notification).where(Notification.title.contains("free quota"))) == 1


def test_supplier_order_needs_a_person_and_never_runs_automatically(free):
    db = free
    a = S.load(db, S.Automation)
    a.mode, a.auto_submit_fulfillment = "autonomous", True
    S.save(db, a)
    db.commit()
    assert not S.load(db, S.Automation).auto_submit_fulfillment  # Free Mode overrides the stored switch
    with pytest.raises(Blocked):
        guard.authorize(db, "supplier.submit_order", environment="simulation", actor="automation", automatic=True)
    guard.authorize(db, "supplier.submit_order", environment="simulation", actor="owner")  # a confirmed click is allowed


def test_publishing_always_asks_for_confirmation(free):
    db = free
    a = S.load(db, S.Automation)
    a.require_publish_confirmation = False
    S.save(db, a)
    db.commit()
    assert S.load(db, S.Automation).require_publish_confirmation
    assert not costs.allowed(db, "etsy.publish")[0] and costs.allowed(db, "etsy.publish", authorized=True)[0]
    with pytest.raises(Blocked):
        guard.authorize(db, "etsy.publish", environment="simulation", actor="automation", automatic=True)


@respx.mock
def test_renewal_is_never_switched_on_silently(free):
    db = free
    s = live_shop(db)
    patch = respx.patch(f"{etsy.BASE}/shops/777/listings/9").mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(Blocked) as e:
        etsy.EtsyClient(db, s).update_listing("9", {"should_auto_renew": "true"})
    assert e.value.code == "free_mode" and patch.call_count == 0
    from app.services.etsy.publishing import draft_fields
    li = Listing(title="t", description="d", tags=[], materials=[], price=Decimal(5), currency="USD", quantity=1, who_made="i_did",
                 when_made="made_to_order", listing_type="download", is_supply=False, production_partner={})
    assert draft_fields(li, s)["should_auto_renew"] == "false"


@handler("test.paid_in_schedule")
def _paid(ctx):
    costs.check(ctx.db, "market.dataforseo")
    return {}


def test_scheduled_job_cannot_use_a_paid_provider_even_with_an_exception(free):
    db = free
    fm = S.load(db, S.FreeMode)
    fm.exceptions = ["market.dataforseo"]
    S.save(db, fm)
    db.commit()
    j = jobs.enqueue(db, "test.paid_in_schedule", {}, trigger="schedule")
    db.refresh(j)
    assert j.status == "failed" and j.result["code"] == "free_mode"
    j = jobs.enqueue(db, "test.paid_in_schedule", {})  # the owner's own click, with the exception
    db.refresh(j)
    assert j.status == "succeeded"


def test_switching_free_mode_off_needs_the_owner_and_a_phrase(client, free):
    assert client.put("/api/costs/free-mode", json={"enabled": False}).json()["error"]["code"] == "phrase_required"
    r = client.put("/api/costs/free-mode", json={"enabled": False, "phrase": "ALLOW COSTS"})
    assert r.status_code == 200 and r.json()["free_mode"] is False
    assert client.put("/api/costs/free-mode", json={"enabled": True}).json()["free_mode"] is True


def test_costs_page_shows_zero_service_charges_and_classifies_everything(client, free):
    d = client.get("/api/costs").json()
    assert d["free_mode"] and d["no_service_charges"]
    by = {s["key"]: s for s in d["services"]}
    assert by["ai.ollama"]["class"] == "free" and by["ai.openai"]["class"] == "paid" and by["ai.gemini"]["class"] == "chargeable"
    assert by["market.alura"]["class"] == "quota" and by["etsy.publish"]["needs_confirmation"]
    assert {x["key"] for x in d["lines"]} >= {"ai", "research", "hosting", "storage", "software", "ads", "etsy", "supplier"}
    assert any("transaction" in f["label"].lower() for f in d["marketplace_fees"])
    assert client.put("/api/costs/exceptions", json={"operation": "etsy.publish", "allow": True, "phrase": "ALLOW COSTS"}).json()["error"]["code"] == "confirm_each_time"


def test_local_ai_page_spends_nothing(client):
    d = client.get("/api/costs/local-ai").json()
    assert {"hardware", "installed", "choice", "suggested_pulls", "tasks"} <= set(d)


def test_free_product_flow_with_a_failing_local_model_uses_rules(client, free, fx, paid_ai, ollama_model):
    db = free
    paid_ai.script = [ExternalError("ollama", "Ollama is not reachable", retryable=True)] * 20
    assert client.post("/api/guide/sample").status_code == 200
    ideas = client.get("/api/simple/discover").json()["ideas"]
    assert ideas[0]["business_model"] == "digital"  # digital first in Free Mode: nothing to pay before a sale
    pod = next((c for c in ideas if c["business_model"] == "pod"), None)
    assert pod is None or pod["capital_warning"]
    c = next(c for c in ideas if c["eligible"] and c["business_model"] == "digital")
    assert c["free_tools"]
    r = client.post(f"/api/simple/ideas/{c['id']}/create", json={"acknowledge_weak": True}).json()  # practice data is weak evidence: acknowledged
    assert r["workflow"]["status"] in ("succeeded", "partial"), r["workflow"]
    li = db.scalar(select(Listing).where(Listing.product_id == r["product_id"]))
    assert li.origin == "template"  # the free rules took over; no paid model was tried
    assert {c[0] for c in paid_ai.calls} <= {"ollama"}
    pv = client.get(f"/api/simple/products/{r['product_id']}/preview").json()
    assert pv["publication_cost"]["auto_renew"] is False and pv["after_sale"] and pv["free_mode"]
    assert db.get(Product, r["product_id"]).business_model == "digital"


def test_restart_during_creation_resumes_in_free_mode(client, free, fx, monkeypatch, simulated_ai):
    from app.models import Workflow
    from app.services import workflow
    assert client.post("/api/guide/sample").status_code == 200
    c = next(c for c in client.get("/api/simple/discover").json()["ideas"] if c["eligible"])
    monkeypatch.setattr(jobs, "run_sync", False)
    monkeypatch.setattr(jobs._pool, "submit", lambda *a: None)
    wid = client.post(f"/api/simple/ideas/{c['id']}/create", json={"acknowledge_weak": True}).json()["workflow"]["id"]
    free.expire_all()
    free.scalar(select(Job).where(Job.kind == "workflow.run")).status = "failed"
    free.commit()
    monkeypatch.setattr(jobs, "run_sync", True)
    assert workflow.recover(free) == 1
    free.expire_all()
    assert free.get(Workflow, wid).status in ("succeeded", "partial")
    assert free.scalar(select(func.sum(AiCall.cost_usd))) in (None, 0)


def test_live_publication_cost_needs_confirmation(client, db, fx):
    """Even with Free Mode on, the listing fee is the owner's decision: shown first, charged only after Publish is confirmed."""
    S.save(db, S.FreeMode(enabled=True))
    db.commit()
    set_live(db)
    assert not costs.allowed(db, "etsy.publish")[0]
    assert launch.after_sale  # used by the preview
    assert json.dumps(costs.OPS["etsy.publish"].note).find("0.20") >= 0
