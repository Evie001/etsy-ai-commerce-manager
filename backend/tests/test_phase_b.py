"""Phase B (V2.2): read-only Etsy sync, shop selection, scopes, diagnostics, statement import and reconciliation.

Everything runs against documented contracts and realistic fixtures. Nothing here proves the integrations work with a
real account: that is recorded separately as live verification, and only a real request can set it.
"""
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.core.errors import AppError, Blocked
from app.models import LedgerEntry, Listing, ListingStat, Order, Product, utcnow
from app.services import finance, integrations, statements
from app.services import settings as S
from app.services.etsy import client as etsy
from app.services.etsy import sync

from .conftest import set_live
from .test_operations import live_shop

D = Decimal
API = etsy.BASE
FIXTURE = (Path(__file__).parent / "fixtures" / "etsy_statement_sample.csv").read_text(encoding="utf-8")


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def listing(lid, state="active", views=10, favs=1, title="Calm daily planner", kind="download"):
    """Shaped like Etsy Open API v3 ShopListing (getListingsByShop)."""
    return {"listing_id": lid, "title": title, "description": "A printable planner.", "state": state, "quantity": 999, "url": f"https://www.etsy.com/listing/{lid}",
            "views": views, "num_favorers": favs, "tags": ["planner", "printable"], "materials": [], "listing_type": kind,
            "price": {"amount": 1500, "divisor": 100, "currency_code": "USD"}}


def mock_listings(shop, by_state):
    for st in sync.STATES:
        respx.get(f"{API}/shops/{shop.etsy_shop_id}/listings", params={"state": st}).mock(
            return_value=httpx.Response(200, json={"count": len(by_state.get(st, [])), "results": by_state.get(st, [])}))


# ---- listing import and read-only sync ------------------------------------------------------------
@respx.mock
def test_listing_import_is_read_only_and_records_view_differences(client, db, fx):
    shop = live_shop(db)
    set_live(db)
    mock_listings(shop, {"active": [listing(1501234567, views=40, favs=3)], "draft": [listing(1501234999, state="draft", title="Wedding sign", kind="physical")]})
    r = ok(client.post(f"/api/shops/{shop.id}/sync-listings"))
    assert r["imported"] == 2 and r["baselines"] == 2 and r["stats"] == 0  # first snapshot: no daily figure is invented
    assert all(c.request.method == "GET" for c in respx.calls)  # nothing is written to Etsy
    p = db.scalar(select(Product).where(Product.etsy_listing_id == "1501234567"))
    assert p.business_model == "digital" and p.stage == "published" and p.meta["imported"] and p.environment == "live"
    li = db.scalar(select(Listing).where(Listing.etsy_listing_id == "1501234999"))
    assert li.status == "etsy_draft" and li.origin == "imported"
    # next sync: 12 more views, 1 more favourite, and the draft went live
    respx.reset()
    mock_listings(shop, {"active": [listing(1501234567, views=52, favs=4), listing(1501234999, title="Wedding sign", kind="physical", views=15)]})
    r = ok(client.post(f"/api/shops/{shop.id}/sync-listings"))
    assert r["imported"] == 0 and r["updated"] == 2 and r["stats"] == 2
    assert {c["to"] for c in r["state_changes"]} == {"active"}
    s = db.scalar(select(ListingStat).where(ListingStat.product_id == p.id))
    # the API counts page views, not visits: they are kept as views and visits stay unknown
    assert s.views == 12 and s.visits is None and s.favorites == 1 and s.nature == "actual" and "Etsy API" in s.source


@respx.mock
def test_sync_runs_in_development_mode_because_it_only_reads(client, db, fx):
    S.save(db, S.Business(mode="development"))
    db.commit()
    shop = live_shop(db)
    mock_listings(shop, {"active": [listing(1)]})
    assert ok(client.post(f"/api/shops/{shop.id}/sync-listings"))["imported"] == 1


@respx.mock
def test_sync_stops_on_emergency_stop(client, db, fx):
    shop = live_shop(db)
    a = S.load(db, S.Automation)
    a.emergency_stop = True
    S.save(db, a)
    db.commit()
    assert client.post(f"/api/shops/{shop.id}/sync-listings").json()["error"]["code"] == "emergency_stop"


@respx.mock
def test_rate_limit_and_bad_responses_are_reported_not_guessed(client, db, fx, monkeypatch):
    shop = live_shop(db)
    respx.get(f"{API}/shops/{shop.etsy_shop_id}/listings").mock(return_value=httpx.Response(429, json={"error": "Too many requests"}))
    r = client.post(f"/api/shops/{shop.id}/sync-listings")
    assert r.status_code >= 400
    assert db.scalar(select(func.count()).select_from(Product)) == 0


def test_imported_listing_keeps_unknown_costs_unknown(db):
    shop = live_shop(db)
    sync.apply(db, shop, [listing(42)])
    p = db.scalar(select(Product).where(Product.etsy_listing_id == "42"))
    assert p.production_cost is None and "unknown" in p.meta["note"]


# ---- shops, scopes, diagnostics -----------------------------------------------------------------------
def test_shop_selection_and_scope_report(client, db):
    a = live_shop(db)
    from app.models import Shop
    b = Shop(environment="live", etsy_shop_id="888", name="Second", currency="USD", status="connected", scopes="listings_r shops_r", config={})
    db.add(b)
    db.commit()
    from app.services.etsy.publishing import pick_shop
    assert pick_shop(db, "live").id == a.id
    ok(client.post(f"/api/shops/{b.id}/select"))
    db.expire_all()
    assert pick_shop(db, "live").id == b.id
    rep = integrations.scope_report(b)
    assert "transactions_r" in rep["missing"] and rep["read_only_ok"] is False


def test_diagnostics_separate_implementation_from_live_verification(client, db):
    d = {x["key"]: x for x in ok(client.get("/api/integrations"))}
    assert d["etsy"]["implementation"] == "implemented" and d["etsy"]["live_verification"] == "never"
    assert d["etsy"]["configured"] is False and "developer key" in d["etsy"]["next"] and d["etsy"]["fallback"]
    live_shop(db)
    d = {x["key"]: x for x in ok(client.get("/api/integrations"))}
    assert d["etsy"]["configured"] and d["etsy"]["live_verification"] == "never"  # configured is not verified
    assert d["etsy"]["shops"][0]["active"] is True


@respx.mock
def test_a_failed_check_is_recorded_as_failed(client, db):
    live_shop(db)
    respx.get(f"{API}/openapi-ping").mock(return_value=httpx.Response(403, json={"error": "Invalid API key"}))
    r = ok(client.post("/api/integrations/etsy/check"))
    assert r["ok"] is False
    d = {x["key"]: x for x in ok(client.get("/api/integrations"))}
    assert d["etsy"]["live_verification"] == "failed"


# ---- statement import and reconciliation ---------------------------------------------------------------
def test_statement_parsing_handles_etsy_formats():
    rows = statements.parse(FIXTURE)
    assert len(rows) == 12
    dep = next(r for r in rows if r["type"] == "deposit")
    assert dep["net"] == D("-21.03")
    assert statements.money("-$0.20") == D("-0.20") and statements.money("--") is None and statements.money("$1,234.50") == D("1234.50")
    with pytest.raises(AppError):
        statements.parse("a,b\n1,2")


def test_statement_import_replaces_estimates_and_is_idempotent(client, db, fx):
    env = "simulation"
    day = statements.parse_date("October 27, 2026")
    finance.post(db, environment=env, category="fee_transaction", amount=D("-1.50"), currency="USD", occurred_at=day, source="fee_engine",
                 description="estimate")
    db.commit()
    r = ok(client.post("/api/finance/statements", files={"file": ("statement.csv", FIXTURE.encode(), "text/csv")}))
    assert r["posted"] == 9 and r["duplicates"] == 0 and r["sales_rows"] == 2 and not r["sales_posted"]
    assert [u["type"] for u in r["unknown_rows"]] == ["adjustment"]  # unknown types are reported, never guessed
    assert {u["order"] for u in r["sales_without_order"]} == {"3412345679", "3412345601"}
    tx = next(x for x in r["reconciliation"] if x["category"] == "fee_transaction")
    assert D(str(tx["statement"])) == D("-1.76") and D(str(tx["app_estimate"])) == D("-1.50") and D(str(tx["difference"])) == D("-0.26")
    # the estimate is dropped from totals inside the statement period
    rows = finance.entries(db, env, day - timedelta(days=1), day + timedelta(days=1))
    assert not any(x.source == "fee_engine" for x in rows)
    again = ok(client.post("/api/finance/statements", files={"file": ("statement.csv", FIXTURE.encode(), "text/csv")}))
    assert again["posted"] == 0 and again["duplicates"] == 9
    payout = db.scalar(select(LedgerEntry).where(LedgerEntry.category == "payout"))
    assert payout.amount == D("21.03")
    p = finance.pnl(db, env, day - timedelta(days=40), day + timedelta(days=10))
    assert p["payouts_received"] == D("21.03")  # a deposit is never profit


def test_sales_from_a_statement_only_when_no_orders_exist(client, db, fx):
    r = ok(client.post("/api/finance/statements?include_sales=true", files={"file": ("s.csv", FIXTURE.encode(), "text/csv")}))
    assert r["sales_posted"] and r["posted"] == 11
    assert db.scalar(select(func.sum(LedgerEntry.amount)).where(LedgerEntry.category == "revenue")) == D(27)


def test_statement_matches_existing_orders(client, db, fx):
    db.add(Order(environment="simulation", external_id="3412345679", status="delivered", total=D(15), currency="USD", ordered_at=utcnow(),
                 subtotal=D(15), tax=D(0), refunded=D(0), buyer="", issues=[], profit={}))
    db.commit()
    r = ok(client.post("/api/finance/statements", files={"file": ("s.csv", FIXTURE.encode(), "text/csv")}))
    assert [u["order"] for u in r["sales_without_order"]] == ["3412345601"]


def test_statement_import_needs_an_operator_and_a_csv(client):
    r = client.post("/api/finance/statements", files={"file": ("s.txt", b"hello", "text/plain")})
    assert r.status_code >= 400


def test_writes_stay_locked_in_development_mode(db):
    S.save(db, S.Business(mode="development"))
    set_live(db)
    from app.services import guard
    with pytest.raises(Blocked) as e:
        guard.authorize(db, "etsy.create_draft", environment="live", actor="owner")
    assert e.value.code == "development_mode"
