"""One-click market data collection. Every outside service is replaced by a recorded-shape stand-in."""
import json
from datetime import date, timedelta
from decimal import Decimal as D
from email.utils import format_datetime

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.core.errors import AppError, Blocked
from app.models import (
    AuditLog,
    CollectionRun,
    Credential,
    DataSource,
    Job,
    KeywordCandidate,
    Observation,
    Opportunity,
    SourceCall,
    SupplierItem,
    utcnow,
)
from app.services import jobs, opportunities, research, tasks
from app.services import settings as S
from app.services.ai import router as ai_router
from app.services.market import collect, sources, store
from app.services.platform import set_credential

from .conftest import set_live

TODAY = utcnow().date()


def rss(items):
    body = "".join(f"<item><title>{t}</title><ht:approx_traffic>{n}</ht:approx_traffic><pubDate>{format_datetime(utcnow())}</pubDate></item>" for t, n in items)
    return f'<?xml version="1.0"?><rss xmlns:ht="https://trends.google.com/trending/rss"><channel>{body}</channel></rss>'


def monthly_items(value):
    first, out = TODAY.replace(day=1) - timedelta(days=1), []
    for n in range(24):
        y, m = divmod(first.year * 12 + first.month - 1 - n, 12)
        out.append({"timestamp": f"{y}{m + 1:02d}0100", "views": value(n)})
    return out[::-1]


def wiki_titles(request):
    asked = request.url.params["titles"].split("|")
    return httpx.Response(200, json={"query": {"pages": [
        {"title": t, "pageprops": {"disambiguation": ""}} if t == "Running" else {"title": t, "missing": True} if t == "Baking" else {"title": t, "pageprops": {}}
        for t in asked]}})


def wiki_views(request):
    if "/aggregate/" in str(request.url):
        return httpx.Response(200, json={"items": monthly_items(lambda n: 3_000_000_000)})
    monthly = "/monthly/" in str(request.url)
    if not monthly:
        return httpx.Response(200, json={"items": [{"timestamp": f"{TODAY - timedelta(days=1):%Y%m%d}00", "views": 140}]})
    return httpx.Response(200, json={"items": monthly_items(lambda n: 3000 if n < 3 else 2000)})


PF_PRODUCTS = {"result": [{"id": 71, "title": "Bella + Canvas 3001 Unisex T-Shirt", "is_discontinued": False},
                          {"id": 19, "title": "White Glossy Mug", "is_discontinued": False},
                          {"id": 99, "title": "All-Over Print Tote Bag", "is_discontinued": False}]}


def pf_product(size, price):
    return {"result": {"product": {"currency": "USD"}, "variants": [
        {"id": 4012, "size": size, "color": "White", "price": price, "in_stock": True, "availability_regions": {"US": "x", "EU": "x", "UK": "x"}}]}}


@pytest.fixture
def web():
    """All key-free services answering normally; anything else is an error."""
    with respx.mock(assert_all_called=False) as m:
        m.get(url__startswith="https://date.nager.at/").mock(return_value=httpx.Response(200, json=[
            {"date": (TODAY + timedelta(days=20)).isoformat(), "name": "Test Holiday"}]))
        m.get(url__startswith="https://trends.google.com/trending/rss").mock(return_value=httpx.Response(200, text=rss([("some team score", "2000+")])))
        m.get(url__startswith="https://en.wikipedia.org/w/api.php").mock(side_effect=wiki_titles)
        m.get(url__startswith="https://wikimedia.org/api/rest_v1/").mock(side_effect=wiki_views)
        m.get("https://api.printful.com/products").mock(return_value=httpx.Response(200, json=PF_PRODUCTS))
        m.get("https://api.printful.com/products/71").mock(return_value=httpx.Response(200, json=pf_product("M", "11.95")))
        m.get("https://api.printful.com/products/19").mock(return_value=httpx.Response(200, json=pf_product("11 oz", "5.50")))
        yield m


@pytest.fixture(autouse=True)
def no_local_ai(db):
    r = S.load(db, S.AiRouting)
    r.tiers = {k: [m for m in v if not m.startswith("ollama/")] for k, v in r.tiers.items()}
    S.save(db, r)
    db.commit()


ALURA_USAGE = {"plan": "free", "period": {"end": "2026-12-01T00:00:00Z"}, "credits": {"allowance": 100, "used": 0, "remaining": 100}}


def alura_kw(k, volume=1200, listings=4000, change=0.4, price=24.1):
    return {"id": "1", "keyword": k, "volume": {"etsy_monthly": volume, "google_monthly": None},
            "competition": {"level": "low", "competing_listings": listings}, "trend": {"change_3m": change, "change_yoy": None},
            "market": {"avg_price_usd": price, "est_avg_monthly_sales": None}, "as_of": (utcnow() - timedelta(days=3)).isoformat()}


def add_alura(db, m, trending=("houseplant mug",), remaining=100):
    set_credential(db, "alura", {"api_key": "alura_sk_test_1234567890"})
    db.commit()
    m.get("https://api.alura.io/v1/usage").mock(return_value=httpx.Response(200, json={
        **ALURA_USAGE, "credits": {"allowance": 100, "used": 100 - remaining, "remaining": remaining}}))
    m.get("https://api.alura.io/v1/research/keywords/trending").mock(return_value=httpx.Response(
        200, json={"data": [alura_kw(k) for k in trending]}, headers={"Alura-Credits-Cost": "10", "Alura-Credits-Remaining": "90"}))

    def lookup(request):
        qs = request.url.params.get_list("q")
        return httpx.Response(200, json={"data": [alura_kw(k, volume=0 if "fishing" in k else 900) for k in qs[:-1]], "pending": qs[-1:], "unfetched": []},
                              headers={"Alura-Credits-Cost": str(len(qs) - 1), "Alura-Credits-Remaining": "71"})
    return m.get(url__regex=r"https://api\.alura\.io/v1/research/keywords\?").mock(side_effect=lookup)


def go(db, period="today", **kw):
    run, job = collect.start(db, period, "owner@example.com", **kw)
    db.expire_all()
    return db.get(CollectionRun, run.id), db.get(Job, job.id)


# ---- the one click -------------------------------------------------------------------------------
def test_one_click_works_without_any_key(client, db, web, fx):
    r = client.post("/api/market/collect", json={"period": "today"})
    assert r.status_code == 200, r.text
    run = client.get(f"/api/market/runs/{r.json()['run']['id']}").json()
    assert run["status"] == "succeeded", run
    assert [s["status"] for s in run["stages"]] == ["done"] * 8
    assert run["counts"]["records"] > 0 and run["counts"]["keywords"] >= 10
    assert run["sources"]["wikimedia"]["status"] == "ok" and run["sources"]["wikimedia"]["records"] > 0
    assert run["sources"]["erank"]["status"] == "unavailable"
    assert run["sources"]["alura"]["status"] == "not_connected"
    assert run["results"], "general interest gives weak, clearly labelled ideas"
    assert "weak ideas" in run["summary"]["ideas_note"]
    # no exact phrase was confirmed by anything, and nothing pretends otherwise
    assert run["counts"]["validated"] == 0 and run["counts"]["topic_only"] > 0
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action.in_(("collect_start", "collect_done")))) == 2


def test_every_figure_keeps_its_source_date_scope_and_market(db, web, fx):
    add_alura(db, web)
    go(db)
    rows = list(db.scalars(select(Observation)))
    assert rows
    for o in rows:
        assert o.source and o.source_detail and o.scope and o.observed_on and o.retrieved_at and o.confidence and o.run_id and o.fingerprint
        assert o.nature in ("observed", "estimated")
        assert o.observed_on <= TODAY
    a = [o for o in rows if o.source == "alura"]
    assert all(o.nature == "estimated" and "Alura estimate" in o.source_detail for o in a)
    assert all(o.observed_on == TODAY - timedelta(days=3) for o in a), "dated when Alura measured it, not when we asked"
    assert {o.scope for o in rows if o.metric == "search_volume"} == {"etsy"}
    assert not [o for o in rows if o.source in ("wikimedia", "google_trending") and o.metric == "search_volume"]
    assert {o.country for o in rows if o.source == "google_trending"} <= set(S.load(db, S.Preferences).target_countries)


def test_alura_turns_candidates_into_verified_keywords_and_ranked_ideas(db, web, fx):
    add_alura(db, web, trending=("houseplant mug", "beekeeping shirt"))
    run, job = go(db)
    assert run.status == "succeeded", (run.summary, run.sources, job.message)
    assert run.counts["validated"] >= 3
    cands = {c.phrase: c for c in db.scalars(select(KeywordCandidate))}
    assert cands["houseplant mug"].status == "validated" and cands["houseplant mug"].origin == "alura"
    ids = [x["id"] for x in run.summary["opportunities"]]
    opps = [db.get(Opportunity, i) for i in ids]
    assert opps and all(o.run_id == run.id for o in opps)
    assert [(o.eligible, o.score) for o in opps] == sorted(((o.eligible, o.score) for o in opps), reverse=True)
    top = next(o for o in opps if "houseplant mug" in o.keywords)
    assert any(e["metric"] == "search_volume" and D(e["value"]) == 1200 for e in top.evidence)
    # printful without a token: shipping unknown, so profit is not claimed and the gate stays shut
    assert top.eligible is False and top.economics == {}
    assert run.sources["alura"]["cost"] and D(str(run.sources["alura"]["cost"])) > 10
    assert "still being prepared" in run.sources["alura"]["message"]
    assert any(t["keyword"] == "houseplant mug" and t["direction"] == "rising" for t in run.summary["trends"])


def test_with_shipping_the_existing_profit_gate_decides(db, web, fx):
    add_alura(db, web)
    set_credential(db, "printful", {"api_token": "pf_test_token_123456", "store_id": ""})
    db.commit()
    web.post("https://api.printful.com/shipping/rates").mock(return_value=httpx.Response(200, json={"result": [
        {"rate": "6.99", "minDeliveryDays": 4, "maxDeliveryDays": 7}]}))
    run, _ = go(db)
    mug = db.scalar(select(SupplierItem).where(SupplierItem.product_type == "mug", SupplierItem.source.startswith("Printful API")))
    assert (mug.production_cost, mug.shipping_cost, mug.currency, mug.nature) == (D("5.50"), D("6.99"), "USD", "observed")
    assert "GB" in mug.regions and "UK" not in mug.regions
    top = next(o for o in db.scalars(select(Opportunity)) if "houseplant mug" in o.keywords)
    assert top.economics and top.inputs["price_source"].startswith("Average market price")
    assert {f["name"] for f in top.filters}, "existing gates ran"


def test_missing_is_never_zero_and_zero_is_kept(db, web, fx):
    run = CollectionRun(environment="simulation", period="today", starts_on=TODAY, ends_on=TODAY, stages=[], sources={}, counts={}, summary={})
    db.add(run)
    db.flush()
    ctx = store.Ctx(db, run, ["US"])
    kw = dict(source="t", keyword="fishing mug", metric="search_volume", detail="d", scope="etsy", nature="estimated", confidence="low", observed_on=TODAY)
    assert store.put(ctx, value=None, **kw) == "rejected"
    for bad in ("NaN", "Infinity", "abc", -1, True, 10**13):
        assert store.put(ctx, value=bad, **kw) == "rejected", bad
    assert store.put(ctx, value=1, **{**kw, "observed_on": TODAY + timedelta(days=9)}) == "rejected"
    assert store.put(ctx, value=1, **{**kw, "metric": "made_up"}) == "rejected"
    assert db.scalar(select(func.count()).select_from(Observation)) == 0
    assert store.put(ctx, value=0, **kw) == "new"
    assert store.put(ctx, value=-12, **{**kw, "metric": "pinterest_growth", "keyword": "x"}) == "new"


# ---- duplicates ----------------------------------------------------------------------------------
def test_running_twice_adds_nothing_twice(db, web, fx):
    add_alura(db, web)
    first, _ = go(db)
    n, opps = db.scalar(select(func.count()).select_from(Observation)), db.scalar(select(func.count()).select_from(Opportunity))
    second, _ = go(db)
    assert db.scalar(select(func.count()).select_from(Observation)) == n
    assert second.counts["records"] == 0 and second.counts["duplicates"] > 0
    assert db.scalar(select(func.count()).select_from(Opportunity)) == opps
    assert second.counts["opportunities"] == 0
    assert db.scalar(select(func.count()).select_from(KeywordCandidate)) == len(set(db.scalars(select(KeywordCandidate.phrase))))


def test_a_repeated_lookup_is_not_paid_for_twice(db, web, fx):
    route = add_alura(db, web)
    go(db)
    asked = set(route.calls[0].request.url.params.get_list("q"))
    go(db)
    again = set(route.calls[1].request.url.params.get_list("q")) if len(route.calls) > 1 else set()
    assert len(again & asked) <= 1, "only the keyword still being prepared may be asked again"
    assert db.scalar(select(func.count()).select_from(SourceCall).where(SourceCall.what == "trending")) == 1


def test_second_click_joins_the_running_collection(db, web, monkeypatch):
    monkeypatch.setattr(jobs, "run_sync", False)
    monkeypatch.setattr(jobs._pool, "submit", lambda *a: None)
    a, ja = collect.start(db, "today", "o")
    b, jb = collect.start(db, "30d", "o")
    assert a.id == b.id and ja.id == jb.id
    assert db.scalar(select(func.count()).select_from(CollectionRun)) == 1


def test_rejected_ideas_stay_rejected(db, web, fx):
    add_alura(db, web)
    go(db)
    for o in db.scalars(select(Opportunity)):
        opportunities.decide(db, o, "rejected", "owner")
    db.commit()
    n = db.scalar(select(func.count()).select_from(Opportunity))
    run, _ = go(db)
    assert all(o.status == "rejected" for o in db.scalars(select(Opportunity).where(Opportunity.run_id != run.id)))
    names = [o.keywords[0] + o.product_type for o in db.scalars(select(Opportunity))]
    assert len(names) == len(set(names)) and len(names) >= n


def test_supplier_row_follows_stock_instead_of_multiplying(db, web, fx):
    go(db)
    other = pf_product("11 oz", "5.75")
    other["result"]["variants"][0]["id"] = 9999
    web.get("https://api.printful.com/products/19").mock(return_value=httpx.Response(200, json=other))
    go(db)
    rows = list(db.scalars(select(SupplierItem).where(SupplierItem.product_type == "mug", SupplierItem.source.startswith("Printful API"))))
    assert [(r.variant, r.production_cost) for r in rows] == [("9999", D("5.75"))]


# ---- failures ------------------------------------------------------------------------------------
def test_one_failing_source_does_not_stop_the_others(db, web, fx):
    web.get(url__startswith="https://date.nager.at/").mock(side_effect=httpx.ConnectError("down"))
    web.get(url__startswith="https://trends.google.com/trending/rss").mock(return_value=httpx.Response(503))
    run, job = go(db)
    assert run.status == "partial" and job.status == "succeeded"
    assert run.sources["calendar"]["status"] == run.sources["google_trending"]["status"] == "unreachable"
    assert run.sources["wikimedia"]["status"] == "ok"
    row = db.scalar(select(DataSource).where(DataSource.key == "calendar"))
    assert row.status == "unreachable" and row.last_success_at is None
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "source_failed")) == 2


def test_records_before_a_late_failure_are_kept(db, web, fx):
    n = {"v": 0}

    def flaky(request):
        n["v"] += 1
        return wiki_views(request) if n["v"] <= 4 else httpx.Response(500)
    web.get(url__startswith="https://wikimedia.org/api/rest_v1/").mock(side_effect=flaky)
    run, _ = go(db)
    assert run.status == "partial" and run.sources["wikimedia"]["status"] == "unreachable"
    assert run.sources["wikimedia"]["records"] == db.scalar(select(func.count()).select_from(Observation).where(Observation.source == "wikimedia")) > 0


def test_everything_down_invents_nothing(db, fx):
    with respx.mock(assert_all_called=False) as m:
        m.route().mock(side_effect=httpx.ConnectError("offline"))
        run, job = go(db)
    assert run.status == "partial" and job.status == "succeeded"
    assert db.scalar(select(func.count()).select_from(Observation)) == 0
    assert db.scalar(select(func.count()).select_from(Opportunity)) == 0
    assert "no opportunity was invented" in run.summary["ideas_note"]


@pytest.mark.parametrize("code,status", [(401, "expired"), (403, "denied"), (402, "payment"), (429, "quota")])
def test_credential_and_quota_problems_are_named(db, web, fx, code, status):
    add_alura(db, web)
    web.get("https://api.alura.io/v1/usage").mock(return_value=httpx.Response(code, json={"title": "no"}))
    web.get("https://api.alura.io/v1/research/keywords/trending").mock(return_value=httpx.Response(code, json={"title": "no"}))
    run, _ = go(db)
    assert run.sources["alura"]["status"] == status
    assert store.usage(db, "alura")["month"] == 0, "a refused request costs nothing"


def test_odd_answers_are_contained(db, web, fx):
    web.get(url__startswith="https://date.nager.at/").mock(return_value=httpx.Response(200, text="<html>"))
    web.get(url__startswith="https://trends.google.com/trending/rss").mock(return_value=httpx.Response(200, text='<!DOCTYPE x [<!ENTITY a "b">]><rss/>'))
    run, job = go(db)
    assert job.status == "succeeded"
    assert run.sources["calendar"]["status"] == "error" and run.sources["google_trending"]["status"] == "unreachable"


def test_ambiguous_or_missing_wikipedia_pages_are_skipped(db, web, fx):
    go(db)
    kws = set(db.scalars(select(Observation.keyword).where(Observation.source == "wikimedia")))
    assert "running" not in kws and "baking" not in kws and kws


# ---- money ---------------------------------------------------------------------------------------
def test_source_limits_are_enforced_before_the_request(db, web, fx):
    route = add_alura(db, web)
    src = sources.ensure_rows(db)["alura"]
    src.daily_limit = D(5)
    db.commit()
    run, _ = go(db)
    assert not [c for c in web.calls if "trending" in str(c.request.url) and "alura" in str(c.request.url)]
    assert run.sources["alura"]["status"] == "ok"
    assert len(route.calls[0].request.url.params.get_list("q")) == 5, "asks for no more than the limit allows"
    run, _ = go(db)
    assert store.usage(db, "alura")["today"] <= 5
    src = sources.ensure_rows(db)["alura"]
    src.daily_limit = D(0)
    db.commit()
    run, _ = go(db)
    assert run.sources["alura"]["status"] == "limit"


def test_provider_quota_is_respected(db, web, fx):
    route = add_alura(db, web, remaining=3)
    go(db)
    assert len(route.calls[0].request.url.params.get_list("q")) == 3


def test_concurrent_reservations_cannot_pass_the_limit(db):
    src = sources.ensure_rows(db)["dataforseo"]
    src.daily_limit = src.monthly_limit = D("0.15")
    db.commit()
    store.reserve(db, src, "USD", D("0.09"), "x", None)
    with pytest.raises(Blocked):
        store.reserve(db, src, "USD", D("0.09"), "x", None)


DFS = {"status_code": 20000, "cost": 0.09, "tasks": [{"status_code": 20000, "result": [
    {"keyword": "teacher mug", "search_volume": 2900, "monthly_searches": [{"year": 2026, "month": 9, "search_volume": 2400},
                                                                          {"year": 2026, "month": 10, "search_volume": 3400}]},
    {"keyword": "nurse mug", "search_volume": None, "monthly_searches": None}]}]}


def test_paid_source_is_off_by_default_and_never_used_in_practice(db, web, fx):
    set_credential(db, "dataforseo", {"login": "someone", "password": "pw-123456789"})
    db.commit()
    paid = web.post(url__startswith="https://api.dataforseo.com/").mock(return_value=httpx.Response(200, json=DFS))
    run, _ = go(db)
    assert run.sources["dataforseo"]["status"] == "disabled"
    sources.ensure_rows(db)["dataforseo"].enabled = True
    db.commit()
    run, _ = go(db)
    assert run.sources["dataforseo"]["status"] == "practice" and not paid.called


def test_google_volumes_are_labelled_google(db, web, fx):
    set_live(db)
    set_credential(db, "dataforseo", {"login": "someone", "password": "pw-123456789"})
    sources.ensure_rows(db)["dataforseo"].enabled = True
    db.commit()
    web.post(url__startswith="https://api.dataforseo.com/").mock(return_value=httpx.Response(200, json=DFS))
    run, _ = go(db)
    assert run.environment == "live" and run.sources["dataforseo"]["status"] == "ok"
    o = db.scalar(select(Observation).where(Observation.metric == "google_searches"))
    assert (o.keyword, o.value, o.scope, o.nature, o.observed_on) == ("teacher mug", 2900, "google_search", "estimated", date(2026, 10, 1))
    assert not db.scalar(select(Observation.id).where(Observation.keyword == "nurse mug", Observation.scope == "google_search"))
    assert not db.scalar(select(Observation.id).where(Observation.metric == "search_volume"))
    assert store.usage(db, "dataforseo")["month"] == D("0.09")
    opp = Opportunity(environment="live", name="Teacher mug idea", business_model="pod", product_type="mug", category="", keywords=["teacher mug"], concept="x" * 30,
                      audience="", differentiation="", risks=[], origin="manual", inputs={}, scoring={}, economics={}, filters=[], evidence=[])
    db.add(opp)
    db.flush()
    opportunities.evaluate(db, opp)
    d = next(c for c in opp.scoring["components"] if c["key"] == "demand")
    assert d["value"] <= 70 and "Not Etsy demand" in d["evidence"]


def test_a_write_that_may_have_been_billed_is_counted(db, web, fx):
    set_live(db)
    set_credential(db, "dataforseo", {"login": "someone", "password": "pw-123456789"})
    sources.ensure_rows(db)["dataforseo"].enabled = True
    db.commit()
    web.post(url__startswith="https://api.dataforseo.com/").mock(side_effect=httpx.ReadTimeout("slow"))
    run, _ = go(db)
    assert run.sources["dataforseo"]["status"] == "unreachable"
    assert store.usage(db, "dataforseo")["month"] == D("0.09")


# ---- periods -------------------------------------------------------------------------------------
def test_periods():
    assert collect.window("today") == (TODAY, TODAY)
    assert collect.window("7d") == (TODAY - timedelta(days=6), TODAY)
    assert collect.window("30d") == (TODAY - timedelta(days=29), TODAY)
    a, b = TODAY - timedelta(days=60), TODAY - timedelta(days=40)
    assert collect.window("custom", a, b) == (a, b)
    assert collect.window("custom", a, TODAY + timedelta(days=1)) == (a, TODAY)
    for bad in ((None, None), (b, a), (TODAY, TODAY + timedelta(days=2)), (TODAY - timedelta(days=900), TODAY)):
        with pytest.raises(AppError):
            collect.window("custom", *bad)


def test_past_period_never_uses_sources_that_only_know_now(client, db, web, fx):
    add_alura(db, web)
    a, b = TODAY - timedelta(days=60), TODAY - timedelta(days=40)
    r = client.post("/api/market/collect", json={"period": "custom", "start": a.isoformat(), "end": b.isoformat()})
    run = client.get(f"/api/market/runs/{r.json()['run']['id']}").json()
    for k in ("google_trending", "alura", "printful"):
        assert run["sources"][k]["status"] == "skipped"
    assert run["sources"]["wikimedia"]["status"] == "ok"
    assert not [c for c in web.calls if "alura" in str(c.request.url)]
    daily = [c.request.url.path for c in web.calls if "/daily/" in str(c.request.url)]
    assert daily and all(p.endswith(f"/{a:%Y%m%d}00/{b:%Y%m%d}00") for p in daily)


# ---- discovery -----------------------------------------------------------------------------------
def test_ai_keywords_stay_candidates_until_a_source_confirms_them(db, web, fx, monkeypatch):
    class R:
        provider, model, simulated = "anthropic", "test", False
        value = collect.Candidates(candidates=[collect.Candidate(phrase="Sourdough Baker Mug", topic="sourdough", theme="emerging_niche"),
                                               collect.Candidate(phrase="disney princess mug", topic="disney", theme="trend"),
                                               collect.Candidate(phrase="<script>alert</script>", topic="x", theme="trend")])
    seen = {}

    def fake(db, **kw):
        seen.update(kw)
        return R()
    monkeypatch.setattr(ai_router, "run", lambda db, **kw: fake(db, **kw) if kw["prompt"] == "keyword_candidates" else (_ for _ in ()).throw(AppError("x", "no ai")))
    go(db)
    c = {x.phrase: x for x in db.scalars(select(KeywordCandidate))}
    assert c["sourdough baker mug"].origin == "ai" and "unverified" in c["sourdough baker mug"].origin_detail
    assert c["sourdough baker mug"].status == "topic_only"
    assert c["disney princess mug"].status == "rejected"
    assert not [p for p in c if "script" in p]
    assert not db.scalar(select(Observation.id).where(Observation.keyword == "sourdough baker mug")), "a suggestion is not an observation"
    assert "signals" in seen["untrusted"], "outside text is fenced as untrusted"
    assert "some team score" in seen["untrusted"]["signals"]


def test_topics_are_subjects_and_late_occasions_are_dropped(db, web, fx, monkeypatch):
    day = (TODAY + timedelta(days=10)).isoformat()
    monkeypatch.setattr(collect.src, "seasonal_calendar", lambda *a: [{"name": "Christmas", "date": day}])

    class R:
        provider, model, simulated = "ollama", "test", False
        value = collect.Candidates(candidates=[collect.Candidate(phrase=p, topic=t, theme="seasonal") for p, t in (
            ("beekeeping mug", "mug"), ("christmas t shirt", "t shirt"), ("christmas printable wall art", "poster"))])
    monkeypatch.setattr(ai_router, "run", lambda db, **kw: R() if kw["prompt"] == "keyword_candidates" else (_ for _ in ()).throw(AppError("x", "no ai")))
    go(db)
    c = {x.phrase: x for x in db.scalars(select(KeywordCandidate))}
    assert c["beekeeping mug"].topic == "beekeeping", "interest in mugs is not interest in beekeeping"
    assert c["christmas t shirt"].status == "rejected" and "10 days left" in c["christmas t shirt"].reason
    assert c["christmas printable wall art"].status != "rejected", "a download can still be bought in time"


def test_news_trends_never_become_keywords(db, web, fx):
    go(db)
    assert db.scalar(select(Observation.id).where(Observation.metric == "google_trending_min"))
    assert "some team score" not in [r["keyword"] for r in research.keyword_table(db, "simulation", limit=2000)]
    assert not db.scalar(select(KeywordCandidate.id).where(KeywordCandidate.phrase == "some team score"))


def test_practice_mode_ai_is_not_called_ai(db, web, fx, simulated_ai):
    run, _ = go(db)
    assert run.status == "succeeded"
    assert "ai" not in set(db.scalars(select(KeywordCandidate.origin)))
    sim = [o for o in db.scalars(select(Opportunity)) if o.origin == "ai"]
    assert sim and all(o.inputs["simulated"] for o in sim)


def test_wikipedia_interest_is_capped_and_named(db, web, fx):
    run, _ = go(db)
    o = db.get(Opportunity, run.summary["opportunities"][0]["id"])
    d = next(c for c in o.scoring["components"] if c["key"] == "demand")
    assert d["value"] <= 35 and "not shopping demand" in d["evidence"]
    assert next(c for c in o.scoring["components"] if c["key"] == "competition")["value"] is None


def series(values):
    return [(f"{2024 + n // 12}-{n % 12 + 1:02d}", float(v)) for n, v in enumerate(values)]


def test_bot_bursts_and_seasons_are_not_trends():
    season = [10] * 11 + [100]
    assert research.wiki_change(series(season * 2)) == 0, "December is not a trend"
    assert research.wiki_change(series([100] * 21 + [130] * 3)) == 30
    assert research.wiki_change(series([6000] * 23 + [70000])) is None, "a sudden burst proves nothing"
    assert research.wiki_change(series([100] * 10)) is None


def test_a_site_wide_decline_is_not_a_falling_topic(db, web, fx):
    web.get(url__startswith="https://wikimedia.org/api/rest_v1/").mock(side_effect=lambda r: httpx.Response(200, json={
        "items": monthly_items(lambda n: (700 if n < 12 else 1000) * (10**6 if "/aggregate/" in str(r.url) else 1))}) if "/monthly/" in str(r.url) else wiki_views(r))
    run, _ = go(db)
    assert run.sources["wikimedia"]["status"] == "ok" and run.sources["wikimedia"]["records"] > 0
    assert run.summary["trends"] == []


# ---- Pinterest -----------------------------------------------------------------------------------
def test_pinterest_growth_and_token_refresh(db, web, fx):
    set_credential(db, "pinterest", {"access_token": "old-token-123456", "refresh_token": "refresh-123456", "app_id": "1", "app_secret": "secret-123456"})
    db.commit()

    def trends(request):
        if request.headers["authorization"] != "Bearer new-token-123456":
            return httpx.Response(401, json={"message": "expired"})
        return httpx.Response(200, json={"trends": [{"keyword": "Mushroom Tote Bag", "pct_growth_mom": 80}, {"keyword": "falling thing", "pct_growth_mom": None}]})
    web.get(url__regex=r"https://api\.pinterest\.com/v5/trends/keywords/").mock(side_effect=trends)
    web.post("https://api.pinterest.com/v5/oauth/token").mock(return_value=httpx.Response(200, json={"access_token": "new-token-123456"}))
    run, _ = go(db)
    assert run.sources["pinterest"]["status"] == "ok"
    o = db.scalar(select(Observation).where(Observation.source == "pinterest"))
    assert (o.keyword, o.value, o.metric, o.scope) == ("mushroom tote bag", 80, "pinterest_growth", "pinterest")
    assert not db.scalar(select(Observation.id).where(Observation.keyword == "falling thing", Observation.source == "pinterest"))
    raw = db.scalar(select(Credential).where(Credential.provider == "pinterest"))
    assert "new-token" not in str(raw.secret), "still encrypted after a refresh"


# ---- licence and permission ----------------------------------------------------------------------
def test_alura_figures_disappear_after_24_hours_everywhere(db, web, fx):
    add_alura(db, web)
    run, _ = go(db)
    top = next(o for o in db.scalars(select(Opportunity)) if "houseplant mug" in o.keywords)
    assert all(o.expires_at <= utcnow() + timedelta(hours=24) for o in db.scalars(select(Observation).where(Observation.source == "alura")))
    for o in db.scalars(select(Observation).where(Observation.source == "alura")):
        o.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert "houseplant mug" not in [r["keyword"] for r in research.keyword_table(db, "simulation", limit=2000) if r["metrics"]], "hidden before the purge"
    assert store.purge_expired(db) > 0
    db.refresh(top)
    assert top.data_expired and not top.eligible
    text = json.dumps([top.evidence, top.scoring, top.inputs, top.economics, run.summary], default=str)
    assert "1200" not in text and "24.1" not in text and "4000" not in text
    assert top.score > 0, "the conclusion stays"
    with pytest.raises(AppError):
        opportunities.decide(db, top, "approved", "owner", acknowledge_weak=True)
    assert not db.scalar(select(Observation.id).where(Observation.source == "alura"))
    assert db.scalar(select(Observation.id).where(Observation.source == "wikimedia")), "other sources are kept"


def test_etsy_needs_a_recorded_permission(client, db, web, fx):
    set_credential(db, "etsy", {"keystring": "k" * 24, "shared_secret": "s" * 12, "redirect_uri": "http://localhost/x"})
    db.commit()
    r = client.post("/api/research/etsy", json={"keywords": ["mug"]})
    assert r.status_code == 409 and "written permission" in r.text
    r = client.put("/api/market/sources/etsy_market", json={"enabled": True})
    run, _ = go(db)
    assert run.sources["etsy_market"]["status"] == "permission"
    assert not [c for c in web.calls if "etsy.com" in str(c.request.url)]
    assert client.post("/api/market/etsy-permission", json={"statement": "yes"}).status_code >= 400
    assert client.post("/api/market/etsy-permission", json={"statement": "I HAVE ETSY'S WRITTEN PERMISSION"}).status_code == 200
    assert db.scalar(select(AuditLog.id).where(AuditLog.action == "etsy_permission"))
    web.get(url__regex=r"https://(openapi|api)\.etsy\.com/").mock(return_value=httpx.Response(200, json={"count": 321, "results": [
        {"price": {"amount": 2000 + n, "divisor": 100, "currency_code": "USD"}} for n in range(8)]}))
    run, _ = go(db)
    assert run.sources["etsy_market"]["status"] == "ok"
    o = db.scalar(select(Observation).where(Observation.source == "etsy_api", Observation.metric == "competition_listings"))
    assert o.value == 321 and o.environment == "simulation" and o.nature == "observed"
    assert client.post("/api/market/etsy-permission", json={"statement": "REVOKE"}).status_code == 200
    run, _ = go(db)
    assert run.sources["etsy_market"]["status"] == "disabled"


# ---- isolation, stop, cancel ---------------------------------------------------------------------
def test_practice_and_live_stay_apart(db, web, fx):
    go(db)
    assert set(db.scalars(select(Observation.environment))) == {"simulation"}
    set_live(db)
    run, _ = go(db)
    assert run.environment == "live" and run.counts["records"] > 0, "practice records never satisfy a live collection"
    assert {o.environment for o in db.scalars(select(Opportunity).where(Opportunity.run_id == run.id))} <= {"live"}


def test_emergency_stop_blocks_and_interrupts(db, web, fx, monkeypatch):
    real = sources.google_trending

    def stop_midway(ctx, src):
        real(ctx, src)
        a = S.load(ctx.db, S.Automation)
        a.emergency_stop = True
        S.save(ctx.db, a)
    monkeypatch.setattr(sources, "google_trending", stop_midway)
    run, job = go(db)
    assert run.status == "cancelled" and job.status in ("failed", "cancelled")
    assert run.sources["wikimedia"]["status"] == "waiting"
    assert {s["status"] for s in run.stages} <= {"done", "stopped"}
    with pytest.raises(Blocked):
        collect.start(db, "today", "o")


def test_cancel_from_the_page(client, db, web, fx, monkeypatch):
    real = sources.calendar

    def cancel(ctx, src):
        j = ctx.db.scalar(select(Job).where(Job.kind == "research.collect"))
        j.status = "cancelling"
        return real(ctx, src)
    monkeypatch.setattr(sources, "calendar", cancel)
    run, job = go(db)
    assert run.status == "cancelled" and job.status == "cancelled"


def test_interrupted_runs_are_closed(db, web):
    run = CollectionRun(environment="simulation", period="today", starts_on=TODAY, ends_on=TODAY, stages=[{"key": "check", "status": "running"}], sources={}, counts={}, summary={})
    db.add(run)
    db.commit()
    tasks.recover_runs(db)
    db.refresh(run)
    assert run.status == "failed" and run.stages[0]["status"] == "stopped"


# ---- schedule ------------------------------------------------------------------------------------
def test_schedule_is_off_until_enabled_and_then_runs_without_a_browser(client, db, web, fx):
    row = next(r for r in tasks.schedule(db) if r["kind"] == "research.collect")
    assert row["on"] is False
    a, m = S.load(db, S.Automation), S.load(db, S.Market)
    a.mode, m.schedule_enabled, m.every_hours, m.schedule_period = "semi", True, 6, "7d"
    S.save(db, a)
    S.save(db, m)
    db.commit()
    assert "research.collect" in tasks.tick(db)
    db.expire_all()
    run = db.scalar(select(CollectionRun))
    assert run.trigger == "schedule" and run.period == "7d" and run.status == "succeeded"
    assert "research.collect" not in tasks.tick(db), "not due again for six hours"
    nxt = next(r for r in tasks.schedule(db) if r["kind"] == "research.collect")
    assert nxt["hours"] == 6 and timedelta(hours=5) < nxt["next_run"] - utcnow() <= timedelta(hours=6)
    other = next(r for r in tasks.schedule(db) if r["kind"] == "research.opportunities")
    assert other["on"] is False, "ideas are part of the collection, so they are not generated twice"


def test_manual_mode_never_schedules(db):
    m, a = S.load(db, S.Market), S.load(db, S.Automation)
    m.schedule_enabled, a.mode = True, "manual"
    S.save(db, m)
    S.save(db, a)
    db.commit()
    assert "research.collect" not in tasks.tick(db)


# ---- management ----------------------------------------------------------------------------------
def test_sources_page_and_limits(client, db):
    d = client.get("/api/market/sources").json()
    by = {s["key"]: s for s in d["sources"]}
    assert by["erank"]["state"] == "unavailable" and by["keyword_planner"]["state"] == "unavailable"
    assert by["wikimedia"]["state"] == "ready" and by["dataforseo"]["row"]["enabled"] is False
    assert client.put("/api/market/sources/wikimedia", json={"enabled": False}).status_code == 200
    assert client.get("/api/market/sources").json()["ready"] == d["ready"] - 1
    assert client.put("/api/market/sources/alura", json={"daily_limit": 500, "monthly_limit": 10}).status_code >= 400
    assert client.put("/api/market/sources/erank", json={"enabled": True}).status_code == 409
    assert client.put("/api/market/sources/nope", json={"enabled": True}).status_code >= 400
    assert client.put("/api/market/sources/alura", json={"daily_limit": -1}).status_code == 422


def test_connection_test_costs_nothing_and_reports_truthfully(client, db, web):
    assert client.post("/api/market/sources/alura/test").json()["ok"] is False
    add_alura(db, web)
    r = client.post("/api/market/sources/alura/test").json()
    assert r["ok"] and "100 of 100 credits" in r["message"]
    assert store.usage(db, "alura")["month"] == 0
    web.get("https://api.alura.io/v1/usage").mock(return_value=httpx.Response(401, json={"title": "Unauthorized"}))
    assert client.post("/api/market/sources/alura/test").json()["ok"] is False
    assert db.scalar(select(Credential.status).where(Credential.provider == "alura")) == "error"
    assert client.post("/api/market/sources/erank/test").json()["ok"] is False


def test_secrets_never_leave(client, db, web, fx):
    add_alura(db, web)
    run, job = go(db)
    blob = json.dumps([client.get("/api/market/sources").json(), client.get("/api/market/runs").json(), job.log,
                       [a.details for a in db.scalars(select(AuditLog))]], default=str)
    assert "alura_sk_test" not in blob


def test_viewers_and_strangers_cannot_start(anon):
    assert anon.post("/api/market/collect", json={"period": "today"}).status_code in (401, 403)
    assert anon.get("/api/market/sources").status_code in (401, 403)


def test_bad_period_is_refused(client):
    assert client.post("/api/market/collect", json={"period": "yesterday"}).status_code == 422
    assert client.post("/api/market/collect", json={"period": "custom"}).status_code in (400, 409, 422)
