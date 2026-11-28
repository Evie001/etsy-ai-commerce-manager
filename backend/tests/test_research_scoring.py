from decimal import Decimal as D

import pytest

from app.core.errors import AppError, Blocked
from app.models import Observation, Opportunity, SupplierItem
from app.services import compliance, opportunities, research

ERANK = b"""Keyword,Average Searches,Average Clicks,Average CTR,Etsy Competition,Google Searches
teacher mug,"2,400",1900,79%,45000,1300
dog mom tote,< 20,15,75%,"1,200",Unknown
"""


def trends(months=24, base=50):
    rows = ["Category: All categories", "", "Month,teacher mug: (United States)"]
    for i in range(months):
        rows.append(f"{2025 + i // 12}-{i % 12 + 1:02d},{base + (i % 12)}")
    return "\n".join(rows).encode()


def test_erank_import_keeps_provenance_and_skips_bounds(db):
    imp = research.import_csv(db, ERANK, "kw.csv", "erank", country="US")
    assert imp.rows == 2
    o = research.latest(db, "simulation", "Teacher  Mug", "search_volume")
    assert o.value == 2400 and o.nature == "estimated" and "eRank" in o.source_detail and o.retrieved_at
    # "< 20" and "Unknown" are not values, so nothing is stored for them
    assert research.latest(db, "simulation", "dog mom tote", "search_volume") is None
    assert research.latest(db, "simulation", "dog mom tote", "google_searches") is None
    assert research.latest(db, "simulation", "dog mom tote", "competition_listings").value == 1200


def test_google_trends_import_and_seasonality(db):
    research.import_csv(db, trends(), "multiTimeline.csv", "google_trends")
    s = research.trend_series(db, "simulation", "teacher mug")
    assert len(s) == 24 and s[0] == ("2025-01", 50.0)
    assert research.seasonality(s)["peak_month"] == 12
    research.import_csv(db, trends(), "again.csv", "google_trends")  # re-import refreshes, does not double
    assert len(research.trend_series(db, "simulation", "teacher mug")) == 24


def test_seasonality_needs_a_year(db):
    research.import_csv(db, trends(6), "t.csv", "google_trends")
    assert research.seasonality(research.trend_series(db, "simulation", "teacher mug")) is None


@pytest.mark.parametrize("bad", [b"", b"foo,bar\n1,2\n", b"Keyword,Colour\nmug,red\n"])
def test_bad_csv_rejected(db, bad):
    with pytest.raises(AppError):
        research.import_csv(db, bad, "x.csv", "erank")


@pytest.mark.parametrize("raw,want", [("1,234", D(1234)), ("2.5k", D(2500)), ("1.2M", D(1200000)), ("45%", D(45)), ("<1", D(0)),
                                      ("< 20", None), ("n/a", None), ("", None), ("NaN", None), ("Infinity", None), ("abc", None)])
def test_parse_number(raw, want):
    assert research.parse_number(raw) == want


def test_manual_needs_source(db):
    with pytest.raises(AppError):
        research.add_manual(db, "mug", "search_volume", D(5), source_detail=" ", nature="observed", confidence="low")


def opp(db, **k):
    o = Opportunity(**{**dict(environment="simulation", name="Teacher appreciation mug", business_model="pod", product_type="mug",
                              keywords=["teacher mug"], inputs={"price": "22", "production_cost": "6", "shipping_cost": "5"},
                              scoring={}, economics={}, filters=[], evidence=[]), **k})
    db.add(o)
    db.flush()
    return opportunities.evaluate(db, o)


def test_no_evidence_means_low_score_not_average(db, fx):
    o = opp(db, inputs={}, keywords=["unknown phrase"])
    assert float(o.score) == 0 and o.scoring["coverage_percent"] == 0
    assert all(c["value"] is None for c in o.scoring["components"])
    assert not o.eligible  # profitability unknown is a failed gate


def test_weights_sum_and_components(db, fx):
    research.import_csv(db, ERANK, "kw.csv", "erank")
    research.import_csv(db, trends(), "t.csv", "google_trends")
    db.add(SupplierItem(environment="simulation", provider="printify", external_id="1", product_type="mug", title="Mug", production_cost=D(6),
                        shipping_cost=D(5), reliability=D(90), reliability_source="test", in_stock=True, regions=["US", "GB"]))
    o = opp(db, inputs={"price": "30", "differentiation_rating": 70})
    comps = {c["key"]: c for c in o.scoring["components"]}
    assert sum(c["weight"] for c in comps.values()) == 100 and o.scoring["coverage_percent"] == 100
    assert abs(float(o.score) - sum(c["weight"] * c["value"] for c in comps.values()) / 100) < 0.06
    assert o.supplier == "printify" and o.inputs["cost_source"] == "supplier"
    assert o.evidence and all(e["source"] and e["retrieved_at"] for e in o.evidence)
    assert o.eligible


def test_gates_cannot_be_outscored(db, fx):
    research.import_csv(db, ERANK, "kw.csv", "erank")
    o = opp(db, name="Harry Potter teacher mug", inputs={"price": "60", "production_cost": "5", "shipping_cost": "4",
                                                          "differentiation_rating": 100})
    assert float(o.score) > 40 and not o.eligible
    with pytest.raises(Blocked):
        opportunities.decide(db, o, "approved", "me")


def test_low_margin_fails_gate(db, fx):
    o = opp(db, inputs={"price": "13", "production_cost": "8", "shipping_cost": "4"})
    assert [f["status"] for f in o.filters if f["name"] == "Minimum profitability"] == ["fail"]


def test_derived_price_cannot_satisfy_its_own_gate(db, fx):
    o = opp(db, inputs={"production_cost": "6", "shipping_cost": "5"})
    assert o.inputs["price_circular"] and o.economics["margin_percent"] and not o.eligible
    assert next(c for c in o.scoring["components"] if c["key"] == "margin")["value"] is None
    research.add_manual(db, "teacher mug", "price_median", D(26), source_detail="test", nature="observed", confidence="high")
    opportunities.evaluate(db, o)
    assert "price_circular" not in o.inputs and D(o.inputs["price"]) == 26 and o.eligible


def test_approval_creates_one_product(db, fx):
    o = opp(db, inputs={"price": "30", "production_cost": "6", "shipping_cost": "5"})
    with pytest.raises(Blocked) as e:  # no demand evidence at all: weak, so never approved silently
        opportunities.decide(db, o, "approved", "me")
    assert e.value.code == "weak_evidence"
    p = opportunities.decide(db, o, "approved", "me", acknowledge_weak=True)
    assert p.price == D(30) and p.sku.startswith("ACM-") and p.environment == "simulation"
    with pytest.raises(AppError):
        opportunities.decide(db, o, "approved", "me")


def test_generation_requires_evidence(db):
    with pytest.raises(AppError) as e:
        opportunities.generate(db, 3)
    assert e.value.code == "no_research"


def test_live_and_simulated_observations_do_not_mix(db, fx):
    db.add(Observation(environment="live", keyword="teacher mug", metric="search_volume", value=D(9999), source="x"))
    db.flush()
    o = opp(db)
    assert next(c for c in o.scoring["components"] if c["key"] == "demand")["value"] is None


def test_supplier_comparison_prefers_cheaper_and_excludes_out_of_stock(db):
    for n, cost, stock in (("a", 5, True), ("b", 9, True), ("c", 1, False)):
        db.add(SupplierItem(environment="simulation", provider=n, external_id=n, product_type="mug", title=n, production_cost=D(cost),
                            shipping_cost=D(2), in_stock=stock))
    db.add(SupplierItem(environment="simulation", provider="d", external_id="d", product_type="mug", title="d"))
    db.flush()
    r = opportunities.compare_suppliers(db, "simulation", "mug", ["US"])
    assert r[0]["provider"] == "a"
    assert next(x for x in r if x["provider"] == "c")["score"] == 0
    assert next(x for x in r if x["provider"] == "d")["landed_cost"] is None


@pytest.mark.parametrize("text,hit", [("Cute Mickey Mouse tee", True), ("MICKEY-MOUSE", True), ("Pokémon party", True), ("Nike's best", True),
                                      ("Legos box", True), ("a legolas fan", False), ("disneyish", False), ("plain floral mug", False)])
def test_ip_scan(db, text, hit):
    assert bool(compliance.ip_scan(db, text)) is hit


def test_policy_rules():
    codes = lambda *a, **k: {f.code for f in compliance.policy_scan(*a, **k)}  # noqa: E731
    assert "ai_instructions" in codes("Crochet pattern PDF", ai_used=True)
    assert "instructional" in codes("Crochet pattern PDF", ai_used=False)
    assert "prompt_bundle" in codes("100 Midjourney prompts")
    assert "dropship_finished_goods" in codes("finished mug", business_model="craft_supply")
    assert not codes("Floral wall art print")


def test_fee_lines_survive_saving_and_edits_keep_supplier_provenance(client, fx):
    from .test_workflow import ok
    ok(client.put("/api/suppliers/offer", json={"provider": "printify", "product_type": "mug", "title": "Mug",
                                                "production_cost": 6, "shipping_cost": 5, "in_stock": True}))
    body = {"name": "Teacher mug", "product_type": "mug", "keywords": ["teacher mug"], "price": 25}
    o = ok(client.post("/api/opportunities", json=body))
    o = next(x for x in ok(client.get("/api/opportunities")) if x["id"] == o["id"])  # as stored, not as returned
    assert len(o["economics"]["fees"]) == 4 and o["inputs"]["cost_source"] == "supplier"
    o = ok(client.put(f"/api/opportunities/{o['id']}", json={**body, "name": "Mug v2", "production_cost": 6, "shipping_cost": 5}))
    assert o["inputs"]["cost_source"] == "supplier" and "printify" in o["inputs"]["cost_detail"]
    o = ok(client.put(f"/api/opportunities/{o['id']}", json={**body, "production_cost": 7, "shipping_cost": 5}))
    assert o["inputs"]["cost_source"] == "manual"
