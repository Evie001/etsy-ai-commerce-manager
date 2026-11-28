"""My shop data: from an empty workspace to one listing with traffic, an order, fees and a profit traced to the statement.

Hand calculation for tests/fixtures/statement_first_sale.csv (one digital listing, cost per sale 0):
  sale                          +8.00
  listing fee (Nov 20)          -0.20   listing #1601234567
  transaction fee               -0.52   listing #1601234567
  processing fee                -0.86   order #3501234501 -> the same listing
  listing fee (renewal, Nov 21) -0.20   listing #1601234567
  listing profit                 6.22
  regulatory operating fee      -0.09   no listing named -> shop-level
  net profit                     6.13
  deposit to the bank            6.13   cash movement, not profit
"""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.errors import AppError
from app.models import LedgerEntry, Order, Product, StatementImport, TrafficPeriod
from app.services import settings as S
from app.services import traffic

D = Decimal
FIX = Path(__file__).parent / "fixtures"
FIRST = (FIX / "statement_first_sale.csv").read_bytes()
TODAY = date.today()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def err(r, code=None):
    assert r.status_code >= 400, r.text
    if code:
        assert r.json()["error"]["code"] == code, r.text
    return r.json()["error"]


def upload(client, data=FIRST, name="etsy_statement_2026_11.csv"):
    return ok(client.post("/api/shopdata/statements/preview", files={"file": (name, data, "text/csv")}))


def first_listing(client, **k):
    body = {"listing_id": "https://www.etsy.com/listing/1601234567/teacher-lesson-planner", "title": "Teacher lesson planner", "price": "8.00",
            "currency": "USD", "digital": True, "cost_per_sale": "0", "live_since": "2026-11-01"} | k
    return ok(client.post("/api/shopdata/listings", json=body))


def totals(db, env="simulation"):
    return {c: db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(LedgerEntry.environment == env, LedgerEntry.category == c))
            for c in ("revenue", "fee_listing", "fee_transaction", "fee_processing", "fee_other", "payout")}


def test_empty_workspace_shows_the_first_step(client, fx):
    d = ok(client.get("/api/shopdata"))
    assert d["environment"] == "simulation" and "Practice" in d["environment_label"]
    assert d["next"]["key"] == "shop" and not d["complete"]
    assert [s["key"] for s in d["steps"]] == ["shop", "access", "listings", "traffic", "statement", "reconcile"]
    assert all(s["where"] for s in d["steps"])  # every step says where to find the input


def test_first_session_without_an_api_key_reaches_a_traced_profit(client, db, fx):
    ok(client.put("/api/shopdata/shop", json={"name": "QuietDeskPrints", "url": "https://www.etsy.com/shop/QuietDeskPrints"}))
    d = ok(client.get("/api/shopdata"))
    assert d["shop"]["name"] == "QuietDeskPrints" and d["shop"]["source"] == "manual" and d["next"]["key"] == "listings"
    p = first_listing(client)
    assert p["etsy_listing_id"] == "1601234567"
    r = ok(client.post("/api/shopdata/traffic", json={"product_id": p["id"], "starts_on": "2026-11-15", "ends_on": "2026-11-21", "views": 61, "visits": 40,
                                                       "favorites": 3, "orders": 1}))
    assert r["outcome"] == "added" and r["period"]["impressions"] is None  # left empty: unknown, never zero
    pv = upload(client)
    st = {v["line"]: v for v in pv["rows"]}
    assert pv["needs_choice"] == 0 and pv["counts"] == {"ready": 7}
    sale = next(v for v in pv["rows"] if v["handling"] == "sale")
    assert sale["product"]["id"] == p["id"] and "transaction fee on line" in sale["message"]  # matched, with the reason shown
    assert st[3]["attribution"] == "shop"  # the regulatory fee names no listing
    assert st[2]["attribution"] == "cash"
    rep = ok(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}))
    assert rep["posted"] == 7 and rep["orders_created"][0]["order"] == "3501234501"
    o = db.scalar(select(Order).where(Order.external_id == "3501234501"))
    assert o.source == "etsy_statement" and o.items[0].product_id == p["id"]
    pr = ok(client.get("/api/shopdata/profit?days=60&until=2026-11-30"))
    li = next(x for x in pr["listings"] if x["id"] == p["id"])
    assert D(str(li["revenue"])) == D("8.00") and D(str(li["fees"])) == D("-1.78") and D(str(li["actual_profit"])) == D("6.22")
    assert li["fees_from"] == "statement" and li["orders"] == 1 and li["units"] is None  # the statement does not state units
    assert D(str(pr["totals"]["shop_level"])) == D("-0.09") and D(str(pr["totals"]["net_profit"])) == D("6.13")
    assert {c["category"]: D(str(c["amount"])) for c in pr["cash"]} == {"payout": D("6.13")}  # a deposit is a cash movement
    assert li["expected_profit"] is not None  # the app's own estimate is kept apart from the recorded figure
    traced = [x for x in li["lines"] if x["statement"]]
    assert {x["statement"]["line"] for x in traced} == {4, 5, 6, 7, 8} and all(x["source"] == "Etsy statement" for x in traced)
    assert pr["certainty"]["status"] == "reconciled", pr["certainty"]
    d = ok(client.get("/api/shopdata"))
    assert d["complete"] and d["next"] is None
    assert {x["what"]: x["count"] for x in d["data"]}["Orders"] == 1
    # importing the same statement again changes nothing
    before = totals(db)
    pv2 = upload(client)
    assert pv2["counts"] == {"duplicate": 7}
    rep2 = ok(client.post(f"/api/shopdata/statements/{pv2['id']}/commit", json={"resolutions": {}}))
    assert rep2["posted"] == 0 and not rep2["orders_created"]
    db.expire_all()
    assert totals(db) == before and db.scalar(select(func.count()).select_from(Order)) == 1
    pr2 = ok(client.get("/api/shopdata/profit?days=60&until=2026-11-30"))
    assert pr2["totals"] == pr["totals"]


def test_overlapping_statement_books_only_new_rows(client, db, fx):
    ok(client.put("/api/shopdata/shop", json={"name": "QuietDeskPrints"}))
    first_listing(client)
    ok(client.post(f"/api/shopdata/statements/{upload(client)['id']}/commit", json={"resolutions": {}}))
    lines = FIRST.decode().splitlines()
    overlap = "\n".join([lines[0], lines[3], lines[4], '"November 26, 2026",Fee,"Listing fee",Listing #1601234567,USD,--,-$0.20,-$0.20,--']) + "\n"
    pv = upload(client, overlap.encode(), "etsy_statement_overlap.csv")
    assert sorted(v["status"] for v in pv["rows"]) == ["duplicate", "duplicate", "ready"]
    rep = ok(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}))
    assert rep["posted"] == 1
    booked = select(func.sum(LedgerEntry.amount)).where(LedgerEntry.category == "fee_listing", LedgerEntry.source == "etsy_statement")
    assert db.scalar(booked) == D("-0.60")  # two from the first file, one new; the overlapping row is not booked again


AMBIGUOUS = """Date,Type,Title,Info,Currency,Amount,"Fees & Taxes",Net,"Tax Details"
"November 21, 2026",Sale,"Payment for Order #3501234777",Order #3501234777,USD,$9.00,--,$9.00,--
"November 21, 2026",Sale,"Payment for Order #3501234778",Order #3501234778,USD,$5.00,--,$5.00,--
"31/31/2026",Fee,"Listing fee",Listing #1601234567,USD,--,-$0.20,-$0.20,--
"November 22, 2026",Adjustment,"Account credit",,USD,$1.00,--,$1.00,--
"November 23, 2026",Fee,"Processing fee",Order #3501234777,USD,--,-$0.90,-$0.90,--
"""


def test_ambiguous_rows_wait_for_the_owner_and_errors_say_what_to_fix(client, db, fx):
    a = first_listing(client)
    b = first_listing(client, listing_id="1601239999", title="Substitute teacher binder")
    pv = upload(client, AMBIGUOUS.encode(), "s.csv")
    by = {v["line"]: v for v in pv["rows"]}
    assert by[2]["status"] == "needs_choice" and {c["id"] for c in by[2]["candidates"]} == {a["id"], b["id"]}  # never guessed
    assert by[4]["status"] == "error" and "not a date" in by[4]["message"] and "skip" in by[4]["message"]
    assert by[5]["status"] == "needs_choice" and by[5]["options"] == ["shop", "skip"]
    e = err(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}), "choices_needed")
    assert sorted(e["details"]["lines"]) == [2, 3, 5]
    rep = ok(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {
        "2": {"action": "product", "product_id": b["id"]}, "3": {"action": "skip"}, "5": {"action": "shop"}}}))
    assert [x["order"] for x in rep["orders_created"]] == ["3501234777"] and rep["skipped"] == 2  # the skipped sale and the unreadable row
    o = db.scalar(select(Order).where(Order.external_id == "3501234777"))
    assert o.items[0].product_id == b["id"]
    fee = db.scalar(select(LedgerEntry).where(LedgerEntry.category == "fee_processing"))
    assert fee.order_id == o.id and fee.product_id == b["id"]  # the processing fee follows the order to its listing
    credit = db.scalar(select(LedgerEntry).where(LedgerEntry.category == "other"))
    assert credit.amount == D("1.00") and credit.product_id is None
    pr = ok(client.get("/api/shopdata/profit?days=60&until=2026-11-30"))
    assert pr["certainty"]["status"] == "incomplete" and any("could not be read" in i for i in pr["certainty"]["issues"])
    # a previous preview cannot be committed twice
    err(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}), "already_committed")


def test_sales_matched_to_synchronised_orders_are_not_booked_twice(client, db, fx):
    p = first_listing(client)
    o = Order(environment="simulation", external_id="3501234501", status="delivered", total=D(8), currency="USD", ordered_at=statements_day(),
              subtotal=D(8), tax=D(0), refunded=D(0), buyer="", issues=[], profit={}, source="etsy")
    db.add(o)
    db.commit()
    pv = upload(client)
    sale = next(v for v in pv["rows"] if v["handling"] == "sale")
    assert sale["status"] == "matched"
    ok(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}))
    assert db.scalar(select(func.count()).select_from(Order)) == 1
    assert db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.category == "revenue", LedgerEntry.source == "etsy_statement")) == 0
    assert p


def statements_day():
    from app.services import statements
    return statements.parse_date("November 21, 2026")


def test_missing_cost_is_reported_before_the_result_is_called_reconciled(client, db, fx):
    p = first_listing(client, cost_per_sale="0")
    db.get(Product, p["id"]).production_cost = None  # e.g. a listing imported from Etsy: its cost is unknown
    db.commit()
    ok(client.post(f"/api/shopdata/statements/{upload(client)['id']}/commit", json={"resolutions": {}}))
    pr = ok(client.get("/api/shopdata/profit?days=60&until=2026-11-30"))
    assert pr["certainty"]["status"] == "incomplete" and any("cost per sale not entered" in i for i in pr["certainty"]["issues"])
    ok(client.put(f"/api/shopdata/listings/{p['id']}/cost", json={"cost_per_sale": "0"}))
    assert ok(client.get("/api/shopdata/profit?days=60&until=2026-11-30"))["certainty"]["status"] == "reconciled"


# ---- traffic ------------------------------------------------------------------------------------------------------------
def test_traffic_periods_never_inflate_totals(client, db, fx):
    p = first_listing(client)
    base = {"product_id": p["id"], "starts_on": "2026-11-01", "ends_on": "2026-11-07", "visits": 20, "views": 30}
    ok(client.post("/api/shopdata/traffic", json=base))
    again = ok(client.post("/api/shopdata/traffic", json=base | {"visits": 22}))
    assert again["outcome"] == "updated"  # the same period entered twice replaces, never adds
    ok(client.post("/api/shopdata/traffic", json=base | {"starts_on": "2026-11-03", "ends_on": "2026-11-05", "visits": 9}))  # overlaps
    ok(client.post("/api/shopdata/traffic", json=base | {"starts_on": "2026-11-08", "ends_on": "2026-11-14", "visits": 15, "views": None}))
    w = traffic.window(db, "simulation", p["id"], date(2026, 11, 1), date(2026, 11, 14))
    assert w["visits"] == 37 and w["views"] == 30  # 22 + 15; the overlapping 9 are not added; views only known for one week
    assert w["coverage_days"]["views"] == 7 and w["full_visits"]
    assert any("overlaps" in g for g in w["gaps"]) and w["impressions"] is None
    part = traffic.window(db, "simulation", p["id"], date(2026, 11, 5), date(2026, 11, 14))
    assert part["visits"] == 15 and any("only partly inside" in g for g in part["gaps"])  # a period is never split up


def test_conversion_only_when_figures_are_compatible(client, db, fx):
    p = first_listing(client)
    ok(client.post("/api/shopdata/traffic", json={"product_id": p["id"], "starts_on": "2026-11-15", "ends_on": "2026-11-21", "visits": 40}))
    w = traffic.window(db, "simulation", p["id"], date(2026, 11, 15), date(2026, 11, 21))
    assert traffic.conversion(w, 1)["value"] == 2.5
    wide = traffic.window(db, "simulation", p["id"], date(2026, 11, 1), date(2026, 11, 21))
    c = traffic.conversion(wide, 1)
    assert c["value"] is None and "only 7 of 21 days" in c["basis"]
    assert traffic.conversion(traffic.window(db, "simulation", p["id"], date(2026, 10, 1), date(2026, 10, 7)), 0)["value"] is None


def test_counters_and_bad_figures(client, db, fx):
    p = first_listing(client)
    r = ok(client.post("/api/shopdata/traffic/counter", json={"product_id": p["id"], "as_of": "2026-11-10", "views": 100}))
    assert r["outcome"] == "baseline"
    r = ok(client.post("/api/shopdata/traffic/counter", json={"product_id": p["id"], "as_of": "2026-11-17", "views": 160}))
    assert r["views"] == 60 and r["period"] == ["2026-11-11", "2026-11-17"]
    r = ok(client.post("/api/shopdata/traffic/counter", json={"product_id": p["id"], "as_of": "2026-11-17", "views": 160}))  # typed again
    w = traffic.window(db, "simulation", p["id"], date(2026, 11, 1), date(2026, 11, 30))
    assert w["views"] == 60 and w["visits"] is None  # views are never turned into visits
    err(client.post("/api/shopdata/traffic/counter", json={"product_id": p["id"], "as_of": "2026-11-20", "views": 120}), "counter_decreased")
    err(client.post("/api/shopdata/traffic", json={"product_id": p["id"], "starts_on": "2026-11-01", "ends_on": "2026-11-07", "visits": 3, "orders": 5}), "bad_figure")
    err(client.post("/api/shopdata/traffic", json={"product_id": p["id"], "starts_on": "2026-11-01", "ends_on": "2026-11-07"}), "nothing_entered")
    err(client.post("/api/shopdata/traffic", json={"product_id": p["id"], "starts_on": (TODAY + timedelta(days=5)).isoformat(),
                                                   "ends_on": (TODAY + timedelta(days=6)).isoformat(), "visits": 1}), "bad_period")
    with pytest.raises(AppError):
        traffic.record(db, "simulation", product_id=None, starts_on=date(2026, 11, 7), ends_on=date(2026, 11, 1), figures={"visits": 1})


# ---- environment isolation and permissions ----------------------------------------------------------------------------------
def test_practice_and_real_data_never_mix(client, db, fx):
    p = first_listing(client)
    ok(client.post("/api/shopdata/traffic", json={"product_id": p["id"], "starts_on": "2026-11-01", "ends_on": "2026-11-07", "visits": 20}))
    pv = upload(client)
    g = S.load(db, S.General)
    g.workspace = "live"
    S.save(db, g)
    db.commit()
    d = ok(client.get("/api/shopdata"))
    assert d["environment"] == "live" and d["listings"] == [] and d["traffic"] == [] and d["next"]["key"] == "shop"
    # ids from the practice workspace are invisible from the real one
    err(client.post("/api/shopdata/traffic", json={"product_id": p["id"], "starts_on": "2026-11-08", "ends_on": "2026-11-09", "visits": 1}), "not_found")
    err(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}), "not_found")
    assert db.scalar(select(func.count()).select_from(TrafficPeriod).where(TrafficPeriod.environment == "live")) == 0


def test_viewer_cannot_enter_data(client, anon, db, fx):
    ok(client.post("/api/users", json={"email": "viewer@example.com", "password": "viewer password 1", "role": "viewer", "name": "V"}))
    client.post("/api/auth/logout")
    ok(anon.post("/api/auth/login", json={"email": "viewer@example.com", "password": "viewer password 1"}))
    anon.headers["x-csrf-token"] = anon.cookies["acm_csrf"]
    assert anon.get("/api/shopdata").status_code == 200
    assert anon.post("/api/shopdata/traffic", json={"starts_on": "2026-11-01", "ends_on": "2026-11-07", "visits": 1}).status_code == 403
    assert anon.put("/api/shopdata/shop", json={"name": "Mine"}).status_code == 403
    assert anon.post("/api/shopdata/statements/preview", files={"file": ("s.csv", FIRST, "text/csv")}).status_code == 403


def test_listing_identification_checks(client, db, fx):
    err(client.post("/api/shopdata/listings", json={"listing_id": "abc", "title": "X planner", "cost_per_sale": "0"}), "bad_listing")
    first_listing(client)
    err(client.post("/api/shopdata/listings", json={"listing_id": "1601234567", "title": "Another", "cost_per_sale": "0"}), "listing_known")
    assert db.scalar(select(func.count()).select_from(StatementImport)) == 0
