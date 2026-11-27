"""One click: discover what to research, check it against outside data, and turn it into ranked opportunities."""
import logging
import re
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.errors import AppError, Blocked, ExternalError
from ...models import AiCall, CollectionRun, DataSource, KeywordCandidate, Observation, Opportunity, utcnow
from .. import compliance, guard, jobs, opportunities, research
from .. import settings as S
from ..ai import router
from ..catalog import TYPES
from ..platform import audit, notify
from . import sources as src
from . import store
from .store import Ctx

log = logging.getLogger(__name__)

STAGES = [("check", "Checking your data sources"), ("discover", "Discovering what to research"), ("retrieve", "Collecting market data"),
          ("suppliers", "Refreshing supplier costs"), ("clean", "Cleaning and verifying"), ("analyse", "Analysing trends"),
          ("ideas", "Creating product opportunities"), ("rank", "Scoring and ranking")]
RETRIEVE = ("alura", "dataforseo", "pinterest", "wikimedia", "etsy_market")
SUPPLY = ("printful", "printify")
SNAPSHOT_ONLY = {"google_trending", "alura", "pinterest", "etsy_market", "printful", "printify"}
PERIODS = {"today": 1, "7d": 7, "30d": 30}


def window(period: str, start: date | None = None, end: date | None = None) -> tuple[date, date]:
    today = utcnow().date()
    if period in PERIODS:
        return today - timedelta(days=PERIODS[period] - 1), today
    if end == today + timedelta(days=1):
        end = today  # your calendar may already be a day ahead of the server's
    if period != "custom" or not start or not end:
        raise AppError("bad_period", "Choose today, the last 7 or 30 days, or a start and end date")
    if start > end or end > today or (end - start).days > 730:
        raise AppError("bad_period", "Choose a range of up to two years that ends today or earlier")
    return start, end


def start(db: Session, period: str, actor: str, *, starts_on: date | None = None, ends_on: date | None = None, trigger: str = "manual"):
    """-> (run, job). Only one collection runs at a time; a second click joins the first."""
    guard.check_not_stopped(db)
    a, b = window(period, starts_on, ends_on)
    active = db.scalar(select(jobs.Job).where(jobs.Job.kind == "research.collect", jobs.Job.status.in_(("queued", "running", "cancelling"))))
    if active and (run := db.get(CollectionRun, active.params.get("run_id", ""))):
        return run, active
    run = CollectionRun(environment=S.workspace(db), period=period, starts_on=a, ends_on=b, trigger=trigger, started_by=actor, counts={}, sources={}, summary={},
                        stages=[{"key": k, "label": label, "status": "waiting", "detail": ""} for k, label in STAGES])
    db.add(run)
    db.flush()
    audit(db, "market", "collect_start", actor=actor, entity=run, summary=f"{period} {a} to {b}", details={"environment": run.environment})
    job = jobs.enqueue(db, "research.collect", {"run_id": run.id}, entity=run, dedupe="collect", trigger=trigger)
    if job.params.get("run_id") != run.id:  # another collection slipped in first: join it
        other = db.get(CollectionRun, job.params.get("run_id", ""))
        db.delete(run)
        db.commit()
        return other, job
    run.job_id = job.id
    db.commit()
    db.refresh(run)
    return run, job


def start_scheduled(db: Session, job):
    """The scheduler created the job first; give it a run."""
    m = S.load(db, S.Market)
    a, b = window(m.schedule_period)
    run = CollectionRun(environment=S.workspace(db), period=m.schedule_period, starts_on=a, ends_on=b, trigger=job.trigger, started_by=job.trigger, counts={},
                        sources={}, summary={}, stages=[{"key": k, "label": label, "status": "waiting", "detail": ""} for k, label in STAGES])
    db.add(run)
    db.flush()
    run.job_id = job.id
    job.entity_type, job.entity_id, job.params = run.__tablename__, run.id, {**job.params, "run_id": run.id}
    audit(db, "market", "collect_start", entity=run, summary=f"scheduled {m.schedule_period}")
    db.commit()
    return run, job


class Progress:
    def __init__(self, db: Session, run: CollectionRun, tick: Callable[[int, str], None]):
        self.db, self.run, self.tick = db, run, tick

    def stage(self, key: str, status: str, detail: str = "") -> None:
        self.run.stages = [{**s, "status": status, "detail": detail or s["detail"]} if s["key"] == key else s for s in self.run.stages]
        n = [k for k, _ in STAGES].index(key)
        self.db.commit()
        if status == "running":
            guard.check_not_stopped(self.db)
            self.tick(int((n + 0.3) / len(STAGES) * 100), dict(STAGES)[key])

    def source(self, key: str, **kw: Any) -> None:
        self.run.sources = {**self.run.sources, key: {**(self.run.sources.get(key) or {}), **jsonable_encoder(kw)}}
        self.db.commit()

    def count(self, **kw: int) -> None:
        self.run.counts = {**self.run.counts, **kw}
        self.db.commit()


def _guarded(p: Progress, ctx: Ctx, key: str, fn: Callable, *args) -> Any:
    """Runs one source. Whatever happens to it, the others continue."""
    db = p.db
    row = db.scalar(select(DataSource).where(DataSource.key == key))
    run_id = p.run.id
    if key in SNAPSHOT_ONLY and not ctx.includes_now:
        p.source(key, status="skipped", message="Only knows today, so it cannot describe a period that has ended")
        return None
    p.source(key, status="running", message="")
    row.last_attempt_at = utcnow()
    db.commit()
    before, had = store.usage(db, key)["month"], Decimal(str((p.run.sources.get(key) or {}).get("cost") or 0))
    try:
        out = fn(ctx, row, *args)
        db.commit()
        row.status, row.message, row.last_success_at = "ok", "", utcnow()
        msg = f"{ctx.pending[key]} keywords are still being prepared by the provider; they will be included next time" if ctx.pending.get(key) else ""
        p.source(key, status="ok", message=msg, cost=had + store.usage(db, key)["month"] - before, unit=src.SOURCES[key].unit)
        return out
    except jobs.Cancelled:
        raise
    except Exception as e:
        db.rollback()
        p.run = db.get(CollectionRun, run_id)
        ctx.run = p.run
        row = db.scalar(select(DataSource).where(DataSource.key == key))
        status, msg = "error", "Unexpected answer from this source"
        if isinstance(e, Blocked) and e.code == "emergency_stop":
            raise
        if isinstance(e, Blocked):
            status, msg = "limit" if e.code == "source_budget" else "blocked", e.message
        elif isinstance(e, ExternalError):
            status = {401: "expired", 402: "payment", 403: "denied", 429: "quota"}.get(e.http_status, "unreachable")
            msg = {"expired": "The credentials were refused. Reconnect it in Settings > Data sources.", "quota": "Its usage limit is reached. Try again later.",
                   "payment": "The provider now asks for payment, so this source was switched off. Nothing was bought.",
                   "denied": "Access was refused. Your plan or permissions at this provider may not include it.",
                   "unreachable": e.message}[status]
        elif isinstance(e, AppError):
            status, msg = "error", e.message
        else:
            log.exception("source %s failed", key)
        row.status, row.message = status, msg[:400]
        if status == "payment":  # a free source that starts charging is switched off until the owner decides
            row.enabled = False
            from ..platform import notify
            notify(db, f"{src.SOURCES[key].label} now asks for payment", "It was switched off. The other free sources keep working.", "warning",
                   "/costs", f"payment-{key}")
        audit(db, "market", "source_failed", entity=p.run, summary=f"{key}: {msg}"[:300], outcome="error")
        p.source(key, status=status, message=msg, cost=had + store.usage(db, key)["month"] - before, unit=src.SOURCES[key].unit)
        return None


# ---- discovery -----------------------------------------------------------------------------------
class Candidate(BaseModel):
    phrase: str = Field(min_length=3, max_length=80)
    topic: str = Field(max_length=60)
    theme: Literal["trend", "emerging_niche", "seasonal", "audience", "design_style", "personalized", "digital", "print_on_demand"]


class Candidates(BaseModel):
    candidates: list[Candidate] = Field(min_length=1, max_length=80)


AUDIENCES = ["teacher", "nurse", "dog lover", "cat lover", "houseplant", "gardening", "camping", "hiking", "coffee", "book club", "knitting", "baking",
             "fishing", "yoga", "running", "new mom", "grandparent", "bride", "retirement", "graduation", "beekeeping", "birdwatching", "pickleball", "sourdough"]
GIFTS = {"Christmas": "christmas", "Valentine": "valentines day", "Mother's Day": "mothers day", "Father's Day": "fathers day", "Halloween": "halloween",
         "Thanksgiving": "thanksgiving", "Easter": "easter", "New Year": "new year", "Independence": "4th of july", "Back to school": "back to school"}


def occasion(name: str) -> str:
    return next((v for k, v in GIFTS.items() if k.lower() in name.lower()), "")


LEAD_PRINTED, LEAD_DIGITAL = 28, 7  # days


def rule_candidates(events: list[dict], models: list[str], seed: int) -> list[tuple[str, str, str, str]]:
    """Without AI: occasions and evergreen audiences combined with products you sell. Rotates so each run covers new ground."""
    pod, dig = ["mug", "shirt", "tote bag"] if "pod" in models else [], ["printable wall art", "digital planner"] if "digital" in models else []
    out = []
    for e in events:
        occ = occasion(e["name"])
        days = (date.fromisoformat(e["date"]) - utcnow().date()).days
        # Printed goods need time to be made and delivered; a download only needs to be found.
        prods = [*(pod[:2] if days >= LEAD_PRINTED else []), *(dig[:1] if days >= LEAD_DIGITAL else [])]
        if occ:
            out += [(f"{occ} {p}", occ, "seasonal", f"{e['name']} on {e['date']}") for p in prods]
    out = out[:9]  # leave room for audiences
    k = seed % len(AUDIENCES)
    for n, a in enumerate(AUDIENCES[k:] + AUDIENCES[:k]):
        prods = [*pod, *dig]
        if prods:
            out.append((f"{a} {prods[n % len(prods)]}", a, "audience", "Evergreen audience list"))
    return list(dict.fromkeys(out))


_OK = re.compile(r"[a-z0-9][a-z0-9 '&\-]{2,79}")


def clean_phrase(s: str) -> str | None:
    p = research.norm_kw(re.sub(r"[“”\"#]", "", s))
    return p if _OK.fullmatch(p) and len(p.split()) <= 8 else None


def too_late(ctx: Ctx, phrase: str) -> str:
    """Why an occasion product would miss its occasion, or an empty string."""
    kind = next((TYPES[v] for pat, v in WORD_TYPE if re.search(pat, phrase)), None)
    need = LEAD_DIGITAL if kind and kind.model == "digital" else LEAD_PRINTED
    for occ, days in ctx.soon.items():
        if re.search(rf"\b{re.escape(occ).replace('days', 'days?')}\b", phrase.replace("'", "")) and days < need:
            return f"Only {days} days left, and buyers need about {need}"
    return ""


def add_candidate(ctx: Ctx, phrase: str, origin: str, *, topic: str = "", theme: str = "", detail: str = "") -> KeywordCandidate | None:
    p = clean_phrase(phrase)
    if not p:
        return None
    db = ctx.db
    c = db.scalar(select(KeywordCandidate).where(KeywordCandidate.environment == ctx.env, KeywordCandidate.phrase == p))
    if c is None:
        c = KeywordCandidate(environment=ctx.env, phrase=p, origin=origin, origin_detail=detail[:300], theme=theme, topic=(src.topic_of(topic) or src.topic_of(p))[:120])
        db.add(c)
    c.run_id, c.last_seen_at = ctx.run.id, utcnow()
    bad = [f for f in compliance.ip_scan(db, p) + compliance.policy_scan(p, ai_used=True) if f.severity == "block"]
    c.status, c.reason = ("rejected", bad[0].message) if bad else ("rejected", late) if (late := too_late(ctx, p)) else ("candidate", "")
    db.flush()
    return c


def discover(ctx: Ctx, p: Progress, ready: set[str], events: list[dict], alura_kws: list[str], pin_kws: list[str]) -> None:
    db, m, pref = ctx.db, S.load(ctx.db, S.Market), S.load(ctx.db, S.Preferences)
    for e in events:
        occ, days = occasion(e["name"]), (date.fromisoformat(e["date"]) - utcnow().date()).days
        if occ:
            ctx.soon[occ] = min(days, ctx.soon.get(occ, days))
    for k in alura_kws:
        add_candidate(ctx, k, "alura", theme="trend", detail="Alura rising Etsy keywords")
    for k in pin_kws:
        add_candidate(ctx, k, "pinterest", theme="trend", detail="Growing on Pinterest")
    note = ""
    if m.use_ai:
        types = [t.label for t in TYPES.values() if t.model in pref.business_models]
        lines = [f"Occasion: {e['name']} on {e['date']}" for e in events if ctx.soon.get(occasion(e["name"]), 99) >= LEAD_PRINTED][:20]
        lines += [f"Rising on Etsy: {k}" for k in alura_kws[:25]] + [f"Growing on Pinterest: {k}" for k in pin_kws[:25]]
        lines += [f"Google trending now (mostly news): {s}" for s in ctx.signals[:25]]
        try:
            r = router.run(db, agent="market_research", task="keyword discovery", tier="light", prompt="keyword_candidates", schema=Candidates,
                           variables=dict(count=m.max_keywords, models=", ".join(pref.business_models), types=", ".join(types), today=utcnow().date().isoformat(),
                                          countries=", ".join(ctx.countries), niches=", ".join(pref.niches) or "any"),
                           untrusted={"signals": "\n".join(lines) or "none"}, simulate=lambda: Candidates(candidates=[
                               Candidate(phrase=a, topic=b, theme="audience") for a, b, _, _ in rule_candidates(events, pref.business_models, 0)[:m.max_keywords]]))
            for c in r.value.candidates[:m.max_keywords]:
                add_candidate(ctx, c.phrase, "rules" if r.simulated else "ai", topic=c.topic, theme=c.theme,
                              detail="Built-in list (practice mode)" if r.simulated else f"Suggested by {r.provider}/{r.model}; unverified")
        except AppError as e:
            note = f"AI was not used: {e.message}"
    else:
        note = "AI is switched off for collection"
    if note:
        p.run.summary = {**p.run.summary, "ai_note": note}
    for phrase, topic, theme, why in rule_candidates(events, pref.business_models, utcnow().toordinal()):
        n = db.scalar(select(func.count()).select_from(KeywordCandidate).where(KeywordCandidate.run_id == ctx.run.id, KeywordCandidate.status != "rejected"))
        if n >= m.max_keywords + len(alura_kws) + len(pin_kws):
            break
        add_candidate(ctx, phrase, "calendar" if theme == "seasonal" else "rules", topic=topic, theme=theme, detail=why)
    rows = list(db.scalars(select(KeywordCandidate).where(KeywordCandidate.run_id == ctx.run.id, KeywordCandidate.status != "rejected")))
    # Guesses first: keywords that arrived from a data source are already checked by that source.
    rows.sort(key=lambda c: (c.origin in ("alura", "pinterest"), c.created_at))
    ctx.phrases = [c.phrase for c in rows]
    ctx.topics = [c.topic for c in rows if c.topic]


def validate(ctx: Ctx) -> dict[str, int]:
    """A candidate counts as verified only when an outside source returned a figure for that exact phrase."""
    n = {"validated": 0, "topic_only": 0, "unverified": 0}
    exact = set(ctx.db.scalars(select(Observation.keyword).where(
        Observation.environment == ctx.env, research.alive(), Observation.nature != "simulated",
        Observation.retrieved_at > utcnow() - timedelta(days=120),
        Observation.metric.in_(("search_volume", "google_searches", "pinterest_growth", "competition_listings")))))
    topical = set(ctx.db.scalars(select(Observation.keyword).where(Observation.environment == ctx.env, research.alive(), Observation.scope == "wikipedia")))
    for c in ctx.db.scalars(select(KeywordCandidate).where(KeywordCandidate.run_id == ctx.run.id, KeywordCandidate.status != "rejected")):
        c.status = "validated" if c.phrase in exact else "topic_only" if c.topic in topical else "unverified"
        n[c.status] += 1
    ctx.db.flush()
    return n


# ---- ideas ---------------------------------------------------------------------------------------
WORD_TYPE = [(r"\bhoodie", "hoodie"), (r"\bsweatshirt|\bcrewneck", "sweatshirt"), (r"\bshirts?\b|\btee\b|\bt-shirt", "tshirt"), (r"\bmugs?\b", "mug"),
             (r"\btote", "tote"), (r"\bplanner|\bjournal", "planner"), (r"\binvitation|\binvite", "invitation"), (r"\btemplate", "template"),
             (r"\bprintable|\bdigital (art|print)", "wall_art"), (r"\bposter|\bwall art|\bprint\b", "poster"), (r"\bgifts?\b", "gift")]


def rule_ideas(ctx: Ctx, keywords: list[str], count: int) -> list[Opportunity]:
    """Used when no AI is available: one plain idea per verified keyword that names a product you sell."""
    pref = S.load(ctx.db, S.Preferences)
    out: list[Opportunity] = []
    used: list[str] = []
    topics = {c.phrase: c.topic for c in ctx.db.scalars(select(KeywordCandidate).where(KeywordCandidate.environment == ctx.env))}
    for k in keywords:
        t = next((TYPES[v] for pat, v in WORD_TYPE if re.search(pat, k) and TYPES[v].model in pref.business_models), None)
        if not t:
            continue
        if sum(topics.get(k, "") == t2 for t2 in used) >= 2:
            continue  # variety: at most two ideas about the same subject
        used.append(topics.get(k, ""))
        kws = [k, *([topics[k]] if topics.get(k) and topics[k] != k else [])]
        o = opportunities.find_twin(ctx.db, ctx.env, t.key, kws)
        if o is not None and o.status not in ("new", "saved"):
            continue  # decided earlier
        if o is None:
            o = Opportunity(environment=ctx.env, run_id=ctx.run.id, name=k.title()[:150], business_model=t.model, product_type=t.key, category=t.etsy_category,
                            keywords=kws, concept=f"An original {t.label.lower()} for people looking for “{k}”. Add your own angle.", audience="", differentiation="",
                            risks=["Built by rules from keyword data; the creative idea still has to be yours"], origin="rules", inputs={}, scoring={},
                            economics={}, filters=[], evidence=[])
            ctx.db.add(o)
            ctx.db.flush()
        out.append(opportunities.evaluate(ctx.db, o))
        if len(out) >= count:
            break
    return out


def trends(ctx: Ctx) -> list[dict]:
    """Names and directions only: conclusions we may keep, not licensed figures."""
    out: dict[str, dict] = {}
    for o in ctx.db.scalars(select(Observation).where(Observation.environment == ctx.env, research.alive(), Observation.run_id == ctx.run.id,
                                                      Observation.metric.in_(("etsy_change_3m", "pinterest_growth")), Observation.value >= 20)
                            .order_by(Observation.value.desc()).limit(40)):
        out.setdefault(o.keyword, {"keyword": o.keyword, "direction": "rising", "where": "Etsy (Alura estimate)" if o.source == "alura" else "Pinterest"})
    for t in dict.fromkeys(ctx.topics):
        m = research.wiki_change(research.trend_series(ctx.db, ctx.env, t, "wikipedia_share_monthly"))
        if m is not None and abs(m) >= 15 and t not in out:
            out[t] = {"keyword": t, "direction": "rising" if m > 0 else "falling", "where": "Wikipedia interest, against last year"}
    return list(out.values())[:30]


# ---- the run -------------------------------------------------------------------------------------
def execute(db: Session, run: CollectionRun, tick: Callable[[int, str], None]) -> dict:
    began = utcnow()
    store.purge_expired(db)
    ctx = Ctx(db, run, S.load(db, S.Preferences).target_countries or ["US"])
    p = Progress(db, run, tick)

    p.stage("check", "running")
    rows = src.ensure_rows(db)
    ready = set()
    for k, r in rows.items():
        state, why = src.readiness(db, k, r)
        if state == "ready":
            ready.add(k)
            p.source(k, status="waiting")
        else:
            p.source(k, status=state, message=why)
    for k, s in src.SOURCES.items():
        if s.access == "unavailable":
            p.source(k, status="unavailable", message=s.note)
    p.stage("check", "done", f"{len(ready)} sources ready")

    p.stage("discover", "running")
    events = (_guarded(p, ctx, "calendar", src.calendar) if "calendar" in ready else None) or []
    if "google_trending" in ready:
        _guarded(p, ctx, "google_trending", src.google_trending)
    alura_kws = (_guarded(p, ctx, "alura", src.alura_trending) if "alura" in ready else None) or []
    pin_kws = (_guarded(p, ctx, "pinterest", src.pinterest) if "pinterest" in ready else None) or []
    discover(ctx, p, ready, events, alura_kws, pin_kws)
    p.count(keywords=len(ctx.phrases), occasions=len(events))
    p.stage("discover", "done", f"{len(ctx.phrases)} keywords to check")

    p.stage("retrieve", "running")
    fns = {"alura": src.alura, "dataforseo": src.dataforseo, "wikimedia": src.wikimedia, "etsy_market": src.etsy_market}
    for k in RETRIEVE:
        if k in ready and k in fns:
            tick(35, f"Collecting from {src.SOURCES[k].label}")
            _guarded(p, ctx, k, fns[k])
            p.count(records=sum(s.get("records", 0) for s in p.run.sources.values()))
    p.stage("retrieve", "done", f"{p.run.counts.get('records', 0)} new records")

    p.stage("suppliers", "running")
    for k in SUPPLY:
        if k in ready:
            _guarded(p, ctx, k, getattr(src, k))
    p.stage("suppliers", "done")

    p.stage("clean", "running")
    checked = validate(ctx)
    dup = sum(s.get("duplicates", 0) for s in p.run.sources.values())
    p.count(records=sum(s.get("records", 0) for s in p.run.sources.values()), duplicates=dup,
            rejected=sum(s.get("rejected", 0) for s in p.run.sources.values()), **checked)
    p.stage("clean", "done", f"{checked['validated']} verified, {dup} duplicates skipped")

    p.stage("analyse", "running")
    found = trends(ctx)
    p.run.summary = {**p.run.summary, "trends": found, "occasions": events[:12]}
    p.count(trends=len(found))
    p.stage("analyse", "done", f"{len(found)} trends")

    p.stage("ideas", "running")
    good = [c.phrase for c in db.scalars(select(KeywordCandidate).where(KeywordCandidate.run_id == run.id, KeywordCandidate.status == "validated"))]
    topical = [c for c in db.scalars(select(KeywordCandidate).where(KeywordCandidate.run_id == run.id, KeywordCandidate.status == "topic_only"))]
    want = S.load(db, S.Automation).opportunities_per_run
    made, note = [], ""
    if good or topical:
        known = good + list(dict.fromkeys(c.topic for c in topical))
        if S.load(db, S.Market).use_ai:
            try:
                made, _ = opportunities.generate(db, want, keywords=known, run_id=run.id)
            except AppError as e:
                note = e.message
        if not made and (note or not S.load(db, S.Market).use_ai):
            table = {r["keyword"]: i for i, r in enumerate(research.keyword_table(db, ctx.env, limit=2000))}
            growth = {c.phrase: research.wiki_change(research.trend_series(db, ctx.env, c.topic, "wikipedia_share_monthly")) or -100 for c in topical}
            ranked = sorted(good, key=lambda k: table.get(k, 9999)) + sorted(growth, key=lambda k: -growth[k])
            made = rule_ideas(ctx, ranked, want)
            note = f"Ideas were built by rules, without AI. {note}".strip()
    else:
        note = "No keyword could be verified by an outside source, so no opportunity was invented."
    run = p.run
    if good == [] and made:
        note = f"No exact phrase could be verified, only general interest in the topics. Treat these as weak ideas. {note}".strip()
    db.commit()
    p.stage("ideas", "done", f"{len(made)} opportunities")

    p.stage("rank", "running")
    for o in db.scalars(select(Opportunity).where(Opportunity.environment == ctx.env, Opportunity.status.in_(("new", "saved", "monitoring", "insufficient")),
                                                  ~Opportunity.data_expired)):
        opportunities.evaluate(db, o)
    made.sort(key=lambda o: (o.eligible, o.score), reverse=True)
    ids = [o.id for o in made]
    fresh = [o for o in made if o.run_id == run.id]
    run.summary = {**run.summary, "ideas_note": note, "opportunities": [{"id": i} for i in ids]}
    run.ai_cost_usd = db.scalar(select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(
        AiCall.created_at >= began, AiCall.agent.in_(("market_research", "product_discovery")))) or Decimal(0)
    p.count(opportunities=len(fresh), refreshed=len(made) - len(fresh), eligible=sum(o.eligible for o in made))
    tips = []
    states = {k: s.get("status") for k, s in run.sources.items()}
    if states.get("alura") == "not_connected":
        tips.append({"text": "Connect Alura (free plan, 100 credits a month) for Etsy searches, competition and prices.", "link": "/settings?tab=sources"})
    if "pod" in S.load(db, S.Preferences).business_models and "printful" in ready and not src.get_credential(db, "printful"):
        tips.append({"text": "Add a free Printful token so shipping is known. Without it no profit can be calculated for printed products.",
                     "link": "/settings?tab=sources"})
    if "expired" in states.values():
        tips.append({"text": "Some credentials were refused. Reconnect them.", "link": "/settings?tab=sources"})
    run.summary = {**run.summary, "tips": tips}
    p.stage("rank", "done", f"{sum(o.eligible for o in made)} pass every check")

    failed = [k for k, s in run.sources.items() if s.get("status") in ("error", "unreachable", "expired", "denied", "quota", "limit", "blocked")]
    run.status, run.finished_at = "partial" if failed else "succeeded", utcnow()
    audit(db, "market", "collect_done", entity=run, summary=f"{run.counts.get('records', 0)} records, {len(made)} opportunities", details={
        "counts": run.counts, "failed_sources": failed, "ai_cost_usd": run.ai_cost_usd})
    notify(db, "Market research finished", f"{len(made)} opportunities, {run.counts.get('eligible', 0)} ready to make", "success", f"/opportunities?run={run.id}",
           f"run-{run.id}")
    db.commit()
    return {"run_id": run.id, "opportunities": len(made)}


def mark_stopped(db: Session, run_id: str, status: str, why: str) -> None:
    run = db.get(CollectionRun, run_id)
    if run and run.status == "running":
        run.status, run.finished_at = status, utcnow()
        run.summary = {**run.summary, "stopped": why}
        run.stages = [{**s, "status": "stopped"} if s["status"] in ("running", "waiting") else s for s in run.stages]
        db.commit()
