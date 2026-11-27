from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.core.errors import AppError
from app.models import FeeRule, LedgerEntry, utcnow
from app.services import finance
from app.services import settings as S


def econ(**k):
    return finance.Economics(**{"price": D(25), "shipping_charged": D(5), "production_cost": D(10), "shipping_cost": D(4), **k})


def test_morocco_fees_by_hand(db, fx):
    r = finance.compute(db, econ())
    fees = {f["code"]: f["amount"] for f in r["fees"]}
    # revenue 30: listing .20; 6.5% = 1.95; 4.5% = 1.35 + 5 MAD (0.50) = 1.85; conversion 2.5% = .75
    assert fees == {"listing": D("0.20"), "transaction": D("1.95"), "payment_processing": D("1.85"), "currency_conversion": D("0.75")}
    assert r["fees_total"] == D("4.75")
    assert r["contribution_profit"] == D("11.25")
    assert r["margin_percent"] == D("37.50")


def test_processing_fee_includes_collected_tax(db, fx):
    a = {f["code"]: f["amount"] for f in finance.compute(db, econ(tax_collected=D(10)))["fees"]}
    assert a["payment_processing"] == D("2.30")  # 4.5% of 40 + 0.50
    assert a["transaction"] == D("1.95")


def test_no_conversion_fee_when_currencies_match(db, fx):
    g = S.load(db, S.General)
    g.payout_currency = "USD"
    S.save(db, g)
    assert "currency_conversion" not in {f["code"] for f in finance.compute(db, econ())["fees"]}


def test_missing_fx_is_an_error_not_a_guess(db):
    with pytest.raises(AppError) as e:
        finance.compute(db, econ())
    assert e.value.code == "fx_missing"


def test_unverified_fees_are_off_by_default_and_flagged(db, fx):
    assert "offsite_ads" not in {f["code"] for f in finance.compute(db, econ(offsite_ad_sale=True))["fees"]}
    assert finance.compute(db, econ())["unverified_fees"] == ["Etsy transaction fee"]


@pytest.mark.parametrize("margin", [0, 10, 25, 40])
@pytest.mark.parametrize("kw", [{}, {"quantity": 3}, {"discount_percent": D(20)}, {"ad_cost_percent": D(8)}, {"tax_collected": D(7)},
                                {"shipping_charged": D(0)}])
def test_price_for_margin_round_trips(db, fx, margin, kw):
    e = econ(**kw)
    p = finance.price_for_margin(db, e, D(margin))
    got = finance.compute(db, e.model_copy(update={"price": p}))["margin_percent"]
    assert abs(got - D(margin)) < D("0.1")


def test_seller_fee_tax_round_trips(db, fx):
    r = db.query(FeeRule).filter_by(code="seller_fee_tax").one()
    r.enabled, r.percent = True, D(20)
    db.flush()
    f = {x["code"]: x["amount"] for x in finance.compute(db, econ())["fees"]}
    assert f["seller_fee_tax"] == D("0.95")
    p = finance.price_for_margin(db, econ(), D(30))
    assert abs(finance.compute(db, econ(price=p))["margin_percent"] - 30) < D("0.1")


def test_impossible_margin_returns_none(db, fx):
    assert finance.price_for_margin(db, econ(), D(95)) is None


def test_fee_versions_apply_by_date(db, fx, client):
    r = client.post("/api/finance/fees", json={"code": "transaction", "label": "Etsy transaction fee", "percent": 8, "base": "item_and_shipping",
                                               "effective_from": "2027-01-01", "verified": True})
    assert r.status_code == 200, r.text
    db.expire_all()
    old = finance.compute(db, econ(), date(2026, 12, 31))
    new = finance.compute(db, econ(), date(2027, 1, 1))
    assert new["fees_total"] - old["fees_total"] == D("0.45")


def test_fx_inverse_and_cross(db):
    finance.set_fx(db, "EUR", "USD", D("1.25"), "t", date(2026, 1, 1))
    finance.set_fx(db, "EUR", "MAD", D("10"), "t", date(2026, 1, 1))
    assert finance.convert(db, D(10), "USD", "EUR") == D(8)
    assert finance.convert(db, D(10), "USD", "MAD") == D(80)


def test_pnl_separates_environments_and_dedupes(db, fx):
    now = datetime.now(UTC)
    kw = dict(category="revenue", currency="USD", occurred_at=now)
    finance.post(db, environment="live", amount=D(100), external_ref="a", **kw)
    assert finance.post(db, environment="live", amount=D(100), external_ref="a", **kw) is None
    finance.post(db, environment="simulation", amount=D(999), nature="simulated", **kw)
    p = finance.pnl(db, "live", now - timedelta(days=1), now + timedelta(days=1))
    assert p["revenue"] == D(100) and p["nature"] == "actual"
    s = finance.pnl(db, "simulation", now - timedelta(days=1), now + timedelta(days=1))
    assert s["revenue"] == D(999) and s["nature"] == "simulated"


def test_reporting_currency_change_rebases_history(db, fx):
    finance.post(db, environment="live", category="revenue", amount=D(10), currency="USD", occurred_at=datetime.now(UTC))
    finance.rebase_ledger(db, "MAD")
    le = db.query(LedgerEntry).filter(LedgerEntry.category != "capital").one()  # the test deposit is also in the ledger
    assert le.amount_base == D(100) and le.base_currency == "MAD" and le.amount == D(10)


def test_payouts_are_not_profit(db, fx):
    now = datetime.now(UTC)
    finance.post(db, environment="live", category="payout", amount=D(500), currency="USD", occurred_at=now)
    p = finance.pnl(db, "live", now - timedelta(days=1), now + timedelta(days=1))
    assert p["net_profit"] == 0 and p["payouts_received"] == D(500)


def test_simulator(db, fx):
    r = finance.simulate(db, econ(), [D(20), D(30)], [10, 100], D(50))
    assert r["nature"] == "simulated"
    row = r["rows"][1]
    assert row["scenarios"][0]["net_profit"] == row["unit_contribution"] * 10 - 50
    assert row["scenarios"][1]["supplier_capital"] == D(1400)


def test_cash_flow_flags_shortfall(db, fx):
    finance.post(db, environment="live", category="other", amount=D(-1005), currency="USD", occurred_at=utcnow())  # 1000 test deposit - 1005
    assert finance.cash_flow(db, "live")["shortfall"] is True


def test_orders_before_the_first_fee_version_still_pay_fees(db, fx):
    """Regression: fee rules seeded as effective today silently made every earlier order fee-free."""
    assert finance.compute(db, econ(), date(2025, 3, 1))["fees_total"] == finance.compute(db, econ())["fees_total"] > 0


def test_disabling_a_version_does_not_revive_an_older_one(db, fx, client):
    client.post("/api/finance/fees", json={"code": "transaction", "label": "Etsy fee", "percent": 6.5, "base": "item_and_shipping",
                                           "effective_from": "2027-01-01", "enabled": False})
    db.expire_all()
    assert "transaction" not in finance.active_rules(db, "MA", date(2027, 2, 1))
    assert "transaction" in finance.active_rules(db, "MA", date(2026, 12, 1))


def test_cash_flow_counts_open_orders_and_deposit_fee(client, db, fx):
    from .test_workflow import new_product, ok
    new_product(client)
    ok(client.put("/api/settings/general", json={"payout_delay_days": 7}))
    ok(client.post("/api/orders/simulate", json={"count": 1, "days": 1}))
    o = ok(client.get("/api/orders"))[0]
    db.expire_all()
    cf = finance.cash_flow(db, "simulation", 14)
    cost = D(o["profit"]["production_cost"]) + D(o["profit"]["shipping_cost"])
    # The opening balance is today's available cash from the capital authority (pending payouts are added when they arrive).
    assert cf["series"][0]["known_out"] == cost and cf["series"][0]["balance"] == cf["opening_balance"] - cost
    paid = next(x for x in cf["series"] if x["known_in"] > 0)
    assert paid["known_out"] == D(2)  # 20 MAD at the test rate; the deposit is below 1,000 MAD
