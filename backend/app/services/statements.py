"""Etsy monthly statement CSV import and reconciliation (manual fallback that needs no API access).

The format follows the CSV that Shop Manager > Finances > Monthly statements offers for download
(columns Date, Type, Title, Info, Currency, Amount, Fees & Taxes, Net, Tax Details). It is tested with a realistic
fixture (tests/fixtures/etsy_statement_sample.csv); it has NOT been checked against a real downloaded file yet, so
unknown row types are reported, never guessed.

What is posted to the ledger: fees, marketing (Offsite Ads), taxes on fees, deposits (payouts) and, only when asked
(no orders synchronised), sales and refunds. Everything else is reconciled: sales are matched to orders by order
number. The statement period becomes a statement window, so the app's own fee estimates for those days are replaced
by Etsy's figures (finance.entries drops `fee_engine` rows inside windows). Re-importing the same file adds nothing.
"""
import csv
import hashlib
import io
import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import LedgerEntry, Order, Setting, utcnow
from . import finance

D0 = Decimal(0)
COLUMNS = ("Date", "Type", "Title", "Info", "Currency", "Amount", "Fees & Taxes", "Net")
TITLE_MAP = [("offsite", "fee_ads"), ("etsy ads", "advertising"), ("transaction fee", "fee_transaction"), ("renew", "fee_listing"),
             ("listing fee", "fee_listing"), ("processing fee", "fee_processing"), ("currency conversion", "fee_conversion"),
             ("conversion", "fee_conversion"), ("deposit fee", "fee_other"), ("regulatory", "fee_other"), ("vat", "fee_other"),
             ("tax", "fee_other"), ("shipping label", "supplier_shipping"), ("fee", "fee_other")]
ORDER = re.compile(r"order\s*#?\s*(\d{5,})", re.I)


def money(v: str) -> Decimal | None:
    s = (v or "").strip()
    if s in ("", "--", "-"):
        return None
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = re.sub(r"[^\d.,]", "", s)
    if s.count(",") and s.count("."):
        s = s.replace(",", "")
    elif s.count(",") == 1 and len(s.split(",")[1]) == 2:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return -d if neg else d


def parse_date(v: str) -> datetime:
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(v.strip(), fmt).replace(hour=12, tzinfo=UTC)
        except ValueError:
            continue
    raise AppError("bad_date", f"Unrecognised date “{v}”")


def parse(text: str) -> list[dict[str, Any]]:
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not rd.fieldnames or any(c not in rd.fieldnames for c in COLUMNS):
        raise AppError("bad_statement", "This does not look like an Etsy monthly statement CSV. Expected columns: " + ", ".join(COLUMNS))
    rows = []
    for i, r in enumerate(rd, start=2):
        net, amount, fees = money(r["Net"]), money(r["Amount"]), money(r["Fees & Taxes"])
        typ = (r["Type"] or "").strip().lower()
        if net is None and typ == "deposit":  # deposits carry the amount in the title, e.g. "USD 45.10 sent to your bank account"
            m = re.search(r"([\d.,]+)", r["Title"] or "")
            net = -money(m.group(1)) if m else None
        rows.append({"line": i, "date": parse_date(r["Date"]), "type": typ, "title": (r["Title"] or "").strip(), "info": (r["Info"] or "").strip(),
                     "currency": (r["Currency"] or "USD").strip().upper() or "USD", "amount": amount, "fees": fees, "net": net,
                     "order": (m.group(1) if (m := ORDER.search(f"{r['Title']} {r['Info']}")) else None),
                     "hash": hashlib.sha256("|".join(str(r.get(c, "")) for c in COLUMNS).encode()).hexdigest()[:32]})
    if not rows:
        raise AppError("empty_statement", "The statement has no rows")
    return rows


def classify(r: dict) -> tuple[str | None, str]:
    """-> (ledger category or None, how it is handled)."""
    t = r["type"]
    if t == "sale":
        return "revenue", "sale"
    if t == "refund":
        return "refund", "refund"
    if t == "deposit":
        return "payout", "post"
    if t in ("fee", "marketing", "tax", "shipping"):
        title = r["title"].lower()
        return next((c for k, c in TITLE_MAP if k in title), "fee_other"), "post"
    return None, "unknown"


def import_statement(db: Session, env: str, text: str, *, include_sales: bool = False, actor: str = "owner") -> dict[str, Any]:
    rows = parse(text)
    start, end = min(r["date"] for r in rows), max(r["date"] for r in rows)
    posted, duplicates, unknown, sales, unmatched = 0, 0, [], 0, []
    by_cat: dict[str, Decimal] = defaultdict(lambda: D0)
    orders = {o.external_id: o for o in db.scalars(select(Order).where(Order.environment == env))}
    for r in rows:
        cat, how = classify(r)
        if how == "unknown" or r["net"] is None:
            unknown.append({"line": r["line"], "type": r["type"], "title": r["title"]})
            continue
        if how in ("sale", "refund"):
            sales += how == "sale"
            if r["order"] and r["order"] not in orders:
                unmatched.append({"line": r["line"], "order": r["order"], "net": str(r["net"]), "title": r["title"]})
            if not include_sales:
                continue
        amount = r["net"]
        if cat == "payout":
            amount = -amount  # leaving the Etsy balance is arriving in the bank
        by_cat[cat] += amount
        le = finance.post(db, environment=env, category=cat, amount=amount, currency=r["currency"], occurred_at=r["date"],
                          nature="actual" if env == "live" else "simulated", source="etsy_statement",
                          external_ref=f"stmt:{r['hash']}", order_id=orders[r["order"]].id if r["order"] in orders else None,
                          description=f"{r['title']} ({r['info']})"[:500])
        if le is None:
            duplicates += 1
        else:
            posted += 1
    _add_window(db, env, start, end)
    report = reconcile(db, env, start, end, by_cat) | {
        "period": [start.date().isoformat(), end.date().isoformat()], "rows": len(rows), "posted": posted, "duplicates": duplicates,
        "unknown_rows": unknown, "sales_rows": sales, "sales_without_order": unmatched, "sales_posted": include_sales,
        "format_note": "Parsed with the expected Etsy statement columns; not yet checked against a real downloaded file.",
        "imported_at": utcnow().isoformat(), "by": actor}
    _save(db, env, report)
    return report


def _add_window(db: Session, env: str, start: datetime, end: datetime) -> None:
    key = f"statement_windows:{env}"
    row = db.scalar(select(Setting).where(Setting.key == key))
    w = [start.isoformat(), end.replace(hour=23, minute=59).isoformat()]
    if row is None:
        db.add(Setting(key=key, value={"windows": [w]}))
    elif w not in row.value.get("windows", []):
        row.value = {"windows": [*row.value.get("windows", []), w]}
    db.flush()


def windows(db: Session, env: str) -> list[tuple[datetime, datetime]]:
    row = db.scalar(select(Setting).where(Setting.key == f"statement_windows:{env}"))
    return [(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in (row.value.get("windows", []) if row else [])]


def reconcile(db: Session, env: str, start: datetime, end: datetime, statement: dict[str, Decimal]) -> dict[str, Any]:
    """Etsy's figures against the app's own estimates for the same days (the estimates are now superseded)."""
    est = dict(db.execute(select(LedgerEntry.category, func.sum(LedgerEntry.amount_base)).where(
        LedgerEntry.environment == env, LedgerEntry.source == "fee_engine", LedgerEntry.occurred_at >= start,
        LedgerEntry.occurred_at <= end.replace(hour=23, minute=59)).group_by(LedgerEntry.category)).all())
    lines = []
    for cat in sorted(set(est) | set(statement)):
        s, e = statement.get(cat, D0), Decimal(est.get(cat) or 0)
        lines.append({"category": cat, "statement": finance.q(s), "app_estimate": finance.q(e), "difference": finance.q(s - e)})
    return {"reconciliation": lines,
            "explain": "Negative numbers are money out. The app's estimates for these days are replaced by Etsy's statement in every total."}


def _save(db: Session, env: str, report: dict) -> None:
    key = f"statement_import:{env}"
    row = db.scalar(select(Setting).where(Setting.key == key))
    from fastapi.encoders import jsonable_encoder
    val = jsonable_encoder(report)
    if row:
        row.value = val
    else:
        db.add(Setting(key=key, value=val))
    db.flush()


def last(db: Session, env: str) -> dict | None:
    row = db.scalar(select(Setting).where(Setting.key == f"statement_import:{env}"))
    return row.value if row else None
