"""Weekly review: three typical listings, each with its own explanation and next step; experiments from a recommendation."""
from datetime import date, timedelta

from sqlalchemy import func, select

from app.models import Commitment, Experiment, LedgerEntry, Listing, utcnow

TODAY = date.today()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def d(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def etsy_day(n: int) -> str:
    return (TODAY - timedelta(days=n)).strftime("%B %d, %Y")


def listing(client, lid, title, days_live, price="8.00", cost="0"):
    return ok(client.post("/api/shopdata/listings", json={"listing_id": str(lid), "title": title, "price": price, "currency": "USD", "digital": True,
                                                         "cost_per_sale": cost, "live_since": d(days_live)}))


def traffic(client, pid, start, end, **figures):
    return ok(client.post("/api/shopdata/traffic", json={"product_id": pid, "starts_on": d(start), "ends_on": d(end), **figures}))


def statement(client, rows: list[str]):
    csv = 'Date,Type,Title,Info,Currency,Amount,"Fees & Taxes",Net,"Tax Details"\n' + "\n".join(rows) + "\n"
    pv = ok(client.post("/api/shopdata/statements/preview", files={"file": ("s.csv", csv.encode(), "text/csv")}))
    return ok(client.post(f"/api/shopdata/statements/{pv['id']}/commit", json={"resolutions": {}}))


def review(client):
    return ok(client.get("/api/review/weekly"))


def item(r, pid):
    return next(x for x in r["items"] if x["product"]["id"] == pid)


def test_three_cases_get_their_own_explanation_and_next_step(client, db, fx):
    new = listing(client, 1700000001, "Weekly meal planner", 5)
    traffic(client, new["id"], 4, 1, visits=6, views=9)
    quiet = listing(client, 1700000002, "Teacher lesson planner", 40)
    traffic(client, quiet["id"], 35, 1, visits=160, views=240, favorites=11, orders=0)
    thin = listing(client, 1700000003, "Classroom labels", 45, price="3.00", cost="1.00")
    traffic(client, thin["id"], 40, 1, visits=130)
    statement(client, [f'"{etsy_day(6)}",Sale,"Payment for Order #3600000001",Order #3600000001,USD,$3.00,--,$3.00,--',
                       f'"{etsy_day(6)}",Fee,"Transaction fee: Classroom labels",Listing #1700000003,USD,--,-$0.20,-$0.20,--',
                       f'"{etsy_day(6)}",Fee,"Processing fee",Order #3600000001,USD,--,-$0.64,-$0.64,--'])
    before = (db.scalar(select(func.count()).select_from(LedgerEntry)), db.scalar(select(func.count()).select_from(Commitment)),
              db.scalar(select(func.count()).select_from(Experiment)), [li.price for li in db.scalars(select(Listing).order_by(Listing.id))])
    r = review(client)
    assert r["period"]["to"] == TODAY.isoformat() and r["prior_period"]["to"] == d(7)
    a, b, c = item(r, new["id"]), item(r, quiet["id"]), item(r, thin["id"])
    # 1. a new listing with too little data: a concrete collection step and a date to look again
    assert a["diagnosis"]["key"] == "too_little" and a["diagnosis"]["action"]["kind"] == "collect"
    assert a["diagnosis"]["strength"] == "insufficient" and a["diagnosis"]["review_on"] > TODAY.isoformat()
    assert "100 visits" in a["diagnosis"]["observation"]
    # 2. visits without orders: hypotheses, and an experiment ready to start
    assert b["diagnosis"]["key"] == "no_orders" and b["diagnosis"]["hypotheses"] and "favourites" in b["diagnosis"]["hypotheses"][0]
    assert b["diagnosis"]["action"]["kind"] == "experiment" and b["diagnosis"]["action"]["template"]["product_id"] == quiet["id"]
    # 3. sales with a poor realised margin (3.00 - 0.84 fees - 1.00 cost = 1.16, 38.7% < 60%)
    assert c["diagnosis"]["key"] == "margin" and "38.67%" in c["diagnosis"]["observation"]
    assert c["since_launch"]["fees_from"] == "statement" and c["diagnosis"]["action"]["template"]["metric"] == "profit"
    assert r["lead"]["product"]["id"] == thin["id"]  # the listing that needs attention comes first
    # this week's figures are shown with the comparable prior week and the gaps in coverage
    assert a["week"]["visits"] is None or a["week"]["coverage"]["visits"] <= 7
    assert b["prior"] is not None and "visits" in b["changes"]
    assert any("Impressions unknown" in g for g in b["week"]["gaps"])
    # advice only: nothing was booked, held, started or changed by looking
    after = (db.scalar(select(func.count()).select_from(LedgerEntry)), db.scalar(select(func.count()).select_from(Commitment)),
             db.scalar(select(func.count()).select_from(Experiment)), [li.price for li in db.scalars(select(Listing).order_by(Listing.id))])
    assert before == after


def test_missing_impressions_are_not_diagnosed(client, fx):
    p = listing(client, 1700000010, "Desk calendar", 40)
    traffic(client, p["id"], 35, 1, visits=30)
    x = item(review(client), p["id"])
    assert x["diagnosis"]["key"] == "visibility" and "cannot tell" in x["diagnosis"]["observation"]
    assert x["diagnosis"]["action"]["label"] == "Record impressions"


def test_no_figures_asks_for_them(client, fx):
    p = listing(client, 1700000011, "Chore chart", 10)
    x = item(review(client), p["id"])
    assert x["diagnosis"]["key"] == "no_data" and "Shop Manager" in x["diagnosis"]["action"]["detail"]


def test_a_confirmed_loss_is_shown_immediately(client, fx):
    p = listing(client, 1700000020, "Mini sticker sheet", 3, price="1.00", cost="0.50")
    statement(client, [f'"{etsy_day(1)}",Sale,"Payment for Order #3600000020",Order #3600000020,USD,$1.00,--,$1.00,--',
                       f'"{etsy_day(1)}",Fee,"Transaction fee: Mini sticker sheet",Listing #1700000020,USD,--,-$0.07,-$0.07,--',
                       f'"{etsy_day(1)}",Fee,"Processing fee",Order #3600000020,USD,--,-$0.55,-$0.55,--'])
    r = review(client)
    x = item(r, p["id"])
    assert x["diagnosis"]["key"] == "loss" and x["diagnosis"]["urgent"]  # shown although there is very little data
    assert any("#3600000020" in a["text"] and "lost" in a["text"] for a in r["alerts"])


def test_experiment_from_a_recommendation_to_a_decision(client, db, fx):
    p = listing(client, 1700000030, "Teacher lesson planner", 40)
    traffic(client, p["id"], 35, 1, visits=160)
    t = item(review(client), p["id"])["diagnosis"]["action"]["template"]
    r = client.post("/api/experiments", json=t | {"change": "", "start_now": True})
    assert r.status_code == 400 and r.json()["error"]["code"] == "change_required"  # one change, written down
    e = ok(client.post("/api/experiments", json=t | {"change": "New first photo showing the weekly spread", "start_now": True}))
    assert e["status"] == "running" and e["product"]["id"] == p["id"] and e["baseline"]["visits_known"] == 160
    assert e["baseline"]["from"] < e["baseline"]["to"] and e["limitations"]
    x = item(review(client), p["id"])
    assert x["experiment"]["id"] == e["id"]
    r = client.post(f"/api/experiments/{e['id']}/conclude", json={"verdict": "keep", "outcome": ""})
    assert r.json()["error"]["code"] == "reason_required"
    e = ok(client.post(f"/api/experiments/{e['id']}/conclude", json={"verdict": "inconclusive", "outcome": "Too few visits during the test", "time_minutes": 45}))
    assert e["status"] == "concluded" and e["verdict_label"] == "Inconclusive" and e["current"] is not None
    assert any("below your rule" in lim for lim in e["limitations"])
    hist = [h["decision"] for h in e["history"]]
    assert hist == ["inconclusive", "started", "planned"]
    assert e["baseline"]["visits_per_day"] is not None and any("differ in length" in lim for lim in e["limitations"])
    assert not db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.category == "advertising"))


def test_time_invested_and_prior_period_are_reported(client, fx):
    p = listing(client, 1700000040, "Budget sheet", 20)
    ok(client.put(f"/api/performance/products/{p['id']}/time", json={"minutes": 150}))
    traffic(client, p["id"], 13, 7, visits=10)
    traffic(client, p["id"], 6, 0, visits=14)
    x = item(review(client), p["id"])
    assert x["product"]["time_hours"] == 2.5
    assert x["week"]["visits"] == 14 and x["prior"]["visits"] == 10 and x["changes"]["visits"]["delta"] == 4
    assert utcnow()
