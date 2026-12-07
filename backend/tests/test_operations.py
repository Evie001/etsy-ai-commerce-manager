"""Guard, idempotency, Etsy, suppliers, orders, engagement and automation."""
import json
import threading
import time
from datetime import timedelta
from decimal import Decimal as D

import httpx
import pytest
import respx
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.errors import Blocked, ExternalError
from app.core.security import encrypt_json
from app.models import (
    Fulfillment,
    Job,
    LedgerEntry,
    Order,
    Product,
    Recommendation,
    Shop,
    utcnow,
)
from app.services import analyst, engagement, finance, guard, http, jobs, orders, tasks
from app.services import settings as S
from app.services.etsy import client as etsy
from app.services.platform import set_credential
from app.services.suppliers import adapters

from .conftest import set_live
from .test_workflow import make_listing_ready, new_product, ok

API = etsy.BASE


# ---- guard ---------------------------------------------------------------------------------------
def test_live_needs_both_keys(db):
    g = lambda: guard.authorize(db, "etsy.publish", environment="live", actor="x")  # noqa: E731
    with pytest.raises(Blocked, match="locked by the server"):
        g()
    from app.core.config import get_config
    get_config().allow_live_actions = True
    with pytest.raises(Blocked, match="disabled"):
        g()
    set_live(db)
    g()


def test_emergency_stop_beats_everything(client, db):
    set_live(db)
    j = Job(kind="orders.sync", status="queued")
    db.add(j)
    db.commit()
    ok(client.post("/api/automation/stop"))
    db.expire_all()
    assert db.get(Job, j.id).status == "cancelled"
    with pytest.raises(Blocked, match="Emergency"):
        guard.authorize(db, "etsy.publish", environment="simulation", actor="x")
    with pytest.raises(Exception, match="Emergency"):
        jobs.enqueue(db, "orders.sync", trigger="schedule")
    assert tasks.tick(db) == []
    # settings save cannot silently clear it
    ok(client.put("/api/settings/automation", json={"emergency_stop": False, "live_actions_enabled": True, "mode": "manual"}))
    assert ok(client.get("/api/auth/me"))["emergency_stop"] is True
    ok(client.post("/api/automation/resume"))
    assert ok(client.get("/api/auth/me"))["emergency_stop"] is False


def test_automation_can_never_publish(db):
    set_live(db, mode="autonomous", auto_submit_fulfillment=True)
    for a in guard.ALWAYS_HUMAN:
        with pytest.raises(Blocked) as e:
            guard.authorize(db, a, environment="live", actor="automation", automatic=True)
        assert e.value.code == "human_required"
    guard.authorize(db, "supplier.submit_order", environment="live", actor="automation", automatic=True)


def test_semi_mode_cannot_submit(db):
    set_live(db, mode="semi", auto_submit_fulfillment=True)
    with pytest.raises(Blocked) as e:
        guard.authorize(db, "supplier.submit_order", environment="live", actor="automation", automatic=True)
    assert e.value.code == "not_permitted"


def test_live_toggle_needs_latch_and_phrase(client):
    from app.core.config import get_config
    assert client.post("/api/automation/live", json={"enabled": True, "confirm": "ENABLE LIVE"}).status_code == 409
    get_config().allow_live_actions = True
    assert client.post("/api/automation/live", json={"enabled": True, "confirm": "yes"}).status_code == 400
    assert client.post("/api/automation/live", json={"enabled": True, "confirm": "ENABLE LIVE"}).status_code == 200


def test_once_semantics(db):
    n = []
    f = lambda: (n.append(1), {"id": "a"})[1]  # noqa: E731
    assert guard.once(db, "k1", "x", f) == guard.once(db, "k1", "x", f) == {"id": "a"} and len(n) == 1

    def clean():
        raise ExternalError("X", "400 bad")

    def ambiguous():
        raise ExternalError("X", "timeout", ambiguous=True)
    with pytest.raises(ExternalError):
        guard.once(db, "k2", "x", clean)
    assert guard.once(db, "k2", "x", f) == {"id": "a"}  # definite refusal: safe to retry
    with pytest.raises(ExternalError):
        guard.once(db, "k3", "x", ambiguous)
    with pytest.raises(Blocked) as e:
        guard.once(db, "k3", "x", f)
    assert e.value.code == "duplicate_operation" and len(n) == 2
    guard.resolve_key(db, "k3", "failed", "me")
    db.commit()
    assert guard.once(db, "k3", "x", f) == {"id": "a"}


def test_once_concurrent(db):
    calls, res = [], []

    def slow():
        calls.append(1)
        time.sleep(0.3)
        return {"id": "z"}

    def go():
        with SessionLocal() as s:
            try:
                res.append(guard.once(s, "race", "x", slow)["id"])
            except Blocked as e:
                res.append(e.code)
    ts = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(calls) == 1 and res.count("z") >= 1 and set(res) <= {"z", "duplicate_operation"}


# ---- HTTP ----------------------------------------------------------------------------------------
@respx.mock
def test_http_retry_rules():
    r = respx.get("https://x.test/a").mock(side_effect=[httpx.Response(500), httpx.ReadTimeout("t"), httpx.Response(200, json={})])
    assert http.request("X", "GET", "https://x.test/a").status_code == 200 and r.call_count == 3
    p = respx.post("https://x.test/b").mock(side_effect=httpx.ReadTimeout("t"))
    with pytest.raises(ExternalError) as e:
        http.request("X", "POST", "https://x.test/b")
    assert e.value.ambiguous and p.call_count == 1
    p5 = respx.post("https://x.test/c").mock(return_value=httpx.Response(503))
    with pytest.raises(ExternalError) as e:
        http.request("X", "POST", "https://x.test/c")
    assert e.value.ambiguous and p5.call_count == 1
    p4 = respx.post("https://x.test/d").mock(side_effect=[httpx.Response(429, headers={"retry-after": "0"}), httpx.Response(200, json={})])
    assert http.request("X", "POST", "https://x.test/d").status_code == 200 and p4.call_count == 2


# ---- Etsy ----------------------------------------------------------------------------------------
def etsy_creds(db):
    set_credential(db, "etsy", {"keystring": "key123", "shared_secret": "sec456", "redirect_uri": "https://localhost/cb"})
    db.commit()


def live_shop(db, **config):
    etsy_creds(db)
    s = Shop(environment="live", etsy_shop_id="777", name="MyShop", currency="USD", status="connected",
             token=encrypt_json({"access": "1.tok", "refresh": "1.ref"}), token_expires_at=utcnow() + timedelta(hours=1),
             config={"shipping_profile_id": 1, "readiness_state_id": 2, "return_policy_id": 3, "production_partner_id": 4, **config})
    db.add(s)
    db.commit()
    return s


@respx.mock
def test_oauth_pkce_flow(client, db):
    from urllib.parse import parse_qs, urlparse
    etsy_creds(db)
    url = ok(client.post("/api/shops/connect"))["url"]
    qs = parse_qs(urlparse(url).query)
    assert qs["code_challenge_method"] == ["S256"] and qs["client_id"] == ["key123"] and "sec456" not in url
    tok = respx.post(etsy.TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "55.abc", "refresh_token": "55.def", "expires_in": 3600}))
    respx.get(f"{API}/users/me").mock(return_value=httpx.Response(200, json={"user_id": 55, "shop_id": 777}))
    respx.get(f"{API}/shops/777").mock(return_value=httpx.Response(200, json={"shop_name": "MyShop", "currency_code": "USD"}))
    assert client.post("/api/shops/callback", json={"url": "https://localhost/cb?code=c&state=forged"}).status_code == 400
    back = f"https://localhost/cb?code=abc&state={qs['state'][0]}"
    s = ok(client.post("/api/shops/callback", json={"url": back}))
    assert s["name"] == "MyShop" and "token" not in s
    body = parse_qs(tok.calls[0].request.content.decode())
    assert 43 <= len(body["code_verifier"][0]) <= 128
    assert respx.calls[-1].request.headers["x-api-key"] == "key123:sec456"
    assert "55.abc" not in db.scalar(select(Shop)).token  # encrypted at rest
    assert client.post("/api/shops/callback", json={"url": back}).status_code == 400  # state is single use


def test_http_redirect_uri_refused(client, db):
    set_credential(db, "etsy", {"keystring": "k", "shared_secret": "s", "redirect_uri": "http://localhost/cb"})
    db.commit()
    assert client.post("/api/shops/connect").json()["error"]["code"] == "redirect_https"


@respx.mock
def test_token_refresh_rotates_and_persists(db):
    s = live_shop(db)
    s.token_expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    r = respx.post(etsy.TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "1.new", "refresh_token": "1.newref", "expires_in": 3600}))
    respx.get(f"{API}/shops/777/listings").mock(return_value=httpx.Response(200, json={"results": []}))
    c = etsy.EtsyClient(db, s)
    c.listings()
    c.listings()
    assert r.call_count == 1 and respx.calls[-1].request.headers["authorization"] == "Bearer 1.new"


def to_live(db, pid):
    """Promote a prepared product to live for tests."""
    db.expire_all()
    p = db.get(Product, pid)
    p.environment = "live"
    db.commit()


@pytest.fixture
def ready(client, db, fx):
    pid = new_product(client, personalization=[{"question_text": "Name", "required": True, "max_allowed_characters": 20}])
    li = make_listing_ready(client, pid)["listings"][0]
    ok(client.patch(f"/api/listings/{li['id']}", json={"taxonomy_id": 482}))
    ok(client.post(f"/api/listings/{li['id']}/approve", json={"acknowledge": True}))
    to_live(db, pid)
    return pid, li["id"]


@respx.mock
def test_live_draft_is_blocked_by_default(client, db, ready):
    r = client.post(f"/api/listings/{ready[1]}/etsy-draft")
    assert r.json()["error"]["code"] == "live_locked" and not respx.calls


@respx.mock
def test_live_draft_payload_and_resume(client, db, ready):
    live_shop(db)
    set_live(db)
    lid = ready[1]
    draft = respx.post(f"{API}/shops/777/listings").mock(return_value=httpx.Response(201, json={"listing_id": 900}))
    img = respx.post(f"{API}/shops/777/listings/900/images").mock(side_effect=[httpx.Response(400, json={"error": "bad image"}),
                                                                              httpx.Response(201, json={"listing_image_id": 1})])
    per = respx.post(f"{API}/shops/777/listings/900/personalization").mock(return_value=httpx.Response(200, json={}))
    assert client.post(f"/api/listings/{lid}/etsy-draft").status_code == 502
    r = ok(client.post(f"/api/listings/{lid}/etsy-draft"))  # resumes: no second draft
    assert draft.call_count == 1 and img.call_count == 2 and r["status"] == "etsy_draft" and r["etsy_listing_id"] == "900"
    from urllib.parse import parse_qs
    f = {k: v[0] for k, v in parse_qs(draft.calls[0].request.content.decode()).items()}
    assert f["who_made"] == "i_did" and f["taxonomy_id"] == "482" and f["production_partner_ids"] == "4" and f["readiness_state_id"] == "2"
    assert "state" not in f and len(f["tags"].split(",")) <= 13
    q = json.loads(per.calls[0].request.content)["personalization_questions"][0]
    assert q == {"question_type": "text_input", "question_text": "Name", "instructions": "", "required": True, "max_allowed_characters": 20}
    pub = respx.patch(f"{API}/shops/777/listings/900").mock(return_value=httpx.Response(200, json={"state": "active"}))
    assert client.post(f"/api/listings/{lid}/publish", json={}).status_code == 409 and pub.call_count == 0
    assert ok(client.post(f"/api/listings/{lid}/publish", json={"confirm": True}))["status"] == "published"


@respx.mock
def test_ambiguous_draft_never_duplicates(client, db, ready):
    live_shop(db)
    set_live(db)
    d = respx.post(f"{API}/shops/777/listings").mock(side_effect=httpx.ReadTimeout("t"))
    assert client.post(f"/api/listings/{ready[1]}/etsy-draft").status_code == 502
    r = client.post(f"/api/listings/{ready[1]}/etsy-draft")
    assert r.json()["error"]["code"] == "duplicate_operation" and d.call_count == 1
    op = next(o for o in ok(client.get("/api/operations")) if o["status"] == "unknown")
    assert client.post("/api/operations/resolve", json={"key": op["key"], "outcome": "done"}).status_code == 400
    ok(client.post("/api/operations/resolve", json={"key": op["key"], "outcome": "done", "provider_id": "900"}))


def test_preflight_lists_gaps(client, db, ready):
    live_shop(db, shipping_profile_id=None)
    set_live(db)
    r = client.post(f"/api/listings/{ready[1]}/etsy-draft")
    assert r.json()["error"]["code"] == "preflight" and "shipping profile" in r.text


# ---- orders --------------------------------------------------------------------------------------
def money(x):
    return {"amount": int(x * 100), "divisor": 100, "currency_code": "USD"}


def receipt(rid=1, sku="", **k):
    now = int(utcnow().timestamp())
    return {**{"receipt_id": rid, "created_timestamp": now, "is_paid": True, "status": "paid", "name": "Jane Roe", "first_line": "1 Main St",
               "city": "Austin", "state": "TX", "zip": "78701", "country_iso": "US", "subtotal": money(25), "total_shipping_cost": money(5),
               "total_tax_cost": money(2), "grandtotal": money(32), "discount_amt": money(0), "transactions": [
                   {"transaction_id": 1, "title": "Tee", "quantity": 1, "sku": sku, "listing_id": 900, "price": money(25),
                    "expected_ship_date": now + 86400, "variations": []}]}, **k}


@pytest.fixture
def live_order(client, db, fx):
    s = live_shop(db)
    set_live(db)
    set_credential(db, "printify", {"api_token": "tok-123456789", "shop_id": "55"})
    p = Product(environment="live", name="Tee", business_model="pod", product_type="tshirt", sku="ACM-AAAA", price=D(25), production_cost=D(9),
                shipping_cost=D(4), supplier="printify", supplier_ref={"product_id": "pp1", "variant_ids": [11]}, personalization=[], meta={})
    db.add(p)
    db.flush()
    o = orders.ingest_receipt(db, s, receipt(sku="ACM-AAAA"))
    db.commit()
    return o


def test_ingest_profit_and_ledger(db, live_order):
    o = live_order
    assert o.status == "new" and not orders.blocking(o) and "Jane" not in o.buyer
    # 30 revenue - fees(.20+1.95+(32*4.5%=1.44+.5)+.75=4.84) - 13 = 12.16
    assert D(o.profit["contribution_profit"]) == D("12.16") and o.profit["nature"] == "estimated"
    total = sum(x.amount_base for x in db.scalars(select(LedgerEntry).where(LedgerEntry.category != "capital")))  # not the test deposit
    assert abs(total - D("12.16")) < D("0.02")
    n = db.query(LedgerEntry).count()
    orders.process(db, o)
    orders.process(db, o)
    assert db.query(LedgerEntry).count() == n


def test_reingest_updates_without_duplicating(db, live_order):
    s = db.scalar(select(Shop))
    o = orders.ingest_receipt(db, s, receipt(sku="ACM-AAAA", refunds=[{"amount": money(10)}]))
    assert o.id == live_order.id and len(o.items) == 1 and o.refunded == 10
    assert sum(x.amount for x in db.scalars(select(LedgerEntry).where(LedgerEntry.category == "refund"))) == -10
    orders.ingest_receipt(db, s, receipt(sku="ACM-AAAA", status="Canceled"))
    assert db.query(LedgerEntry).filter(LedgerEntry.category != "capital").count() == 0


def test_order_issues(db, live_order):
    s = db.scalar(select(Shop))
    codes = lambda o: {i["code"] for i in o.issues}  # noqa: E731
    assert "unknown_product" in codes(orders.ingest_receipt(db, s, receipt(2, sku="NOPE", transactions=[
        {"title": "?", "quantity": 1, "price": money(5), "listing_id": 1}])))
    assert "address_incomplete" in codes(orders.ingest_receipt(db, s, receipt(3, sku="ACM-AAAA", city="")))
    assert "buyer_message" in codes(orders.ingest_receipt(db, s, receipt(4, sku="ACM-AAAA", message_from_buyer="hi")))
    v = receipt(5, sku="ACM-AAAA")
    v["transactions"][0]["variations"] = [{"property_id": 513, "formatted_name": "Size", "formatted_value": "XXL"}]
    assert "variant_unmapped" in codes(orders.ingest_receipt(db, s, v))
    p = db.scalar(select(Product))
    p.personalization = [{"question_text": "Name", "required": True, "max_allowed_characters": 10}]
    assert "personalization_missing" in codes(orders.ingest_receipt(db, s, receipt(6, sku="ACM-AAAA")))


PF = "https://api.printify.com/v1/shops/55"


def printify_mocks(prod=900, ship=400):
    respx.post(f"{PF}/orders/shipping.json").mock(return_value=httpx.Response(200, json={"standard": ship}))
    respx.get(f"{PF}/products/pp1.json").mock(return_value=httpx.Response(200, json={"variants": [{"id": 11, "cost": prod}], "images": []}))
    return (respx.post(f"{PF}/orders.json").mock(return_value=httpx.Response(200, json={"id": "po-1"})),
            respx.post(f"{PF}/orders/po-1/send_to_production.json").mock(return_value=httpx.Response(200, json={})))


@respx.mock
def test_fulfilment_happy_path(client, db, live_order):
    create, confirm = printify_mocks()
    oid = live_order.id
    v = ok(client.post(f"/api/orders/{oid}/prepare"))
    assert v["fulfillment"]["cost"] == 13.0 and "payload" not in v["fulfillment"] and not create.called
    assert client.post(f"/api/orders/{oid}/submit", json={}).json()["error"]["code"] == "confirm_spend" and not create.called
    v = ok(client.post(f"/api/orders/{oid}/submit", json={"confirm": True}))
    assert v["status"] == "in_production" and create.call_count == confirm.call_count == 1
    body = json.loads(create.calls[0].request.content)
    assert body["external_id"].startswith("ACM-") and body["line_items"] == [{"product_id": "pp1", "variant_id": 11, "quantity": 1}]
    assert client.post(f"/api/orders/{oid}/submit", json={"confirm": True}).status_code == 400 and create.call_count == 1
    # tracking → actual cost and Etsy shipment
    respx.get(f"{PF}/orders/po-1.json").mock(return_value=httpx.Response(200, json={
        "status": "fulfilled", "total_price": 950, "total_shipping": 400, "shipments": [{"carrier": "usps", "number": "9400"}]}))
    ship = respx.post(f"{API}/shops/777/receipts/1/tracking").mock(return_value=httpx.Response(200, json={"receipt_id": 1}))
    v = ok(client.post(f"/api/orders/{oid}/tracking"))
    assert v["status"] == "shipped" and v["tracking_synced"] and v["fulfillment"]["cost"] == 13.5 and v["fulfillment"]["cost_nature"] == "actual"
    assert json.loads(ship.calls[0].request.content) == {"tracking_code": "9400", "carrier_name": "usps"}
    assert v["profit"]["nature"] == "actual"


@respx.mock
def test_concurrent_submit_orders_once(db, live_order):
    create, confirm = printify_mocks()
    orders.prepare(db, live_order, "x")
    db.commit()
    oid, errs = live_order.id, []

    def go():
        with SessionLocal() as s:
            try:
                orders.submit(s, s.get(Order, oid), "x")
            except Exception as e:
                errs.append(str(e))
    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert create.call_count == 1 and confirm.call_count == 1 and len(errs) == 3


@respx.mock
def test_timeout_after_create_blocks_retry_until_resolved(client, db, live_order):
    printify_mocks()
    create = respx.post(f"{PF}/orders.json").mock(side_effect=httpx.ReadTimeout("t"))
    oid = live_order.id
    ok(client.post(f"/api/orders/{oid}/prepare"))
    assert client.post(f"/api/orders/{oid}/submit", json={"confirm": True}).status_code == 502
    db.expire_all()
    f = db.scalar(select(Fulfillment))
    assert f.status == "unknown" and guard.supplier_spend(db, "live", guard.day_start()) == 13  # still counted
    assert client.post(f"/api/orders/{oid}/submit", json={"confirm": True}).status_code == 400 and create.call_count == 1
    ok(client.post(f"/api/orders/{oid}/resolve", json={"outcome": "not_submitted"}))
    create.mock(side_effect=None, return_value=httpx.Response(200, json={"id": "po-1"}))
    assert ok(client.post(f"/api/orders/{oid}/submit", json={"confirm": True}))["status"] == "in_production"


@respx.mock
@pytest.mark.parametrize("field,value,code", [("max_order_cost", D(5), "max_order_cost"), ("daily_supplier_limit", D(10), "daily_supplier_limit"),
                                              ("max_financial_exposure", D(10), "max_exposure")])
def test_spend_limits(client, db, live_order, field, value, code):
    create, _ = printify_mocks()
    set_live(db, **{field: value})
    ok(client.post(f"/api/orders/{live_order.id}/prepare"))
    r = client.post(f"/api/orders/{live_order.id}/submit", json={"confirm": True})
    assert r.json()["error"]["code"] == code and not create.called


@respx.mock
def test_insufficient_capital(client, db, live_order):
    create, _ = printify_mocks()
    # 1000 recorded (test deposit), 80 protected by the owner: an expense of 919.50 leaves 0.50 spendable
    S.save(db, S.Capital(reserve_minimum=D(80), software_budget=D(100)))
    finance.post(db, environment="live", category="other", amount=D("-919.50"), currency="USD", occurred_at=utcnow())
    db.commit()
    ok(client.post(f"/api/orders/{live_order.id}/prepare"))
    r = client.post(f"/api/orders/{live_order.id}/submit", json={"confirm": True})
    assert r.json()["error"]["code"] == "insufficient_capital" and not create.called


@respx.mock
def test_stop_between_draft_and_confirm(client, db, live_order, monkeypatch):
    create, confirm = printify_mocks()
    ok(client.post(f"/api/orders/{live_order.id}/prepare"))

    def create_then_stop(request):
        with SessionLocal() as s:
            tasks.emergency_stop(s, "x")
            s.commit()
        return httpx.Response(200, json={"id": "po-1"})
    create.mock(side_effect=create_then_stop)
    r = client.post(f"/api/orders/{live_order.id}/submit", json={"confirm": True})
    assert r.json()["error"]["code"] == "emergency_stop" and create.called and not confirm.called
    db.expire_all()
    assert db.scalar(select(Fulfillment)).status == "prepared"


@respx.mock
def test_auto_fulfilment_only_when_authorised(client, db, live_order):
    create, _ = printify_mocks()
    assert ok(client.post("/api/automation/run", json={"kind": "orders.process"}))["result"] == {"prepared": 1, "submitted": 0, "blocked": []}
    assert not create.called
    set_live(db, mode="autonomous", auto_submit_fulfillment=True)
    j = ok(client.post("/api/automation/run", json={"kind": "orders.process"}))
    assert j["result"]["submitted"] == 1 and create.call_count == 1


def test_waivable_issues_only(client, db, live_order):
    assert client.post(f"/api/orders/{live_order.id}/acknowledge", json={"code": "unknown_product"}).status_code == 400


@respx.mock
def test_ledger_sync_replaces_estimates(db, live_order):
    s = db.scalar(select(Shop))
    now = int(utcnow().timestamp())
    respx.get(f"{API}/shops/777/payment-account/ledger-entries").mock(return_value=httpx.Response(200, json={"results": [
        {"entry_id": 1, "amount": -195, "currency": "USD", "ledger_type": "transaction", "created_timestamp": now},
        {"entry_id": 2, "amount": -190, "currency": "USD", "ledger_type": "PAYMENT_PROCESSING_FEE", "created_timestamp": now},
        {"entry_id": 3, "amount": 3200, "currency": "USD", "ledger_type": "PAYMENT_GROSS", "created_timestamp": now},
        {"entry_id": 4, "amount": -2000, "currency": "USD", "ledger_type": "DISBURSE2", "created_timestamp": now},
        {"entry_id": 5, "amount": -50, "currency": "USD", "ledger_type": "mystery", "created_timestamp": now}]}))
    r = orders.sync_ledger(db, s)
    assert r["added"] == 3 and r["unmapped_types"] == ["mystery"]
    assert orders.sync_ledger(db, s)["added"] == 0
    from app.services import finance
    p = finance.pnl(db, "live", utcnow() - timedelta(days=2), utcnow() + timedelta(days=1))
    assert p["fees"] == D("3.85") and p["revenue"] == 30 and p["payouts_received"] == 20


def test_printful_and_gelato_payloads(db):
    set_credential(db, "printful", {"api_token": "t123456789"})
    set_credential(db, "gelato", {"api_key": "g123456789"})
    a = {"name": "Jane Roe", "line1": "1 St", "city": "X", "zip": "1", "country": "US", "state": "TX"}
    it = [{"product_id": "", "variant_id": "77", "quantity": 2, "file_url": "https://f"}]
    pf = adapters.Printful(db).order_payload("R1", it, a)
    assert pf["external_id"] == "R1" and pf["items"] == [{"sync_variant_id": 77, "quantity": 2}] and "confirm" not in pf
    ge = adapters.Gelato(db).order_payload("R1", it, a)
    assert ge["orderType"] == "draft" and ge["shippingAddress"]["lastName"] == "Roe"


# ---- simulation ----------------------------------------------------------------------------------
def test_simulated_orders_stay_in_simulation(client, db, fx):
    new_product(client)
    ok(client.post("/api/orders/simulate", json={"count": 6, "days": 10}))
    d = ok(client.get("/api/dashboard"))
    assert d["environment"] == "simulation" and d["nature"] == "simulated" and d["current"]["orders"] == 6 and d["current"]["revenue"] > 0
    oid = ok(client.get("/api/orders"))[0]["id"]
    ok(client.post(f"/api/orders/{oid}/prepare"))
    ok(client.post(f"/api/orders/{oid}/submit", json={"confirm": True}))
    assert ok(client.post(f"/api/orders/{oid}/tracking"))["status"] == "in_production"
    assert ok(client.post(f"/api/orders/{oid}/tracking"))["status"] == "shipped"
    ok(client.put("/api/settings/general", json={"workspace": "live"}))
    d = ok(client.get("/api/dashboard"))
    assert d["current"]["orders"] == 0 and d["current"]["revenue"] == 0
    assert client.post("/api/orders/simulate", json={"count": 1}).status_code == 400


def test_delay_detection(db, live_order):
    live_order.ship_by = utcnow() - timedelta(days=1)
    db.commit()
    assert [o.id for o in orders.detect_delays(db, "live")] == [live_order.id]


# ---- customer service & marketing ----------------------------------------------------------------
def test_reply_checks_catch_inventions(client, db, live_order):
    c = ok(client.post("/api/cases", json={"category": "refund_request", "customer_message": "I want my money back", "order_id": live_order.id}))
    r = ok(client.post(f"/api/cases/{c['id']}/draft", json={"use_ai": False}))
    assert r["draft"].startswith("Hello Jane,") and any("always need your decision" in w for w in r["warnings"])
    r = ok(client.patch(f"/api/cases/{c['id']}", json={"draft": "I will refund you. Tracking 1Z999AA10123456784 arrives within 3 days. www.x.com"}))
    w = " ".join(r["warnings"])
    assert "1Z999AA10123456784" in w and "commitment" in w and "timeframe" in w and "link" in w
    assert client.patch(f"/api/cases/{c['id']}", json={"status": "sent_manually"}).status_code == 400
    ok(client.patch(f"/api/cases/{c['id']}", json={"status": "approved"}))
    ok(client.patch(f"/api/cases/{c['id']}", json={"status": "sent_manually"}))


def test_real_tracking_is_not_flagged(db):
    f = {"tracking": {"code": "1Z999AA10123456784", "carrier": "ups"}}
    assert engagement.check_reply("Your tracking number is 1Z999AA10123456784.", f) == []


def test_marketing(client, db, fx):
    pid = new_product(client)
    assert client.post("/api/campaigns", json={"name": "Big", "budget": 10}).json()["error"]["code"] == "ad_limit"
    c = ok(client.post("/api/campaigns", json={"name": "Launch", "kind": "launch"}))
    items = ok(client.post(f"/api/campaigns/{c['id']}/generate", json={"product_ids": [pid], "channels": ["pinterest", "video_script"], "use_ai": False}))
    assert len(items) == 2 and items[0]["status"] == "draft"
    assert client.patch(f"/api/content/{items[0]['id']}", json={"status": "published_manually"}).status_code == 400
    ok(client.patch(f"/api/content/{items[0]['id']}", json={"status": "approved"}))
    r = ok(client.patch(f"/api/content/{items[0]['id']}", json={"body": "edited text here"}))
    assert r["status"] == "draft"  # edits void approval
    m = ok(client.put(f"/api/campaigns/{c['id']}/metrics", json={"impressions": 1000, "clicks": 20, "orders": 2, "revenue": 50, "spend": 10}))
    assert m["performance"]["ctr_percent"] == 2.0 and m["performance"]["roas"] == 5.0


# ---- analyst & scheduler -------------------------------------------------------------------------
def test_rules_need_data_and_never_act(client, db, fx):
    assert analyst.analyse(db, "simulation")["new"] == 0
    pid = new_product(client, production_cost=30)
    ok(client.post("/api/orders/simulate", json={"count": 6}))
    r = analyst.analyse(db, "simulation")
    db.commit()
    rec = db.scalar(select(Recommendation).where(Recommendation.kind == "unprofitable"))
    assert r["new"] >= 1 and rec.supporting_data["units_30d"] >= 6 and rec.reasoning and rec.risks and rec.confidence
    assert db.get(Product, pid).price == 25 and not db.get(Product, pid).archived
    assert analyst.analyse(db, "simulation")["new"] == 0  # no duplicates


def test_scheduler_runs_due_jobs_once(db, fx):
    assert "analyst.run" in tasks.tick(db)
    assert tasks.tick(db) == []
    a = S.load(db, S.Automation)
    a.mode = "manual"
    S.save(db, a)
    db.commit()
    assert not any(r["on"] for r in tasks.schedule(db))


def test_job_failure_is_recorded(db, monkeypatch):
    monkeypatch.setitem(jobs.HANDLERS, "boom", lambda ctx: 1 / 0)
    j = jobs.enqueue(db, "boom")
    assert j.status == "failed" and "Unexpected error" in j.message
    jobs.execute(j.id)  # a redelivered message is ignored
    db.refresh(j)
    assert j.status == "failed"


def test_stale_running_jobs_are_not_rerun(db):
    j = Job(kind="orders.sync", status="running", started_at=utcnow() - timedelta(hours=2))
    db.add(j)
    db.commit()
    assert jobs.recover_stale(db) == 1
    db.refresh(j)
    assert j.status == "failed" and "Review before" in j.message


def test_buyer_data_is_erased_after_retention_but_money_remains(db, live_order):
    o = live_order
    o.ordered_at = utcnow() - timedelta(days=200)
    db.commit()
    assert orders.purge_personal_data(db) == 0 and o.buyer  # still open: the address is needed
    o.status = "delivered"
    db.commit()
    assert orders.purge_personal_data(db) == 1
    db.refresh(o)
    assert o.buyer == "" and o.buyer_message == "" and o.total == 32 and o.profit["contribution_profit"]
    assert db.query(LedgerEntry).count() > 0 and orders.purge_personal_data(db) == 0
