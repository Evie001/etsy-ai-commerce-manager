"""The MVP acceptance criteria, exercised through the public API."""
import io
import json
import zipfile

from PIL import Image

from app.models import Product
from app.services.compliance import TAGS_MAX

from .conftest import CONTRIB, png
from .test_research_scoring import ERANK


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def import_research(client):
    return ok(client.post("/api/research/import", files={"file": ("kw.csv", ERANK, "text/csv")}, data={"source": "erank", "country": "US"}))


def make_listing_ready(client, pid, use_ai=False):
    """Product with approved design + supplier mockup → draft listing."""
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main", "brief": "Bold retro lettering"}))
    v = ok(client.post(f"/api/designs/{d['id']}/typography", json={"text": "Best Teacher Ever", "layout": "badge"}))
    assert v["validation"]["status"] == "pass", v["validation"]
    ok(client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": v["id"], "contribution": CONTRIB}))
    i = ok(client.post(f"/api/products/{pid}/images", files={"file": ("m.png", png(2000, 2000), "image/png")},
                       data={"kind": "supplier_mockup", "label": "Front", "rights_confirmed": "true"}))
    ok(client.patch(f"/api/images/{i['id']}", json={"status": "approved"}))
    j = ok(client.post(f"/api/products/{pid}/listings/generate", json={"count": 2, "use_ai": use_ai}))
    assert j["status"] == "succeeded", j
    return ok(client.get(f"/api/products/{pid}"))


def test_mvp_end_to_end(client, db, fx, simulated_ai):
    # import legitimate research → generate ranked opportunities
    assert import_research(client)["rows"] == 2
    ok(client.put("/api/suppliers/offer", json={"provider": "printify", "product_type": "tshirt", "title": "Tee", "production_cost": 8,
                                                "shipping_cost": 4, "in_stock": True, "reliability": 88, "reliability_source": "my records"}))
    j = ok(client.post("/api/opportunities/generate", json={"count": 2}))
    assert j["status"] == "succeeded", j
    opps = ok(client.get("/api/opportunities"))
    assert opps and all(o["origin"] == "ai" and o["inputs"]["simulated"] for o in opps)
    o = next(x for x in opps if x["product_type"] == "tshirt")
    # No market price was imported, so the derived price must not satisfy the profitability gate.
    assert o["economics"]["fees_total"] and not o["eligible"]
    assert client.post(f"/api/opportunities/{o['id']}/decide?status=approved").status_code == 409
    o = ok(client.put(f"/api/opportunities/{o['id']}", json={"name": o["name"], "product_type": "tshirt", "keywords": o["keywords"], "price": 29}))
    assert o["eligible"], o["filters"]

    # approve → product
    p = ok(client.post(f"/api/opportunities/{o['id']}/decide?status=approved&acknowledge_weak=true"))["product"]
    pid = p["id"]
    assert p["stage"] == "design"

    full = make_listing_ready(client, pid)
    assert full["stage"] == "compliance"
    li = full["listings"][0]
    assert len(li["title"]) <= 140 and 5 <= len(li["tags"]) <= TAGS_MAX and all(len(t) <= 20 for t in li["tags"])
    assert li["quality"]["score"] > 0 and li["production_partner"]["name"] == "Printify"

    # compliance, approval with acknowledgement
    rep = ok(client.post(f"/api/listings/{li['id']}/review", json={}))
    assert rep["verdict"] == "review" and "not legal advice" in rep["disclaimer"], rep["findings"]
    assert client.post(f"/api/listings/{li['id']}/approve", json={}).status_code == 409
    assert ok(client.post(f"/api/listings/{li['id']}/approve", json={"acknowledge": True}))["status"] == "approved"
    assert ok(client.get(f"/api/products/{pid}"))["stage"] == "ready"

    # persistent draft & export
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/listings/{li['id']}/export").content))
    names = set(z.namelist())
    assert {"listing.json", "listing.txt", "listing.csv", "compliance.json"} <= names
    assert any(n.startswith("images/") for n in names) and any(n.startswith("print/") for n in names)
    assert json.loads(z.read("listing.json"))["sku"] == p["sku"]
    art = Image.open(io.BytesIO(z.read(next(n for n in names if n.startswith("print/")))))
    assert art.size == (4500, 5400) and art.mode == "RGBA" and round(art.info["dpi"][0]) == 300

    # usage costs and logs
    assert "budget" in ok(client.get("/api/ai"))
    acts = {a["action"] for a in ok(client.get("/api/audit?limit=200"))["rows"]}
    assert {"import", "generate_opportunities", "approved", "approve", "export"} <= acts

    # simulated Etsy draft then publish (no network)
    ok(client.post(f"/api/listings/{li['id']}/etsy-draft"))
    assert client.post(f"/api/listings/{li['id']}/publish", json={}).status_code == 409
    assert ok(client.post(f"/api/listings/{li['id']}/publish", json={"confirm": True}))["status"] == "published"
    assert ok(client.get("/api/pipeline"))["stages"]["published"][0]["id"] == pid


def new_product(client, t="tshirt", **k):
    pid = ok(client.post("/api/products", json={"name": "Teacher tee", "product_type": t}))["id"]
    ok(client.patch(f"/api/products/{pid}", json={"price": 25, "production_cost": 9, "shipping_cost": 4, "supplier": "printify", **k}))
    return pid


def test_edit_after_approval_voids_it(client, fx):
    pid = new_product(client)
    li = make_listing_ready(client, pid)["listings"][0]
    ok(client.post(f"/api/listings/{li['id']}/approve", json={"acknowledge": True}))
    img = ok(client.get(f"/api/products/{pid}"))["images"][0]
    ok(client.patch(f"/api/images/{img['id']}", json={"alt_text": "changed"}))
    r = client.post(f"/api/listings/{li['id']}/etsy-draft")
    assert r.status_code == 409 and r.json()["error"]["code"] == "changed_since_approval"
    assert ok(client.get(f"/api/products/{pid}"))["stage"] != "ready"


def test_unapproved_listing_cannot_reach_etsy(client, fx):
    li = make_listing_ready(client, new_product(client))["listings"][0]
    r = client.post(f"/api/listings/{li['id']}/etsy-draft")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_approved"


def test_human_contribution_is_mandatory(client, fx):
    pid = new_product(client)
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
    v = ok(client.post(f"/api/designs/{d['id']}/typography", json={"text": "Hello"}))
    r = client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": v["id"], "contribution": "ok"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "human_contribution"


def test_low_resolution_art_cannot_be_approved(client, fx):
    pid = new_product(client)
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
    v = ok(client.post(f"/api/designs/{d['id']}/upload", files={"file": ("a.png", png(300, 360), "image/png")}))
    assert v["validation"]["status"] == "fail"
    r = client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": v["id"], "contribution": CONTRIB})
    assert r.json()["error"]["code"] == "print_quality"


def test_upscaling_keeps_a_warning(client, fx):
    pid = new_product(client)
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
    v = ok(client.post(f"/api/designs/{d['id']}/upload", files={"file": ("a.png", png(1000, 1200), "image/png")}))
    ok(client.post(f"/api/design-versions/{v['id']}/edit", json={"op": "fit_print"}))
    vs = ok(client.get(f"/api/products/{pid}"))["designs"][0]["versions"]
    assert vs[1]["asset"]["width"] == 4500 and vs[1]["validation"]["status"] == "warn" and "Enlarged 4.5" in vs[1]["validation"]["summary"]


def test_ai_use_forces_disclosure_everywhere(client, fx):
    pid = new_product(client)
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
    v = ok(client.post(f"/api/designs/{d['id']}/upload", files={"file": ("a.png", png(4500, 5400), "image/png")}, data={"ai_used": "true"}))
    e = ok(client.post(f"/api/design-versions/{v['id']}/edit", json={"op": "recolor", "params": {"color": "#112233"}}))
    vid = e["result"]["version"]  # AI origin survives edits
    ok(client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": vid, "contribution": CONTRIB}))
    ok(client.post(f"/api/products/{pid}/listings/generate", json={"count": 1, "use_ai": False}))
    li = ok(client.get(f"/api/products/{pid}"))["listings"][0]
    assert "artificial intelligence" in li["ai_disclosure"]
    assert client.patch(f"/api/listings/{li['id']}", json={"ai_disclosure": ""}).status_code == 400


def test_simulated_design_never_passes(client, fx, simulated_ai):
    pid = new_product(client)
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
    j = ok(client.post(f"/api/designs/{d['id']}/generate", json={"prompts": ["flowers"], "confirmed": True}))
    assert j["status"] == "succeeded", j
    v = ok(client.get(f"/api/products/{pid}"))["designs"][0]["versions"][0]
    assert v["simulated"] and v["ai_used"]


def test_protected_terms_block_generation_and_approval(client, fx, simulated_ai):
    pid = new_product(client)
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
    j = ok(client.post(f"/api/designs/{d['id']}/generate", json={"prompts": ["Mickey Mouse drinking coffee"], "confirmed": True}))
    assert j["status"] == "failed" and "protected character" in j["message"]
    full = make_listing_ready(client, pid)
    li = full["listings"][0]
    ok(client.patch(f"/api/listings/{li['id']}", json={"tags": ["disney teacher"]}))
    r = client.post(f"/api/listings/{li['id']}/approve", json={"acknowledge": True})
    assert r.json()["error"]["code"] == "compliance_failed"


def test_photo_label_rules(client, fx):
    pid = new_product(client)
    up = lambda **d: client.post(f"/api/products/{pid}/images", files={"file": ("p.png", png(1200, 1200), "image/png")}, data=d)  # noqa: E731
    assert up(kind="photo", rights_confirmed="true", ai_used="true").json()["error"]["code"] == "photo_not_ai"
    assert up(kind="photo").json()["error"]["code"] == "rights_required"


def test_3d_render_is_labelled_and_tied_to_the_artwork(client, fx):
    pid = new_product(client)
    up = lambda **d: client.post(f"/api/products/{pid}/images", files={"file": ("r.png", png(2000, 2000), "image/png")}, data=d)  # noqa: E731
    # A render shows the artwork, so there must be artwork first.
    assert up(kind="render", label="Main", rights_confirmed="true").json()["error"]["code"] == "design_required"
    full = make_listing_ready(client, pid)
    r = ok(up(kind="render", label="Main", rights_confirmed="true"))
    assert r["kind"] == "render" and r["label"] == "3D render: Main"
    assert r["design_version_id"] == full["designs"][0]["approved_version_id"]
    # Rendered pictures can be used in the listing but never count as a photo of the real item.
    ok(client.patch(f"/api/images/{r['id']}", json={"status": "approved"}))
    assert any(i["kind"] == "render" and i["status"] == "approved" for i in ok(client.get(f"/api/products/{pid}"))["images"])
    assert up(kind="render", label="Main").json()["error"]["code"] == "rights_required"


def test_stale_mockup_detected(client, fx):
    pid = new_product(client)
    full = make_listing_ready(client, pid)
    d = full["designs"][0]
    ok(client.post(f"/api/products/{pid}/mockups", json={"kind": "illustration", "params": {"color": "#334455"}}))
    i = ok(client.get(f"/api/products/{pid}"))["images"][-1]
    ok(client.patch(f"/api/images/{i['id']}", json={"status": "approved"}))
    v2 = ok(client.post(f"/api/designs/{d['id']}/typography", json={"text": "Different words"}))
    ok(client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": v2["id"], "contribution": CONTRIB}))
    rep = ok(client.post(f"/api/listings/{full['listings'][0]['id']}/review", json={}))
    assert "stale_mockup" in {f["code"] for f in rep["findings"]}


def test_digital_product_flow(client, fx, db):
    pid = new_product(client, "planner")
    fs = ok(client.post(f"/api/products/{pid}/files/generate", json={"kind": "planner", "params": {"title": "Calm Year", "year": 2027}}))
    ok(client.post(f"/api/products/{pid}/files/generate", json={"kind": "budget", "params": {"categories": ["=cmd()", "Food"]}}))
    pdf = client.get(f"/api/assets/{fs[0]['asset_id']}?download=true")
    assert pdf.content[:5] == b"%PDF-" and "attachment" in pdf.headers["content-disposition"]
    ok(client.patch(f"/api/products/{pid}", json={"meta": {"human_contribution": CONTRIB, "keywords": ["daily planner"]}}))
    for i in ok(client.get(f"/api/products/{pid}"))["images"]:
        ok(client.patch(f"/api/images/{i['id']}", json={"status": "approved"}))
    ok(client.post(f"/api/products/{pid}/listings/generate", json={"count": 1, "use_ai": False}))
    full = ok(client.get(f"/api/products/{pid}"))
    li = full["listings"][0]
    assert li["listing_type"] == "download" and not li["production_partner"] and not li["ai_disclosure"]
    assert ok(client.post(f"/api/listings/{li['id']}/approve", json={"acknowledge": True}))["status"] == "approved"
    b = ok(client.post(f"/api/products/{pid}/files/generate", json={"kind": "bundle"}))
    assert b[0]["asset"]["mime"] == "application/zip"
    assert db.get(Product, pid).business_model == "digital"


def test_budget_workbook_has_live_formulas(client, fx):
    from openpyxl import load_workbook
    pid = new_product(client, "template")
    f = ok(client.post(f"/api/products/{pid}/files/generate", json={"kind": "budget", "params": {"categories": ["=cmd()", "Food"]}}))[0]
    wb = load_workbook(io.BytesIO(client.get(f"/api/assets/{f['asset_id']}").content))
    assert wb["Jan"]["A11"].value == "cmd()" and str(wb["Jan"]["C12"].value).startswith("=SUMIF")


def test_svg_export_escapes(client, fx):
    pid = new_product(client, "invitation")
    d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
    v = ok(client.post(f"/api/designs/{d['id']}/typography", json={"text": "<script>alert(1)</script> & you"}))
    ok(client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": v["id"], "contribution": CONTRIB}))
    f = ok(client.post(f"/api/products/{pid}/files/generate", json={"kind": "svg"}))[0]
    r = client.get(f"/api/assets/{f['asset_id']}")
    assert b"<script>" not in r.content and "attachment" in r.headers["content-disposition"]


def test_illustrations_for_every_type(client, fx):
    for t in ("tshirt", "hoodie", "sweatshirt", "mug", "tote", "poster", "gift"):
        pid = new_product(client, t)
        d = ok(client.post(f"/api/products/{pid}/designs", json={"name": "Main"}))
        v = ok(client.post(f"/api/designs/{d['id']}/typography", json={"text": "Good Vibes", "layout": "stacked"}))
        ok(client.post(f"/api/designs/{d['id']}/decide", json={"status": "approved", "version_id": v["id"], "contribution": CONTRIB}))
        for kind, prm in (("illustration", {"color": "#112233"}), ("closeup", {}), ("flat", {})):
            i = ok(client.post(f"/api/products/{pid}/mockups", json={"kind": kind, "params": prm}))
            assert i["asset"]["width"] == 2000


def test_template_mockup_and_bad_quad(client, fx):
    pid = new_product(client)
    make_listing_ready(client, pid)
    t = ok(client.post("/api/mockup-templates", files={"file": ("t.png", png(1200, 1200, (240, 240, 240, 255)), "image/png")},
                       data={"rights_confirmed": "true"}))
    q = [[.3, .3], [.7, .32], [.7, .7], [.3, .68]]
    i = ok(client.post(f"/api/products/{pid}/mockups", json={"kind": "template_mockup", "params": {"template_asset_id": t["id"], "quad": q}}))
    assert i["kind"] == "template_mockup"
    r = client.post(f"/api/products/{pid}/mockups", json={"kind": "template_mockup", "params": {"template_asset_id": t["id"], "quad": [[0, 0]] * 4}})
    assert r.status_code == 400


def test_background_removal():
    from app.services import imaging
    im = Image.new("RGB", (400, 400), (255, 255, 255))
    im.paste((20, 60, 200), (120, 120, 280, 280))
    out = imaging.open_image(imaging.remove_background(imaging.to_png(im)))
    assert out.getpixel((5, 5))[3] == 0 and out.getpixel((200, 200)) == (20, 60, 200, 255)


def test_listing_field_rules(client, fx):
    li = make_listing_ready(client, new_product(client))["listings"][0]

    def codes(**k):
        return {f["code"] for f in ok(client.patch(f"/api/listings/{li['id']}", json=k))["validation"]}
    assert "title_length" in codes(title="x" * 141)
    assert "title_symbol" in codes(title="A & B & C mug for teachers")
    assert "title_chars" in codes(title="Cute mug 😀 teacher")
    assert {"tag_length", "tag_duplicate"} <= codes(tags=["a" * 21, "gift", "Gift"])
    assert "tag_chars" in codes(tags=["50% off!"])
    assert "tag_count" in codes(tags=[f"tag {i}" for i in range(14)])
    assert "personalization_text" in codes(personalization=[{"question_text": "x" * 46, "max_allowed_characters": 20}])


def test_daily_draft_limit(client, fx, db):
    from app.services import settings as S
    a = S.load(db, S.Automation)
    a.max_daily_drafts = 1
    S.save(db, a)
    db.commit()
    make_listing_ready(client, new_product(client))
    j = ok(client.post(f"/api/products/{new_product(client)}/listings/generate", json={"use_ai": False}))
    assert j["status"] == "failed" and "Daily draft" in j["message"]


def test_dashboard_and_pages_load_empty(client):
    for p in ("dashboard", "setup", "research", "opportunities", "products", "pipeline", "listings", "suppliers", "orders", "cases",
              "campaigns", "finance", "analyst", "automation", "audit", "jobs", "notifications", "ai", "ai/prompts", "ai/calls",
              "credentials", "settings", "operations", "shops", "users", "ip-terms", "product-types", "design-options", "mockup-templates",
              "finance/ledger", "finance/export", "research/documents"):
        r = client.get(f"/api/{p}")
        assert r.status_code == 200, (p, r.text)
