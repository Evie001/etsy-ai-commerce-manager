"""V2: Command Center, capital policy, Opportunity Intelligence, Performance & Learning and feature status."""
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError

from ..core.errors import AppError
from ..models import Experiment, Opportunity, Product, utcnow
from ..services import business, capital, finance, intelligence, launch, learning, lifecycle, opportunities, readiness
from ..services import settings as S
from ..services.platform import audit
from .deps import Db, Operator, Owner, Viewer, get_or_404

api = APIRouter()


@api.get("/command")
def command(db: Db, user: Viewer):
    return jsonable_encoder(intelligence.command(db))


@api.get("/system/features")
def features(db: Db, user: Viewer):
    return jsonable_encoder(intelligence.features(db))


@api.get("/lifecycle")
def stages(user: Viewer):
    return [{"key": k, "label": label, "meaning": m} for k, label, m in lifecycle.STAGES]


# ---- business mode and readiness ---------------------------------------------------------------------
@api.get("/business")
def business_status(db: Db, user: Viewer):
    return jsonable_encoder(business.status(db))


@api.get("/readiness")
def readiness_report(db: Db, user: Viewer):
    return jsonable_encoder(readiness.report(db))


class Activate(BaseModel):
    phrase: str = Field("", max_length=60)
    acknowledged: list[str] = Field(default_factory=list, max_length=50)
    fees_reviewed: bool = False


@api.post("/business/activate")
def activate(body: Activate, db: Db, user: Owner):
    """Commercial Mode: only after readiness, disclosed risks, fee review and a recorded deposit. Publishes and spends nothing."""
    return jsonable_encoder(business.activate(db, actor=user.email, phrase=body.phrase, acknowledged=body.acknowledged, fees_reviewed=body.fees_reviewed))


@api.post("/business/lock")
def lock(db: Db, user: Operator):
    """Back to Development Mode, immediately, with no checks: the safe state is always one click away."""
    return jsonable_encoder(business.lock(db, user.email))


# ---- capital ---------------------------------------------------------------------------------------
@api.get("/capital")
def position(db: Db, user: Viewer):
    return jsonable_encoder({**capital.position(db), "policy": capital.policy(db).model_dump(mode="json"), "mode": business.mode(db),
                             "series": capital.series(db, S.workspace(db), 90)})


@api.get("/capital/commitments")
def commitments(db: Db, user: Viewer, open_only: bool = True):
    from sqlalchemy import select

    from ..models import Commitment
    st = select(Commitment).where(Commitment.environment == S.workspace(db))
    if open_only:
        st = st.where(Commitment.state.in_(capital.OPEN))
    return jsonable_encoder([capital.commitment_view(c) for c in db.scalars(st.order_by(Commitment.created_at.desc()).limit(200))])


class Resolve(BaseModel):
    state: Literal["settled", "released"]
    note: str = Field(min_length=3, max_length=300)


@api.post("/capital/commitments/{cid}/resolve")
def resolve(cid: str, body: Resolve, db: Db, user: Owner):
    """After checking the provider: the charge happened (settled) or it did not (released)."""
    c = capital.resolve(db, cid, body.state, user.email, body.note)
    db.commit()
    return jsonable_encoder(capital.commitment_view(c))


class Withdrawal(BaseModel):
    amount: Decimal = Field(gt=0, le=1_000_000)
    note: str = Field("", max_length=200)
    confirm: bool = False


@api.post("/capital/withdrawal")
def withdrawal(body: Withdrawal, db: Db, user: Owner):
    """Records money taken out of the business. Never an expense; it reduces total capital. Nothing is transferred."""
    if not body.confirm:
        raise AppError("confirm_required", "Confirm that this money has really been taken out of the business.")
    env = S.workspace(db)
    pos = capital.position(db, env)
    room = pos["spendable"] if pos["spendable"] is not None else max(pos["available_cash"], 0)  # never more than is there
    if body.amount > room:
        raise AppError("below_reserve", f"Only {room} {pos['currency']} can leave the business without breaking your reserve.")
    finance.post(db, environment=env, category="withdrawal", amount=-body.amount, currency=pos["currency"], occurred_at=utcnow(),
                 nature="actual" if env == "live" else "simulated", source="owner", description=body.note or "Owner withdrawal")
    audit(db, "capital", "withdrawal", actor=user.email, summary=f"{body.amount} {pos['currency']} withdrawn")
    db.commit()
    return jsonable_encoder(capital.position(db, env))


@api.put("/capital/policy")
def set_policy(body: dict, db: Db, user: Owner):
    try:
        pol = S.Capital.model_validate({**capital.policy(db).model_dump(), **body})
    except ValidationError as e:
        raise AppError("invalid_policy", "; ".join(x["msg"].removeprefix("Value error, ") for x in e.errors())) from e
    S.save(db, pol)
    audit(db, "capital", "policy", actor=user.email, summary="Capital policy updated", details=pol.model_dump(mode="json"))
    db.commit()
    return jsonable_encoder(pol)


class Deposit(BaseModel):
    amount: Decimal = Field(gt=0, le=1_000_000)
    note: str = Field("", max_length=200)
    confirm: bool = False


@api.post("/capital/deposit")
def deposit(body: Deposit, db: Db, user: Owner):
    """Records money really set aside for the business. Nothing is moved: this is a ledger entry you confirm."""
    if not body.confirm:
        raise AppError("confirm_required", "Confirm that this money has really been set aside for the business.")
    env = S.workspace(db)
    if env == "live":
        # Sequence: technical readiness -> risk review -> real capital -> explicit activation -> separate approval of each charge.
        if others := business.technical_blockers(db):
            raise AppError("not_ready", "Record real capital only after the readiness checks pass: " + "; ".join(others[:5]), details={"blockers": others})
    cur = S.load(db, S.General).reporting_currency
    finance.post(db, environment=env, category="capital", amount=body.amount, currency=cur, occurred_at=utcnow(),
                 nature="actual" if env == "live" else "simulated", source="owner", description=body.note or "Capital deposit")
    audit(db, "capital", "deposit", actor=user.email, summary=f"{body.amount} {cur} recorded as capital")
    db.commit()
    return jsonable_encoder(capital.position(db, env))


class Scenario(BaseModel):
    price: Decimal = Field(gt=0, le=100000)
    units_per_month: int = Field(ge=0, le=100000)
    production_cost: Decimal = Field(Decimal(0), ge=0)
    shipping_cost: Decimal = Field(Decimal(0), ge=0)
    shipping_charged: Decimal = Field(Decimal(0), ge=0)
    ad_percent: Decimal = Field(Decimal(0), ge=0, le=90)
    refund_percent: Decimal = Field(Decimal(0), ge=0, le=100)
    fee_change_percent: Decimal = Field(Decimal(0), ge=-50, le=200)  # e.g. +20 = marketplace fees 20% higher
    monthly_fixed: Decimal = Field(Decimal(0), ge=0)
    business_model: Literal["digital", "pod"] = "digital"


# multipliers: price, volume, costs, shipping, refunds (added points), ads (added points), fees
CASES = {"optimistic": (Decimal("1.0"), Decimal("1.5"), Decimal("0.95"), Decimal("1.0"), Decimal(0), Decimal(0), Decimal(0)),
         "conservative": (Decimal("1.0"), Decimal("1.0"), Decimal("1.0"), Decimal("1.0"), Decimal(0), Decimal(0), Decimal(0)),
         "adverse": (Decimal("0.85"), Decimal("0.4"), Decimal("1.15"), Decimal("1.2"), Decimal(5), Decimal(5), Decimal(15))}


@api.post("/capital/scenarios")
def scenarios(body: Scenario, db: Db, user: Viewer):
    """Optimistic, conservative and adverse months from your own assumptions. Never presented as actual results."""
    g, pol = S.load(db, S.General), capital.policy(db)
    out = []
    for name, (pm, vm, cm, sm, rp, ap, fp) in CASES.items():
        price = (body.price * pm).quantize(Decimal("0.01"))
        units = int((Decimal(body.units_per_month) * vm).to_integral_value())
        e = finance.Economics(currency=g.listing_currency, price=price, shipping_charged=body.shipping_charged,
                              production_cost=body.production_cost * cm, shipping_cost=body.shipping_cost * sm,
                              ad_cost_percent=min(Decimal(90), body.ad_percent + ap))
        unit = finance.compute(db, e)
        fees = unit["fees_total"] * (1 + (body.fee_change_percent + fp) / 100)
        contribution = unit["revenue"] - fees - unit["advertising"] - unit["production_cost"] - unit["shipping_cost"]
        refund_rate = min(Decimal(100), body.refund_percent + rp) / 100
        revenue = unit["revenue"] * units
        refunds = revenue * refund_rate
        monthly = contribution * units - refunds - body.monthly_fixed
        margin = (contribution / unit["revenue"] * 100) if unit["revenue"] else Decimal(0)
        floor = pol.min_margin_digital if body.business_model == "digital" else pol.min_margin_pod
        out.append({"case": name, "price": price, "units": units, "revenue": finance.q(revenue), "fees": finance.q(fees * units),
                    "refunds": finance.q(refunds), "unit_contribution": finance.q(contribution), "margin_percent": finance.q(margin),
                    "monthly_result": finance.q(monthly), "supplier_capital": finance.q((e.production_cost + e.shipping_cost) * units),
                    "meets_policy": margin >= floor and contribution >= pol.min_contribution,
                    "break_even_units": int((body.monthly_fixed / contribution).to_integral_value("ROUND_CEILING")) if contribution > 0 and body.monthly_fixed else (0 if contribution > 0 else None)})
    return jsonable_encoder({"currency": g.listing_currency, "cases": out, "nature": "simulated",
                             "assumptions": {"optimistic": "50% more sales, costs 5% lower", "conservative": "your figures as entered",
                                             "adverse": "price 15% lower, 60% fewer sales, costs 15% and shipping 20% higher, refunds +5 points, ads +5 points, fees 15% higher"},
                             "note": "Your assumptions, not forecasts. Nothing here is revenue."})


# ---- opportunity intelligence -----------------------------------------------------------------------
@api.get("/intel/opportunities")
def board(db: Db, user: Viewer):
    return jsonable_encoder(intelligence.board(db, S.workspace(db)))


@api.get("/intel/opportunities/{oid}")
def opportunity(oid: str, db: Db, user: Viewer):
    o = get_or_404(db, Opportunity, oid)
    return jsonable_encoder(intelligence.detail(db, o))


class Decide(BaseModel):
    decision: Literal["investigate", "approve", "reject", "monitor", "insufficient"]
    reason: str = Field("", max_length=2000)
    acknowledge_weak: bool = False


@api.post("/intel/opportunities/{oid}/decide")
def decide(oid: str, body: Decide, db: Db, user: Operator):
    o = get_or_404(db, Opportunity, oid)
    if body.decision == "approve":  # approval starts development (free preparation work); nothing is published or spent
        p, _ = launch.create_from_idea(db, o, user.email, body.reason, acknowledge_weak=body.acknowledge_weak)
    else:
        p = opportunities.decide(db, o, lifecycle.DECISIONS[body.decision], user.email, body.reason)
        db.commit()
    return {"status": o.status, "product_id": p.id if p else None, "lifecycle": lifecycle.view(lifecycle.opportunity_stage(o))}


# ---- performance & learning -------------------------------------------------------------------------
@api.get("/performance")
def performance(db: Db, user: Viewer):
    return jsonable_encoder(learning.overview(db, S.workspace(db)))


class ProductState(BaseModel):
    state: Literal["paused", "discontinued", "active"]
    reason: str = Field("", max_length=2000)


@api.post("/performance/products/{pid}/state")
def product_state(pid: str, body: ProductState, db: Db, user: Operator):
    p = get_or_404(db, Product, pid)
    learning.set_product_state(db, p, body.state, body.reason, user.email)
    db.commit()
    return {"ok": True}


class Time(BaseModel):
    minutes: int = Field(ge=0, le=100000)


@api.put("/performance/products/{pid}/time")
def product_time(pid: str, body: Time, db: Db, user: Operator):
    learning.set_time(db, get_or_404(db, Product, pid), body.minutes)
    db.commit()
    return {"ok": True}


class NewExperiment(BaseModel):
    product_id: str | None = None
    title: str = Field(min_length=3, max_length=200)
    hypothesis: str = Field(min_length=10, max_length=2000)
    change: str = Field("", max_length=2000)
    metric: Literal["visits", "favorites", "orders", "conversion", "revenue", "profit"] = "orders"
    target: str = Field("", max_length=500)
    budget: Decimal = Field(Decimal(0), ge=0, le=100000)
    review_days: int = Field(30, ge=1, le=365)
    start_now: bool = False  # the change is made today: the baseline is the same number of days just before


@api.post("/experiments")
def new_experiment(body: NewExperiment, db: Db, user: Operator):
    e = learning.create_experiment(db, S.workspace(db), actor=user.email, **body.model_dump())
    db.commit()
    return jsonable_encoder(learning.exp_view(db, e))


@api.post("/experiments/{eid}/start")
def start_experiment(eid: str, db: Db, user: Operator):
    e = get_or_404(db, Experiment, eid)
    learning.start_experiment(db, e, user.email)
    db.commit()
    return jsonable_encoder(learning.exp_view(db, e))


class Conclude(BaseModel):
    verdict: Literal["keep", "revise", "stop", "inconclusive", "improve", "maintain", "reprice", "expand", "pause", "discontinue", "collect_more", ""] = ""
    outcome: str = Field("", max_length=4000)
    time_minutes: int = Field(0, ge=0, le=100000)
    abandon: bool = False


@api.post("/experiments/{eid}/conclude")
def conclude(eid: str, body: Conclude, db: Db, user: Operator):
    e = get_or_404(db, Experiment, eid)
    learning.conclude(db, e, verdict=body.verdict, outcome=body.outcome, time_minutes=body.time_minutes, actor=user.email, abandon=body.abandon)
    db.commit()
    return jsonable_encoder(learning.exp_view(db, e))


@api.get("/review/weekly")
def weekly_review(db: Db, user: Viewer, until: date | None = None, days: int = Query(7, ge=7, le=31)):
    """The weekly review: the listing that needs attention first, with the observation and one next action. Advisory only."""
    from ..services import review
    return jsonable_encoder(review.weekly(db, S.workspace(db), until, days))


@api.get("/decisions")
def decisions(db: Db, user: Viewer, entity_id: str | None = None):
    return jsonable_encoder(lifecycle.history(db, S.workspace(db), entity_id, 200))


@api.get("/listings/export.csv")
def export_listings(db: Db, user: Viewer):
    """Listings as CSV for review outside the app. Read-only; nothing is sent anywhere."""
    import csv
    import io

    from fastapi.responses import Response
    from sqlalchemy import select

    from ..models import Listing
    env = S.workspace(db)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["product", "sku", "variant", "status", "title", "price", "currency", "tags", "category", "ai_disclosure", "description"])
    for li, p in db.execute(select(Listing, Product).join(Product, Product.id == Listing.product_id).where(Product.environment == env)
                            .order_by(Product.name, Listing.variant)):
        w.writerow([p.name, p.sku, li.variant, li.status, li.title, li.price if li.price is not None else "", li.currency, ", ".join(li.tags),
                    li.category, li.ai_disclosure, li.description])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="listings.csv"'})


# ---- integrations and statements (Phase B) -----------------------------------------------------------
@api.get("/integrations")
def integration_diagnostics(db: Db, user: Viewer):
    from ..services import integrations
    return jsonable_encoder(integrations.diagnostics(db))


@api.post("/integrations/{key}/check")
def integration_check(key: Literal["etsy", "printify", "printful", "gelato", "alura", "pinterest", "ollama", "fx"], db: Db, user: Operator):
    """A real, free, read-only request; its result is recorded as the live verification status."""
    from ..services import integrations
    return integrations.check(db, key)


@api.post("/finance/statements")
async def import_statement(db: Db, user: Operator, file: UploadFile = File(...), include_sales: bool = False):
    """Etsy monthly statement CSV (manual fallback, no API needed). Fees and deposits are booked; sales are matched to orders."""
    from ..services import statements
    if not (file.filename or "").lower().endswith(".csv"):
        raise AppError("bad_file", "Upload the CSV file from Shop Manager > Finances > Monthly statements")
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise AppError("too_large", "The statement file is larger than 5 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise AppError("bad_encoding", "The file is not UTF-8 text") from e
    out = statements.import_statement(db, S.workspace(db), text, include_sales=include_sales, actor=user.email)
    audit(db, "finance", "import_statement", actor=user.email, summary=f"{out['posted']} rows booked, {out['duplicates']} already known")
    db.commit()
    return jsonable_encoder(out)


@api.get("/finance/statements/last")
def last_statement(db: Db, user: Viewer):
    from ..services import statements
    return jsonable_encoder(statements.last(db, S.workspace(db)))
