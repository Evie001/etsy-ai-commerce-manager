"""Opportunity generation, scoring and the approval workflow.

Scoring is deterministic. A component with no evidence contributes 0 and is listed as missing, so an idea can never
rank highly because nothing is known about it.
"""
import math
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError, Blocked
from ..models import Observation, Opportunity, Product, SupplierItem, new_id, utcnow
from . import compliance, finance, research
from . import settings as S
from .ai import router
from .catalog import TYPES, get_type
from .platform import audit

D = Decimal
ROUND = D("0.01")
GENERIC = {"gift", "gifts", "for", "the", "a", "and", "with", "custom", "personalized", "cute"}


def _clamp(x: float) -> float:
    return max(0.0, min(100.0, x))


class Component(BaseModel):
    key: str
    weight: int
    value: float | None
    evidence: str
    nature: str
    confidence: str
    observation_ids: list[str] = []


def best_supplier(db: Session, env: str, product_type: str, countries: list[str]) -> SupplierItem | None:
    items = compare_suppliers(db, env, product_type, countries)
    return db.get(SupplierItem, items[0]["id"]) if items and items[0]["landed_cost"] is not None else None


def compare_suppliers(db: Session, env: str, product_type: str, countries: list[str]) -> list[dict[str, Any]]:
    """Rank offers by landed cost, stock, delivery time and documented reliability. Unknowns are shown, not guessed."""
    rows = [r for r in db.scalars(select(SupplierItem).where(SupplierItem.environment == env,
                                                             SupplierItem.product_type == product_type))]
    g = S.load(db, S.General)

    def cost(r: SupplierItem) -> Decimal | None:
        if r.production_cost is None or r.shipping_cost is None:
            return None
        try:
            return finance.convert(db, r.production_cost + r.shipping_cost, r.currency, g.listing_currency)
        except AppError:
            return None
    costs = {r.id: cost(r) for r in rows}
    known = [c for c in costs.values() if c is not None]
    lo, hi = (min(known), max(known)) if known else (D(0), D(0))
    out = []
    for r in rows:
        c = costs[r.id]
        parts = {
            "cost": float(100 if hi == lo else (hi - c) / (hi - lo) * 100) if c is not None else None,
            "availability": None if r.in_stock is None else (100.0 if r.in_stock else 0.0),
            "delivery": _clamp(100 - (r.delivery_days_max - 3) * 5) if r.delivery_days_max else None,
            "reliability": float(r.reliability) if r.reliability is not None else None,
            "region": (100.0 if not r.regions or "WORLDWIDE" in r.regions or set(countries) <= set(r.regions)
                       else 50.0 if set(countries) & set(r.regions) else 0.0) if countries and r.regions else None}
        w = {"cost": 40, "availability": 20, "delivery": 15, "reliability": 15, "region": 10}
        score = sum(w[k] * (v or 0) for k, v in parts.items()) / 100
        if r.in_stock is False:
            score = 0
        out.append({"id": r.id, "provider": r.provider, "print_provider": r.print_provider, "title": r.title,
                    "variant": r.variant, "production_cost": r.production_cost, "shipping_cost": r.shipping_cost,
                    "currency": r.currency, "landed_cost": c.quantize(ROUND) if c is not None else None,
                    "landed_currency": g.listing_currency, "delivery_days_min": r.delivery_days_min,
                    "delivery_days_max": r.delivery_days_max, "in_stock": r.in_stock, "reliability": r.reliability,
                    "reliability_source": r.reliability_source, "regions": r.regions, "nature": r.nature,
                    "source": r.source, "retrieved_at": r.retrieved_at, "score": round(score, 1), "parts": parts,
                    "unknown": [k for k, v in parts.items() if v is None]})
    return sorted(out, key=lambda x: (-x["score"], x["landed_cost"] or D("1e9")))


# ---- scoring -------------------------------------------------------------------------------------
def _best_obs(db: Session, env: str, keywords: list[str], metric: str, pick) -> Observation | None:
    obs = [o for k in keywords if (o := research.latest(db, env, k, metric))]
    return pick(obs, key=lambda o: o.value) if obs else None


def evaluate(db: Session, o: Opportunity) -> Opportunity:
    sc, pref, g = S.load(db, S.Scoring), S.load(db, S.Preferences), S.load(db, S.General)
    env, kws = o.environment, [research.norm_kw(k) for k in o.keywords]
    comps: list[Component] = []
    inputs = dict(o.inputs)
    if inputs.pop("price_auto", False):  # derived earlier: derive again from current data
        for k in ("price", "price_source", "price_nature", "price_circular"):
            inputs.pop(k, None)

    # --- inputs & economics
    digital = o.business_model == "digital"
    sup = None
    if not digital:
        sup = best_supplier(db, env, o.product_type, pref.target_countries)
        if sup and inputs.get("cost_source") in (None, "", "supplier"):
            inputs |= {"production_cost": str(finance.convert(db, sup.production_cost, sup.currency, g.listing_currency)),
                       "shipping_cost": str(finance.convert(db, sup.shipping_cost, sup.currency, g.listing_currency)),
                       "cost_source": "supplier", "cost_nature": sup.nature,
                       "cost_detail": f"{sup.provider} {sup.print_provider} {sup.title} {sup.variant}".strip()}
            o.supplier = sup.provider
    price_obs = _best_obs(db, env, kws, "price_median", max)
    if not inputs.get("price") and price_obs and price_obs.unit in finance.CURRENCIES:
        inputs |= {"price": str(finance.convert(db, price_obs.value, price_obs.unit, g.listing_currency).quantize(ROUND)),
                   "price_source": f"Median observed price ({price_obs.source_detail})", "price_nature": "estimated",
                   "price_auto": True}
    o.economics = {}
    have_cost = digital or (inputs.get("production_cost") is not None and inputs.get("shipping_cost") is not None)
    econ_error = ""
    if have_cost:
        e = finance.Economics(
            currency=g.listing_currency, price=D(inputs.get("price") or 0), shipping_charged=D(inputs.get("shipping_charged") or 0),
            production_cost=D(inputs.get("production_cost") or 0), shipping_cost=D(inputs.get("shipping_cost") or 0),
            ad_cost_percent=pref.expected_ad_cost_percent,
            cost_nature="actual" if inputs.get("cost_nature") == "observed" else inputs.get("cost_nature") or "estimated")
        try:
            if not inputs.get("price") and (p := finance.price_for_margin(db, e, sc.target_margin_percent)):
                inputs |= {"price": str(p), "price_nature": "estimated",
                           "price_source": f"Price needed for a {sc.target_margin_percent}% margin (not a market price)", "price_auto": True,
                           "price_circular": True}
                e = e.model_copy(update={"price": p})
            if e.price > 0:
                def plain(d: dict) -> dict:
                    return {k: str(v) if isinstance(v, Decimal) else v for k, v in d.items()}
                r = finance.compute(db, e)
                # Assigned once, complete: later in-place changes to a JSON column would not be saved.
                o.economics = plain({**r, "fees": [plain(f) for f in r["fees"]]})
        except AppError as err:
            econ_error = err.message
    o.inputs = inputs

    # --- components
    def add(key, value, evidence, nature="", confidence="", ids=()):
        comps.append(Component(key=key, weight=getattr(sc, key), value=None if value is None else round(value, 1),
                               evidence=evidence, nature=nature, confidence=confidence, observation_ids=list(ids)))
    vol = _best_obs(db, env, kws, "search_volume", max)
    tr = next(((k, s) for k in kws if (s := research.trend_series(db, env, k))), None)
    if vol:
        v = _clamp(100 * math.log10(float(vol.value) + 1) / math.log10(sc.demand_volume_cap + 1))
        ev, mom = f"{vol.value:.0f} searches/month for “{vol.keyword}” ({vol.source_detail})", None
        if tr and (mom := research.momentum(tr[1])) is not None:
            v = _clamp(v + max(-10, min(10, mom / 5)))
            ev += f"; trend {mom:+.0f}% quarter on quarter"
        add("demand", v, ev, vol.nature, vol.confidence, [vol.id])
    elif tr:
        add("demand", _clamp(sum(x for _, x in tr[1][-13:]) / len(tr[1][-13:])) * 0.6,
            f"Relative interest only for “{tr[0]}” (no volume data, capped at 60)", "observed", "low")
    else:
        add("demand", None, "No search volume or trend data imported for these keywords")
    comp = _best_obs(db, env, kws, "competition_listings", min)
    if comp:
        add("competition", _clamp(100 - 100 * math.log10(float(comp.value) + 1) / math.log10(sc.competition_listing_cap + 1)),
            f"{comp.value:.0f} competing listings for “{comp.keyword}” ({comp.source_detail})", comp.nature,
            comp.confidence, [comp.id])
    else:
        add("competition", None, "No competition data for these keywords")
    # A price solved from the target margin proves nothing about profitability, so it earns no score and opens no gate.
    circular = bool(o.inputs.get("price_circular"))
    margin = D(o.economics["margin_percent"]) if o.economics and not circular else None
    if circular:
        add("margin", None, "No market price and no price from you; the price shown is only what your target would require")
    elif margin is not None:
        add("margin", _clamp(float(margin / sc.target_margin_percent * 100)),
            f"{margin}% contribution margin at {o.economics['currency']} {inputs.get('price')}",
            "estimated", "medium" if o.economics.get("cost_nature") == "actual" else "low")
    else:
        add("margin", None, econ_error or "Production and shipping costs are unknown")
    dr = inputs.get("differentiation_rating")
    add("differentiation", None if dr is None else _clamp(float(dr)),
        "Rating by " + ("AI (an opinion, not data)" if o.origin == "ai" else "you") if dr is not None else "Not rated",
        "estimated", "low")
    if digital:
        add("reliability", 100, "Digital delivery by Etsy; no physical fulfilment", "observed", "high")
    elif sup and sup.reliability is not None:
        add("reliability", float(sup.reliability), f"{sup.provider}: {sup.reliability_source}", "observed", "medium")
    else:
        add("reliability", None, "No documented supplier reliability figure")
    season = research.seasonality(tr[1]) if tr else None
    if season:
        add("seasonality", _clamp(100 - season["variation"] * 125),
            f"Month-to-month variation {season['variation']:.2f}, peak in month {season['peak_month']}", "observed", "medium")
    else:
        add("seasonality", None, "Needs about a year of trend data")
    total = sum(c.weight * (c.value or 0) for c in comps) / 100
    covered = sum(c.weight for c in comps if c.value is not None)
    o.score = D(str(round(total, 2)))
    natures = {c.nature for c in comps if c.value is not None}
    o.scoring = {"components": [c.model_dump() for c in comps], "coverage_percent": covered,
                 "upper_bound": round(total + (100 - covered), 1),
                 "confidence": "low" if covered < 60 else "medium" if covered < 90 or "estimated" in natures else "high",
                 "competition_level": None if not comp else ("low" if comp.value < 5000 else "medium" if comp.value < 50000
                                                             else "high")}
    o.evidence = [{"id": ob.id, "keyword": ob.keyword, "metric": ob.metric, "value": str(ob.value), "unit": ob.unit,
                   "source": ob.source_detail or ob.source, "retrieved_at": ob.retrieved_at.isoformat(),
                   "confidence": ob.confidence, "nature": ob.nature} for ob in (vol, comp, price_obs) if ob]
    o.filters = _filters(db, o, pref, margin)
    o.eligible = all(f["status"] != "fail" for f in o.filters)
    return o


def _filters(db: Session, o: Opportunity, pref: S.Preferences, margin: Decimal | None) -> list[dict]:
    """Mandatory gates. These never trade off against the score."""
    out = []

    def gate(name, status, msg):
        out.append({"name": name, "status": status, "message": msg})
    texts = (o.name, o.concept, o.differentiation, " ".join(o.keywords), o.category)
    ip = compliance.ip_scan(db, *texts)
    sev = {x.severity for x in ip}
    gate("Intellectual property", "fail" if "block" in sev else "review" if sev else "pass",
         "; ".join(x.message for x in ip) or "No listed terms found. This is not legal clearance.")
    pol = compliance.policy_scan(*texts, ai_used=True, business_model=o.business_model)
    if o.business_model not in ("pod", "digital", "craft_supply"):
        pol.append(compliance.Finding(severity="block", code="model", message="Unsupported business model"))
    sev = {x.severity for x in pol}
    gate("Etsy policy", "fail" if "block" in sev else "review" if sev else "pass",
         "; ".join(x.message for x in pol) or "No policy rule triggered")
    if margin is None:
        gate("Minimum profitability", "fail",
             "The only price available was derived from your target margin. Import a market price or enter your own."
             if o.inputs.get("price_circular") else "Profitability cannot be calculated yet. Add cost data.")
    else:
        profit = D(o.economics["contribution_profit"])
        ok = margin >= pref.min_margin_percent and profit >= pref.min_profit
        gate("Minimum profitability", "pass" if ok else "fail",
             f"{margin}% margin and {profit} {o.economics['currency']} profit against minimums of "
             f"{pref.min_margin_percent}% and {pref.min_profit}")
    cost = D(o.inputs.get("production_cost") or 0)
    if cost > pref.max_production_cost:
        gate("Maximum production cost", "fail", f"{cost} exceeds {pref.max_production_cost}")
    if o.business_model not in pref.business_models:
        gate("Business model", "fail", "Not enabled in your preferences")
    return out


# ---- AI generation -------------------------------------------------------------------------------
class Idea(BaseModel):
    name: str = Field(min_length=5, max_length=150)
    business_model: Literal["pod", "digital", "craft_supply"]
    product_type: str
    audience: str = Field(max_length=400)
    keywords: list[str] = Field(min_length=1, max_length=8)
    concept: str = Field(min_length=20, max_length=1200)
    differentiation: str = Field(max_length=800)
    differentiation_rating: int = Field(ge=0, le=100)
    risks: list[str] = Field(max_length=6)
    evidence_ids: list[str] = Field(max_length=20)


class Ideas(BaseModel):
    ideas: list[Idea] = Field(min_length=1, max_length=20)


def generate(db: Session, count: int, *, niche: str = "", confirmed: bool = False) -> tuple[list[Opportunity], Any]:
    env, pref = S.workspace(db), S.load(db, S.Preferences)
    table = research.keyword_table(db, env, niche, limit=60)
    if not table:
        raise AppError("no_research", "Import or enter market research first. Opportunities are only generated from data.",
                       status=409)
    ev, ids = [], {}
    for n, r in enumerate(table):
        for metric, m in r["metrics"].items():
            short = f"E{len(ids) + 1}"
            ids[short] = m["id"]
            ev.append(f"{short} | {r['keyword']} | {metric} = {m['value']} {m['unit']} | {m['nature']} | {m['source']}")
        if r.get("trend"):
            ev.append(f"   {r['keyword']} trend momentum: {r['trend']['momentum_percent']}")
        if n > 60:
            break
    types = [t.key for t in TYPES.values() if t.model in pref.business_models]

    def sim() -> Ideas:
        out = []
        for r in table[:count]:
            t = types[len(out) % len(types)]
            out.append(Idea(name=f"[Simulated] {r['keyword'].title()} {get_type(t).label}", business_model=get_type(t).model,
                            product_type=t, audience="Simulated audience", keywords=[r["keyword"]],
                            concept=f"Simulated concept for testing the workflow around {r['keyword']}.",
                            differentiation="Simulated differentiation", differentiation_rating=50,
                            risks=["Simulated output: not market advice"], evidence_ids=[]))
        return Ideas(ideas=out)
    res = router.run(
        db, agent="product_discovery", task="opportunity ideas", tier="complex", prompt="opportunity_ideas",
        variables=dict(count=count, models=", ".join(pref.business_models), types=", ".join(types),
                       niches=niche or ", ".join(pref.niches) or "any", risk=pref.risk_tolerance),
        schema=Ideas, untrusted={"evidence": "\n".join(ev)}, simulate=sim, confirmed=confirmed)
    made = []
    for i in res.value.ideas[:count]:
        if i.product_type not in TYPES:
            continue
        t = TYPES[i.product_type]
        # Keep the idea tied to the evidence it cites, but only where the wording really overlaps: a model that cites
        # an unrelated high-volume keyword must not inherit its score.
        words = set(compliance.normalise(f"{i.name} {' '.join(i.keywords)}").split()) - GENERIC
        cited = [db.get(Observation, ids[x]).keyword for x in i.evidence_ids if x in ids]
        linked = [k for k in dict.fromkeys(cited) if len(set(k.split()) & words) >= min(2, len(k.split()))]
        o = Opportunity(environment=env, name=i.name, business_model=t.model, product_type=t.key, category=t.etsy_category,
                        audience=i.audience, keywords=list(dict.fromkeys([*linked, *(research.norm_kw(k) for k in i.keywords)]))[:10], concept=i.concept,
                        differentiation=i.differentiation, risks=i.risks, origin="ai",
                        inputs={"differentiation_rating": i.differentiation_rating,
                                "cited_evidence": [ids[x] for x in i.evidence_ids if x in ids],
                                "generated_by": f"{res.provider}/{res.model}", "simulated": res.simulated})
        db.add(o)
        db.flush()
        made.append(evaluate(db, o))
    if not made:
        raise AppError("no_ideas", "The model returned no usable ideas. Try a different niche or model.")
    audit(db, "research", "generate_opportunities", summary=f"{len(made)} ideas from {res.provider}/{res.model}")
    return made, res


# ---- decisions -----------------------------------------------------------------------------------
def decide(db: Session, o: Opportunity, status: str, actor: str) -> Product | None:
    if status not in ("approved", "rejected", "saved", "new"):
        raise AppError("bad_status", "Unknown decision")
    if o.status == "approved":
        raise AppError("already_approved", "This opportunity already became a product")
    if status == "approved":
        evaluate(db, o)
        fails = [f for f in o.filters if f["status"] == "fail"]
        if fails:
            raise Blocked("filters_failed", "Mandatory filters failed: " + "; ".join(f"{f['name']}: {f['message']}"
                                                                                       for f in fails), fails)
    o.status, o.decided_by, o.decided_at = status, actor, utcnow()
    audit(db, "opportunity", status, actor=actor, entity=o, summary=o.name)
    if status != "approved":
        return None
    i = o.inputs
    p = Product(environment=o.environment, opportunity_id=o.id, name=o.name, business_model=o.business_model,
                product_type=o.product_type, sku=f"ACM-{new_id()[:8].upper()}", price=D(i["price"]) if i.get("price") else None,
                currency=S.load(db, S.General).listing_currency,
                production_cost=D(i.get("production_cost") or 0), shipping_cost=D(i.get("shipping_cost") or 0),
                shipping_price=D(i.get("shipping_charged") or 0),
                cost_nature="actual" if i.get("cost_nature") == "observed" else "estimated",
                cost_source=str(i.get("cost_detail") or i.get("cost_source") or "")[:200], supplier=o.supplier,
                stage="design", supplier_ref={}, personalization=[],
                meta={"audience": o.audience, "concept": o.concept, "keywords": o.keywords,
                      "differentiation": o.differentiation})
    db.add(p)
    db.flush()
    audit(db, "product", "created", actor=actor, entity=p, summary=p.name)
    return p
