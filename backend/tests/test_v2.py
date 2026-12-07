"""V2 foundations: capital policy, opportunity intelligence, lifecycle, learning, Command Center and feature status."""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.models import Decision, Experiment, ListingStat, Opportunity, Product, utcnow
from app.services import capital, finance, learning, lifecycle
from app.services import settings as S

from .conftest import CONTRIB, owner_limits
from .test_simple import ok, photo, pick, prepared, upload

D = Decimal


# ---- capital ---------------------------------------------------------------------------------------
def test_no_starting_budget_or_limit_is_assumed(client, db):
    p = ok(client.get("/api/capital"))
    assert p["capital_status"] == "none" and D(p["starting_capital"]) == 0 and "planned_capital" not in p
    assert D(p["available_cash"]) == 0 and p["spendable"] is None and p["reserve_minimum"] is None and not p["cash_limited"]
    assert {b["key"]: b["limit"] for b in p["budgets"]} == {k: None for k in ("listing", "experiment", "advertising", "software", "contingency")}
    assert "starting_capital" not in p["policy"]
    assert not p["alerts"]
    assert capital.check_spend(db, S.workspace(db), "listing", D(500)) == []  # no limit set: nothing assumed, nothing refused here
    r = client.post("/api/capital/deposit", json={"amount": "100"})
    assert r.json()["error"]["code"] == "confirm_required"
    p = ok(client.post("/api/capital/deposit", json={"amount": "100", "confirm": True}))
    assert p["capital_status"] == "recorded" and D(p["starting_capital"]) == 100 and D(p["spendable"]) == 100


def test_cash_position_separates_revenue_expenses_and_pending_payouts(client, db):
    env = S.workspace(db)
    owner_limits(db, env)
    now = utcnow()
    finance.post(db, environment=env, category="revenue", amount=D(20), currency="USD", occurred_at=now)
    finance.post(db, environment=env, category="fee_listing", amount=D("-0.20"), currency="USD", occurred_at=now)
    finance.post(db, environment=env, category="fee_transaction", amount=D("-1.30"), currency="USD", occurred_at=now)
    db.commit()
    p = capital.position(db, env)
    assert p["revenue"] == D(20) and p["expenses"] == D("1.50") and p["realized_profit"] == D("18.50")
    assert p["total_capital"] == D("118.50")
    listing = next(b for b in p["budgets"] if b["key"] == "listing")
    assert listing["used"] == D("0.20") and listing["remaining"] == D("4.80")
    assert p["reinvestable_profit"] == D("9.25")  # 50% of realized profit


def test_money_limits_are_optional_and_chosen_by_the_owner(client):
    saved = ok(client.put("/api/capital/policy", json={"listing_budget": "2", "reserve_minimum": "500"}))
    assert D(saved["listing_budget"]) == 2 and D(saved["reserve_minimum"]) == 500  # no starting amount to fit under
    saved = ok(client.put("/api/capital/policy", json={"listing_budget": None, "reserve_minimum": None}))
    assert saved["listing_budget"] is None and saved["reserve_minimum"] is None
    r = client.put("/api/capital/policy", json={"listing_budget": "-1"})
    assert r.json()["error"]["code"] == "invalid_policy"


def test_spending_beyond_budget_or_reserve_is_refused(client, db):
    env = S.workspace(db)
    owner_limits(db, env)
    assert capital.check_spend(db, env, "listing", D("0.20")) == []
    why = capital.check_spend(db, env, "listing", D(6))
    assert any("Listing fees" in w for w in why)
    why = capital.check_spend(db, env, "contingency", D(25))
    assert any("minimum reserve" in w for w in why)


def test_publishing_beyond_the_listing_budget_is_blocked(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    pid = prepared(client, "digital")
    ok(upload(client, pid, [("02-main.jpg", photo())]))
    pol = S.load(db, S.Capital)
    pol.listing_budget = D(0)
    S.save(db, pol)
    db.commit()
    pv = ok(client.get(f"/api/simple/products/{pid}/preview"))
    assert pv["capital_check"]["ok"] is False
    r = client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True})
    assert r.json()["error"]["code"] == "capital_policy"
    db.expire_all()
    assert db.get(Product, pid).stage != "published"


# ---- opportunity intelligence ------------------------------------------------------------------------
def test_opportunity_fields_say_what_kind_of_information_they_are(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    c = pick(client, "digital")
    d = ok(client.get(f"/api/intel/opportunities/{c['id']}"))
    f = d["fields"]
    assert f["complaints"]["nature"] == "missing"  # no permitted source: never invented
    assert f["fees"]["nature"] == "calculated" and f["development_time"]["nature"] == "estimate"
    assert f["concept"]["nature"] in ("hypothesis", "entered")
    assert d["recommended"]["decision"] in ("approve", "investigate", "insufficient", "reject")
    assert d["against"], "the app challenges its own idea"
    assert any(x["name"] == "Capital policy" for x in d["filters"])
    assert D(d["working_capital"]["per_order"]) == 0  # digital: listing fee only


def test_physical_idea_that_needs_more_than_spendable_cash_is_rejected(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    pol = S.load(db, S.Capital)
    pol.reserve_minimum = D(95)
    pol.listing_budget = D(5)
    pol.experiment_budget = pol.contingency_budget = D(0)
    S.save(db, pol)
    db.commit()
    d = ok(client.post("/api/simple/discover", json={}))
    pods = [db.get(Opportunity, c["id"]) for c in d["ideas"] if c["business_model"] == "pod"]
    costed = [o for o in pods if o.inputs.get("production_cost") is not None]
    assert costed
    for o in pods:
        gate = next(f for f in o.filters if f["name"] == "Capital policy")
        assert not o.eligible
        assert gate["status"] == ("fail" if o in costed else "review"), gate


def test_discovery_concludes_nothing_when_no_idea_passes(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    pol = S.load(db, S.Capital)
    pol.min_margin_digital = pol.min_margin_pod = D(95)
    S.save(db, pol)
    db.commit()
    ok(client.post("/api/simple/discover", json={}))
    b = ok(client.get("/api/intel/opportunities"))
    assert b["conclusion"]["verdict"] == "none" and "nothing is recommended" in b["conclusion"]["message"].lower()
    steps = [s["key"] for s in b["workflow"]["steps"]]
    assert steps[0] == "business"
    cmd = ok(client.get("/api/command"))
    assert cmd["conclusion"]["verdict"] == "none"


def test_decisions_keep_their_reason_and_evidence(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    c = pick(client, "digital")
    r = ok(client.post(f"/api/intel/opportunities/{c['id']}/decide", json={"decision": "monitor", "reason": "Wait for the autumn data"}))
    assert r["lifecycle"]["key"] == "monitoring"
    d = db.scalar(select(Decision).where(Decision.entity_id == c["id"]))
    assert d.decision == "monitoring" and d.reason == "Wait for the autumn data" and "score" in d.evidence
    r = client.post(f"/api/intel/opportunities/{c['id']}/decide", json={"decision": "approve", "reason": "Measured demand"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "weak_evidence"  # practice data: weak, never approved silently
    r = ok(client.post(f"/api/intel/opportunities/{c['id']}/decide", json={"decision": "approve", "reason": "Measured demand", "acknowledge_weak": True}))
    assert r["product_id"]
    p = db.get(Product, r["product_id"])
    assert lifecycle.product_stage(p) in ("in_development", "quality_review")
    hist = ok(client.get(f"/api/decisions?entity_id={c['id']}"))
    assert len(hist) == 2 and hist[0]["evidence"]["weak_evidence_acknowledged"] and "review" in hist[0]["evidence"]


def test_rejected_opportunity_cannot_be_approved_when_it_fails(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    pol = S.load(db, S.Capital)
    pol.min_margin_digital = pol.min_margin_pod = D(95)
    S.save(db, pol)
    db.commit()
    ok(client.post("/api/simple/discover", json={}))
    o = db.scalar(select(Opportunity).where(Opportunity.status == "new"))
    r = client.post(f"/api/intel/opportunities/{o.id}/decide", json={"decision": "approve"})
    assert r.json()["error"]["code"] == "filters_failed"


# ---- learning --------------------------------------------------------------------------------------
def _published(db, client) -> Product:
    pid = prepared(client, "digital")
    p = db.get(Product, pid)
    p.stage = "published"
    p.meta = {**p.meta, "published_at": (utcnow() - timedelta(days=45)).isoformat()}
    db.commit()
    return p


def test_little_data_only_ever_asks_for_more_evidence(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    p = _published(db, client)
    env = p.environment
    db.add(ListingStat(environment=env, product_id=p.id, day=(utcnow() - timedelta(days=3)).date(), visits=12, favorites=1))
    db.commit()
    row = next(r for r in ok(client.get("/api/performance"))["products"] if r["id"] == p.id)
    assert row["recommendation"]["action"] == "collect_more" and row["metrics"]["impressions"] is None
    assert row["lifecycle"]["key"] == "under_evaluation"


def test_many_visits_and_no_sale_suggests_improving(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    p = _published(db, client)
    for i in range(5):
        db.add(ListingStat(environment=p.environment, product_id=p.id, day=(utcnow() - timedelta(days=i + 1)).date(), visits=30, impressions=400))
    db.commit()
    row = next(r for r in ok(client.get("/api/performance"))["products"] if r["id"] == p.id)
    assert row["recommendation"]["action"] == "improve" and row["metrics"]["impressions"] == 2000
    ok(client.post(f"/api/performance/products/{p.id}/state", json={"state": "paused", "reason": "Rework the photos"}))
    row = next(r for r in ok(client.get("/api/performance"))["products"] if r["id"] == p.id)
    assert row["lifecycle"]["key"] == "paused" and row["recommendation"] is None


def test_experiment_records_baseline_and_conclusion(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    p = _published(db, client)
    e = ok(client.post("/api/experiments", json={"product_id": p.id, "title": "New first photo", "hypothesis": "A lifestyle photo converts better",
                                                "metric": "orders", "review_days": 14}))
    assert e["status"] == "planned"
    e = ok(client.post(f"/api/experiments/{e['id']}/start"))
    assert e["status"] == "running" and e["baseline"] is not None and e["enough_evidence"] is False
    e = ok(client.post(f"/api/experiments/{e['id']}/conclude", json={"verdict": "collect_more", "outcome": "Too early", "time_minutes": 90}))
    assert e["status"] == "concluded" and e["verdict_label"] == "Collect more evidence"
    # planned, started and concluded are each kept in the decision history
    assert db.scalar(select(func.count()).select_from(Decision).where(Decision.entity_type == "experiment")) == 3


def test_experiment_budget_respects_the_policy(client, db):
    owner_limits(db, S.workspace(db))
    r = client.post("/api/experiments", json={"title": "Sample order", "hypothesis": "A sample proves the print quality", "budget": "30"})
    assert r.json()["error"]["code"] == "capital_policy"
    assert db.scalar(select(func.count()).select_from(Experiment)) == 0


# ---- command center and status ---------------------------------------------------------------------
def test_command_center_and_feature_status(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    d = ok(client.get("/api/command"))
    for k in ("position", "capital_series", "products", "orders", "experiments", "alerts", "actions", "opportunities"):
        assert k in d
    assert len(d["capital_series"]) == 90 and d["actions"]
    f = ok(client.get("/api/system/features"))
    assert {x["status"] for x in f} <= {"functional", "real_data", "partial", "needs_setup", "in_development", "demo"}
    assert any(x["status"] == "in_development" for x in f)  # unfinished parts are said to be unfinished
    assert all(x["status"] != "real_data" for x in f)  # practice workspace: nothing claims real data


def test_scenarios_are_labelled_and_adverse_is_worse(client, fx):
    r = ok(client.post("/api/capital/scenarios", json={"price": "12", "units_per_month": 10, "refund_percent": "2"}))
    by = {c["case"]: c for c in r["cases"]}
    assert r["nature"] == "simulated"
    assert D(by["adverse"]["monthly_result"]) < D(by["conservative"]["monthly_result"]) < D(by["optimistic"]["monthly_result"])


def test_listings_export(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    prepared(client, "digital")
    r = client.get("/api/listings/export.csv")
    assert r.status_code == 200 and r.text.startswith("product,sku")


def test_lifecycle_labels_cover_every_state(client, db):
    keys = [x["key"] for x in ok(client.get("/api/lifecycle"))]
    for k in ("discovered", "validated", "approved", "in_development", "quality_review", "ready_to_publish", "published", "under_evaluation",
              "profitable", "paused", "rejected", "discontinued"):
        assert k in keys
    assert learning.ACTIONS["collect_more"] == "Collect more evidence"
