"""Guidance, onboarding, sample data, quick create and prepare-everything."""
from datetime import timedelta
from decimal import Decimal as D

import httpx
import pytest
import respx
from PIL import Image
from sqlalchemy import select

from app.models import FxRate, LedgerEntry, Listing, Observation, Order, Product, ProductImage, utcnow
from app.services import guide
from app.services import settings as S

from .conftest import CONTRIB
from .test_workflow import ok

FEED = {"result": "success", "time_last_update_unix": 1795564951, "rates": {"USD": 1, "MAD": 9.995204, "EUR": 0.91245, "GBP": 0.763269}}


@respx.mock
def test_one_click_rate(client, db):
    r = respx.get("https://open.er-api.com/v6/latest/USD").mock(return_value=httpx.Response(200, json=FEED))
    assert "action:fx" in {s["href"] for s in ok(client.get("/api/guide"))["steps"]}
    assert ok(client.post("/api/finance/fx/auto"))["usd_mad"] == pytest.approx(9.995204)
    f = db.scalar(select(FxRate).where(FxRate.quote == "MAD"))
    assert f.source.startswith("ExchangeRate-API") and f.as_of.isoformat() == "2026-11-25"
    assert ok(client.post("/api/finance/fx/auto"))["updated"] == 0 and r.call_count == 1  # at most one fetch per half day
    assert "action:fx" not in {s["href"] for s in ok(client.get("/api/guide"))["steps"]}


@respx.mock
@pytest.mark.parametrize("bad", [{"result": "error"}, {**FEED, "rates": {**FEED["rates"], "MAD": 0.0001}}, {**FEED, "rates": {"USD": 1}}])
def test_bad_rate_feed_is_refused(client, db, bad):
    respx.get("https://open.er-api.com/v6/latest/USD").mock(return_value=httpx.Response(200, json=bad))
    assert client.post("/api/finance/fx/auto").status_code == 502
    assert db.query(FxRate).count() == 0


def test_experience_flags(client):
    me = ok(client.get("/api/auth/me"))
    assert me["onboarded"] is False and me["simple"] is True
    ok(client.put("/api/guide/experience", json={"onboarded": True}))
    ok(client.put("/api/guide/experience", json={"simple": False}))
    me = ok(client.get("/api/auth/me"))
    assert me["onboarded"] is True and me["simple"] is False


def test_sample_data_is_marked_and_practice_only(client, db, fx):
    ok(client.post("/api/guide/sample"))
    assert client.post("/api/guide/sample").json()["error"]["code"] == "already_loaded"
    assert {o.nature for o in db.scalars(select(Observation))} == {"simulated"}
    ideas = ok(client.get("/api/opportunities"))
    assert len(ideas) == 4 and all(i["inputs"]["simulated"] for i in ideas) and any(i["eligible"] for i in ideas)
    ok(client.put("/api/settings/general", json={"workspace": "live"}))
    assert ok(client.get("/api/opportunities")) == []
    assert client.post("/api/guide/sample").json()["error"]["code"] == "not_simulation"
    assert client.post("/api/guide/clear-practice").json()["error"]["code"] == "not_simulation"


def test_sample_needs_a_rate(client):
    assert client.post("/api/guide/sample").json()["error"]["code"] == "fx_missing"


def quick(client, **k):
    return ok(client.post("/api/guide/quick-product", json={
        "name": "Teacher tee", "product_type": "tshirt", "concept": "Warm retro badge for teachers.", "keywords": ["Teacher Shirt"], "price": 29,
        "production_cost": 9, "shipping_cost": 4, "typography": {"text": "Best Teacher", "layout": "badge"}, **k}))


def approve_design(client, pid):
    d = ok(client.get(f"/api/products/{pid}"))["designs"][0]
    ok(client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": d["versions"][0]["id"], "contribution": CONTRIB}))


def test_quick_create_then_prepare_approves_nothing(client, db, fx):
    p = quick(client)
    pid = p["id"]
    assert p["stage"] == "design"
    j = ok(client.post(f"/api/products/{pid}/prepare", json={}))
    assert j["status"] == "failed" and j["result"]["code"] == "design_required"
    approve_design(client, pid)
    j = ok(client.post(f"/api/products/{pid}/prepare", json={}))
    assert j["status"] == "succeeded" and j["result"]["images"] == 3 and j["result"]["listings"] == 2, j
    assert {i.status for i in db.scalars(select(ProductImage))} == {"draft"} and {x.status for x in db.scalars(select(Listing))} == {"draft"}
    again = ok(client.post(f"/api/products/{pid}/prepare", json={}))["result"]
    assert again["images"] == 0 and again["listings"] == 0  # running twice adds nothing
    assert ok(client.post(f"/api/products/{pid}/images/approve-all"))["approved"] == 3
    c = {x["label"]: x["done"] for x in ok(client.get(f"/api/products/{pid}/checklist"))}
    assert c["Design approved"] and c["Pictures approved"] and c["Listing written"] and not c["You approved it"] and not c["A realistic picture"]


def test_approve_all_skips_simulated_pictures(client, db, fx):
    p = quick(client)
    approve_design(client, p["id"])
    ok(client.post(f"/api/products/{p['id']}/prepare", json={}))
    i = db.scalar(select(ProductImage).limit(1))
    i.simulated = True
    db.commit()
    assert ok(client.post(f"/api/products/{p['id']}/images/approve-all"))["approved"] == 2


def test_quick_create_uses_best_supplier(client, db, fx):
    ok(client.post("/api/guide/sample"))
    p = quick(client, production_cost=None, shipping_cost=None)
    assert quick(client, supplier="Printful", name="Other tee")["supplier"] == "printful"
    assert p["production_cost"] == 8.4 and p["supplier"] == "sample supplier" and p["cost_nature"] == "estimated"


def test_preview_is_fast_small_and_saves_nothing(client, db):
    import io
    for t in ("tshirt", "mug", "poster", "invitation"):
        r = client.post("/api/guide/preview", json={"product_type": t, "text": "Hello", "product_color": "#112233"})
        assert r.status_code == 200 and Image.open(io.BytesIO(r.content)).size == (720, 720)
    assert client.post("/api/guide/preview", json={"product_type": "tshirt", "text": ""}).status_code == 200
    from app.models import Asset
    assert db.query(Asset).count() == 0


def test_next_steps_follow_the_facts(client, db, fx):
    kinds = [s["kind"] for s in ok(client.get("/api/guide"))["steps"]]
    assert "product" in kinds and "research" in kinds
    p = quick(client)
    s = ok(client.get("/api/guide"))["steps"]
    assert s[0]["title"] == "Teacher tee" and "design" in s[0]["why"].lower() and s[0]["href"].startswith(f"/products/{p['id']}")
    ok(client.post("/api/orders/simulate", json={"count": 2}))
    s = ok(client.get("/api/guide"))["steps"]
    assert s[0]["kind"] == "orders" and s[0]["urgent"] and s[0]["count"] == 2
    j = {x["key"]: x["done"] for x in ok(client.get("/api/guide"))["journey"]}
    assert j["idea"] and j["sale"] and not j["publish"]


def test_search(client, fx):
    quick(client)
    r = ok(client.get("/api/search", params={"q": "teach"}))
    assert r[0]["group"] == "Products"
    assert ok(client.get("/api/search", params={"q": "%_"})) == []


def test_clear_practice_leaves_the_real_shop_alone(client, db, fx):
    ok(client.post("/api/guide/sample"))
    quick(client)
    ok(client.post("/api/orders/simulate", json={"count": 3}))
    live = Product(environment="live", name="Real", business_model="pod", product_type="mug", sku="REAL-1", meta={}, supplier_ref={}, personalization=[])
    db.add_all([live, Observation(environment="live", keyword="real", metric="search_volume", value=D(5), source="erank"),
                LedgerEntry(environment="live", category="revenue", amount=D(10), currency="USD", amount_base=D(10), occurred_at=utcnow() - timedelta(days=1))])
    db.commit()
    ok(client.post("/api/guide/clear-practice"))
    db.expire_all()
    assert [p.sku for p in db.scalars(select(Product))] == ["REAL-1"] and db.query(Order).count() == 0
    assert [o.keyword for o in db.scalars(select(Observation))] == ["real"] and db.query(LedgerEntry).filter(LedgerEntry.category != "capital").count() == 1
    assert db.query(FxRate).count() == 1
    ok(client.post("/api/guide/sample"))  # can be loaded again


def test_ai_status_spends_nothing(client, db, monkeypatch):
    monkeypatch.setattr(guide.router, "test_provider", lambda db, n: "Installed: qwen2.5:7b")
    a = ok(client.get("/api/guide/ai"))
    assert a["ollama"] is True and a["cloud"] == [] and a["images"] is False
    assert S.load(db, S.Experience).onboarded is False
