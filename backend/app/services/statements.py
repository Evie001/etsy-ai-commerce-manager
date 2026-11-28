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
LISTING = re.compile(r"listing\s*#?\s*(\d{5,})", re.I)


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


def read(text: str) -> list[dict[str, Any]]:
    """Every row, readable or not. A row that cannot be read carries `error` (what is wrong and how to fix it) instead
    of stopping the whole file. `hash` identifies the row: identical rows in one file are numbered, so re-importing the
    same or an overlapping statement finds the same identities and books nothing twice."""
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not rd.fieldnames or any(c not in rd.fieldnames for c in COLUMNS):
        raise AppError("bad_statement", "This does not look like an Etsy monthly statement CSV. Expected columns: " + ", ".join(COLUMNS)
                       + ". In Shop Manager open Finances > Monthly statements, choose the month and click Download CSV.")
    rows, seen = [], defaultdict(int)
    for i, r in enumerate(rd, start=2):
        if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
            continue
        key = hashlib.sha256("|".join(str(r.get(c, "")) for c in COLUMNS).encode()).hexdigest()[:32]
        seen[key] += 1
        net, amount, fees = money(r["Net"]), money(r["Amount"]), money(r["Fees & Taxes"])
        typ = (r["Type"] or "").strip().lower()
        if net is None and typ == "deposit":  # deposits carry the amount in the title, e.g. "USD 45.10 sent to your bank account"
            m = re.search(r"([\d.,]+)", r["Title"] or "")
            net = -money(m.group(1)) if m and money(m.group(1)) is not None else None
        error, when = "", None
        try:
            when = parse_date(r["Date"] or "")
        except AppError:
            error = f"The date “{r['Date']}” is not a date Etsy uses. Correct it in the file (for example October 27, 2026) or skip this row."
        if not error and net is None:
            error = "No amount could be read in the Net column. Check this row in the file; nothing was booked for it."
        info = (r["Info"] or "").strip()
        rows.append({"line": i, "date": when, "type": typ, "title": (r["Title"] or "").strip(), "info": info,
                     "currency": (r["Currency"] or "USD").strip().upper() or "USD", "amount": amount, "fees": fees, "net": net,
                     "order": (m.group(1) if (m := ORDER.search(f"{r['Title']} {r['Info']}")) else None),
                     "listing": (m.group(1) if (m := LISTING.search(info)) else None),
                     "hash": key if seen[key] == 1 else f"{key[:28]}n{seen[key]:03d}", "error": error})
    if not rows:
        raise AppError("empty_statement", "The statement has no rows")
    return rows


def parse(text: str) -> list[dict[str, Any]]:
    """Strict reading for the quick import: the first unreadable date stops it."""
    rows = read(text)
    for r in rows:
        if r["date"] is None:
            raise AppError("bad_date", r["error"])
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
        if how == "unknown" or r["net"] is None or r["error"]:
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


# ---- preview, owner choices, commit (the normal path) ------------------------------------------------------------------
# Row statuses shown before anything is booked:
#   ready        will be booked (or will create the order it describes) as shown
#   matched      already known to the app through another route (an order synchronised from Etsy); nothing is booked
#   duplicate    this exact row was booked by an earlier import; nothing is booked again
#   needs_choice the app cannot decide alone (which listing a sale belongs to, a row type it does not know): you choose
#   error        cannot be read; it is skipped and the message says what to fix in the file
def _ref(r: dict) -> str:
    return f"stmt:{r['hash']}"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _catalogue(db: Session, env: str) -> list[dict[str, Any]]:
    """Products the owner can attribute rows to, with their Etsy listing numbers and titles."""
    from ..models import Listing, Product
    out = []
    for p in db.scalars(select(Product).where(Product.environment == env, ~Product.archived).order_by(Product.created_at)):
        lis = list(db.scalars(select(Listing).where(Listing.product_id == p.id)))
        ids = {x for x in [p.etsy_listing_id, *(li.etsy_listing_id for li in lis)] if x}
        out.append({"id": p.id, "name": p.name, "listing_ids": sorted(ids),
                    "titles": [_norm(p.name), *(_norm(li.title) for li in lis if li.title)], "digital": p.business_model == "digital"})
    return out


def _by_listing(cat: list[dict], lid: str | None) -> dict | None:
    return next((c for c in cat if lid and lid in c["listing_ids"]), None)


def _by_title(cat: list[dict], title: str) -> list[dict]:
    t = _norm(title.split(":", 1)[1] if ":" in title else "")
    if len(t) < 4:
        return []
    return [c for c in cat if any(x and (x.startswith(t) or t.startswith(x)) for x in c["titles"])]


def _sale_candidates(r: dict, rows: list[dict], cat: list[dict]) -> tuple[list[dict], str]:
    """Which listing a sale belongs to, from the other rows of the same statement: a transaction fee on the same day
    names the listing. Several possibilities are never decided by the app."""
    same_day = [x for x in rows if x is not r and x["date"] and r["date"] and x["date"].date() == r["date"].date()
                and "transaction fee" in x["title"].lower()]
    found: dict[str, tuple[dict, str]] = {}
    for x in same_day:
        if (c := _by_listing(cat, x["listing"])) is not None:
            found.setdefault(c["id"], (c, f"the transaction fee on line {x['line']} names listing #{x['listing']}"))
        for c in _by_title(cat, x["title"]):
            found.setdefault(c["id"], (c, f"the transaction fee on line {x['line']} names “{x['title'].split(':', 1)[1].strip()}”"))
    why = "" if found else "No transaction fee on the same day names a listing the app knows."
    return [c | {"why": w} for c, w in found.values()], why


def _short(c: dict | None) -> dict | None:
    return {"id": c["id"], "name": c["name"]} if c else None


def _order_product(o: Order, cat: list[dict]) -> dict | None:
    ids = {i.product_id for i in o.items}
    if len(ids) != 1 or None in ids:
        return None
    pid = ids.pop()
    return next((_short(c) for c in cat if c["id"] == pid), {"id": pid, "name": ""})


def _counts(rows: list[dict]) -> dict[str, int]:
    c: dict[str, int] = defaultdict(int)
    for r in rows:
        c[r["status"]] += 1
    return dict(c)


def analyse(db: Session, env: str, rows: list[dict]) -> list[dict[str, Any]]:
    """What would happen to each row, given what the app already holds. Books nothing."""
    cat = _catalogue(db, env)
    orders = {o.external_id: o for o in db.scalars(select(Order).where(Order.environment == env))}
    known = set(db.scalars(select(LedgerEntry.external_ref).where(LedgerEntry.environment == env, LedgerEntry.external_ref.like("stmt:%"))))
    out = []
    for r in rows:
        cat_, how = classify(r) if not r["error"] else (None, "error")
        v: dict[str, Any] = {k: r[k] for k in ("line", "type", "title", "info", "currency", "order", "listing", "hash")}
        v |= {"date": r["date"].date().isoformat() if r["date"] else None, "amount": str(r["amount"]) if r["amount"] is not None else None,
              "net": str(r["net"]) if r["net"] is not None else None, "category": cat_, "handling": how, "product": None,
              "candidates": [], "options": [], "attribution": "shop", "message": ""}
        if how == "error":
            v |= {"status": "error", "message": r["error"]}
        elif how == "unknown":
            v |= {"status": "duplicate" if _ref(r) in known else "needs_choice", "options": ["shop", "skip"],
                  "message": f"Etsy row type “{r['type'] or 'blank'}” is not one the app knows. Book it as a shop-level item "
                             f"({r['net']} {r['currency']}) or skip it."}
        elif how in ("sale", "refund"):
            o = orders.get(r["order"]) if r["order"] else None
            if not r["order"]:
                v |= {"status": "duplicate" if _ref(r) in known else "needs_choice", "options": ["shop", "skip"],
                      "message": "This row names no order number. Book it as a shop-level item or skip it."}
            elif how == "refund" and o is not None and o.source == "etsy" and o.refunded:
                v |= {"status": "matched", "message": f"The refund is already known from order #{o.external_id} synchronised from Etsy."}
            elif how == "refund":
                prod = _order_product(o, cat) if o is not None else None
                v |= {"status": "duplicate" if _ref(r) in known else "ready", "product": prod, "attribution": "listing" if prod else "shop",
                      "message": f"Refund of order #{r['order']}" + (f" for {prod['name']}" if prod else ": the order is not in the app, booked as shop-level")}
            elif o is not None:
                v |= {"status": "duplicate" if o.source == "etsy_statement" else "matched", "product": _order_product(o, cat), "attribution": "listing",
                      "message": f"Order #{o.external_id} is already in the app" + (" from an earlier statement" if o.source == "etsy_statement"
                                                                                   else " (synchronised from Etsy)") + "; nothing is booked twice."}
            else:
                cands, why = _sale_candidates(r, rows, cat)
                if len(cands) == 1:
                    v |= {"status": "ready", "product": _short(cands[0]), "attribution": "listing",
                          "message": f"New order #{r['order']} for {cands[0]['name']}: {cands[0]['why']}."}
                else:
                    v |= {"status": "needs_choice", "options": ["product", "shop", "skip"],
                          "candidates": [_short(c) | {"why": c["why"]} for c in cands] or [_short(c) | {"why": ""} for c in cat],
                          "message": (f"Order #{r['order']} could belong to {len(cands)} listings. Choose which one." if cands else
                                      f"Order #{r['order']}: {why} Choose the listing it was for, or book it as a shop-level sale.")}
        else:  # fees, marketing, taxes, deposits
            v["status"] = "duplicate" if _ref(r) in known else "ready"
            if cat_ == "payout":
                v |= {"message": "Money sent to your bank: a cash movement, never profit.", "attribution": "cash"}
            elif r["order"] and r["order"] in orders:
                prod = _order_product(orders[r["order"]], cat)
                v |= {"product": prod, "attribution": "listing" if prod else "shop", "message": f"Linked to order #{r['order']}"}
            elif r["order"]:
                v |= {"order_pending": True, "message": f"Linked to order #{r['order']} once that order is booked from this statement"}
            elif r["listing"] and (c := _by_listing(cat, r["listing"])):
                v |= {"product": _short(c), "attribution": "listing", "message": f"Listing #{r['listing']} is {c['name']}"}
            elif r["listing"]:
                v |= {"message": f"Listing #{r['listing']} is not in the app, so this is booked as a shop-level cost. Add the listing first to attribute it."}
            else:
                v |= {"message": "Not tied to one listing: a shop-level cost."}
        out.append(v)
    # fee rows that name an order created from this same statement inherit its listing
    sale_product = {v["order"]: v["product"] for v in out if v["handling"] == "sale" and v["product"]}
    for v in out:
        if v.get("order_pending"):
            if sale_product.get(v["order"]):
                v |= {"product": sale_product[v["order"]], "attribution": "listing"}
            else:
                v["message"] = f"Order #{v['order']} is not in the app; if you book that sale below this follows it, otherwise it is shop-level."
    return out


def preview(db: Session, env: str, text: str, filename: str = "", actor: str = "owner") -> Any:
    """Reads the statement and stores what would happen to each row, for the owner to check. Books nothing."""
    from ..models import StatementImport
    rows = read(text)
    out = analyse(db, env, rows)
    dated = [r["date"] for r in rows if r["date"]]
    imp = StatementImport(environment=env, filename=filename[:255], sha256=hashlib.sha256(text.encode()).hexdigest(),
                          period_start=min(dated).date() if dated else None, period_end=max(dated).date() if dated else None,
                          status="preview", rows=out, actor=actor, report={"counts": _counts(out)}, resolutions={"text": text})
    db.add(imp)
    db.flush()
    return imp


def preview_view(imp: Any) -> dict[str, Any]:
    counts = _counts(imp.rows)
    return {"id": imp.id, "filename": imp.filename, "status": imp.status, "period": [imp.period_start, imp.period_end], "rows": imp.rows,
            "counts": counts, "needs_choice": counts.get("needs_choice", 0), "report": imp.report if imp.status == "committed" else None,
            "explain": {"ready": "Will be booked", "matched": "Already known from Etsy; nothing booked",
                        "duplicate": "Already booked by an earlier import; nothing booked again", "needs_choice": "Needs your choice",
                        "error": "Cannot be read; skipped (fix the file to include it)"}}


def commit(db: Session, imp: Any, resolutions: dict[str, dict], actor: str = "owner") -> dict[str, Any]:
    """Books the previewed statement with the owner's choices. Re-running it, or importing the same rows again, books
    nothing twice: every row has a stable identity, and an order is created only once."""
    from ..models import OrderItem, Product
    from . import orders as orders_service
    env = imp.environment
    if imp.status == "committed":
        raise AppError("already_committed", "This preview was already imported. Upload the file again to see its current state.")
    text = (imp.resolutions or {}).get("text") or ""
    raw = read(text)
    rows = analyse(db, env, raw)  # the state may have changed since the preview was shown
    by_line = {r["line"]: r for r in raw}
    pending = [v for v in rows if v["status"] == "needs_choice" and not (resolutions.get(str(v["line"])) or {}).get("action")]
    if pending:
        raise AppError("choices_needed", f"{len(pending)} row(s) need your choice before importing: lines " + ", ".join(str(v["line"]) for v in pending[:10]),
                       {"lines": [v["line"] for v in pending]})
    nature = "actual" if env == "live" else "simulated"
    booked, skipped, created, by_cat = 0, 0, [], defaultdict(lambda: D0)
    orders = {o.external_id: o for o in db.scalars(select(Order).where(Order.environment == env))}
    products = {p.id: p for p in db.scalars(select(Product).where(Product.environment == env))}
    sale_pid: dict[str, str] = {}
    for v in rows:  # 1. sales become orders (once), so their fees and refunds can attach to them
        if v["handling"] != "sale" or v["status"] not in ("ready", "needs_choice"):
            continue
        ch = resolutions.get(str(v["line"])) or {}
        r = by_line[v["line"]]
        if ch.get("action") == "skip":
            skipped += 1
            continue
        gross = r["amount"] if r["amount"] is not None else r["net"]
        if ch.get("action") == "shop" or not r["order"]:
            booked += _post(db, env, r, "revenue", gross, nature, None, None, by_cat)
            continue
        pid = ch.get("product_id") if ch.get("action") == "product" else (v["product"] or {}).get("id")
        if pid not in products:
            raise AppError("bad_choice", f"Line {v['line']}: choose one of your listings for order #{r['order']}")
        p = products[pid]
        # Paid and handled on Etsy already; the app only needs it for the books, so it is not sent to fulfilment.
        o = Order(environment=env, external_id=r["order"], ordered_at=r["date"], status="delivered", currency=r["currency"], subtotal=gross,
                  total=gross, tax=D0, discount=D0, shipping_charged=D0, refunded=D0, buyer="", source="etsy_statement", profit={}, issues=[],
                  items=[OrderItem(product_id=p.id, sku=p.sku, title=p.name, quantity=1, price=gross, is_digital=p.business_model == "digital",
                                   external_listing_id=p.etsy_listing_id or "")])
        db.add(o)
        db.flush()
        orders_service.process(db, o)  # revenue and the app's own fee estimate; the statement's real fees replace the estimate
        o.issues = [*[i for i in o.issues if i["code"] not in ("address_missing", "address_incomplete")],
                    {"severity": "info", "code": "from_statement", "acknowledged": True,
                     "message": f"Created from line {v['line']} of {imp.filename or 'a statement'}. Fulfilled on Etsy. The statement does not "
                                "say how many units were bought, so units are unknown."}]
        orders[o.external_id] = o
        sale_pid[o.external_id] = p.id
        created.append({"order": o.external_id, "product": p.name, "amount": str(gross), "line": v["line"]})
        booked += 1
    for v in rows:  # 2. fees, refunds, deposits and shop-level rows the owner chose to book
        if v["handling"] == "sale" or v["status"] in ("matched", "duplicate", "error"):
            continue
        ch = resolutions.get(str(v["line"])) or {}
        if ch.get("action") == "skip":
            skipped += 1
            continue
        r = by_line[v["line"]]
        o = orders.get(r["order"]) if r["order"] else None
        cat = v["category"] or ("refund" if v["handling"] == "refund" else "other")
        pid = ch.get("product_id") if ch.get("action") == "product" else (v["product"] or {}).get("id")
        if pid is None and o is not None:
            pid = sale_pid.get(o.external_id) or (_order_product(o, []) or {}).get("id")
        if cat == "payout":
            booked += _post(db, env, r, cat, -r["net"], nature, None, None, by_cat)
        else:
            booked += _post(db, env, r, cat, r["net"], nature, o.id if o else None, pid, by_cat)
    skipped += sum(1 for v in rows if v["status"] == "error")
    start = end = None
    if imp.period_start:
        start = datetime.combine(imp.period_start, datetime.min.time(), tzinfo=UTC)
        end = datetime.combine(imp.period_end, datetime.min.time(), tzinfo=UTC).replace(hour=12)
        _add_window(db, env, start, end)
    counts = _counts(rows)
    recon = reconcile(db, env, start, end, by_cat) if start else {"reconciliation": []}
    report = recon | {
        "period": [imp.period_start.isoformat() if imp.period_start else None, imp.period_end.isoformat() if imp.period_end else None],
        "rows": len(rows), "posted": booked, "duplicates": counts.get("duplicate", 0) + counts.get("matched", 0), "skipped": skipped,
        "errors": [{"line": v["line"], "message": v["message"]} for v in rows if v["status"] == "error"], "orders_created": created,
        "counts": counts, "import_id": imp.id, "filename": imp.filename,
        "unknown_rows": [{"line": v["line"], "type": v["type"], "title": v["title"]} for v in rows if v["handling"] == "unknown"],
        "sales_rows": sum(1 for v in rows if v["handling"] == "sale"), "sales_without_order": [], "sales_posted": True,
        "format_note": "Parsed with the expected Etsy statement columns; not yet checked against a real downloaded file.",
        "imported_at": utcnow().isoformat(), "by": actor}
    from fastapi.encoders import jsonable_encoder
    imp.rows, imp.resolutions, imp.report = rows, jsonable_encoder(resolutions), jsonable_encoder(report)
    imp.status, imp.committed_at = "committed", utcnow()
    _save(db, env, report)
    db.flush()
    return report


def _post(db: Session, env: str, r: dict, cat: str, amount: Decimal | None, nature: str, order_id: str | None, product_id: str | None,
          by_cat: dict) -> int:
    if amount is None:
        return 0
    le = finance.post(db, environment=env, category=cat, amount=amount, currency=r["currency"], occurred_at=r["date"], nature=nature,
                      source="etsy_statement", external_ref=_ref(r), order_id=order_id, product_id=product_id,
                      description=f"{r['title']} ({r['info']}) · statement line {r['line']}"[:500])
    if le is None:
        return 0
    by_cat[cat] += amount
    return 1


def trace(db: Session, env: str, ref: str | None) -> dict[str, Any] | None:
    """Where a booked statement row came from: the import, its file name and line."""
    from ..models import StatementImport
    if not ref or not ref.startswith("stmt:"):
        return None
    h = ref.removeprefix("stmt:")
    for imp in db.scalars(select(StatementImport).where(StatementImport.environment == env, StatementImport.status == "committed")
                          .order_by(StatementImport.committed_at)):
        for v in imp.rows:
            if v.get("hash") == h:
                return {"import_id": imp.id, "filename": imp.filename, "line": v["line"], "date": v["date"], "title": v["title"]}
    return None


def trace_sale(db: Session, env: str, order_number: str) -> dict[str, Any] | None:
    """The statement line an order was created from (statement-only shops have no other record of the sale)."""
    from ..models import StatementImport
    for imp in db.scalars(select(StatementImport).where(StatementImport.environment == env, StatementImport.status == "committed")
                          .order_by(StatementImport.committed_at)):
        for v in imp.rows:
            if v.get("handling") == "sale" and v.get("order") == order_number:
                return {"import_id": imp.id, "filename": imp.filename, "line": v["line"], "date": v["date"], "title": v["title"]}
    return None
