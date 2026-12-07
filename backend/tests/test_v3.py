"""Phase A (V2.1): Development Mode lock, the single capital authority and transaction-safe reservations."""
import threading
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.core.errors import AppError, Blocked, ExternalError
from app.models import AuditLog, Commitment, LedgerEntry, Listing, Workflow, utcnow
from app.services import business, capital, costs, finance, guard, readiness
from app.services import settings as S

from .conftest import CONTRIB, owner_limits, set_live
from .test_security import _login
from .test_simple import ok, photo, prepared, upload

D = Decimal


@pytest.fixture
def dev(db):
    """The real default: Development Mode (conftest switches older tests to Commercial Mode)."""
    S.save(db, S.Business(mode="development"))
    db.commit()
    return db


def _post(db, env, cat, amount, ref=None):
    finance.post(db, environment=env, category=cat, amount=D(amount), currency="USD", occurred_at=utcnow(), external_ref=ref)


# ---- Development Mode ------------------------------------------------------------------------------
def test_development_mode_is_the_default():
    assert S.Business().mode == "development"


def test_development_mode_outranks_every_switch(client, dev, fx):
    set_live(dev)  # live latch open and live actions enabled
    S.save(dev, S.FreeMode(enabled=False, exceptions=["ai.anthropic"]))
    a = S.load(dev, S.Automation)
    a.mode, a.auto_submit_fulfillment = "autonomous", True
    S.save(dev, a)
    dev.commit()
    for action in ("etsy.publish", "etsy.create_draft", "supplier.submit_order", "supplier.create_product", "etsy.update_price"):
        with pytest.raises(Blocked) as e:
            guard.authorize(dev, action, environment="live", actor="owner@example.com")
        assert e.value.code == "development_mode"
    for key in ("ai.anthropic", "ai.openai", "ai.image", "market.dataforseo", "etsy.ads", "storage.s3", "unknown:example.com"):
        assert not costs.allowed(dev, key, authorized=True)[0], key
    with pytest.raises(Blocked) as e:
        costs.check(dev, "ai.anthropic", authorized=True)
    assert e.value.code == "development_mode"
    assert dev.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.category == "development_mode")) >= 6  # every refusal logged


def test_free_operations_and_practice_keep_working(dev):
    for key in ("ai.ollama", "market.calendar", "market.wikimedia", "fx.rates", "etsy.read", "supplier.read"):
        assert costs.allowed(dev, key)[0], key
    # The practice workspace charges nothing, so a confirmed practice publication is allowed.
    assert costs.allowed(dev, "etsy.publish", authorized=True, environment="simulation")[0]
    assert not costs.allowed(dev, "etsy.publish", authorized=True, environment="live")[0]
    assert not costs.allowed(dev, "etsy.publish", authorized=True, automatic=True, environment="simulation")[0]


def test_http_layer_refuses_marketplace_writes_in_development(dev):
    costs.gate_http("GET", "https://api.etsy.com/v3/application/listings/active")
    costs.gate_http("POST", "https://api.etsy.com/v3/public/oauth/token")  # connecting the shop stays possible
    costs.gate_http("POST", "https://api.printful.com/shipping/rates")  # a quote, not an order
    for method, url in (("POST", "https://api.etsy.com/v3/application/shops/1/listings"), ("PATCH", "https://api.etsy.com/v3/application/shops/1/listings/2"),
                        ("POST", "https://api.printify.com/v1/shops/5/orders.json"), ("POST", "https://api.printful.com/orders")):
        with pytest.raises(Blocked) as e:
            costs.gate_http(method, url)
        assert e.value.code == "development_mode"


def test_practice_lifecycle_runs_in_development_mode(client, dev, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    pid = prepared(client, "digital")
    ok(upload(client, pid, [("02-main.jpg", photo())]))
    pv = ok(client.get(f"/api/simple/products/{pid}/preview"))
    assert pv["capital_check"]["ok"] and pv["capital_check"]["mode"] == "development"
    wf = ok(client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}))
    assert wf["status"] == "succeeded", wf
    li = dev.scalar(select(Listing).where(Listing.product_id == pid))
    c = dev.scalar(select(Commitment).where(Commitment.key == f"listing_fee:{li.id}"))
    assert c.state == "settled" and c.environment == "simulation" and [h["to"] for h in c.history] == ["reserved", "committed", "settled"]
    fee = dev.scalar(select(LedgerEntry).where(LedgerEntry.external_ref == f"listing_fee:{li.id}"))
    assert fee.category == "fee_listing" and fee.nature == "simulated" and fee.amount < 0
    assert dev.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.environment == "live")) == 0  # nothing real


# ---- commercial activation -------------------------------------------------------------------------
def test_commercial_mode_stays_locked_until_every_condition(client, dev):
    st = ok(client.get("/api/business"))
    assert st["mode"] == "development" and not st["can_activate"] and st["blockers"]
    r = client.post("/api/business/activate", json={"phrase": "ACTIVATE COMMERCIAL MODE", "fees_reviewed": True})
    assert r.json()["error"]["code"] == "not_ready"
    assert client.post("/api/business/activate", json={"phrase": "yes"}).json()["error"]["code"] == "phrase_required"
    assert S.load(dev, S.Business).mode == "development"


def test_activation_needs_risks_and_fees_but_no_deposit_then_lock_is_immediate(client, dev, monkeypatch):
    real = readiness.report

    def all_passed(db):
        r = real(db)
        for c in r["categories"]:
            for i in c["items"]:
                if i["key"] != "capital_recorded":
                    i["status"], i["blocking"] = ("deferred" if i["risk"] else "passed"), False
        return r
    monkeypatch.setattr(readiness, "report", all_passed)
    body = {"phrase": "ACTIVATE COMMERCIAL MODE", "fees_reviewed": True, "acknowledged": []}
    assert not business.recorded_capital(dev)  # no deposit and no starting amount are required
    assert client.post("/api/business/activate", json=body).json()["error"]["code"] == "risks_not_acknowledged"
    risks = [x["key"] for x in ok(client.get("/api/business"))["risks"]]
    assert risks
    assert client.post("/api/business/activate", json={**body, "acknowledged": risks, "fees_reviewed": False}).json()["error"]["code"] == "fees_not_reviewed"
    st = ok(client.post("/api/business/activate", json={**body, "acknowledged": risks}))
    assert st["mode"] == "commercial"
    a = S.load(dev, S.Automation)
    assert not a.live_actions_enabled  # activation opens nothing by itself
    client.post("/api/users", json={"email": "op@example.com", "password": "correct horse battery", "role": "operator"})
    op = _login("op@example.com", "correct horse battery")
    assert ok(op.post("/api/business/lock"))["mode"] == "development"
    assert op.post("/api/business/activate", json={**body, "acknowledged": risks}).status_code == 403  # owner only
    op.__exit__(None, None, None)


# ---- the single capital authority ------------------------------------------------------------------
def test_one_authority_for_available_cash(client, dev, fx):
    env = "live"
    _post(dev, env, "capital", "100")
    _post(dev, env, "revenue", "30")
    _post(dev, env, "fee_transaction", "-2")
    _post(dev, env, "payout", "20")  # money moving from Etsy to the bank: not profit
    _post(dev, env, "withdrawal", "-10")  # owner takes money out: not an expense
    dev.commit()
    p = capital.position(dev, env)
    assert p["capital_status"] == "recorded" and p["starting_capital"] == D(100)
    assert p["revenue"] == D(30) and p["expenses"] == D(2) and p["realized_profit"] == D(28)
    assert p["withdrawals"] == D(10) and p["total_capital"] == D(118)
    assert finance.available_capital(dev, env) == p["available_cash"]
    assert finance.cash_flow(dev, env)["opening_balance"] == p["available_cash"]
    assert finance.pnl(dev, env, capital.EPOCH, utcnow())["net_profit"] == D(28)


def test_pending_payouts_are_never_spendable(client, db, fx):
    from .test_workflow import new_product
    new_product(client)
    ok(client.post("/api/orders/simulate", json={"count": 1, "days": 1}))
    p = capital.position(db, "simulation")
    assert p["pending_payouts"] > 0
    assert p["available_cash"] == p["total_capital"] - p["pending_payouts"] - p["committed"] - p["reserved"]


# ---- reservations ----------------------------------------------------------------------------------
def test_reservation_is_idempotent_and_counts_against_the_budget(db):
    env = "simulation"
    owner_limits(db, env)
    a = capital.reserve(db, env, key="k1", budget="listing", amount=D("0.20"), operation="etsy.publish", what="fee", actor="t")
    b = capital.reserve(db, env, key="k1", budget="listing", amount=D("0.20"), operation="etsy.publish", what="fee", actor="t")
    db.commit()
    assert a.id == b.id and db.scalar(select(func.count()).select_from(Commitment)) == 1
    p = capital.position(db, env)
    listing = next(x for x in p["budgets"] if x["key"] == "listing")
    assert listing["held"] == D("0.20") and p["reserved"] == D("0.20") and p["available_cash"] == D("99.80")
    with pytest.raises(Blocked) as e:
        capital.reserve(db, env, key="k2", budget="listing", amount=D(5), operation="etsy.publish", what="too much", actor="t")
    assert e.value.code == "capital_policy"
    capital.mark(db, env, "k1", "released", "t")
    db.commit()
    assert capital.position(db, env)["reserved"] == 0


def test_reserve_is_never_spent(db):
    owner_limits(db)
    with pytest.raises(Blocked):
        capital.reserve(db, "simulation", key="big", budget="", amount=D(21), operation="supplier.submit_order", what="order", actor="t")


def test_concurrent_reservations_cannot_share_the_same_money(db):
    pol = S.load(db, S.Capital)
    pol.listing_budget = D(5)
    S.save(db, pol)
    db.commit()
    results: list[str] = []

    def take(i: int):
        with SessionLocal() as s:
            try:
                capital.reserve(s, "simulation", key=f"race-{i}", budget="listing", amount=D(3), operation="etsy.publish", what="race", actor="t")
                s.commit()
                results.append("ok")
            except Blocked:
                s.rollback()
                results.append("blocked")
    threads = [threading.Thread(target=take, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1 and results.count("blocked") == 3


def test_unknown_charge_keeps_holding_money_until_resolved(client, db):
    capital.reserve(db, "simulation", key="u1", budget="listing", amount=D(1), operation="etsy.publish", what="fee", actor="t")
    capital.mark(db, "simulation", "u1", "committed")
    c = capital.mark(db, "simulation", "u1", "unknown", note="timeout")
    db.commit()
    assert capital.position(db, "simulation")["committed"] == D(1)
    assert any("unknown outcome" in a["text"] for a in capital.position(db, "simulation")["alerts"])
    r = ok(client.post(f"/api/capital/commitments/{c.id}/resolve", json={"state": "settled", "note": "Seen on the Etsy bill"}))
    assert r["state"] == "settled"
    with pytest.raises(AppError):
        capital.mark(db, "simulation", "u1", "reserved")  # a settled charge never comes back


def test_ambiguous_publication_never_retries_the_charge(client, db, fx, simulated_ai, monkeypatch):
    ok(client.post("/api/guide/sample"))
    pid = prepared(client, "digital")
    ok(upload(client, pid, [("02-main.jpg", photo())]))
    pv = ok(client.get(f"/api/simple/products/{pid}/preview"))
    from app.services.etsy import publishing

    def timeout(*a, **k):
        raise ExternalError("Etsy", "timed out", ambiguous=True)
    monkeypatch.setattr(publishing, "publish", timeout)
    wf = client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}).json()
    db.expire_all()
    li = db.scalar(select(Listing).where(Listing.product_id == pid))
    assert db.scalar(select(Commitment).where(Commitment.key == f"listing_fee:{li.id}")).state == "unknown"
    w = db.get(Workflow, wf["id"]) if "id" in wf else db.scalar(select(Workflow).where(Workflow.kind == "publish"))
    assert w.status in ("failed", "blocked")
    r = ok(client.post(f"/api/simple/workflows/{w.id}/resume", json={}))
    assert r["status"] in ("failed", "blocked") and "unknown outcome" in r["message"]


def test_unknown_listing_fee_is_never_zero(client, db, fx, simulated_ai):
    from app.models import FeeRule
    ok(client.post("/api/guide/sample"))
    pid = prepared(client, "digital")
    ok(upload(client, pid, [("02-main.jpg", photo())]))
    for r in db.scalars(select(FeeRule).where(FeeRule.code == "listing")):
        r.enabled = False
    db.commit()
    pv = ok(client.get(f"/api/simple/products/{pid}/preview"))
    assert pv["capital_check"]["ok"] is False
    r = client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True})
    assert r.json()["error"]["code"] == "fee_unknown"


def test_experiment_budget_is_held_then_released(client, db):
    e = ok(client.post("/api/experiments", json={"title": "Print sample", "hypothesis": "A sample proves the print quality", "budget": "4"}))
    assert capital.position(db, "simulation")["reserved"] == D(4)
    ok(client.post(f"/api/experiments/{e['id']}/conclude", json={"abandon": True, "outcome": "Not needed"}))
    db.expire_all()
    assert capital.position(db, "simulation")["reserved"] == 0


def test_withdrawal_cannot_break_the_reserve(client, db):
    assert client.post("/api/capital/withdrawal", json={"amount": "1", "confirm": True}).json()["error"]["code"] == "below_reserve"  # nothing is there
    owner_limits(db)
    assert client.post("/api/capital/withdrawal", json={"amount": "25", "confirm": True}).json()["error"]["code"] == "below_reserve"
    p = ok(client.post("/api/capital/withdrawal", json={"amount": "5", "confirm": True}))
    assert D(p["withdrawals"]) == 5 and D(p["expenses"]) == 0 and D(p["total_capital"]) == 95


# ---- readiness and roles ---------------------------------------------------------------------------
def test_readiness_is_never_complete_without_evidence(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(readiness, "VERIFY_DIR", tmp_path)
    r = ok(client.get("/api/readiness"))
    assert r["summary"]["percent"] < 100 and r["summary"]["blocking"] > 0 and r["summary"]["commercially_validated"] is False
    items = {i["key"]: i for c in r["categories"] for i in c["items"]}
    assert items["capital_authority"]["status"] == "not_tested"
    assert items["etsy_live"]["status"] == "deferred" and items["etsy_live"]["risk"]
    assert items["etsy"]["status"] == "awaiting_credentials"
    (tmp_path / "backend.xml").write_text('<testsuite><testcase classname="tests.test_v3" name="test_reserve_is_never_spent"><failure/></testcase></testsuite>')
    items = {i["key"]: i for c in ok(client.get("/api/readiness"))["categories"] for i in c["items"]}
    assert items["capital_authority"]["status"] == "failed"


def test_viewer_cannot_spend_ai_capacity(client):
    client.post("/api/users", json={"email": "viewer@example.com", "password": "correct horse battery", "role": "viewer"})
    v = _login("viewer@example.com", "correct horse battery")
    assert v.post("/api/assistant", json={"question": "How are sales?", "history": []}).status_code == 403
    assert v.get("/api/capital").status_code == 200
    v.__exit__(None, None, None)


def test_supplier_order_respects_the_reserve(db):
    owner_limits(db)
    with pytest.raises(Blocked) as e:
        guard.check_supplier_budget(db, "simulation", D(25))
    assert e.value.code == "insufficient_capital" and "minimum reserve" in e.value.message


def test_business_status_reports_mode(client, dev):
    assert ok(client.get("/api/auth/me"))["business_mode"] == "development"
    assert business.development(dev)


# ---- owner review follow-up: sequence, planned capital, stress ----------------------------------------
def test_no_budget_is_assumed_in_the_real_workspace(client, dev):
    g = S.load(dev, S.General)
    g.workspace = "live"
    S.save(dev, g)
    dev.commit()
    p = capital.position(dev, "live")
    assert "planned_capital" not in p and p["starting_capital"] == 0 and p["available_cash"] == 0
    assert p["spendable"] is None and p["spendable_basis"] == "no limit set"
    assert capital.check_spend(dev, "live", "listing", D("0.20")) == []  # money rules add no assumed limit...
    with pytest.raises(Blocked) as e:  # ...and Development Mode still blocks every real charge
        guard.authorize(dev, "etsy.publish", environment="live", actor="owner@example.com")
    assert e.value.code == "development_mode"
    owner_limits(dev, "live", deposit=0, reserve_minimum=D(10))  # a reserve the owner chose, with nothing recorded
    with pytest.raises(Blocked):
        capital.reserve(dev, "live", key="x", budget="listing", amount=D("0.20"), operation="etsy.publish", what="fee", actor="t")
    with pytest.raises(Blocked):
        guard.check_supplier_budget(dev, "live", D(1))


def test_real_deposit_only_after_the_readiness_checks(client, dev):
    g = S.load(dev, S.General)
    g.workspace = "live"
    S.save(dev, g)
    dev.commit()
    r = client.post("/api/capital/deposit", json={"amount": "100", "confirm": True})
    assert r.json()["error"]["code"] == "not_ready"
    assert not business.recorded_capital(dev)


def test_paid_ai_and_paid_data_pass_through_the_capital_authority(client, db, monkeypatch):
    from app.services.ai import router
    owner_limits(db, "live", deposit=1000, software_budget=D(0))
    with pytest.raises(Blocked) as e:  # commercial mode, Free Mode off, money recorded, but the owner set the software budget to 0
        router._reserve(db, D("0.05"), agent="t", task="t", provider="anthropic", model="m", prompt_version=1, input_tokens=1)
    assert e.value.code == "capital_policy"
    S.save(db, S.Capital(software_budget=D(10)))
    db.commit()
    row = router._reserve(db, D("0.05"), agent="t", task="t", provider="anthropic", model="m", prompt_version=1, input_tokens=1)
    assert row.status == "reserved"
    assert next(b for b in capital.position(db, "live")["budgets"] if b["key"] == "software")["used"] == D("0.05")


def test_unsupported_paid_operations_stay_blocked_in_commercial_mode(db):
    S.save(db, S.FreeMode(enabled=False))
    db.commit()
    for key in ("etsy.ads", "etsy.renew"):
        assert not costs.allowed(db, key)[0], key


def test_publication_is_accounted_once(client, dev, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    pid = prepared(client, "digital")
    ok(upload(client, pid, [("02-main.jpg", photo())]))
    pv = ok(client.get(f"/api/simple/products/{pid}/preview"))
    ok(client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}))
    assert client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}).json()["error"]["code"] == "already_published"
    listing = next(b for b in capital.position(dev, "simulation")["budgets"] if b["key"] == "listing")
    assert listing["spent"] == D("0.20") and listing["held"] == 0  # booked once, not also still held
    assert dev.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.category == "fee_listing")) == 1


def test_restart_after_an_ambiguous_charge_does_not_call_etsy_again(client, dev, fx, simulated_ai, monkeypatch):
    from app.services import workflow
    from app.services.etsy import publishing
    ok(client.post("/api/guide/sample"))
    pid = prepared(client, "digital")
    ok(upload(client, pid, [("02-main.jpg", photo())]))
    pv = ok(client.get(f"/api/simple/products/{pid}/preview"))
    calls = []

    def crash(*a, **k):
        calls.append(1)
        raise RuntimeError("process killed mid-request")
    monkeypatch.setattr(publishing, "publish", crash)
    client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True})
    w = dev.scalar(select(Workflow).where(Workflow.kind == "publish"))
    w.status = "running"  # as if the server died during the step
    dev.commit()
    workflow.recover(dev)
    dev.expire_all()
    assert len(calls) == 1  # the charge is never attempted again automatically
    li = dev.scalar(select(Listing).where(Listing.product_id == pid))
    assert dev.scalar(select(Commitment).where(Commitment.key == f"listing_fee:{li.id}")).state == "unknown"


def test_scheduled_work_can_never_spend_in_development(dev):
    costs.AUTOMATIC.set(True)
    try:
        assert not costs.allowed(dev, "etsy.publish", authorized=True, environment="simulation")[0]
        assert not costs.allowed(dev, "supplier.submit_order", authorized=True, environment="simulation")[0]
    finally:
        costs.AUTOMATIC.set(False)


def test_mixed_concurrent_spending_never_breaks_the_reserve(db):
    """Eight requests across budgets and the reserve at once: holds never exceed the 20 spendable above the 80 reserve."""
    owner_limits(db)

    def take(i: int):
        with SessionLocal() as s:
            try:
                budget = ("listing", "experiment", "contingency", "")[i % 4]
                capital.reserve(s, "simulation", key=f"mix-{i}", budget=budget, amount=D(4), operation="t", what="mix", actor="t")
                s.commit()
            except Blocked:
                s.rollback()
    threads = [threading.Thread(target=take, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    p = capital.position(db, "simulation")
    assert p["reserved"] <= D(20) and p["available_cash"] >= p["reserve_minimum"]
    for b in p["budgets"]:
        assert b["held"] <= b["limit"], b
