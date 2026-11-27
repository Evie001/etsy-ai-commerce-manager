"""Market data sources. Each says plainly what it measures, what access it needs and how it was verified.

Availability was researched on 2026-11-25; see docs/MARKET_DATA.md for the evidence behind every status.
"""
import re
import xml.etree.ElementTree as ET  # noqa: S405 - DTDs are refused before parsing
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import AppError, Blocked, ExternalError
from ...models import DataSource, KeywordCandidate, Observation, SourceCall, SupplierItem, utcnow
from .. import research
from .. import settings as S
from ..engagement import seasonal_calendar
from ..guard import day_start
from ..http import request
from ..platform import get_credential, require_credential
from . import store
from .store import Ctx

D = Decimal


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    measures: str
    access: str            # open | key | paid | permission | unavailable
    credential: str = ""   # credential provider name
    unit: str = ""         # unit of its costs, empty when free
    daily: str = "0"
    monthly: str = "0"
    history: bool = False  # can answer for a past period
    verified: str = ""
    note: str = ""
    signup: str = ""


SOURCES: dict[str, Source] = {s.key: s for s in [
    Source("calendar", "Holidays and gift seasons", "Dates of holidays and gift occasions", "open", history=True,
           verified="Live on 2026-11-25", note="Nager.Date public holidays plus fixed gift dates. Says when, not how much."),
    Source("google_trending", "Google Trending Now", "What people in a country search for right now, mostly news", "open",
           verified="Live on 2026-11-25", note="Google's own feed. Gives a minimum number of searches. Used as inspiration, never as product demand."),
    Source("wikimedia", "Wikipedia interest", "Views of Wikipedia articles about a topic", "open", history=True,
           verified="Live on 2026-11-25", note="Free and official. Shows whether a topic's share of reading rises, falls or is seasonal. Phone views only, as desktop "
           "figures contain automated traffic. Not shopping demand."),
    Source("alura", "Alura (Etsy data)", "Estimated Etsy searches, competing listings and average prices", "key", credential="alura",
           unit="credits", daily="30", monthly="100", verified="Contract and terms read; not run with a real key",
           note="Official API; the free plan includes 100 credits a month. Figures are Alura's estimates and are deleted after 24 hours, as its terms require.",
           signup="https://platform.alura.io/signup"),
    Source("pinterest", "Pinterest Trends", "Which Pinterest searches are growing", "key", credential="pinterest",
           verified="Official API description read; not run with a real token",
           note="Free with a Pinterest developer app. Gives growth, not volume, for today only.", signup="https://developers.pinterest.com/"),
    Source("dataforseo", "Google volumes (DataForSEO)", "Google Ads search volumes and 12 months of history", "paid", credential="dataforseo",
           unit="USD", daily="0.20", monthly="3", history=True, verified="Documentation read; not run with a real account",
           note="About $0.09 for up to 1,000 keywords, prepaid from $50 by you. Google searches, not Etsy searches.", signup="https://dataforseo.com/"),
    Source("printful", "Printful costs", "Production cost and stock; shipping with a token", "open", credential="printful",
           verified="Catalogue live on 2026-11-25; shipping not run with a real token",
           note="The catalogue needs no account. Add a free Printful token to include shipping, which profit needs."),
    Source("printify", "Printify shipping", "Shipping and availability of offers you already saved", "key", credential="printify",
           verified="Vendor API description read; not run with a real token", note="Printify's catalogue has no production prices."),
    Source("etsy_market", "Etsy search totals", "Competing listings and price median from Etsy's API", "permission", credential="etsy",
           verified="Not run", note="Etsy's API terms forbid analytics without Etsy's written permission. Off unless you confirm you have it.",
           signup="https://www.etsy.com/legal/api"),
    Source("erank", "eRank", "Etsy keyword estimates", "unavailable", note="No public API found. Import its CSV export instead."),
    Source("google_trends_api", "Google Trends API", "Search interest over time", "unavailable",
           note="Closed alpha with an application process. Import the CSV export instead.", signup="https://developers.google.com/search/apis/trends"),
    Source("keyword_planner", "Google Keyword Planner (direct)", "Google Ads search volumes", "unavailable",
           note="Needs brand verification, Basic access and an approved keyword-research use at Google. DataForSEO supplies the same data.",
           signup="https://developers.google.com/google-ads/api/docs/api-policy/access-levels"),
]}


def ensure_rows(db: Session) -> dict[str, DataSource]:
    have = {r.key: r for r in db.scalars(select(DataSource))}
    for k, s in SOURCES.items():
        if k not in have and s.access != "unavailable":
            # Anything that costs money or needs permission starts switched off.
            have[k] = DataSource(key=k, enabled=s.access in ("open", "key"), daily_limit=D(s.daily), monthly_limit=D(s.monthly), quota={}, config={})
            db.add(have[k])
    db.flush()
    return have


def readiness(db: Session, key: str, r: DataSource) -> tuple[str, str]:
    """-> (ready | disabled | practice | not_connected | permission | unavailable, plain reason)"""
    s = SOURCES[key]
    if s.access == "unavailable":
        return "unavailable", s.note
    if not r.enabled:
        return "disabled", "Switched off"
    if s.access == "permission" and not r.config.get("permission_confirmed_by"):
        return "permission", s.note
    from ..costs import SOURCE_OPS, allowed
    ok, why = allowed(db, SOURCE_OPS.get(key, "unknown"))
    if not ok:
        return "free_mode", why
    if s.access == "paid" and S.workspace(db) == "simulation":
        return "practice", "Costs real money, so it stays off in practice mode"
    if s.credential and s.access != "open" and not get_credential(db, s.credential):
        return "not_connected", "Add its key in Settings > Data sources"
    return "ready", ""


def require_etsy_permission(db: Session) -> None:
    r = ensure_rows(db)["etsy_market"]
    if not r.config.get("permission_confirmed_by"):
        raise Blocked("etsy_permission", "Etsy's API terms forbid using the API for analytics without Etsy's written permission. If you have it, confirm "
                      "that in Settings > Data sources.")


# ---- open sources --------------------------------------------------------------------------------
def calendar(ctx: Ctx, src: DataSource) -> list[dict]:
    """Upcoming occasions. Dates are facts; they carry no demand figure and are not stored as observations."""
    today = utcnow().date()
    out = {(e["name"], e["date"]) for e in seasonal_calendar(today, 5)}
    for c in ctx.countries[:3]:
        for y in {today.year, (today + timedelta(days=150)).year}:
            for h in request("Nager.Date", "GET", f"https://date.nager.at/api/v3/PublicHolidays/{y}/{quote(c)}").json():
                d = date.fromisoformat(h["date"])
                if today <= d <= today + timedelta(days=150):
                    out.add((str(h["name"])[:60], d.isoformat()))
    return [{"name": n, "date": d} for n, d in sorted(out, key=lambda x: x[1])]


def google_trending(ctx: Ctx, src: DataSource) -> None:
    ns = "{https://trends.google.com/trending/rss}"
    for c in ctx.countries[:2]:
        raw = request("Google Trends", "GET", f"https://trends.google.com/trending/rss?geo={quote(c)}", headers={"Accept": "text/xml"}).content
        if len(raw) > 2_000_000 or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
            raise ExternalError("Google Trends", "Unexpected feed format")
        for it in ET.fromstring(raw).iter("item"):  # noqa: S314
            title, traffic = it.findtext("title") or "", it.findtext(f"{ns}approx_traffic") or ""
            n = re.sub(r"[^\d]", "", traffic)
            pub = it.findtext("pubDate")
            day = parsedate_to_datetime(pub).astimezone(UTC).date() if pub else utcnow().date()
            if not title or not (ctx.start <= day <= ctx.end + timedelta(days=1)):
                continue
            ctx.signals.append(title[:100])
            if n:
                store.tally(ctx, src.key, store.put(
                    ctx, source="google_trending", keyword=title, metric="google_trending_min", value=n, scope="google_trends", nature="observed",
                    confidence="low", country=c, observed_on=day, detail=f"Google Trending Now feed, {c}. A minimum, all searches, not products"))


FILLER = {"t", "printables", "templates", "planners", "invitations", "posters", "hoodies", "sweatshirts", "totes", "bags", "journal", "gift", "gifts", "for", "the", "a", "an", "and", "of", "with", "custom", "personalized", "personalised", "funny", "cute", "shirt", "shirts", "tee",
          "tshirt", "mug", "mugs", "tote", "bag", "hoodie", "sweatshirt", "poster", "print", "prints", "printable", "wall", "art", "digital", "planner",
          "template", "invitation", "sticker", "design", "svg", "png", "ideas", "decor", "retro", "vintage", "minimalist", "to", "my", "her", "him", "day"}


def topic_of(phrase: str) -> str:
    words = [w for w in research.norm_kw(phrase).split() if w not in FILLER]
    return " ".join(words[:3])


def wikimedia(ctx: Ctx, src: DataSource) -> None:
    topics = [t for t in dict.fromkeys(ctx.topics) if t][:24]
    articles: dict[str, str] = {}
    for i in range(0, len(topics), 40):
        chunk = topics[i:i + 40]
        asked = {t[:1].upper() + t[1:]: t for t in chunk}
        q = request("Wikipedia", "GET", "https://en.wikipedia.org/w/api.php", params={
            "action": "query", "titles": "|".join(asked), "redirects": 1, "prop": "pageprops", "format": "json", "formatversion": 2}).json()["query"]
        hop = {x["from"]: x["to"] for x in [*q.get("normalized", []), *q.get("redirects", [])]}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for title, t in asked.items():
            to = title
            for _ in range(3):
                to = hop.get(to, to)
            p = pages.get(to)
            # An ambiguous or missing page says nothing about this topic, so it is skipped rather than guessed.
            if p and not p.get("missing") and "disambiguation" not in (p.get("pageprops") or {}):
                articles[t] = to
    last = utcnow().date() - timedelta(days=1)
    month_end = min(ctx.end, last).replace(day=1) - timedelta(days=1)  # last complete month
    first = date(month_end.year - 2, month_end.month, 1)
    root = "https://wikimedia.org/api/rest_v1/metrics/pageviews"
    # Phones only: desktop figures contain large bursts of automated reading. And as a share of all reading, because the
    # site as a whole loses readers, which would make every topic look like it is falling.
    totals = {x["timestamp"][:6]: x["views"] for x in request(
        "Wikimedia", "GET", f"{root}/aggregate/en.wikipedia/mobile-web/user/monthly/{first:%Y%m%d}00/{month_end:%Y%m%d}00").json().get("items", [])}
    for t, title in articles.items():
        base = f"{root}/per-article/en.wikipedia/mobile-web/user/{quote(title.replace(' ', '_'), safe='')}"
        detail = f"English Wikipedia article “{title}”, phone views by people worldwide (Wikimedia API)"
        jobs = [("monthly", first, month_end, "wikipedia_share_monthly")]
        d0, d1 = max(ctx.start, ctx.end - timedelta(days=90)), min(ctx.end, last)
        jobs.append(("daily", d0 if d0 <= d1 else d1, d1, "wikipedia_views"))
        for gran, a, b, metric in jobs:
            try:
                items = request("Wikimedia", "GET", f"{base}/{gran}/{a:%Y%m%d}00/{b:%Y%m%d}00").json().get("items", [])
            except ExternalError as e:
                if e.http_status == 404:
                    continue  # no data for this range is not zero views
                raise
            for x in items:
                ts = x["timestamp"]
                day = date(int(ts[:4]), int(ts[4:6]), int(ts[6:8]))
                value = x.get("views")
                if gran == "monthly":
                    value = round(value / totals[ts[:6]] * 1e6, 4) if value is not None and totals.get(ts[:6]) else None
                store.tally(ctx, src.key, store.put(
                    ctx, source="wikimedia", keyword=t, metric=metric, value=value, scope="wikipedia",
                    nature="estimated" if gran == "monthly" else "observed", confidence="low",
                    period=f"{day:%Y-%m}" if gran == "monthly" else day.isoformat(), observed_on=day,
                    detail=detail + (", per million of all phone views" if gran == "monthly" else "")))
        ctx.db.commit()  # keep what already arrived if a later request fails


# ---- Alura ---------------------------------------------------------------------------------------
ALURA = "https://api.alura.io/v1"


def _alura(db: Session, path: str, params=None):
    key = require_credential(db, "alura")["api_key"]
    return request("Alura", "GET", ALURA + path, headers={"Authorization": f"Bearer {key}"}, params=params, retries=2)


def alura_quota(db: Session, src: DataSource) -> dict:
    u = _alura(db, "/usage").json()
    src.quota = {"plan": u.get("plan"), "remaining": u["credits"]["remaining"], "allowance": u["credits"]["allowance"],
                 "resets_at": (u.get("period") or {}).get("end"), "checked_at": utcnow().isoformat()}
    db.flush()
    from ..costs import quota_warnings
    quota_warnings(db, "alura", {"used": src.quota["allowance"] - src.quota["remaining"], "allowance": src.quota["allowance"],
                                 "period_end": src.quota.get("resets_at") or src.quota.get("period_end")})
    return src.quota


def _alura_store(ctx: Ctx, src: DataSource, k: dict) -> None:
    as_of = datetime.fromisoformat(str(k["as_of"]).replace("Z", "+00:00")).date()
    exp = utcnow() + timedelta(hours=24)
    vol, comp, tr, mk = (k.get(x) or {} for x in ("volume", "competition", "trend", "market"))
    pct = lambda v: None if v is None else round(v * 100, 2)  # noqa: E731
    for metric, value, scope, what in (
            ("search_volume", vol.get("etsy_monthly"), "etsy", "Etsy searches a month"),
            ("google_searches", vol.get("google_monthly"), "google_search", "Google searches a month"),
            ("competition_listings", comp.get("competing_listings"), "etsy", "competing Etsy listings"),
            ("etsy_change_3m", pct(tr.get("change_3m")), "etsy", "three-month change in Etsy searches"),
            ("price_average", mk.get("avg_price_usd") or None, "etsy", "average price of ranking listings")):
        if value is None:
            continue
        store.tally(ctx, src.key, store.put(ctx, source="alura", keyword=k["keyword"], metric=metric, value=value, scope=scope, nature="estimated",
                                            confidence="medium", observed_on=as_of, expires_at=exp, detail=f"Alura estimate, English, all countries: {what}, as of {as_of}"))


def _settle(db: Session, call: SourceCall, resp, src: DataSource) -> None:
    cost = resp.headers.get("Alura-Credits-Cost")
    if cost is not None and cost.isdigit():
        call.cost = D(cost)
    left = resp.headers.get("Alura-Credits-Remaining")
    if left is not None and left.isdigit():
        src.quota = {**src.quota, "remaining": int(left), "checked_at": utcnow().isoformat()}
    call.status = "ok"
    db.commit()


def alura_trending(ctx: Ctx, src: DataSource) -> list[str]:
    """Rebuilt once a day by Alura and charged on every call, so it is read at most once per UTC day."""
    if ctx.db.scalar(select(SourceCall.id).where(SourceCall.source == "alura", SourceCall.what == "trending", SourceCall.status == "ok",
                                                 SourceCall.created_at >= day_start()).limit(1)):
        return list(ctx.db.scalars(select(KeywordCandidate.phrase).where(
            KeywordCandidate.environment == ctx.env, KeywordCandidate.origin == "alura", KeywordCandidate.last_seen_at >= day_start())))
    call = store.reserve(ctx.db, src, "credits", D(10), "trending", ctx.run.id)
    try:
        r = _alura(ctx.db, "/research/keywords/trending", {"language": "en", "limit": 50})
    except ExternalError:
        call.status, call.cost = "error", D(0)  # Alura does not charge for errors
        ctx.db.commit()
        raise
    _settle(ctx.db, call, r, src)
    out = []
    for k in r.json().get("data", []):
        _alura_store(ctx, src, k)
        out.append(research.norm_kw(k["keyword"]))
    return out


def alura(ctx: Ctx, src: DataSource) -> None:
    fresh = set(ctx.db.scalars(select(Observation.keyword).where(Observation.environment == ctx.env, Observation.source == "alura", research.alive())))
    todo = [p for p in ctx.phrases if p not in fresh]  # a repeated lookup would be charged again
    quota = alura_quota(ctx.db, src)
    u = store.usage(ctx.db, "alura")
    room = min(int(quota["remaining"]), int(src.daily_limit - u["today"]), int(src.monthly_limit - u["month"]))
    if todo and room <= 0:
        raise Blocked("source_budget", f"No Alura credits left within your limits ({quota['remaining']} left at Alura).")
    todo = todo[:max(0, min(room, 100))]
    if not todo:
        return
    call = store.reserve(ctx.db, src, "credits", D(len(todo)), "lookup", ctx.run.id)
    try:
        r = _alura(ctx.db, "/research/keywords", [("q", p) for p in todo] + [("language", "en")])
    except ExternalError:
        call.status, call.cost = "error", D(0)
        ctx.db.commit()
        raise
    _settle(ctx.db, call, r, src)
    body = r.json()
    for k in body.get("data", []):
        _alura_store(ctx, src, k)
    ctx.pending["alura"] = len(body.get("pending", [])) + len(body.get("unfetched", []))


# ---- Pinterest -----------------------------------------------------------------------------------
PIN = "https://api.pinterest.com/v5"
PIN_REGION = {"US": "US", "CA": "CA", "GB": "GB+IE", "IE": "GB+IE", "DE": "DE", "FR": "FR", "ES": "ES", "IT": "IT", "AU": "AU+NZ", "NZ": "AU+NZ",
              "BR": "BR", "MX": "MX"}


def _pin_token(db: Session) -> str:
    return require_credential(db, "pinterest")["access_token"]


def _pin_refresh(db: Session) -> bool:
    from ...core.security import encrypt_json
    from ...models import Credential
    c = require_credential(db, "pinterest")
    if not all(c.get(k) for k in ("refresh_token", "app_id", "app_secret")):
        return False
    t = request("Pinterest", "POST", f"{PIN}/oauth/token", auth=(c["app_id"], c["app_secret"]), retries=0,
                data={"grant_type": "refresh_token", "refresh_token": c["refresh_token"]}).json()
    c |= {"access_token": t["access_token"], "refresh_token": t.get("refresh_token") or c["refresh_token"]}
    db.scalar(select(Credential).where(Credential.provider == "pinterest")).secret = encrypt_json(c)
    db.commit()
    return True


def _pin_get(db: Session, path: str, params=None):
    for attempt in (1, 2):
        try:
            return request("Pinterest", "GET", PIN + path, headers={"Authorization": f"Bearer {_pin_token(db)}"}, params=params).json()
        except ExternalError as e:
            if e.http_status != 401 or attempt == 2 or not _pin_refresh(db):
                raise
    raise AssertionError


def pinterest(ctx: Ctx, src: DataSource) -> list[str]:
    found: list[str] = []
    today = utcnow().date()
    for region in dict.fromkeys(PIN_REGION[c] for c in ctx.countries if c in PIN_REGION):
        data = _pin_get(ctx.db, f"/trends/keywords/{quote(region, safe='+')}/top/growing", {"limit": 50})
        for t in data.get("trends", []):
            kw = research.norm_kw(t.get("keyword", ""))
            g = t.get("pct_growth_mom")
            if not kw or g is None:
                continue
            found.append(kw)
            cap = " (capped by Pinterest)" if abs(g) >= 10001 else ""
            store.tally(ctx, src.key, store.put(ctx, source="pinterest", keyword=kw, metric="pinterest_growth", value=g, scope="pinterest", nature="observed",
                                                confidence="medium", country=region, observed_on=today,
                                                detail=f"Pinterest Trends API, {region}: month on month change in searches{cap}"))
    return found


# ---- DataForSEO (Google Ads volumes) -------------------------------------------------------------
GEO = {"US": 2840, "GB": 2826, "CA": 2124, "AU": 2036, "DE": 2276, "FR": 2250, "ES": 2724, "IT": 2380, "NL": 2528, "IE": 2372, "NZ": 2554}


def dataforseo(ctx: Ctx, src: DataSource) -> None:
    c = require_credential(ctx.db, "dataforseo")
    country = next((x for x in ctx.countries if x in GEO), None)
    if not country:
        raise AppError("no_country", "None of your target countries is supported by this source")
    recent = set(ctx.db.scalars(select(Observation.keyword).where(
        Observation.environment == ctx.env, Observation.source == "dataforseo", Observation.country == country,
        Observation.retrieved_at > utcnow() - timedelta(days=14))))  # Google updates these monthly
    kws = [p for p in ctx.phrases if p not in recent and len(p) <= 80 and len(p.split()) <= 10 and re.fullmatch(r"[a-z0-9 '\-&]+", p)][:500]
    if not kws:
        return
    call = store.reserve(ctx.db, src, "USD", D("0.09"), "search volume", ctx.run.id)
    try:
        r = request("DataForSEO", "POST", "https://api.dataforseo.com/v3/keywords_data/google_ads/search_volume/live", auth=(c["login"], c["password"]),
                    json=[{"keywords": kws, "location_code": GEO[country], "language_code": "en"}], retries=0).json()
    except ExternalError as e:
        call.status = "error"
        if not e.ambiguous:
            call.cost = D(0)
        ctx.db.commit()
        raise
    call.cost, call.status = D(str(r.get("cost", "0.09"))), "ok"
    ctx.db.commit()
    task = (r.get("tasks") or [{}])[0]
    if r.get("status_code") != 20000 or task.get("status_code") != 20000:
        raise ExternalError("DataForSEO", str(task.get("status_message") or r.get("status_message"))[:200])
    for x in task.get("result") or []:
        kw, months = x.get("keyword"), x.get("monthly_searches") or []
        for m in months:
            day = date(m["year"], m["month"], 1)
            if m.get("search_volume") is not None:
                store.tally(ctx, src.key, store.put(ctx, source="dataforseo", keyword=kw, metric="google_searches_monthly", value=m["search_volume"],
                                                    scope="google_search", nature="estimated", confidence="medium", country=country, period=f"{day:%Y-%m}",
                                                    observed_on=day, detail=f"Google Ads monthly searches via DataForSEO, {country}"))
        if x.get("search_volume") is not None and months:
            newest = max(date(m["year"], m["month"], 1) for m in months)
            store.tally(ctx, src.key, store.put(ctx, source="dataforseo", keyword=kw, metric="google_searches", value=x["search_volume"],
                                                scope="google_search", nature="estimated", confidence="medium", country=country, observed_on=newest,
                                                detail=f"Google Ads average monthly searches via DataForSEO, {country}, through {newest:%Y-%m}"))


# ---- Etsy (only with written permission) ---------------------------------------------------------
def etsy_market(ctx: Ctx, src: DataSource) -> None:
    from ..etsy.client import market_snapshot
    require_etsy_permission(ctx.db)
    today = utcnow().date()
    for p in ctx.phrases[:25]:
        total, prices, cur = market_snapshot(ctx.db, p)
        ctx.db.commit()
        kw = dict(source="etsy_api", keyword=p, scope="etsy", nature="observed", confidence="high", observed_on=today,
                  detail=f"Etsy Open API, sample of {len(prices)} listings")
        store.tally(ctx, src.key, store.put(ctx, metric="competition_listings", value=total, **kw))
        if len(prices) >= 5 and cur == "USD":
            import statistics
            store.tally(ctx, src.key, store.put(ctx, metric="price_median", value=statistics.median(prices), **kw))


# ---- suppliers -----------------------------------------------------------------------------------
# One widely sold blank per product type, found by title so a renumbered catalogue cannot silently swap products.
PRINTFUL_PICK = {"tshirt": r"bella \+ canvas 3001\b", "hoodie": r"gildan 18500\b", "sweatshirt": r"gildan 18000\b", "mug": r"^white glossy mug$",
                 "tote": r"tote bag", "poster": r"^enhanced matte paper poster"}
SIZE_PICK = {"mug": r"11 ?oz", "poster": r"18\D{1,4}24", "tshirt": r"^(S|M|L|XL)$", "hoodie": r"^(S|M|L|XL)$", "sweatshirt": r"^(S|M|L|XL)$"}


def _pf(db: Session, method: str, path: str, **kw):
    c = get_credential(db, "printful")
    h = {"Authorization": f"Bearer {c['api_token']}"} if c and path.startswith("/shipping") else {}
    if h and c.get("store_id"):
        h["X-PF-Store-Id"] = c["store_id"]
    return request("Printful", method, "https://api.printful.com" + path, headers=h, **kw).json().get("result")


def printful(ctx: Ctx, src: DataSource) -> None:
    db, models = ctx.db, S.load(ctx.db, S.Preferences).business_models
    if "pod" not in models:
        return
    recent = db.scalar(select(SupplierItem.id).where(SupplierItem.environment == ctx.env, SupplierItem.provider == "printful",
                                                     SupplierItem.source.startswith("Printful API"), SupplierItem.shipping_cost.is_not(None),
                                                     SupplierItem.retrieved_at > utcnow() - timedelta(hours=6)).limit(1))
    if recent:
        return
    catalog = [p for p in _pf(db, "GET", "/products") if not p.get("is_discontinued")]
    country = next(iter(ctx.countries), "US")
    for t, pat in PRINTFUL_PICK.items():
        hit = sorted((p for p in catalog if re.search(pat, (p.get("title") or ""), re.I) and not re.search(r"all[- ]over|kids|youth|toddler", p["title"], re.I)),
                     key=lambda p: p["id"])
        if not hit:
            continue
        d = _pf(db, "GET", f"/products/{hit[0]['id']}")
        vs = [v for v in d["variants"] if v.get("in_stock") and re.search(SIZE_PICK.get(t, "."), str(v.get("size") or ""), re.I)]
        if not vs:
            continue
        n = Counter(v["price"] for v in vs)
        price = max(n, key=lambda x: (n[x], D(x)))  # the usual price, not the cheapest outlier; the higher one on a tie
        v = min((x for x in vs if x["price"] == price), key=lambda x: (x.get("color") != "White", x["id"]))
        ship = dmin = dmax = None
        if get_credential(db, "printful"):
            rates = _pf(db, "POST", "/shipping/rates", json={"recipient": {"country_code": country}, "currency": "USD",
                                                            "items": [{"variant_id": str(v["id"]), "quantity": 1}]})
            best = min(rates, key=lambda x: D(str(x["rate"])))
            ship, dmin, dmax = D(str(best["rate"])), best.get("minDeliveryDays"), best.get("maxDeliveryDays")
        i = db.scalar(select(SupplierItem).where(SupplierItem.environment == ctx.env, SupplierItem.provider == "printful",
                                                 SupplierItem.external_id == str(hit[0]["id"]), SupplierItem.variant == str(v["id"])))
        if i is None:  # stock moved to another variant: move the same row along instead of adding one
            i = db.scalar(select(SupplierItem).where(SupplierItem.environment == ctx.env, SupplierItem.provider == "printful",
                                                     SupplierItem.product_type == t, SupplierItem.source.startswith("Printful API")).limit(1))
        old = (i.production_cost, i.shipping_cost) if i else None
        if i is None:
            i = SupplierItem(environment=ctx.env, provider="printful", external_id=str(hit[0]["id"]), variant=str(v["id"]), title=hit[0]["title"][:255])
            db.add(i)
        i.external_id, i.variant, i.title = str(hit[0]["id"]), str(v["id"]), hit[0]["title"][:255]
        i.product_type, i.print_provider, i.currency, i.production_cost = t, "Printful", d["product"].get("currency") or "USD", D(str(v["price"]))
        if ship is not None:
            i.shipping_cost, i.delivery_days_min, i.delivery_days_max = ship, dmin, dmax
        i.in_stock, i.nature, i.retrieved_at = True, "observed", utcnow()
        i.regions = sorted({"GB" if r == "UK" else r for r in (v.get("availability_regions") or {}) if len(r) == 2 and r != "EU"})
        i.source = f"Printful API ({country})" if ship is not None else "Printful API (shipping unknown)"
        i.specs = {"size": v.get("size"), "color": v.get("color")}
        db.flush()
        store.tally(ctx, src.key, "duplicate" if old == (i.production_cost, i.shipping_cost) else "new")


def printify(ctx: Ctx, src: DataSource) -> None:
    from ..suppliers.adapters import Printify
    ad = Printify(ctx.db)
    country = next(iter(ctx.countries), "US")
    for i in ctx.db.scalars(select(SupplierItem).where(SupplierItem.environment == ctx.env, SupplierItem.provider == "printify",
                                                       SupplierItem.external_id.contains(":"))).all()[:20]:
        bp, pp = i.external_id.split(":")
        o = next((x for x in ad.offers(bp, country) if x.external_id == f"{bp}:{pp}"), None)
        if o is None:
            i.in_stock = False
        else:
            i.shipping_cost = o.shipping_cost if o.shipping_cost is not None else i.shipping_cost
            i.in_stock, i.regions = o.in_stock, o.regions
        i.retrieved_at = utcnow()
        store.tally(ctx, src.key, "new")


# ---- connection tests (never spend anything) -----------------------------------------------------
def test(db: Session, key: str) -> str:
    rows = ensure_rows(db)
    if key == "alura":
        q = alura_quota(db, rows["alura"])
        return f"Connected ({q['plan']} plan). {q['remaining']} of {q['allowance']} credits left this month."
    if key == "pinterest":
        _pin_get(db, "/trends/keywords/US/top/growing", {"limit": 1})
        return "Connected"
    if key == "dataforseo":
        c = require_credential(db, "dataforseo")
        r = request("DataForSEO", "GET", "https://api.dataforseo.com/v3/appendix/user_data", auth=(c["login"], c["password"])).json()
        if r.get("status_code") != 20000:
            raise ExternalError("DataForSEO", str(r.get("status_message"))[:200])
        bal = (((r.get("tasks") or [{}])[0].get("result") or [{}])[0].get("money") or {}).get("balance")
        rows["dataforseo"].quota = {"balance_usd": bal, "checked_at": utcnow().isoformat()}
        return f"Connected. Balance ${bal}" if bal is not None else "Connected"
    if key == "printful":
        n = len(_pf(db, "GET", "/categories").get("categories", []))
        if get_credential(db, "printful"):
            from ..suppliers.adapters import Printful
            return f"Catalogue reachable ({n} categories). " + Printful(db).test()
        return f"Catalogue reachable ({n} categories). Add a token to include shipping."
    if key == "printify":
        from ..suppliers.adapters import Printify
        return Printify(db).test()
    if key == "etsy_market":
        from ..etsy.client import test_key
        return test_key(db)
    if key == "wikimedia":
        n = request("Wikimedia", "GET", "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/Houseplant/monthly/"
                    f"{utcnow().date() - timedelta(days=62):%Y%m%d}00/{utcnow().date():%Y%m%d}00").json()
        return f"Reachable ({len(n.get('items', []))} recent months)"
    if key == "google_trending":
        raw = request("Google Trends", "GET", "https://trends.google.com/trending/rss?geo=US", headers={"Accept": "text/xml"}).content
        return f"Reachable ({raw.count(b'<item>')} trends)"
    if key == "calendar":
        return f"Reachable ({len(request('Nager.Date', 'GET', f'https://date.nager.at/api/v3/PublicHolidays/{utcnow().year}/US').json())} holidays)"
    raise AppError("unavailable", SOURCES[key].note if key in SOURCES else "Unknown source")
