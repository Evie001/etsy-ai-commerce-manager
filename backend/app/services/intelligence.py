"""Opportunity Intelligence, the Command Center and the feature status registry.

Every field of an opportunity says what kind of information it is:
  observed     measured by a data source (with source and date)
  calculated   computed by the app from observed or entered figures (fees, margin)
  estimate     a rule of thumb or a derived figure, not a measurement
  hypothesis   written by AI or by rules; an idea to verify, not a fact
  missing      not known; shown as missing instead of guessed
"""
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Experiment, Opportunity, Product, Shop, utcnow
from . import business, capital, discovery, learning, lifecycle, opportunities
from . import settings as S
from . import workflow as W
from .catalog import get_type
from .platform import get_credential

# Typical effort by product type: a planning aid, labelled as an estimate everywhere it appears.
EFFORT = {"planner": ("Low", "2–4 hours", "The app builds the planner PDF"), "budget": ("Low", "2–4 hours", "The app builds the spreadsheet"),
          "template": ("Medium", "3–6 hours", "Artwork from ChatGPT plus the app's PDF, PNG and ZIP"),
          "invitation": ("Medium", "3–6 hours", "Artwork from ChatGPT plus the app's PDF and PNG"),
          "wall_art": ("Medium", "3–6 hours", "Print-size artwork from ChatGPT; the app packages the files")}
POD_EFFORT = ("Medium", "4–8 hours plus a sample", "Artwork, a supplier product and mockups; a sample is advised before selling")


def _f(value: Any, nature: str, source: str = "") -> dict[str, Any]:
    return {"value": value, "nature": "missing" if value in (None, "", []) else nature, "source": source}


def provenance(o: Opportunity) -> dict[str, str] | None:
    """Practice evidence is labelled next to each claim it supports. Real evidence keeps its own labels (evidence_level)."""
    if o.environment == "simulation" or any((e or {}).get("nature") == "simulated" for e in o.evidence or []):
        return {"kind": "practice", "label": "Practice sample data",
                "note": "These figures come from the practice workspace's sample or simulated data, not from a real market."}
    return None


def recommended(o: Opportunity) -> dict[str, str]:
    """A decision suggested by fixed rules. The owner always decides."""
    fails = [f for f in o.filters if f["status"] == "fail"]
    comps = {c["key"]: c for c in (o.scoring or {}).get("components", [])}
    demand_known = (comps.get("demand") or {}).get("value") is not None
    data_fail = [f for f in fails if f["name"] == "Minimum profitability" and ("cannot be calculated" in f["message"] or "derived from your target" in f["message"])]
    if o.data_expired:
        return {"decision": "insufficient", "why": "The licensed figures behind this idea were deleted. Fetch market data again."}
    if data_fail and len(fails) == len(data_fail):
        return {"decision": "insufficient", "why": "Price or cost data is missing, so profitability is unknown."}
    if fails:
        return {"decision": "reject", "why": "Fails a mandatory check: " + "; ".join(f["name"] for f in fails) + "."}
    if not demand_known:
        return {"decision": "insufficient", "why": "No demand evidence at all. Do not develop this on intuition alone."}
    if lifecycle.has_measured_demand(o) and (o.scoring or {}).get("confidence") in ("medium", "high"):
        return {"decision": "approve", "why": "Passes every check with measured Etsy demand. Approving starts development; nothing is published or spent."}
    if any(f["status"] == "review" for f in o.filters):
        return {"decision": "investigate", "why": "Passes the mandatory checks but some need a human look (see the risks)."}
    return {"decision": "investigate", "why": "Passes the checks, but demand rests on indirect signals only. Look closer before investing time."}


def against(o: Opportunity, c: dict[str, Any], need: dict[str, Any]) -> list[str]:
    out = [f"{f['name']}: {f['message']}" for f in o.filters if f["status"] in ("fail", "review")]
    comps = {x["key"]: x for x in (o.scoring or {}).get("components", [])}
    for key, text in (("demand", "No demand evidence"), ("competition", "Competition is unknown"), ("margin", "Margin is unknown")):
        if (comps.get(key) or {}).get("value") is None:
            out.append(text + ".")
    if c.get("evidence_level", "").startswith("Indirect"):
        out.append("Demand comes from Google, Pinterest or Wikipedia, not from Etsy searches.")
    if c.get("competition") == "high":
        out.append("Many competing listings for the main keyword.")
    if o.origin == "ai":
        out.append("Concept, audience and differentiation were written by AI and are untested.")
    if o.business_model != "digital" and need["per_order"]:
        out.append(f"Ties up about {need['per_order']} {need['currency']} per order before Etsy pays you.")
    out += [r for r in o.risks if isinstance(r, str)]
    return list(dict.fromkeys(out))[:10]


def detail(db: Session, o: Opportunity) -> dict[str, Any]:
    c = discovery.card(db, o)
    need = opportunities.working_capital(db, o)
    effort = EFFORT.get(o.product_type) or (POD_EFFORT if o.business_model != "digital" else ("Medium", "3–6 hours", "Digital product"))
    comps = {x["key"]: x for x in (o.scoring or {}).get("components", [])}
    made_by = "AI" if o.origin == "ai" else "rules" if o.origin == "rules" else "you"
    hyp = "hypothesis" if o.origin != "manual" else "entered"
    newest = max((e.get("retrieved_at") or "" for e in o.evidence), default="")
    age_h = None
    if newest:
        from datetime import datetime
        age_h = round((utcnow() - datetime.fromisoformat(newest)).total_seconds() / 3600, 1)
    ip = [f for f in o.filters if f["name"] in ("Intellectual property", "Etsy policy")]
    rec = recommended(o)
    return {
        **c,
        "lifecycle": lifecycle.view(lifecycle.opportunity_stage(o)),
        "fields": {
            "concept": _f(o.concept, hyp, f"Written by {made_by}"),
            "target_customer": _f(o.audience, hyp, f"Written by {made_by}"),
            "customer_problem": _f(o.inputs.get("problem"), hyp, f"Written by {made_by}"),
            "product_type": _f(get_type(o.product_type).label, "entered"),
            "demand": _f((comps.get("demand") or {}).get("evidence") if (comps.get("demand") or {}).get("value") is not None else None,
                         "observed", c["evidence_level"]),
            "competition": _f((comps.get("competition") or {}).get("evidence") if (comps.get("competition") or {}).get("value") is not None else None, "observed"),
            "complaints": _f(None, "missing", "No permitted source of customer reviews is connected; read reviews yourself on Etsy before approving."),
            "differentiation": _f(o.differentiation, hyp, f"Written by {made_by}"),
            "price": _f(c["price"], "observed" if c["price_from_market"] else "estimate", c["price_source"]),
            "costs": _f(c["cost"], "observed" if (o.inputs.get("cost_nature") == "observed" or o.business_model == "digital") else "estimate", c["cost_source"]),
            "fees": _f(c["fees"], "calculated", "Etsy fee rules in Finance"),
            "contribution": _f(c["profit"], "calculated", "Price minus fees, production and shipping"),
            "margin": _f(c["margin"], "calculated"),
            "difficulty": _f(effort[0], "estimate", effort[2]),
            "development_time": _f(effort[1], "estimate", "Typical for this product type, not measured"),
            "working_capital": _f(need["total"], "calculated", need["note"]),
            "legal": _f("; ".join(f"{f['name']}: {f['message']}" for f in ip), "calculated", "Automatic scan of listed terms and Etsy rules. Not legal advice."),
        },
        "working_capital": need,
        "sources": o.evidence,
        "freshness": {"newest": newest or None, "age_hours": age_h, "expired": o.data_expired},
        "confidence": {"level": (o.scoring or {}).get("confidence"), "coverage_percent": (o.scoring or {}).get("coverage_percent"),
                       "explain": "Share of the score backed by data. Computed from what was measured, not a probability of success."},
        "against": against(o, c, need),
        "recommended": rec, "provenance": provenance(o),
        "decided_by": o.decided_by or None, "decided_at": o.decided_at,
        "history": lifecycle.history(db, o.environment, o.id, 20),
    }


GROUPS = [("validated", ("new",)), ("investigating", ("saved",)), ("monitoring", ("monitoring",)),
          ("insufficient_evidence", ("insufficient",)), ("approved", ("approved",)), ("rejected", ("rejected",))]


def board(db: Session, env: str) -> dict[str, Any]:
    wf = W.latest(db, "discover", f"discover-{env}")
    rows = list(db.scalars(select(Opportunity).where(Opportunity.environment == env).order_by(Opportunity.eligible.desc(), Opportunity.score.desc()).limit(300)))
    items = []
    for o in rows:
        rec = recommended(o)
        fails = [f for f in o.filters if f["status"] == "fail"]
        comps = {c["key"]: c for c in (o.scoring or {}).get("components", [])}
        gap = next((c for k in ("demand", "competition", "margin") if (c := comps.get(k)) and c.get("value") is None), None)
        uncertainty = (f"{fails[0]['name']}: {fails[0]['message']}" if fails else gap["evidence"] if gap
                       else "Customer complaints and reviews are not collected yet")
        items.append({"id": o.id, "name": o.name, "type": get_type(o.product_type).label, "product_type": o.product_type, "business_model": o.business_model,
                      "audience": o.audience or None, "reason": (o.differentiation or o.concept or "")[:220] or None,
                      "reason_nature": "hypothesis" if o.origin != "manual" else "entered", "uncertainty": uncertainty,
                      "evidence_level": discovery.card(db, o)["evidence_level"],
                      "lifecycle": lifecycle.view(lifecycle.opportunity_stage(o)), "status": o.status, "eligible": o.eligible,
                      "score": float(o.score), "confidence": (o.scoring or {}).get("confidence"),
                      "margin": (o.economics or {}).get("margin_percent"), "profit": (o.economics or {}).get("contribution_profit"),
                      "currency": (o.economics or {}).get("currency"), "recommended": rec, "provenance": provenance(o), "created_at": o.created_at,
                      "failed": [f["name"] for f in o.filters if f["status"] == "fail"]})
    counts: dict[str, int] = {}
    for i in items:
        counts[i["lifecycle"]["key"]] = counts.get(i["lifecycle"]["key"], 0) + 1
    return {"workflow": W.view(wf), "conclusion": (wf.result.get("conclusion") if wf else None), "items": items, "counts": counts,
            "labels": {k: lifecycle.LABEL[k] for k in lifecycle.LABEL}, "freshness": discovery.freshness(db, env),
            "limitations": discovery.limitations(db, env), "policy": capital.position(db, env)["spendable"]}


# ---- feature status --------------------------------------------------------------------------------
STATUS_LABEL = {"functional": "Fully functional", "real_data": "Connected to real data", "mock_tested": "Tested with simulated responses only",
                "partial": "Partially implemented",
                "needs_setup": "Awaiting configuration", "in_development": "In development", "demo": "Practice data"}


def features(db: Session) -> list[dict[str, str]]:
    env = S.workspace(db)
    live = env == "live"
    etsy = db.scalar(select(Shop).where(Shop.environment == "live", Shop.status == "connected").limit(1)) is not None
    from .integrations import verification
    etsy_real = etsy and bool((verification(db, "etsy") or {}).get("last_ok_at"))  # a real read succeeded, not just configured
    printful = bool(get_credential(db, "printful") or get_credential(db, "printify"))
    from .ai import router
    ai = router.ai_on(db)
    pos = capital.position(db, env)

    def data(ok: bool) -> str:
        return "demo" if not live else ("real_data" if ok else "needs_setup")
    from ..models import StatementImport, TrafficPeriod
    real_statement = bool(db.scalar(select(StatementImport.id).where(StatementImport.environment == "live", StatementImport.status == "committed").limit(1)))
    real_traffic = bool(db.scalar(select(TrafficPeriod.id).where(TrafficPeriod.environment == "live").limit(1)))
    out = [
        ("command", "Home", "Capital position and budgets", data(pos["capital_status"] == "recorded"),
         "Practice workspace figures." if not live else "Record your capital deposit in Finance; until then the $100 is a plan." if pos["capital_status"] == "planned" else "From your ledger."),
        ("command", "Home", "Recommended next actions", "functional", "Rules over your own data."),
        ("opportunities", "Ideas", "One-click discovery with capital checks", "partial",
         "Free sources only; exact Etsy volumes need Alura. Customer complaints are not collected (no permitted source)."),
        ("opportunities", "Ideas", "Decisions and decision history", "functional", ""),
        ("opportunities", "Ideas", "Research Inbox and idea comparison", "functional",
         "Paste phrases, import CSV/XLSX or type observations; buyer quotes come from you. Weak or expired evidence never qualifies an idea silently."),
        ("studio", "Products", "Digital product files (PDF, spreadsheet, PNG, ZIP)", "functional", ""),
        ("studio", "Products", "Artwork", "partial", "Made by hand in ChatGPT from prepared prompts; the app checks and packages it."),
        ("studio", "Products", "Print-on-demand products", "mock_tested" if printful and live else "needs_setup" if live else "demo",
         "Needs a free Printful or Printify account." if not printful else "Supplier products and orders have only been tested with simulated responses."),
        ("listings", "Listings", "Listing preparation, checks and preview", "functional", ""),
        ("listings", "Listings", "Publishing to Etsy", "mock_tested" if etsy and live else "needs_setup" if live else "demo",
         "Connect the shop in Settings. Publishing always needs your confirmation and fits the listing budget." if not etsy
         else "Tested only with simulated Etsy responses; never run against a real shop. Always needs your confirmation."),
        ("finance", "Money", "Statement import and profit per listing", "demo" if not live else "real_data" if real_statement else "needs_setup",
         "Works without an API key (My shop data). Checked with fixtures and practice runs." if not real_statement
         else "From your real Etsy statement."),
        ("finance", "Money", "Order and ledger sync from Etsy", data(etsy_real) if etsy_real or not etsy else "mock_tested",
         "Optional: needs read-only Etsy access." if not etsy else "" if etsy_real else "Shop connected; no real read verified yet."),
        ("finance", "Money", "Scenarios and break-even", "functional", "Assumptions you choose, never shown as actual results."),
        ("finance", "Money", "Cash-flow projection", "functional", "A projection from the last 30 days, labelled as such."),
        ("growth", "Marketing", "Organic post writing and calendar", "functional" if ai else "partial", "" if ai else "Without local AI the posts come from templates."),
        ("growth", "Marketing", "Channel performance", "in_development", "No social network statistics are connected."),
        ("performance", "Results", "Weekly review and recommendations", "demo" if not live else "real_data" if real_traffic else "needs_setup",
         "From the Shop Manager figures you enter for a period; impressions only when Etsy shows them. Advice only."),
        ("performance", "Results", "Experiments", "functional", ""),
        ("settings", "Settings", "Local AI", "functional" if ai else "needs_setup", "" if ai else "Start Ollama with a model to enable AI writing."),
    ]
    return [{"section": s, "section_label": sl, "label": label, "status": st, "status_label": STATUS_LABEL[st], "detail": d}
            for s, sl, label, st, d in out]


# ---- command center --------------------------------------------------------------------------------
def product_item(db: Session, p: Product) -> dict[str, Any]:
    """The product's own picture (same rule as the product list) and the first thing its checks say is missing."""
    from ..models import ProductImage
    from . import launch, studio
    imgs = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id).order_by(ProductImage.rank, ProductImage.created_at)))
    v = studio.approved_version(db, p)
    image = next((i.asset_id for i in imgs if i.status == "approved"), None) or (v.asset_id if v else None) or (imgs[0].asset_id if imgs else None)
    first = None
    try:
        first = next((i for i in launch.readiness(db, p)["items"] if i["status"] in ("action", "blocked")), None)
    except Exception:  # an incomplete product must not break the home page
        first = None
    # The most specific next action the checks support; otherwise the accurate general one.
    key = (first or {}).get("key")
    action = ({"artwork": ("Add artwork", "upload"), "images": ("Add pictures", "upload"), "files": ("Add the download file", "upload"),
               "listing": ("Write the listing", "info"), "profit": ("Fix the price", "publish"), "contribution": ("Review and confirm", "publish")}
              .get(key) or ("Continue product", None))
    return {"type": "product", "id": p.id, "name": p.name, "product_type": p.product_type, "type_label": get_type(p.product_type).label,
            "stage": lifecycle.view(lifecycle.product_stage(p)), "image": image, "image_status": "approved" if image and any(i.status == "approved" and i.asset_id == image for i in imgs) else ("draft" if image else None),
            "missing": first["message"] if first else None, "missing_label": first["label"] if first else None,
            "action": action[0], "href": f"/products/{p.id}" + (f"?tab={action[1]}" if action[1] else "")}


def command(db: Session) -> dict[str, Any]:
    env = S.workspace(db)
    pos = capital.position(db, env)
    perf = learning.overview(db, env)
    prods = list(db.scalars(select(Product).where(Product.environment == env, ~Product.archived)))
    stages: dict[str, list[Product]] = {}
    for p in prods:
        stages.setdefault(lifecycle.product_stage(p), []).append(p)
    opps = list(db.scalars(select(Opportunity).where(Opportunity.environment == env, Opportunity.status.in_(("new", "saved")), ~Opportunity.data_expired)))
    validated = [o for o in opps if lifecycle.opportunity_stage(o) == "validated"]
    eligible = [o for o in opps if o.eligible]
    actions: list[dict[str, Any]] = []

    def act(kind: str, title: str, why: str, button: str, href: str, urgent: bool = False, prov: dict | None = None, item: dict | None = None):
        actions.append({"kind": kind, "title": title, "why": why, "button": button, "href": href, "urgent": urgent, "provenance": prov, "item": item})
    from . import guide
    for s in guide.next_steps(db):  # operational items: orders, unknown outcomes, messages, exchange rate
        if s["kind"] in ("check", "orders", "messages"):
            act(s["kind"], s["title"], s["why"], s["button"], s["href"], s["urgent"])
    if any(a["level"] == "bad" for a in pos["alerts"]):
        act("capital", "Preserve capital", next(a["text"] for a in pos["alerts"] if a["level"] == "bad"), "Review finances", "/finance", True)
    for p in stages.get("ready_to_publish", [])[:2]:
        act("publish", f"“{p.name}” is ready to review", "Its checks pass. Publishing costs the listing fee and only happens after you confirm.",
            "Review listing", f"/products/{p.id}?tab=publish", item=product_item(db, p))
    for p in stages.get("quality_review", [])[:2]:
        act("quality", f"Check “{p.name}” before it goes live", "A few checks still need you, or the listing needs your approval.", "Open checks",
            f"/products/{p.id}?tab=publish", item=product_item(db, p))
    for r in perf["products"]:
        rec = r["recommendation"] or {}
        if rec.get("action") in ("improve", "reprice", "pause", "discontinue"):
            act("improve", f"{rec['label']}: “{r['name']}”", f"{rec['reason']} ({rec['basis']})", "See evidence", "/performance")
        elif rec.get("action") == "expand":
            act("expand", f"Expand a profitable product: “{r['name']}”", f"{rec['reason']} ({rec['basis']})", "See evidence", "/performance")
    for p in stages.get("in_development", [])[:2]:
        it = product_item(db, p)
        act("develop", f"Finish “{p.name}”", "Files, pictures or the listing are not finished yet.", it["action"], it["href"], item=it)
    if validated:
        o = validated[0]
        act("opportunity", f"Look at a promising idea: “{o.name}”", "Passes every check with measured demand. Read the evidence and the risks before deciding.",
            "Open idea", f"/opportunities?open={o.id}", prov=provenance(o), item={"type": "idea", "product_type": o.product_type, "image": None, "missing": None})
    elif eligible:
        act("opportunity", f"{len(eligible)} ideas pass the checks on indirect signals", "Worth a closer look before any work starts.", "Review ideas", "/opportunities",
            prov=provenance(eligible[0]))
    elif not stages.get("in_development") and not stages.get("ready_to_publish"):
        act("preserve", "No strong idea right now", "Nothing open meets your criteria, so keeping your money is the right move. Look again when new market data arrives.",
            "Find an idea", "/opportunities")
    if business.development(db):
        actions.append({"kind": "check", "title": "Work through what is left before launch",
                        "why": "Nothing real can be published, ordered or charged until these checks pass and you switch on Commercial Mode.",
                        "button": "See what is left", "href": "/readiness", "urgent": False, "provenance": None, "item": None})
    wf = W.latest(db, "discover", f"discover-{env}")
    oc = capital.orders_count(db, env)
    running = db.scalar(select(func.count()).select_from(Experiment).where(Experiment.environment == env, Experiment.status == "running")) or 0
    alerts = list(pos["alerts"])
    a = S.load(db, S.Automation)
    if a.emergency_stop:
        alerts.insert(0, {"level": "bad", "text": "Emergency stop is active: nothing runs until you resume."})
    from . import costs
    if not costs.free_mode(db):
        alerts.append({"level": "warn", "text": "Free Mode is off: paid services may run within your budgets."})
    return {
        "environment": env, "mode": business.mode(db), "position": pos, "capital_series": capital.series(db, env, 90),
        "products": {"active": len(stages.get("published", [])), "in_development": len(stages.get("in_development", [])),
                     "quality_review": len(stages.get("quality_review", [])), "ready": len(stages.get("ready_to_publish", [])),
                     "paused": len(stages.get("paused", []))},
        "orders": oc, "experiments": {"running": running}, "opportunities": {"validated": len(validated), "passing": len(eligible), "open": len(opps)},
        "alerts": alerts, "actions": actions[:8], "discover": W.view(wf),
        "conclusion": wf.result.get("conclusion") if wf else None, "updated_at": utcnow(),
        "learning": perf["summary"], "recent_decisions": lifecycle.history(db, env, limit=5),
        "since": (utcnow() - timedelta(days=89)).date().isoformat(),
    }
