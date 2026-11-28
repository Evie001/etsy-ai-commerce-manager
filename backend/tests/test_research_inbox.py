"""Research Inbox and idea comparison: paste candidates, import and correct evidence, compare, decide with reasons."""
import io
from datetime import timedelta
from pathlib import Path

from openpyxl import Workbook
from sqlalchemy import func, select

from app.models import CustomerNeed, Decision, Observation, Opportunity, utcnow

FIX = Path(__file__).parent / "fixtures"
ERANK = (FIX / "research_erank.csv").read_bytes()
BUYER = {"buyer": "New primary school teachers", "problem": "Planning a week of lessons takes a whole Sunday", "product_type": "planner"}


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def err(r, code=None):
    assert r.status_code >= 400, r.text
    if code:
        assert r.json()["error"]["code"] == code, r.text
    return r.json()["error"]


def paste(client, phrases="teacher lesson planner\nundated teacher planner\nsubstitute teacher binder"):
    return ok(client.post("/api/ideas/candidates", json=BUYER | {"phrases": phrases}))


def upload(client, data=ERANK, name="erank-teachers.csv", **k):
    form = {"source": "eRank keyword tool", "evidence_kind": "third_party", "collected_on": "2026-11-20", "country": "US", "currency": ""} | k
    return ok(client.post("/api/inbox/upload", data=form, files={"file": (name, data, "text/csv")}))


def test_paste_three_phrases_then_import_correct_and_compare(client, db, fx):
    ideas = paste(client)
    assert len(ideas) == 3 and {i["keywords"][0] for i in ideas} == {"teacher lesson planner", "undated teacher planner", "substitute teacher binder"}
    again = paste(client, "Teacher lesson planner")  # pasting a known phrase finds the same idea
    assert again[0]["id"] == ideas[0]["id"]
    item = upload(client)
    assert item["mapping"] == {"0": "phrase", "1": "search_volume", "2": "competition_listings", "3": "asking_price", "4": "currency", "5": "date"}
    rows = {r["n"]: r for r in item["rows"]}
    assert rows[1]["status"] == "ok" and rows[2]["status"] == "duplicate" and "row 1" in rows[2]["duplicate"]
    assert rows[3]["status"] == "error" and any("not a number" in i for i in rows[3]["issues"])
    # correct the bad row
    item = ok(client.patch(f"/api/inbox/{item['id']}/rows/3", json={"values": {"search_volume": "610", "competition_listings": "1800", "asking_price": "6.00"}}))
    assert {r["n"]: r for r in item["rows"]}[3]["status"] == "ok"
    out = ok(client.post(f"/api/inbox/{item['id']}/confirm"))
    assert out["stored"] == 9 and out["not_stored"] == 1 and len(out["ideas_updated"]) == 3  # rows 1, 3, 4 x 3 figures; row 2 duplicate
    # several asking prices for one phrase become their median: individual competitor listings are not kept
    price = db.scalar(select(Observation).where(Observation.keyword == "teacher lesson planner", Observation.metric == "price_median"))
    assert str(price.value) == "8.0000" and price.unit == "USD" and "median of 2" in price.source_detail
    vol = db.scalar(select(Observation).where(Observation.keyword == "teacher lesson planner", Observation.metric == "search_volume"))
    assert vol.nature == "estimated" and vol.scope == "etsy" and str(vol.observed_on) == "2026-11-20"
    # the same file again adds nothing
    err(client.post("/api/inbox/upload", data={"source": "eRank keyword tool", "evidence_kind": "third_party", "collected_on": "2026-11-20"},
                    files={"file": ("erank-teachers.csv", ERANK, "text/csv")}), "already_imported")
    a, b = ideas[0]["id"], ideas[2]["id"]
    ev = ok(client.get(f"/api/ideas/{a}/evidence"))
    assert ev["gate"]["status"] == "review" and "third-party" in ev["gate"]["message"]
    assert any(s.get("metric") == "search_volume" for s in ev["supports"])
    assert any("measured Etsy search count" in m for m in ev["missing"])
    cmp = ok(client.get(f"/api/ideas/compare?ids={a},{b}"))
    assert [x["id"] for x in cmp["ideas"]] == [a, b] and cmp["leader"]["id"] in (a, b) and cmp["leader"]["why"]
    # approval on a third-party estimate alone needs an explicit acknowledgement
    r = client.post(f"/api/intel/opportunities/{a}/decide", json={"decision": "approve", "reason": "Highest volume"})
    assert r.status_code == 409 and r.json()["error"]["code"] in ("weak_evidence", "filters_failed")


def test_measured_etsy_evidence_qualifies_and_the_decision_can_be_reopened(client, db, fx):
    a = paste(client, "teacher lesson planner")[0]["id"]
    ok(client.post("/api/inbox/manual", json={"phrase": "teacher lesson planner", "kind": "etsy", "metric": "search_volume", "value": "980",
                                              "observed_on": (utcnow().date() - timedelta(days=3)).isoformat(), "market": "US",
                                              "source": "Etsy Marketplace Insights"}))
    ok(client.post("/api/inbox/manual", json={"phrase": "teacher lesson planner", "kind": "etsy", "metric": "competition_listings", "value": "4200",
                                              "observed_on": utcnow().date().isoformat(), "source": "Etsy search results page"}))
    ok(client.post("/api/inbox/manual", json={"phrase": "teacher lesson planner", "kind": "etsy", "metric": "asking_price", "value": "8.50", "currency": "USD",
                                              "observed_on": utcnow().date().isoformat(), "source": "Etsy search, first page"}))
    ok(client.post("/api/inbox/manual", json={"phrase": "teacher lesson planner", "kind": "customer", "source": "Reviews of a similar planner",
                                              "text": "I wish it had undated pages so I could start mid-term"}))
    ok(client.post("/api/inbox/manual", json={"phrase": "teacher lesson planner", "kind": "hypothesis", "text": "Teachers will pay more for an editable version"}))
    ev = ok(client.get(f"/api/ideas/{a}/evidence"))
    assert ev["gate"]["status"] == "pass", ev["gate"]
    assert {n["kind"] for n in ev["notes"]} == {"complaint", "hypothesis"}
    hyp = next(n for n in ev["notes"] if n["kind"] == "hypothesis")
    assert hyp["stance"] == "context"  # a hypothesis is never counted as support
    # the owner marks one figure as speaking against the idea
    comp = next(f for f in ev["figures"] if f["metric"] == "competition_listings")
    ok(client.post(f"/api/ideas/{a}/evidence", json={"observation_id": comp["id"], "stance": "conflicts", "note": "Top results are very polished"}))
    ev = ok(client.get(f"/api/ideas/{a}/evidence"))
    assert any(c.get("metric") == "competition_listings" and c["chosen_by_you"] for c in ev["conflicts"])
    o = db.get(Opportunity, a)
    db.refresh(o)
    gates = {f["name"]: f["status"] for f in o.filters}
    assert gates["Evidence quality"] == "pass"
    ok(client.post(f"/api/intel/opportunities/{a}/decide", json={"decision": "investigate", "reason": "Promising, check editable versions first"}))
    d = db.scalar(select(Decision).where(Decision.entity_id == a))
    review = d.evidence["review"]
    assert review["gate"]["status"] == "pass" and any(s.get("metric") == "search_volume" for s in review["supports"])
    assert any(c.get("metric") == "competition_listings" for c in review["conflicts"]) and review["buyer"] == BUYER["buyer"]
    detail = ok(client.get(f"/api/intel/opportunities/{a}"))
    assert detail["history"][0]["reason"] == "Promising, check editable versions first"


def test_indirect_signals_never_count_as_etsy_demand(client, db, fx):
    a = paste(client, "teacher planner")[0]["id"]
    ok(client.post("/api/inbox/manual", json={"phrase": "teacher planner", "kind": "indirect", "metric": "search_volume", "value": "90000",
                                              "observed_on": utcnow().date().isoformat(), "source": "Google Keyword Planner"}))
    ev = ok(client.get(f"/api/ideas/{a}/evidence"))
    assert ev["gate"]["status"] == "review" and "outside Etsy" in ev["gate"]["message"]
    o = db.get(Opportunity, a)
    db.refresh(o)
    demand = next(c for c in o.scoring["components"] if c["key"] == "demand")
    assert demand["value"] is None  # a Google volume labelled as indirect is not Etsy demand


def test_expired_evidence_blocks_approval(client, db, fx):
    a = paste(client, "teacher lesson planner")[0]["id"]
    ok(client.post("/api/inbox/manual", json={"phrase": "teacher lesson planner", "kind": "third_party", "metric": "search_volume", "value": "1250",
                                              "observed_on": utcnow().date().isoformat(), "source": "Alura"}))
    ob = db.scalar(select(Observation).where(Observation.keyword == "teacher lesson planner"))
    assert ob.expires_at is not None  # Alura figures keep the connector's 24 hour retention limit
    ob.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    ev = ok(client.get(f"/api/ideas/{a}/evidence"))
    assert ev["gate"]["status"] == "fail" and ev["expired"]
    r = client.post(f"/api/intel/opportunities/{a}/decide", json={"decision": "approve", "acknowledge_weak": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "filters_failed" and "expired" in r.json()["error"]["message"]


def test_xlsx_mapping_and_validation(client, db, fx):
    wb = Workbook()
    ws = wb.active
    ws.append(["Search phrase", "Sales per month", "Avg price", "Observed on", "Notes"])
    ws.append(["teacher binder", 35, 12, "2026-11-18", "Buyers ask for editable covers"])
    ws.append(["teacher binder", 40, 14, "2027-12-01", ""])
    buf = io.BytesIO()
    wb.save(buf)
    item = upload(client, buf.getvalue(), "everbee.xlsx", source="EverBee", currency="")
    rows = {r["n"]: r for r in item["rows"]}
    assert item["mapping"]["0"] == "phrase" and item["mapping"]["1"] == "sales_estimate" and item["mapping"]["3"] == "date"
    assert any("currency" in i for i in rows[1]["issues"])  # a price without a currency is not stored
    assert any("future" in i for i in rows[2]["issues"])
    item = ok(client.put(f"/api/inbox/{item['id']}/mapping", json={"mapping": item["mapping"], "currency": "USD"}))
    assert {r["n"]: r for r in item["rows"]}[1]["status"] == "ok"
    ok(client.patch(f"/api/inbox/{item['id']}/rows/2", json={"skip": True}))
    out = ok(client.post(f"/api/inbox/{item['id']}/confirm"))
    assert out["stored"] == 2 and out["not_stored"] == 1
    assert db.scalar(select(func.count()).select_from(CustomerNeed).where(CustomerNeed.topic == "teacher binder")) == 1
    bad = client.patch(f"/api/inbox/{item['id']}/rows/1", json={"skip": True})
    assert bad.status_code >= 400  # a finished import cannot be edited


def test_research_inputs_are_validated(client, fx):
    err(client.post("/api/ideas/candidates", json=BUYER | {"phrases": " \n "}), None)
    err(client.post("/api/inbox/manual", json={"phrase": "x planner", "kind": "etsy", "metric": "search_volume", "value": "lots", "source": "Etsy"}), "bad_observation")
    err(client.post("/api/inbox/manual", json={"phrase": "x planner", "kind": "etsy", "metric": "search_volume", "value": "10"}), "source_required")
    err(client.post("/api/inbox/upload", data={"source": "x", "evidence_kind": "etsy"}, files={"file": ("x.pdf", b"%PDF", "application/pdf")}), "bad_file")
