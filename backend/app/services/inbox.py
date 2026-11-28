"""Research Inbox: the owner brings research in, checks it, corrects it, and only then does it become evidence.

Inputs: a pasted keyword list (phrases to investigate, which are never evidence by themselves), a manual observation,
or a CSV/XLSX file. A file is read into a preview with a column mapping the owner can change; each row is validated
(numbers, currency for prices, dates, duplicates) and can be corrected or skipped. Nothing is stored as an
observation until the owner confirms the preview.

Every observation says what kind of evidence it is, because each tells something different:
  etsy         measured on Etsy (Marketplace Insights, the search results page, Shop Manager)
  third_party  an estimate of Etsy activity by a third party (eRank, Alura, EverBee...)
  indirect     a signal outside Etsy (Google, Pinterest, social media): interest, not purchases
A hypothesis or a buyer quote is stored as a customer note, never as a number.

Rules kept from the rest of the app: a missing figure is never invented; figures from a source with a retention limit
(Alura: 24 hours) expire on the same schedule as the automatic collection; individual competitor listings are not kept,
only aggregates (several asking prices for one phrase become their median and count).
"""
import csv
import hashlib
import io
import re
import statistics
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import CustomerNeed, InboxItem, Observation, ResearchImport, utcnow
from . import research

KINDS = {
    "etsy": {"label": "Measured on Etsy", "scope": "etsy", "nature": "observed", "confidence": "high",
             "explain": "Counted by Etsy itself: Marketplace Insights, the number of results on Etsy search, Shop Manager."},
    "third_party": {"label": "Third-party estimate", "scope": "etsy", "nature": "estimated", "confidence": "medium",
                    "explain": "A tool's estimate of Etsy activity (eRank, Alura, EverBee). Useful, but not a measurement."},
    "indirect": {"label": "Indirect signal", "scope": "indirect", "nature": "observed", "confidence": "low",
                 "explain": "Interest outside Etsy (Google, Pinterest, social media). It is not proof that anyone buys."},
}
# What each figure tells you. Shown next to the input so the owner picks the right one.
METRICS = {
    "search_volume": ("Searches per month", "per month", "How many people look for this phrase. Not how many buy."),
    "competition_listings": ("Competing listings", "listings", "How many listings show up for the phrase: how crowded it is."),
    "asking_price": ("Asking price", "currency", "What sellers ask. Not what buyers paid."),
    "sales_estimate": ("Sales per month (estimate)", "sales per month", "How many sales a tool thinks happen. A sign that people buy, if the tool is right."),
    "clicks": ("Clicks per month", "per month", "How many searchers click a result."),
    "google_searches": ("Google searches per month", "per month", "Interest on Google, not on Etsy."),
    "trend_index": ("Trend index (0-100)", "index 0-100", "Rising or falling interest. Never proof of purchases."),
}
STORE_AS = {"asking_price": "price_median"}
FIELDS = {"phrase": {"keyword", "keywords", "phrase", "query", "search term", "term", "tag", "search phrase"},
          "problem": {"buyer problem", "problem", "need", "customer problem"}, "date": {"date", "observed on", "as of", "day", "month"},
          "market": {"market", "country", "region", "geo"}, "currency": {"currency", "cur"}, "note": {"note", "notes", "comment"},
          "search_volume": research.METRICS["search_volume"][0], "competition_listings": research.METRICS["competition_listings"][0],
          "asking_price": {"price", "asking price", "avg price", "average price", "median price", "price (usd)"},
          "sales_estimate": {"sales", "est. sales", "estimated sales", "monthly sales", "sales per month", "est sales"},
          "clicks": research.METRICS["clicks"][0], "google_searches": research.METRICS["google_searches"][0],
          "trend_index": {"trend index", "interest", "trend"}}
RETENTION_HOURS = {"alura": 24}  # the same limit the Alura connector applies (market/sources.py)
CURRENCIES = ("USD", "EUR", "GBP", "MAD")
MAX_ROWS = 2000


def _h(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def auto_map(headers: list[str]) -> dict[str, str]:
    """{column index: field}. The owner can change every entry."""
    out: dict[str, str] = {}
    used: set[str] = set()
    for i, h in enumerate(headers):
        hh = _h(h).replace("(usa)", "").strip()
        for f, aliases in FIELDS.items():
            if f not in used and (hh in aliases or hh == f.replace("_", " ")):
                out[str(i)] = f
                used.add(f)
                break
    return out


def read_table(data: bytes, filename: str) -> tuple[list[str], list[list[str]]]:
    name = filename.lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001 - any unreadable workbook gets the same plain message
            raise AppError("bad_file", "This Excel file cannot be opened. Save it again as .xlsx or export it as CSV.") from e
        ws = wb.worksheets[0]
        rows = [["" if c is None else (c.date().isoformat() if isinstance(c, datetime) else str(c)) for c in r]
                for r in ws.iter_rows(values_only=True, max_row=MAX_ROWS + 20)]
    elif name.endswith(".csv") or name.endswith(".txt"):
        text = research._decode(data)  # noqa: SLF001 - the same tolerant decoding as the market imports
        rows = list(csv.reader(io.StringIO(text)))
    else:
        raise AppError("bad_file", "Choose a .csv or .xlsx file")
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if len(rows) < 2:
        raise AppError("bad_file", "The file needs a header row and at least one row of figures")
    head = next((i for i, r in enumerate(rows[:10]) if any(_h(c) in FIELDS["phrase"] for c in r)), 0)
    return [str(c) for c in rows[head]], [[str(c) for c in r] for r in rows[head + 1:head + 1 + MAX_ROWS]]


def _num(v: str) -> tuple[Decimal | None, str]:
    s = (v or "").strip()
    if not s or s.lower() in ("-", "--", "n/a", "na", "unknown", "?"):
        return None, ""
    n = research.parse_number(re.sub(r"[€£]|MAD|USD|EUR|GBP", "", s, flags=re.I))
    if n is None:
        return None, f"“{v}” is not a number"
    if n < 0:
        return None, f"“{v}” is negative"
    return n, ""


def _date(v: str, fallback: date | None) -> tuple[date | None, str]:
    s = (v or "").strip()
    if not s:
        return fallback, ""
    for fmt in ("%Y-%m-%d", "%Y-%m", "%d/%m/%Y", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            d = datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).date()
            break
        except ValueError:
            continue
    else:
        return None, f"“{v}” is not a date (use 2026-11-20)"
    if d > utcnow().date():
        return None, f"{d} is in the future"
    return d, ""


def _price_currency(v: str) -> str:
    s = (v or "").upper()
    return next((c for c, sym in (("USD", "$"), ("EUR", "€"), ("GBP", "£"), ("MAD", "MAD")) if c in s or sym in s), "")


def build_rows(headers: list[str], table: list[list[str]], mapping: dict[str, str], ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Proposed rows: one per input row, with every figure it holds."""
    out = []
    for n, r in enumerate(table, start=1):
        cell = {f: (r[int(i)] if int(i) < len(r) else "") for i, f in mapping.items()}
        row = {"n": n, "phrase": research.norm_kw(cell.get("phrase", "")), "problem": cell.get("problem", "").strip()[:400],
               "date": cell.get("date", "").strip(), "market": cell.get("market", "").strip().upper()[:8], "note": cell.get("note", "").strip()[:400],
               "currency": (cell.get("currency", "") or _price_currency(cell.get("asking_price", ""))).strip().upper()[:3],
               "values": {m: cell[m] for m in METRICS if m in cell and (cell[m] or "").strip()}, "skip": False}
        out.append(row)
    return validate(out, ctx)


def validate(rows: list[dict[str, Any]], ctx: dict[str, Any], db: Session | None = None, env: str | None = None) -> list[dict[str, Any]]:
    seen: dict[tuple, int] = {}
    for r in rows:
        issues = []
        if not r["phrase"]:
            issues.append("No phrase: type the search phrase or idea this row is about")
        if not r["values"] and not r["problem"] and not r["note"]:
            issues.append("No figure in this row")
        d, err = _date(r["date"], ctx.get("collected_on"))
        if err:
            issues.append(err)
        if d is None and not err:
            issues.append("No date: give the date the figures describe (or set it for the whole file)")
        clean = {}
        for m, v in r["values"].items():
            num, err = _num(v)
            if err:
                issues.append(f"{METRICS[m][0]}: {err}")
            elif num is not None:
                clean[m] = str(num)
        if "asking_price" in clean and not (r["currency"] or ctx.get("currency")):
            issues.append("A price needs its currency: add a currency column or choose one for the whole file")
        if r["currency"] and r["currency"] not in CURRENCIES:
            issues.append(f"Currency “{r['currency']}” is not supported (USD, EUR, GBP, MAD)")
        r["clean"], r["observed_on"], r["issues"] = clean, d.isoformat() if d else None, issues
        key = (r["phrase"], tuple(sorted(clean.items())), r["observed_on"], r["market"])
        r["duplicate"] = None
        if r["phrase"] and clean and key in seen:
            r["duplicate"] = f"Same as row {seen[key]} of this file"
        else:
            seen.setdefault(key, r["n"])
        if db is not None and not r["duplicate"] and clean and r["observed_on"]:
            same = [m for m, v in clean.items() if (o := _existing(db, env, ctx, r, m)) is not None and o.value == Decimal(v).quantize(Decimal("0.0001"))]
            if same and len(same) == len(clean):
                r["duplicate"] = "Already in your research with the same figures"
        r["status"] = "skipped" if r["skip"] else "error" if issues else "duplicate" if r["duplicate"] else "ok"
    return rows


def _fp(ctx: dict, r: dict, metric: str) -> str:
    stored = STORE_AS.get(metric, metric)
    return hashlib.sha256("|".join((f"inbox:{ctx['source']}", stored, r["phrase"], r["market"] or ctx.get("country", ""), r["observed_on"] or "")).encode()).hexdigest()


def _existing(db: Session, env: str, ctx: dict, r: dict, metric: str) -> Observation | None:
    return db.scalar(select(Observation).where(Observation.environment == env, Observation.fingerprint == _fp(ctx, r, metric)))


def context(item: InboxItem) -> dict[str, Any]:
    n = item.notes[0] if item.notes and isinstance(item.notes[0], dict) else {}
    return {"source": item.source or "my research", "kind": n.get("evidence_kind", "third_party"), "collected_on": item.collected_on,
            "country": item.country, "currency": n.get("currency", ""), "reference": item.reference}


def start(db: Session, env: str, *, data: bytes, filename: str, source: str, evidence_kind: str, collected_on: date | None, country: str,
          currency: str, reference: str, actor: str) -> InboxItem:
    if evidence_kind not in KINDS:
        raise AppError("bad_kind", "Say what kind of evidence this file holds")
    if not source.strip():
        raise AppError("source_required", "Say where these figures come from (for example eRank, Etsy search, Alura)")
    headers, table = read_table(data, filename)
    sha = hashlib.sha256(data + f"|{source}|{evidence_kind}".encode()).hexdigest()
    old = db.scalar(select(InboxItem).where(InboxItem.environment == env, InboxItem.sha256 == sha))
    if old is not None:
        if old.status == "verified":
            raise AppError("already_imported", f"This file was already imported on {old.verified_at.date() if old.verified_at else ''}. Nothing was added twice.",
                           {"inbox_id": old.id})
        return old
    mapping = auto_map(headers)
    ctx = {"source": source.strip(), "kind": evidence_kind, "collected_on": collected_on, "country": country.upper()[:8], "currency": currency}
    item = InboxItem(environment=env, kind="xlsx" if filename.lower().endswith(".xlsx") else "csv", filename=filename[:255], sha256=sha,
                     source=source.strip()[:160], reference=reference[:2000], collected_on=collected_on, country=country.upper()[:8],
                     scope=KINDS[evidence_kind]["scope"], nature=KINDS[evidence_kind]["nature"], status="needs_review",
                     text="", notes=[{"evidence_kind": evidence_kind, "currency": currency, "headers": headers, "mapping": mapping, "table": table, "by": actor}])
    item.rows = validate(build_rows(headers, table, mapping, ctx), ctx, db, env)
    db.add(item)
    db.flush()
    return item


def remap(db: Session, item: InboxItem, mapping: dict[str, str], *, currency: str | None = None, collected_on: date | None = None) -> InboxItem:
    _open(item)
    n = dict(item.notes[0])
    valid = set(FIELDS)
    if any(f not in valid for f in mapping.values()):
        raise AppError("bad_mapping", "Unknown field in the mapping")
    if "phrase" not in mapping.values():
        raise AppError("bad_mapping", "Choose which column holds the phrase")
    n["mapping"] = {k: v for k, v in mapping.items() if v}
    if currency is not None:
        n["currency"] = currency
    if collected_on is not None:
        item.collected_on = collected_on
    item.notes = [n]
    ctx = context(item)
    item.rows = validate(build_rows(n["headers"], n["table"], n["mapping"], ctx), ctx, db, item.environment)
    return item


def correct(db: Session, item: InboxItem, n: int, changes: dict[str, Any]) -> InboxItem:
    _open(item)
    rows = [dict(r) for r in item.rows]
    r = next((x for x in rows if x["n"] == n), None)
    if r is None:
        raise AppError("bad_row", "That row is not in this file")
    for k in ("phrase", "date", "market", "currency", "problem", "note"):
        if k in changes and changes[k] is not None:
            r[k] = research.norm_kw(changes[k]) if k == "phrase" else str(changes[k]).strip()[:400]
    if isinstance(changes.get("values"), dict):
        r["values"] = {m: str(v) for m, v in changes["values"].items() if m in METRICS and str(v or "").strip()}
    if "skip" in changes:
        r["skip"] = bool(changes["skip"])
    r["corrected"] = True
    ctx = context(item)
    item.rows = validate(rows, ctx, db, item.environment)
    return item


def _open(item: InboxItem) -> None:
    if item.status != "needs_review":
        raise AppError("closed", "This import is already finished")


def confirm(db: Session, item: InboxItem, actor: str) -> dict[str, Any]:
    """Stores the checked rows as observations. Rows with errors, duplicates and skipped rows are not stored."""
    _open(item)
    ctx = context(item)
    item.rows = validate([dict(r) for r in item.rows], ctx, db, item.environment)
    k = KINDS[ctx["kind"]]
    imp = ResearchImport(source="inbox", filename=item.filename or "manual entry", notes=f"{k['label']} from {ctx['source']}")
    db.add(imp)
    db.flush()
    exp = utcnow() + timedelta(hours=RETENTION_HOURS[key]) if (key := ctx["source"].lower().split()[0] if ctx["source"] else "") in RETENTION_HOURS else None
    stored = updated = 0
    prices: dict[tuple, list[tuple[Decimal, str, dict]]] = {}
    phrases: set[str] = set()
    for r in item.rows:
        if r["status"] != "ok":
            continue
        phrases.add(r["phrase"])
        for m, v in r["clean"].items():
            if m == "asking_price":  # aggregated below: individual competitor prices are not kept
                prices.setdefault((r["phrase"], r["market"] or ctx["country"], r["observed_on"]), []).append((Decimal(v), r["currency"] or ctx["currency"], r))
                continue
            s, u = _put(db, item.environment, imp, ctx, k, r, m, Decimal(v), METRICS[m][1], exp, f"{ctx['source']}: {METRICS[m][0].lower()}")
            stored, updated = stored + s, updated + u
        if r["problem"] or r["note"]:
            db.add(CustomerNeed(environment=item.environment, inbox_id=item.id, topic=r["phrase"], kind="request" if r["problem"] else "observation",
                                need=r["problem"] or r["note"], quote=r["note"] or r["problem"], source=ctx["source"],
                                collected_on=date.fromisoformat(r["observed_on"]) if r["observed_on"] else None))
    for (phrase, market, on), vals in prices.items():
        curs = {c for _, c, _ in vals}
        if len(curs) != 1:
            continue  # mixed currencies are never averaged; validate() already asks for one currency per price
        cur = curs.pop()
        med = statistics.median([v for v, _, _ in vals])
        r = vals[0][2] | {"market": market, "observed_on": on}
        s, u = _put(db, item.environment, imp, ctx, k, r, "asking_price", med, cur, exp,
                    f"{ctx['source']}: median of {len(vals)} asking price(s) (individual listings are not stored)")
        stored, updated = stored + s, updated + u
    imp.rows, imp.skipped = stored + updated, sum(1 for r in item.rows if r["status"] != "ok")
    item.status, item.verified_by, item.verified_at, item.import_id = "verified", actor, utcnow(), imp.id
    n = dict(item.notes[0])
    n.pop("table", None)  # the raw file is not kept once its checked figures are stored
    item.notes = [n]
    affected = refresh_ideas(db, item.environment, phrases)
    return {"stored": stored, "updated": updated, "not_stored": imp.skipped, "phrases": sorted(phrases), "ideas_updated": affected,
            "expires": exp.isoformat() if exp else None}


def _put(db: Session, env: str, imp: ResearchImport, ctx: dict, k: dict, r: dict, metric: str, value: Decimal, unit: str, exp: datetime | None,
         detail: str) -> tuple[int, int]:
    fp = _fp(ctx, r, metric)
    old = db.scalar(select(Observation).where(Observation.environment == env, Observation.fingerprint == fp))
    if old is not None:
        if old.value == value.quantize(Decimal("0.0001")):
            return 0, 0
        old.value, old.retrieved_at, old.expires_at, old.import_id, old.unit = value, utcnow(), exp, imp.id, unit
        return 0, 1
    db.add(Observation(environment=env, import_id=imp.id, keyword=r["phrase"], metric=STORE_AS.get(metric, metric), value=value, unit=unit,
                       country=r["market"] or ctx["country"], source=f"inbox:{ctx['source']}"[:60], source_detail=detail[:500], retrieved_at=utcnow(),
                       confidence=k["confidence"], nature=k["nature"], scope=k["scope"], observed_on=date.fromisoformat(r["observed_on"]),
                       expires_at=exp, fingerprint=fp))
    db.flush()
    return 1, 0


def manual(db: Session, env: str, *, phrase: str, kind: str, metric: str | None, value: str | None, currency: str, observed_on: date | None,
           market: str, source: str, reference: str, text: str, actor: str) -> dict[str, Any]:
    """One observation typed in by hand. Numbers go through the same checks as a file; a hypothesis or a buyer quote is
    kept as a note, never as a number."""
    phrase = research.norm_kw(phrase)
    if not phrase:
        raise AppError("phrase_required", "Say which phrase or idea this is about")
    if kind in ("hypothesis", "customer"):
        if len(text.strip()) < 5:
            raise AppError("text_required", "Write the hypothesis or the buyer's words")
        n = CustomerNeed(environment=env, topic=phrase, kind="hypothesis" if kind == "hypothesis" else "complaint", need=text.strip()[:2000],
                         quote=text.strip()[:2000], source=(source.strip() or ("my own hypothesis" if kind == "hypothesis" else "buyer words"))[:160],
                         collected_on=observed_on or utcnow().date())
        db.add(n)
        db.flush()
        refresh_ideas(db, env, {phrase})
        return {"note_id": n.id, "stored": 0}
    if metric not in METRICS:
        raise AppError("bad_metric", "Choose what the figure measures")
    if kind not in KINDS:
        raise AppError("bad_kind", "Say what kind of evidence this is")
    if not source.strip():
        raise AppError("source_required", "Say where this figure comes from")
    sha = hashlib.sha256(f"manual|{phrase}|{metric}|{value}|{observed_on}|{source}|{utcnow().isoformat()}".encode()).hexdigest()
    item = InboxItem(environment=env, kind="manual", filename="", sha256=sha, source=source.strip()[:160], reference=reference[:2000],
                     collected_on=observed_on, country=market.upper()[:8], scope=KINDS[kind]["scope"], nature=KINDS[kind]["nature"],
                     status="needs_review", text="", notes=[{"evidence_kind": kind, "currency": currency, "by": actor}])
    ctx = context(item)
    item.rows = validate([{"n": 1, "phrase": phrase, "problem": "", "date": observed_on.isoformat() if observed_on else "", "market": market.upper()[:8],
                           "note": "", "currency": currency, "values": {metric: value or ""}, "skip": False}], ctx, db, env)
    r = item.rows[0]
    if r["status"] == "error":
        raise AppError("bad_observation", "; ".join(r["issues"]))
    db.add(item)
    db.flush()
    if r["status"] == "duplicate":
        item.status = "rejected"
        return {"stored": 0, "duplicate": r["duplicate"]}
    return confirm(db, item, actor)


def refresh_ideas(db: Session, env: str, phrases: set[str]) -> list[str]:
    """Re-scores open ideas whose phrases received new evidence, so the decision view is current."""
    from ..models import Opportunity
    from . import opportunities
    out = []
    for o in db.scalars(select(Opportunity).where(Opportunity.environment == env, Opportunity.status.in_(("new", "saved", "monitoring", "insufficient")))):
        if set(research.norm_kw(k) for k in o.keywords) & phrases:
            opportunities.evaluate(db, o)
            out.append(o.id)
    db.flush()
    return out


def view(item: InboxItem) -> dict[str, Any]:
    n = item.notes[0] if item.notes and isinstance(item.notes[0], dict) else {}
    counts: dict[str, int] = {}
    for r in item.rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"id": item.id, "kind": item.kind, "filename": item.filename, "status": item.status, "source": item.source, "evidence_kind": n.get("evidence_kind"),
            "evidence_label": KINDS.get(n.get("evidence_kind", ""), {}).get("label"), "collected_on": item.collected_on, "country": item.country,
            "currency": n.get("currency", ""), "headers": n.get("headers", []), "mapping": n.get("mapping", {}), "rows": item.rows[:500],
            "counts": counts, "created_at": item.created_at, "verified_at": item.verified_at, "verified_by": item.verified_by}


def recent(db: Session, env: str) -> list[dict[str, Any]]:
    return [{k: v for k, v in view(i).items() if k != "rows"} | {"rows": len(i.rows)} for i in db.scalars(
        select(InboxItem).where(InboxItem.environment == env).order_by(InboxItem.created_at.desc()).limit(20))]


def guide() -> dict[str, Any]:
    return {"kinds": [{"key": k, **v} for k, v in KINDS.items()] + [
        {"key": "hypothesis", "label": "My hypothesis", "explain": "What you believe and want to test. Kept as a note, never as a number."},
        {"key": "customer", "label": "Buyer words", "explain": "A complaint or request in a buyer's own words (a review, a message). Kept with its source."}],
        "metrics": [{"key": k, "label": v[0], "unit": v[1], "explain": v[2]} for k, v in METRICS.items()],
        "fields": sorted(FIELDS), "retention": {"alura": "Alura figures are kept 24 hours, as their terms ask."},
        "never": "A search count is not a sale, an asking price is not a paid price, and a trend is not proof of purchases."}

