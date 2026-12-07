"""Launch Readiness: every claim says what kind of proof stands behind it; practice stays practice; Development Mode refuses
every real publication and every spend."""
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import delete

from app.core.errors import Blocked
from app.models import LedgerEntry, Shop
from app.services import costs, guard, integrations, readiness
from app.services import settings as S
from app.services.etsy import sync

from .conftest import set_live
from .test_operations import etsy_creds

FIRST = (Path(__file__).parent / "fixtures" / "statement_first_sale.csv").read_bytes()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def items(db) -> dict:
    return {i["key"]: i for c in readiness.report(db)["categories"] for i in c["items"]}


@pytest.fixture
def fresh(db):
    """A fresh install: Development Mode, no deposit, no credentials."""
    S.save(db, S.Business(mode="development"))
    db.execute(delete(LedgerEntry))
    db.commit()
    return db


def test_fresh_install_names_the_owner_steps(client, fresh, monkeypatch, tmp_path):
    monkeypatch.setattr(readiness, "VERIFY_DIR", tmp_path)  # no recorded test run on this machine
    r = readiness.report(fresh)
    keys = [s["key"] for s in r["next"]["now"]]
    assert "tests" in keys and "backup" in keys and "fees" in keys
    later = {s["key"] for s in r["next"]["later"]}
    assert {"capital_recorded", "etsy", "etsy_live", "accounting"} <= later
    flat = items(fresh)
    for i in flat.values():
        assert i["evidence_kind"]["kind"] in readiness.EVIDENCE
        if i["status"] not in ("passed", "not_applicable"):
            assert i["resolution"] or i["action"], i["key"]  # every open item says how to resolve it
    assert flat["etsy"]["status"] == "awaiting_credentials" and flat["capital_recorded"]["status"] == "owner_action"
    assert r["smallest_real_check"] and not r["summary"]["commercially_validated"]
    assert all(i["evidence_kind"]["kind"] != "live_read_only" for i in flat.values())


def test_digital_only_shop_has_no_supplier_check(fresh):
    p = S.load(fresh, S.Preferences)
    p.business_models = ["digital"]
    S.save(fresh, p)
    fresh.commit()
    assert items(fresh)["suppliers_live"]["status"] == "not_applicable"
    p.business_models = ["digital", "pod"]
    S.save(fresh, p)
    fresh.commit()
    assert items(fresh)["suppliers_live"]["status"] == "deferred"


def test_a_practice_statement_stays_practice_and_a_real_one_reconciles(client, db, fx):
    ok(client.post("/api/shopdata/listings", json={"listing_id": "1601234567", "title": "Teacher lesson planner", "price": "8", "cost_per_sale": "0"}))
    pv = ok(client.post("/api/shopdata/statements/preview", files={"file": ("s.csv", FIRST, "text/csv")}))
    ok(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}))
    a = items(db)["accounting"]
    assert a["status"] == "deferred" and a["evidence_kind"]["kind"] == "practice_run" and "practice" in a["evidence"]
    # the same workflow in the real workspace is the real financial reconciliation
    set_live(db)
    get = S.load(db, S.General)
    assert get.workspace == "live"
    ok(client.post("/api/shopdata/listings", json={"listing_id": "1601234567", "title": "Teacher lesson planner", "price": "8", "cost_per_sale": "0"}))
    pv = ok(client.post("/api/shopdata/statements/preview", files={"file": ("s.csv", FIRST, "text/csv")}))
    ok(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}))
    a = items(db)["accounting"]
    assert a["status"] == "passed" and a["evidence_kind"]["kind"] == "real_reconciliation"


def test_a_practice_or_mocked_sync_never_marks_etsy_live_verified(db, monkeypatch):
    etsy_creds(db)
    s = Shop(environment="simulation", etsy_shop_id="999", name="Practice", currency="USD", status="connected", token="", config={})
    db.add(s)
    db.commit()

    class Fake:  # a stand-in that answers like Etsy but is not Etsy
        def __init__(self, *a, **k):
            pass

        def listings(self, state):
            return []
    monkeypatch.setattr(sync, "EtsyClient", Fake)
    sync.sync_listings(db, s)
    assert integrations.verification(db, "etsy") is None
    assert items(db)["etsy"]["status"] != "passed"


def test_development_mode_refuses_every_real_publication_and_spend(client, fresh):
    set_live(fresh)  # both live locks open: only Development Mode stands in the way
    for action in ("etsy.publish", "etsy.create_draft", "etsy.renew", "supplier.submit_order"):
        with pytest.raises(Blocked) as e:
            guard.authorize(fresh, action, environment="live", actor="owner@example.com")
        assert e.value.code == "development_mode"
    for key in ("etsy.ads", "ai.openai", "market.dataforseo"):
        assert not costs.allowed(fresh, key, authorized=True)[0], key
    with pytest.raises(Blocked):
        costs.gate_http("POST", "https://api.etsy.com/v3/application/shops/1/listings/2/ads")
    # an experiment with a budget in the real workspace is refused when it breaks a limit the owner set
    fresh.execute(delete(LedgerEntry))
    S.save(fresh, S.Capital(reserve_minimum=Decimal(10)))
    fresh.commit()
    r = client.post("/api/experiments", json={"title": "Etsy Ads test", "hypothesis": "Paid ads bring the first sale", "budget": "5"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "capital_policy", r.text
    assert Decimal(0) == sum((x.amount for x in fresh.query(LedgerEntry).all()), Decimal(0))
