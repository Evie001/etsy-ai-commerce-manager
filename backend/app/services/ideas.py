"""Ideas for a specific buyer, the evidence around each, and why one deserves the owner's time.

An idea is an Opportunity (the existing scoring, gates and decision workflow apply unchanged). This module adds:
  * candidates from a pasted list of phrases, for one buyer and product type
  * the evidence around an idea: every observation for its phrases, graded (evidence.grade), with a stance
    (supports, conflicts, context) chosen by plain rules or by the owner, and the buyer notes for the same phrases
  * what is missing before a decision would be well founded
  * the evidence-quality gate: weak evidence (none, only estimates, only signals outside Etsy, practice data, too old)
    needs an explicit acknowledgement to approve; expired figures block approval
  * a side-by-side comparison and a snapshot stored with every decision, so it can be understood later
"""
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import CustomerNeed, IdeaEvidence, Observation, Opportunity, utcnow
from . import evidence, research
from . import settings as S
from .catalog import TYPES, get_type

STANCE_LABEL = {"supports": "Supports", "conflicts": "Speaks against", "context": "Context only", "ignored": "Not relevant"}


def create_candidates(db: Session, env: str, *, buyer: str, problem: str, product_type: str, phrases: list[str], actor: str) -> list[Opportunity]:
    from . import opportunities
    if product_type not in TYPES:
        raise AppError("bad_type", "Choose a product type")
    if len(buyer.strip()) < 3:
        raise AppError("buyer_required", "Say who the buyer is (for example: new primary school teachers)")
    clean = list(dict.fromkeys(p for x in phrases if (p := research.norm_kw(x))))
    if not clean:
        raise AppError("no_phrases", "Paste at least one phrase, one per line")
    if len(clean) > 10:
        raise AppError("too_many", "Paste at most 10 phrases at a time, so each can be checked")
    t = get_type(product_type)
    out = []
    for ph in clean:
        twin = opportunities.find_twin(db, env, t.key, [ph])
        if twin is not None:
            out.append(twin)
            continue
        o = Opportunity(environment=env, name=f"{ph[:1].upper()}{ph[1:]}"[:200], business_model=t.model, product_type=t.key, category=t.etsy_category,
                        audience=buyer.strip()[:400], keywords=[ph], concept=f"{t.label} for {buyer.strip()}" + (f": {problem.strip()}" if problem.strip() else ""),
                        differentiation="", risks=[], origin="manual",
                        inputs={"problem": problem.strip()[:400], "created_from": "Research Inbox (pasted phrases)", "created_by": actor})
        db.add(o)
        db.flush()
        out.append(opportunities.evaluate(db, o))
    return out


def _obs_for(db: Session, env: str, kws: list[str], extra_ids: list[str]) -> list[Observation]:
    st = select(Observation).where(Observation.environment == env, Observation.period == "",
                                   or_(Observation.keyword.in_(kws), Observation.id.in_(extra_ids or ["-"])))
    return list(db.scalars(st.order_by(Observation.retrieved_at.desc()).limit(200)))


def auto_stance(g: dict[str, Any], o: Opportunity) -> tuple[str, str]:
    m, v = g["metric"], Decimal(g["value"])
    if g["directness"] == "general_trend":
        return "context", "Interest outside Etsy: not proof that anyone buys"
    if g["directness"] == "unknown":
        return "context", "Practice or unclassified data"
    if m == "search_volume":
        return ("supports", f"{v:.0f} searches a month") if v >= 100 else ("conflicts", f"Only {v:.0f} searches a month")
    if m == "competition_listings":
        return ("supports", f"{v:.0f} competing listings: room to stand out") if v < 5000 else \
            ("conflicts", f"{v:.0f} competing listings: crowded") if v > 50000 else ("context", f"{v:.0f} competing listings")
    if m in ("price_median", "price_average"):
        margin = (o.economics or {}).get("margin_percent")
        if margin is not None and not o.inputs.get("price_circular"):
            return "context", f"Sellers ask about {v:.2f} {g['unit']}; your margin at that price is {margin}%"
        return "context", f"Sellers ask about {v:.2f} {g['unit']} (asking prices, not paid prices)"
    if m == "sales_estimate":
        return ("supports", f"About {v:.0f} sales a month (estimate)") if v > 0 else ("conflicts", "No sales estimated")
    return "context", ""


def evidence_for(db: Session, o: Opportunity) -> dict[str, Any]:
    env = o.environment
    kws = [research.norm_kw(k) for k in o.keywords]
    links = list(db.scalars(select(IdeaEvidence).where(IdeaEvidence.opportunity_id == o.id)))
    by_obs = {x.observation_id: x for x in links if x.observation_id}
    by_need = {x.need_id: x for x in links if x.need_id}
    targets = S.load(db, S.Preferences).target_countries
    now = utcnow()
    items = []
    for ob in _obs_for(db, env, kws, list(by_obs)):
        g = evidence.grade(ob, targets)
        expired = ob.expires_at is not None and ob.expires_at <= now
        stance, why = auto_stance(g, o)
        link = by_obs.get(ob.id)
        items.append(g | {"type": "figure", "expired": expired, "observed_on": ob.observed_on or ob.retrieved_at.date(),
                          "stance": link.stance if link else stance, "why": link.note if link and link.note else why, "chosen_by_you": bool(link),
                          "link_id": link.id if link else None})
    for x in links:  # figures that were deleted after a decision: the snapshot keeps what was seen
        if x.observation_id is None and x.snapshot.get("metric"):
            items.append(x.snapshot | {"type": "figure", "expired": True, "stance": x.stance, "why": x.note or "This figure has since expired and was deleted",
                                       "chosen_by_you": True, "link_id": x.id, "deleted": True})
    needs = list(db.scalars(select(CustomerNeed).where(CustomerNeed.environment == env, or_(CustomerNeed.topic.in_(kws), CustomerNeed.id.in_(list(by_need) or ["-"])))))
    notes = []
    for n in needs:
        link = by_need.get(n.id)
        kind = {"hypothesis": "Your hypothesis", "complaint": "Buyer complaint", "request": "Buyer need", "unmet": "Unmet need", "observation": "Observation"}.get(n.kind, n.kind)
        auto = "context" if n.kind in ("hypothesis", "observation") else "supports"
        notes.append({"type": "note", "id": n.id, "kind": n.kind, "kind_label": kind, "text": n.need, "quote": n.quote, "source": n.source,
                      "observed_on": n.collected_on, "stance": link.stance if link else auto, "chosen_by_you": bool(link), "link_id": link.id if link else None,
                      "why": "Your own belief, to test" if n.kind == "hypothesis" else "A buyer problem in their own words"})
    disagree = evidence.conflicts(db, env, kws)
    live = [i for i in items if not i["expired"] and i["stance"] != "ignored"]
    return {"figures": items, "notes": notes, "disagreements": disagree,
            "supports": [i for i in live + notes if i["stance"] == "supports"], "conflicts": [i for i in live + notes if i["stance"] == "conflicts"]
            + [{"type": "disagreement", "why": d["message"]} for d in disagree],
            "context": [i for i in live + notes if i["stance"] == "context"], "expired": [i for i in items if i["expired"]],
            "kinds": {k: sum(1 for i in live if i["directness"] == k) for k in evidence.LABEL}, "missing": missing(o, live, notes),
            "gate": gate(db, o, items)}


def missing(o: Opportunity, live: list[dict], notes: list[dict]) -> list[str]:
    have = {(i["metric"], i["directness"]) for i in live}
    metrics = {m for m, _ in have}
    out = []
    if ("search_volume", "direct_marketplace") not in have:
        out.append("A measured Etsy search count (Etsy Marketplace Insights or the search bar suggestions) for the main phrase"
                   + ("; you only have a third-party estimate" if "search_volume" in metrics else ""))
    if "competition_listings" not in metrics:
        out.append("How many listings compete: search the phrase on Etsy and note the number of results")
    if not metrics & {"price_median", "price_average"} and not o.inputs.get("price") or o.inputs.get("price_circular"):
        out.append("What sellers ask: note the asking prices of a few listings on the first results page (stored as their median)")
    if o.business_model != "digital" and o.inputs.get("production_cost") is None:
        out.append("The production and shipping cost from a supplier")
    if not any(n["kind"] in ("complaint", "request", "unmet") for n in notes):
        out.append("A buyer problem in buyers' own words (reviews of similar products, questions in forums)")
    if any(not i["fresh"] for i in live):
        out.append("Fresh figures: some are older than they should be for a decision")
    return out


def gate(db: Session, o: Opportunity, items: list[dict] | None = None) -> dict[str, Any]:
    """pass: demand measured on Etsy and fresh. review: weak; approval needs your explicit acknowledgement. fail: the
    figures were deleted (licence limit) and nothing else supports demand."""
    if items is None:
        targets = S.load(db, S.Preferences).target_countries
        now = utcnow()
        items = [evidence.grade(ob, targets) | {"expired": ob.expires_at is not None and ob.expires_at <= now}
                 for ob in _obs_for(db, o.environment, [research.norm_kw(k) for k in o.keywords], [])]
    demand = [i for i in items if i["metric"] in ("search_volume", "sales_estimate") and not i.get("deleted")]
    alive = [i for i in demand if not i["expired"]]
    direct_fresh = [i for i in alive if i["directness"] == "direct_marketplace" and i["fresh"] and i["metric"] == "search_volume"]
    reasons = []
    if (demand and not alive) or (o.data_expired and not alive):
        return {"status": "fail", "label": "Expired evidence", "reasons": ["The demand figures behind this idea have expired and were deleted. Collect or import them again."],
                "message": "The demand figures behind this idea have expired. Collect or import them again before approving."}
    if direct_fresh:
        return {"status": "pass", "label": "Measured on Etsy", "reasons": [], "message": f"Demand measured on Etsy ({direct_fresh[0]['source']}), {direct_fresh[0]['age_days']} days old."}
    if not alive:
        reasons.append("No demand evidence at all")
    else:
        kinds = {i["directness"] for i in alive}
        if "direct_marketplace" in kinds:
            reasons.append("The Etsy search figures are too old: " + ", ".join(f"{i['age_days']} days" for i in alive if i["directness"] == "direct_marketplace"))
        if kinds <= {"third_party_estimate", "unknown", "general_trend"} and "third_party_estimate" in kinds:
            reasons.append("Demand rests on a third-party estimate, not on a figure measured by Etsy")
        if kinds <= {"general_trend"}:
            reasons.append("Demand rests only on signals outside Etsy (interest, not purchases)")
        if "unknown" in kinds and not kinds - {"unknown"}:
            reasons.append("The figures are practice data or of unknown origin")
    return {"status": "review", "label": "Weak evidence", "reasons": reasons,
            "message": "Weak evidence: " + "; ".join(reasons) + ". Approving needs your explicit acknowledgement."}


def snapshot(db: Session, o: Opportunity) -> dict[str, Any]:
    """What the owner saw when deciding, kept with the decision."""
    e = evidence_for(db, o)

    def short(i: dict) -> dict:
        if i.get("type") == "note":
            return {"type": "note", "kind": i["kind_label"], "text": i["text"][:300], "source": i["source"], "date": i["observed_on"]}
        if i.get("type") == "disagreement":
            return {"type": "disagreement", "text": i["why"]}
        return {"type": "figure", "phrase": i["keyword"], "metric": i["metric"], "value": i["value"], "unit": i["unit"], "kind": i["directness_label"],
                "source": i["source"], "date": i["observed_on"], "age_days": i["age_days"], "why": i["why"]}
    return {"supports": [short(i) for i in e["supports"][:12]], "conflicts": [short(i) for i in e["conflicts"][:12]],
            "missing": e["missing"], "gate": e["gate"], "expired": len(e["expired"]),
            "economics": {k: (o.economics or {}).get(k) for k in ("currency", "revenue", "contribution_profit", "margin_percent")},
            "price": o.inputs.get("price"), "price_source": o.inputs.get("price_source"), "buyer": o.audience, "problem": o.inputs.get("problem")}


def link(db: Session, o: Opportunity, *, observation_id: str | None, need_id: str | None, stance: str, note: str, actor: str) -> IdeaEvidence:
    if stance not in STANCE_LABEL:
        raise AppError("bad_stance", "Choose supports, speaks against, context or not relevant")
    snap: dict[str, Any] = {}
    if observation_id:
        ob = db.get(Observation, observation_id)
        if ob is None or ob.environment != o.environment:
            raise AppError("bad_evidence", "That figure is not in this workspace")
        g = evidence.grade(ob, S.load(db, S.Preferences).target_countries)
        snap = {k: g[k] for k in ("keyword", "metric", "value", "unit", "source", "directness", "directness_label", "reliability", "age_days", "fresh", "use")} | {
            "observed_on": (ob.observed_on or ob.retrieved_at.date()).isoformat()}
    elif need_id:
        n = db.get(CustomerNeed, need_id)
        if n is None or n.environment != o.environment:
            raise AppError("bad_evidence", "That note is not in this workspace")
        snap = {"text": n.need, "kind": n.kind, "source": n.source}
    else:
        raise AppError("bad_evidence", "Choose a figure or a note")
    x = db.scalar(select(IdeaEvidence).where(IdeaEvidence.opportunity_id == o.id, IdeaEvidence.observation_id == observation_id if observation_id
                                             else IdeaEvidence.need_id == need_id))
    if x is None:
        x = IdeaEvidence(environment=o.environment, opportunity_id=o.id, observation_id=observation_id, need_id=need_id)
        db.add(x)
    x.stance, x.note, x.snapshot, x.actor = stance, note.strip()[:1000], snap, actor
    db.flush()
    return x


def compare(db: Session, ids: list[str]) -> dict[str, Any]:
    from . import intelligence
    if not 2 <= len(ids) <= 4:
        raise AppError("pick_two", "Choose two to four ideas to compare")
    env = S.workspace(db)
    out = []
    for i in ids:
        o = db.get(Opportunity, i)
        if o is None or o.environment != env:
            raise AppError("bad_idea", "One of these ideas is not in this workspace")
        e = evidence_for(db, o)
        comps = {c["key"]: c for c in (o.scoring or {}).get("components", [])}
        out.append({"id": o.id, "name": o.name, "buyer": o.audience, "problem": o.inputs.get("problem"), "phrases": o.keywords, "product_type": get_type(o.product_type).label,
                    "status": o.status, "score": o.score, "coverage": (o.scoring or {}).get("coverage_percent"), "confidence": (o.scoring or {}).get("confidence"),
                    "demand": (comps.get("demand") or {}).get("evidence"), "competition": (comps.get("competition") or {}).get("evidence"),
                    "price": o.inputs.get("price"), "price_source": o.inputs.get("price_source"), "margin": (o.economics or {}).get("margin_percent"),
                    "profit": (o.economics or {}).get("contribution_profit"), "currency": (o.economics or {}).get("currency"),
                    "gates": o.filters, "evidence_gate": e["gate"], "supports": e["supports"], "conflicts": e["conflicts"], "missing": e["missing"],
                    "kinds": e["kinds"], "expired": len(e["expired"]), "recommended": intelligence.recommended(o)})
    best = sorted(out, key=lambda x: ({"pass": 0, "review": 1, "fail": 2}[x["evidence_gate"]["status"]],
                                      sum(f["status"] == "fail" for f in x["gates"]), -float(x["score"] or 0)))[0]
    return {"ideas": out, "leader": {"id": best["id"], "why": _why(best, out)},
            "explain": "Ideas are compared on the same evidence rules. The leader is the one with the strongest evidence and fewest failed checks; it is a suggestion, you decide."}


def _why(best: dict, all_: list[dict]) -> str:
    parts = [f"evidence: {best['evidence_gate']['label'].lower()}"]
    fails = sum(f["status"] == "fail" for f in best["gates"])
    parts.append("passes every mandatory check" if not fails else f"{fails} failed check(s)")
    parts.append(f"score {best['score']} with {best['coverage']}% of the score backed by data")
    if best["missing"]:
        parts.append(f"still missing: {best['missing'][0].split(':')[0].lower()}")
    return "; ".join(parts)

