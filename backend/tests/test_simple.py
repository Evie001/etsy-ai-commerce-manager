"""The simplified workflow: Generate Product Ideas -> Create This Product -> prompts -> upload -> checks -> Publish."""
import io
from datetime import timedelta

import httpx
import pytest
import respx
from PIL import Image, ImageDraw
from sqlalchemy import func, select

from app.models import (
    AuditLog,
    DigitalFile,
    IdempotencyKey,
    Job,
    Listing,
    Observation,
    Opportunity,
    Product,
    PromptSet,
    Workflow,
    utcnow,
)
from app.services import jobs, launch, workflow
from app.services import settings as S
from app.services.etsy import client as etsy

from .conftest import CONTRIB, set_live
from .test_operations import live_shop

API = etsy.BASE


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def art(w=3000, h=3600, transparent=True) -> bytes:
    """A design with a transparent margin, like a real print file."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0) if transparent else (255, 255, 255, 255))
    ImageDraw.Draw(im).ellipse((w // 6, h // 6, w * 5 // 6, h * 5 // 6), fill=(180, 60, 40, 255))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def photo(w=2700, h=2025, color=(90, 120, 160)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, "JPEG", quality=80)
    return b.getvalue()


def upload(client, pid, files, rights=True):
    return client.post(f"/api/simple/products/{pid}/upload", data={"rights": str(rights).lower(), "ai_made": "true"},
                       files=[("files", (n, d, "application/octet-stream")) for n, d in files])


@pytest.fixture
def practice(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    return client


def pick(client, model="pod"):
    d = ok(client.get("/api/simple/discover"))
    return next(c for c in d["ideas"] if c["business_model"] == model and c["eligible"])


def prepared(client, model="pod"):
    c = pick(client, model)
    r = ok(client.post(f"/api/simple/ideas/{c['id']}/create", json={"acknowledge_weak": True}))
    assert r["workflow"]["status"] in ("succeeded", "partial"), r["workflow"]
    return r["product_id"]


# ---- discovery -----------------------------------------------------------------------------------
def test_generate_ideas_uses_fresh_data_and_ranks(practice, db):
    d = ok(practice.post("/api/simple/discover", json={}))
    wf = d["workflow"]
    assert wf["status"] == "succeeded", wf
    steps = {s["key"]: s for s in wf["steps"]}
    assert steps["refresh"]["status"] == "skipped"  # sample data is recent: no outside call
    assert 0 < len(d["ideas"]) <= 5
    c = d["ideas"][0]
    for k in ("name", "concept", "type", "audience", "why", "evidence", "competition", "price", "cost", "profit", "margin", "score", "risks"):
        assert k in c
    assert any(i["eligible"] for i in d["ideas"])
    assert d["limitations"], "missing sources are reported, not hidden"


def test_ideas_per_run_is_configurable(practice, db):
    ok(practice.put("/api/simple/setup", json={"opportunities_per_run": 2}))
    assert len(ok(practice.post("/api/simple/discover", json={}))["ideas"]) <= 2


def test_rejected_idea_is_not_shown_again(practice, db):
    c = pick(practice)
    ok(practice.post(f"/api/simple/ideas/{c['id']}/reject"))
    d = ok(practice.post("/api/simple/discover", json={}))
    assert c["id"] not in [x["id"] for x in d["ideas"]]
    assert db.get(Opportunity, c["id"]).status == "rejected"


def test_no_data_and_every_source_down_invents_nothing(client, db, fx, simulated_ai):
    with respx.mock(assert_all_called=False) as m:
        m.route().mock(side_effect=httpx.ConnectError("down"))
        d = ok(client.post("/api/simple/discover", json={}))
    wf = d["workflow"]
    assert wf["status"] in ("failed", "succeeded", "blocked")
    assert d["ideas"] == [] and db.scalar(select(func.count()).select_from(Observation)) == 0
    assert d["limitations"] or wf["message"]


def test_saved_idea_can_come_back(practice):
    c = pick(practice)
    assert ok(practice.post(f"/api/simple/ideas/{c['id']}/save"))["status"] == "saved"
    assert c["id"] in [x["id"] for x in ok(practice.get("/api/simple/discover"))["saved"]]


# ---- preparation ---------------------------------------------------------------------------------
def test_create_this_product_prepares_everything_and_approves_nothing(practice, db):
    pid = prepared(practice)
    w = ok(practice.get(f"/api/simple/products/{pid}"))
    assert w["listing"]["title"] and len(w["listing"]["tags"]) >= 5 and w["listing"]["status"] == "draft"
    assert w["product"]["price"] and w["product"]["supplier"] == "sample supplier"
    assert w["supplier"]["ok"] and w["supplier"]["why"]
    assert w["pricing"]["current"]["contribution_profit"] is not None
    ps = w["prompts"]
    assert "separate image" in ps["master"] and "never a collage" in ps["master"] and "Save as 01-artwork.png" in ps["master"]
    keys = [x["key"] for x in ps["prompts"]]
    assert keys[0] == "artwork" and "main" in keys and "contents" not in keys
    assert ps["prompts"][0]["production"] and ps["prompts"][0]["transparent"]
    assert w["marketing"], "social posts are prepared in the background"
    assert w["readiness"]["status"] == "action"  # pictures are still missing
    assert not db.scalar(select(Listing).where(Listing.status != "draft"))
    # running preparation again adds nothing twice
    ok(practice.post(f"/api/simple/products/{pid}/prepare", json={}))
    assert db.scalar(select(func.count()).select_from(Listing).where(Listing.product_id == pid)) == 1
    assert db.scalar(select(func.count()).select_from(PromptSet).where(PromptSet.product_id == pid)) == 1


def test_prompt_versions_are_kept(practice, db):
    pid = prepared(practice)
    v2 = ok(practice.post(f"/api/simple/products/{pid}/prompts", json={"direction": "bold retro screen print, two colours"}))
    assert v2["version"] == 2 and "bold retro" in v2["master"]
    v3 = ok(practice.post(f"/api/simple/products/{pid}/prompts/main/regenerate"))
    assert v3["version"] == 3 and v3["brief"] == v2["brief"]
    hist = ok(practice.get(f"/api/simple/products/{pid}/prompts/history"))
    assert [h["version"] for h in hist] == [3, 2, 1] and sum(h["active"] for h in hist) == 1


def test_product_made_elsewhere_gets_prompts_when_opened(practice, db):
    from .test_guide import quick
    pid = quick(practice)["id"]  # the product creator never runs the prepare step
    assert not db.scalar(select(PromptSet.id).where(PromptSet.product_id == pid))
    w = ok(practice.get(f"/api/simple/products/{pid}"))
    assert w["prompts"] and w["prompts"]["master"] and w["prompts"]["prompts"]
    assert w["prompts"]["origin"] == "rules" and w["prompt_versions"] == 1
    ok(practice.get(f"/api/simple/products/{pid}"))  # opening again keeps the same version
    assert db.scalar(select(func.count()).select_from(PromptSet).where(PromptSet.product_id == pid)) == 1


def test_marketing_failure_does_not_block(practice, db, monkeypatch):
    from app.services import engagement
    monkeypatch.setattr(engagement, "generate_content", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    c = pick(practice)
    r = ok(practice.post(f"/api/simple/ideas/{c['id']}/create", json={"acknowledge_weak": True}))
    assert r["workflow"]["status"] == "partial"
    st = {s["key"]: s["status"] for s in r["workflow"]["steps"]}
    assert st["marketing"] == "failed" and st["prompts"] == "done" and st["check"] == "done"


# ---- uploads -------------------------------------------------------------------------------------
def test_upload_recognises_validates_and_keeps_originals(practice, db):
    pid = prepared(practice)
    r = ok(upload(practice, pid, [("01-artwork.png", art()), ("02-main.jpg", photo()), ("random.jpg", photo(color=(1, 2, 3))),
                                  ("02-main-copy.jpg", photo()), ("broken.png", b"not an image")]))
    by = {f["filename"]: f for f in r["files"]}
    assert by["01-artwork.png"]["role"] == "artwork" and by["01-artwork.png"]["status"] == "applied"
    assert by["02-main.jpg"]["role"] == "main" and by["02-main.jpg"]["status"] == "applied"
    assert by["02-main-copy.jpg"]["status"] == "duplicate"
    assert by["broken.png"]["status"] == "rejected"
    assert by["random.jpg"]["status"] == "pending" and by["random.jpg"]["confidence"] != "high"  # uncertain: waits for the owner
    ok(practice.post(f"/api/simple/products/{pid}/assign", json={"asset_id": by["random.jpg"]["asset_id"], "role": "lifestyle"}))
    w = ok(practice.get(f"/api/simple/products/{pid}"))
    assert w["pending"] == [] and {i["kind"] for i in w["images"]} == {"main", "lifestyle"}
    assert w["images"][0]["kind"] == "main" and w["images"][0]["alt_text"]
    assert w["images"][0]["params"]["original_asset_id"]
    assert w["artwork"]["validation"]["status"] in ("pass", "warn")
    assert w["listing"]["ai_disclosure"], "AI pictures add the disclosure automatically"
    assert {c["key"]: c["done"] for c in w["checklist"]}["artwork"]


def test_rights_must_be_confirmed(practice):
    pid = prepared(practice)
    assert upload(practice, pid, [("02-main.jpg", photo())], rights=False).json()["error"]["code"] == "rights_required"


def test_low_resolution_artwork_is_never_called_print_ready(practice, db):
    pid = prepared(practice)
    r = ok(upload(practice, pid, [("01-artwork.png", art(600, 720))]))
    f = r["files"][0]
    assert f["print"] == "fail" and any("will not enlarge" in p["message"] for p in f["problems"])
    ok(upload(practice, pid, [("02-main.jpg", photo())]))
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    item = next(i for i in rd["items"] if i["key"] == "artwork")
    assert item["status"] == "action" and rd["status"] == "action"


def test_opaque_artwork_gets_a_background_fix(practice, db):
    pid = prepared(practice)
    ok(upload(practice, pid, [("01-artwork.png", art(transparent=False))]))
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    item = next(i for i in rd["items"] if i["key"] == "artwork")
    assert item["fix"]["action"] == "remove_background"
    ok(practice.post(f"/api/simple/products/{pid}/fix", json={"action": "remove_background", "version_id": item["fix"]["version_id"]}))
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    assert next(i for i in rd["items"] if i["key"] == "artwork")["status"] != "action"


# ---- publishing ----------------------------------------------------------------------------------
def ready_pod(client):
    pid = prepared(client)
    ok(upload(client, pid, [("01-artwork.png", art()), ("02-main.jpg", photo()), ("04-lifestyle.jpg", photo(color=(9, 9, 9)))]))
    return pid


def test_pod_end_to_end_publish(practice, db):
    pid = ready_pod(practice)
    pv = ok(practice.get(f"/api/simple/products/{pid}/preview"))
    assert pv["readiness"]["status"] == "ready", pv["readiness"]
    assert pv["money"]["contribution_profit"] and pv["listing_fee"] and pv["images"][0]["kind"] == "main"
    assert pv["production_partner"]["name"] and pv["ai_disclosure"]
    r = practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": "short", "acknowledge": True})
    assert r.json()["error"]["code"] == "human_contribution"  # never written by the app
    wf = ok(practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}))
    assert wf["status"] == "succeeded", wf
    assert [s["status"] for s in wf["steps"]] == ["done"] * 6
    db.expire_all()
    p = db.get(Product, pid)
    li = db.scalar(select(Listing).where(Listing.product_id == pid))
    assert p.stage == "published" and li.status == "published" and li.etsy_listing_id.startswith("SIM-") and p.supplier_ref["product_id"]
    rows = ok(practice.get("/api/simple/products?phase=published"))
    assert [x["id"] for x in rows] == [pid]
    # a second click cannot publish twice
    r = practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True})
    assert r.json()["error"]["code"] == "already_published"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "confirmed")) == 1


def test_change_after_preview_needs_a_new_look(practice, db):
    pid = ready_pod(practice)
    pv = ok(practice.get(f"/api/simple/products/{pid}/preview"))
    ok(practice.patch(f"/api/simple/products/{pid}", json={"title": "A different title for the same tee, edited by hand"}))
    r = practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True})
    assert r.json()["error"]["code"] == "changed_since_preview"


def test_change_after_approval_stops_the_publish(practice, db, monkeypatch):
    pid = ready_pod(practice)
    pv = ok(practice.get(f"/api/simple/products/{pid}/preview"))
    real = launch._p_verify

    def edit_then_verify(db_, wf):
        li = db_.get(Listing, wf.params["listing_id"])
        li.title = li.title + " changed"
        db_.commit()
        return real(db_, wf)
    steps = workflow.FLOWS["publish"]
    monkeypatch.setitem(workflow.FLOWS, "publish", [workflow.Step(steps[0].key, steps[0].label, edit_then_verify), *steps[1:]])
    wf = ok(practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}))
    assert wf["status"] == "blocked" and "changed" in wf["message"].lower()
    assert db.scalar(select(Listing).where(Listing.product_id == pid)).etsy_listing_id is None


def test_emergency_stop_halts_and_resume_does_not_duplicate(practice, db, monkeypatch):
    pid = ready_pod(practice)
    pv = ok(practice.get(f"/api/simple/products/{pid}/preview"))

    def stop(on: bool):
        a = S.load(db, S.Automation)
        a.emergency_stop = on
        S.save(db, a)
        db.commit()
    stop(True)
    r = practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True})
    assert r.json()["error"]["code"] == "not_ready"  # refused before anything starts
    stop(False)
    steps = workflow.FLOWS["publish"]
    real = steps[0].fn

    def verify_then_stop(db_, wf):  # the owner presses Emergency stop while publishing runs
        out = real(db_, wf)
        stop(True)
        return out
    monkeypatch.setitem(workflow.FLOWS, "publish", [workflow.Step(steps[0].key, steps[0].label, verify_then_stop), *steps[1:]])
    wf = ok(practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}))
    assert wf["status"] == "blocked" and "Emergency stop" in wf["message"]
    assert db.scalar(select(Listing).where(Listing.product_id == pid)).etsy_listing_id is None
    stop(False)
    monkeypatch.setitem(workflow.FLOWS, "publish", steps)
    wf = ok(practice.post(f"/api/simple/workflows/{wf['id']}/resume"))
    assert wf["status"] == "succeeded" and wf["steps"][0]["status"] == "done"
    db.expire_all()
    assert db.scalar(select(Listing).where(Listing.product_id == pid)).status == "published"


def test_missing_supplier_blocks_a_printed_product(practice, db):
    pid = ready_pod(practice)
    p = db.get(Product, pid)
    p.supplier_ref = {}
    db.commit()
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    assert next(i for i in rd["items"] if i["key"] == "supplier")["status"] == "action" and rd["status"] == "action"
    pv = ok(practice.get(f"/api/simple/products/{pid}/preview"))
    r = practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True})
    assert r.json()["error"]["code"] == "not_ready"


def test_low_profit_offers_a_price_fix(practice, db):
    pid = ready_pod(practice)
    ok(practice.patch(f"/api/simple/products/{pid}", json={"price": "14"}))
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    item = next(i for i in rd["items"] if i["key"] == "profit")
    assert item["status"] == "action" and item["fix"]["action"] == "price"
    ok(practice.post(f"/api/simple/products/{pid}/fix", json={"action": "price", "price": item["fix"]["price"]}))
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    assert next(i for i in rd["items"] if i["key"] == "profit")["status"] == "ok"


def test_protected_term_is_blocked(practice, db):
    pid = ready_pod(practice)
    ok(practice.patch(f"/api/simple/products/{pid}", json={"title": "Disney inspired teacher tee, retro badge design"}))
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    assert rd["status"] == "blocked"


# ---- digital -------------------------------------------------------------------------------------
def test_digital_planner_end_to_end(practice, db):
    pid = prepared(practice, "digital")
    w = ok(practice.get(f"/api/simple/products/{pid}"))
    assert w["files"] and w["files"][0]["asset"]["mime"] == "application/pdf"  # the real deliverable, made by the app
    assert "artwork" not in [x["key"] for x in w["prompts"]["prompts"]]
    ok(upload(practice, pid, [("02-main.jpg", photo())]))
    pv = ok(practice.get(f"/api/simple/products/{pid}/preview"))
    assert pv["readiness"]["status"] == "ready", pv["readiness"]
    wf = ok(practice.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}))
    assert wf["status"] == "succeeded", wf
    assert {s["key"]: s["status"] for s in wf["steps"]}["supplier"] == "skipped"


def test_digital_without_download_file_cannot_publish(practice, db):
    pid = prepared(practice, "digital")
    for f in db.scalars(select(DigitalFile).where(DigitalFile.product_id == pid)):
        db.delete(f)
    db.commit()
    ok(upload(practice, pid, [("02-main.jpg", photo())]))
    rd = ok(practice.get(f"/api/simple/products/{pid}"))["readiness"]
    assert next(i for i in rd["items"] if i["key"] == "files")["status"] == "action"


# ---- restarts and live publishing -----------------------------------------------------------------
def test_restart_continues_an_interrupted_flow(practice, db, monkeypatch):
    c = pick(practice)
    monkeypatch.setattr(jobs, "run_sync", False)
    monkeypatch.setattr(jobs._pool, "submit", lambda *a: None)  # the process "dies" before the job runs
    r = ok(practice.post(f"/api/simple/ideas/{c['id']}/create", json={"acknowledge_weak": True}))
    wid = r["workflow"]["id"]
    db.expire_all()
    j = db.scalar(select(Job).where(Job.kind == "workflow.run"))
    j.status = "failed"  # what recover_stale does after a restart
    db.commit()
    monkeypatch.setattr(jobs, "run_sync", True)
    assert workflow.recover(db) == 1
    db.expire_all()
    assert db.get(Workflow, wid).status in ("succeeded", "partial")


@respx.mock
def test_live_publish_verifies_and_never_duplicates_after_a_timeout(client, db, fx, simulated_ai):
    ok(client.post("/api/guide/sample"))
    pid = prepared(client, "digital")
    ok(upload(client, pid, [("02-main.jpg", photo())]))
    db.expire_all()
    p = db.get(Product, pid)
    p.environment = "live"
    li = db.scalar(select(Listing).where(Listing.product_id == pid))
    li.taxonomy_id = 1234
    db.commit()
    live_shop(db)
    set_live(db)
    draft = respx.post(f"{API}/shops/777/listings").mock(side_effect=httpx.ReadTimeout("t"))
    pv = ok(client.get(f"/api/simple/products/{pid}/preview"))
    assert pv["readiness"]["status"] == "ready", pv["readiness"]
    wf = ok(client.post(f"/api/simple/products/{pid}/publish", json={"hash": pv["hash"], "contribution": CONTRIB, "acknowledge": True}))
    assert wf["status"] in ("failed", "blocked") and draft.call_count == 1
    wf = ok(client.post(f"/api/simple/workflows/{wf['id']}/resume"))
    assert wf["status"] == "blocked" and draft.call_count == 1  # outcome unknown: a person must check first
    key = db.scalar(select(IdempotencyKey).where(IdempotencyKey.status == "unknown"))
    ok(client.post("/api/operations/resolve", json={"key": key.key, "outcome": "done", "provider_id": "900"}))
    respx.post(f"{API}/shops/777/listings/900/images").mock(return_value=httpx.Response(201, json={"listing_image_id": 1}))
    respx.post(f"{API}/shops/777/listings/900/files").mock(return_value=httpx.Response(201, json={"listing_file_id": 2}))
    pub = respx.patch(f"{API}/shops/777/listings/900").mock(return_value=httpx.Response(200, json={"state": "active"}))
    respx.get(f"{API}/listings/900").mock(return_value=httpx.Response(200, json={"listing_id": 900, "state": "active"}))
    wf = ok(client.post(f"/api/simple/workflows/{wf['id']}/resume"))
    assert wf["status"] == "succeeded", wf
    assert draft.call_count == 1 and pub.call_count == 1
    assert wf["result"]["etsy_url"] == "https://www.etsy.com/listing/900"


def test_dashboard_and_orders_load(practice, db):
    h = ok(practice.get("/api/simple/home"))
    assert {"actions", "phases", "money", "orders", "counts"} <= set(h)
    o = ok(practice.get("/api/simple/orders"))
    assert set(o["counts"]) == {"New", "Processing", "In production", "Shipped", "Completed", "Action required"}
    s = ok(practice.put("/api/simple/setup", json={"research_schedule": "weekly", "target_countries": ["us", "de"]}))
    assert s["market_settings"]["every_hours"] == 168 and s["preferences"]["target_countries"] == ["US", "DE"]


def test_recent_data_is_not_refetched(practice, db):
    for o in db.scalars(select(Observation)):
        o.retrieved_at = utcnow() - timedelta(days=3)
    db.commit()
    assert ok(practice.get("/api/simple/discover"))["freshness"]["fresh"] is False
