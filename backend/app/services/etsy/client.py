"""Official Etsy Open API v3 (paths and fields taken from Etsy's published OpenAPI document, read 2026-11-24)."""
import base64
import hashlib
import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ...core.errors import AppError, Blocked, ExternalError
from ...core.security import decrypt_json, encrypt_json
from ...models import Setting, Shop, utcnow
from ..http import request
from ..platform import require_credential

BASE = "https://api.etsy.com/v3/application"
TOKEN_URL = "https://api.etsy.com/v3/public/oauth/token"  # noqa: S105
AUTH_URL = "https://www.etsy.com/oauth/connect"
SCOPES = "listings_r listings_w shops_r shops_w transactions_r transactions_w"


def api_key_header(cred: dict) -> str:
    return f"{cred['keystring']}:{cred['shared_secret']}"


# ---- OAuth ---------------------------------------------------------------------------------------
def start_oauth(db: Session, user_id: str) -> str:
    cred = require_credential(db, "etsy")
    if not cred["redirect_uri"].startswith("https://"):
        raise AppError("redirect_https", "Etsy requires an https:// redirect URI that exactly matches your app settings")
    verifier, state = secrets.token_urlsafe(64)[:96], secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    key = f"oauth:{hashlib.sha256(state.encode()).hexdigest()[:40]}"
    db.add(Setting(key=key, value={"secret": encrypt_json({"verifier": verifier}), "user": user_id,
                                   "expires": (utcnow() + timedelta(minutes=15)).isoformat()}))
    return AUTH_URL + "?" + urlencode({
        "response_type": "code", "client_id": cred["keystring"], "redirect_uri": cred["redirect_uri"],
        "scope": SCOPES, "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})


def finish_oauth(db: Session, user_id: str, redirected_url: str) -> Shop:
    """Accepts the full URL Etsy redirected to, so local setups work without a public callback server."""
    cred = require_credential(db, "etsy")
    qs = parse_qs(urlparse(redirected_url).query)
    if err := qs.get("error"):
        raise AppError("oauth_denied", f"Etsy returned: {err[0]}")
    code, state = (qs.get(k, [""])[0] for k in ("code", "state"))
    if not code or not state:
        raise AppError("oauth_incomplete", "Paste the complete address from your browser, including code and state")
    key = f"oauth:{hashlib.sha256(state.encode()).hexdigest()[:40]}"
    row = db.scalar(select(Setting).where(Setting.key == key).with_for_update())
    if not row or row.value["expires"] < utcnow().isoformat() or row.value["user"] != user_id:
        raise AppError("oauth_state", "This authorisation link is invalid or expired. Start again.")
    verifier = decrypt_json(row.value["secret"])["verifier"]
    db.delete(row)  # single use
    db.commit()
    tok = request("Etsy", "POST", TOKEN_URL, retries=0, data={
        "grant_type": "authorization_code", "client_id": cred["keystring"], "redirect_uri": cred["redirect_uri"],
        "code": code, "code_verifier": verifier}).json()
    uid = tok["access_token"].split(".")[0]
    h = {"x-api-key": api_key_header(cred), "Authorization": f"Bearer {tok['access_token']}"}
    me = request("Etsy", "GET", f"{BASE}/users/me", headers=h).json()
    shop_id = me.get("shop_id")
    if not shop_id:
        raise AppError("no_shop", "This Etsy account has no shop")
    info = request("Etsy", "GET", f"{BASE}/shops/{shop_id}", headers=h).json()
    shop = db.scalar(select(Shop).where(Shop.etsy_shop_id == str(shop_id))) or Shop(etsy_shop_id=str(shop_id), config={})
    shop.environment, shop.etsy_user_id, shop.status = "live", uid, "connected"
    shop.name, shop.currency = info.get("shop_name", ""), info.get("currency_code", "USD")
    shop.scopes = tok.get("scope", SCOPES)
    _store(shop, tok)
    db.add(shop)
    db.flush()
    return shop


def _store(shop: Shop, tok: dict) -> None:
    shop.token = encrypt_json({"access": tok["access_token"], "refresh": tok["refresh_token"]})
    shop.token_expires_at = utcnow() + timedelta(seconds=int(tok.get("expires_in", 3600)))


class EtsyClient:
    def __init__(self, db: Session, shop: Shop):
        if shop.environment != "live":
            raise AppError("simulated_shop", "This is a simulated shop")
        self.db, self.shop = db, shop
        self.cred = require_credential(db, "etsy")

    def _token(self) -> str:
        t = decrypt_json(self.shop.token)
        if self.shop.token_expires_at and self.shop.token_expires_at > utcnow() + timedelta(seconds=90):
            return t["access"]
        # Refresh tokens rotate, so two workers must not refresh at once.
        self.db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": "etsy-refresh:" + self.shop.id})
        self.db.refresh(self.shop)
        t = decrypt_json(self.shop.token)
        if self.shop.token_expires_at > utcnow() + timedelta(seconds=90):
            return t["access"]
        try:
            tok = request("Etsy", "POST", TOKEN_URL, retries=0, data={
                "grant_type": "refresh_token", "client_id": self.cred["keystring"], "refresh_token": t["refresh"]}).json()
        except ExternalError as e:
            if not e.retryable and not e.ambiguous:
                self.shop.status = "reconnect"
                self.db.commit()
                raise Blocked("etsy_reconnect", "Etsy access expired. Reconnect the shop in Settings.") from e
            raise
        _store(self.shop, tok)
        self.shop.status = "connected"
        self.db.commit()
        return tok["access_token"]

    def call(self, method: str, path: str, **kw: Any) -> Any:
        h = {"x-api-key": api_key_header(self.cred), "Authorization": f"Bearer {self._token()}"}
        r = request("Etsy", method, BASE + path, headers=h, **kw)
        return r.json() if r.content else {}

    # -- reads
    def listings(self, state: str = "active") -> list[dict]:
        return self._pages(f"/shops/{self.shop.etsy_shop_id}/listings", {"state": state})

    def receipts(self, since: int) -> list[dict]:
        return self._pages(f"/shops/{self.shop.etsy_shop_id}/receipts",
                           {"min_last_modified": since, "sort_on": "updated", "sort_order": "asc"})

    def ledger(self, start: int, end: int) -> list[dict]:
        return self._pages(f"/shops/{self.shop.etsy_shop_id}/payment-account/ledger-entries",
                           {"min_created": start, "max_created": end})

    def _pages(self, path: str, params: dict, cap: int = 2000) -> list[dict]:
        out: list[dict] = []
        while len(out) < cap:
            page = self.call("GET", path, params={**params, "limit": 100, "offset": len(out)})
            rows = page.get("results") or []
            out += rows
            if len(rows) < 100:
                return out
        raise ExternalError("Etsy", f"More than {cap} records; narrow the date range")

    def get_listing(self, listing_id: str) -> dict:
        """getListing: used to verify a draft or a publication instead of assuming it worked."""
        return self.call("GET", f"/listings/{listing_id}")

    def setup_options(self) -> dict[str, Any]:
        s = f"/shops/{self.shop.etsy_shop_id}"
        return {"shipping_profiles": self.call("GET", f"{s}/shipping-profiles").get("results", []),
                "readiness_states": self.call("GET", f"{s}/readiness-state-definitions").get("results", []),
                "return_policies": self.call("GET", f"{s}/policies/return").get("results", []),
                "production_partners": self.call("GET", f"{s}/production-partners").get("results", [])}

    # -- writes (callers must pass through guard.authorize/once)
    def create_draft(self, fields: dict[str, Any]) -> dict:
        return self.call("POST", f"/shops/{self.shop.etsy_shop_id}/listings", data=fields, retries=2)

    def update_listing(self, listing_id: str, fields: dict[str, Any]) -> dict:
        if str(fields.get("should_auto_renew", "")).lower() == "true" or fields.get("renew"):
            from ..costs import check
            check(self.db, "etsy.renew")  # every renewal charges the listing fee: never switched on silently

        return self.call("PATCH", f"/shops/{self.shop.etsy_shop_id}/listings/{listing_id}", data=fields, retries=2)

    def upload_image(self, listing_id: str, data: bytes, name: str, mime: str, rank: int, alt: str) -> dict:
        return self.call("POST", f"/shops/{self.shop.etsy_shop_id}/listings/{listing_id}/images",
                         files={"image": (name, data, mime)}, data={"rank": rank, "overwrite": "true", "alt_text": alt})

    def upload_file(self, listing_id: str, data: bytes, name: str, mime: str, rank: int) -> dict:
        return self.call("POST", f"/shops/{self.shop.etsy_shop_id}/listings/{listing_id}/files",
                         files={"file": (name, data, mime)}, data={"name": name, "rank": rank})

    def set_personalization(self, listing_id: str, questions: list[dict]) -> dict:
        return self.call("POST", f"/shops/{self.shop.etsy_shop_id}/listings/{listing_id}/personalization",
                         params={"supports_multiple_personalization_questions": "true"},
                         json={"personalization_questions": questions})

    def inventory(self, listing_id: str) -> dict:
        return self.call("GET", f"/listings/{listing_id}/inventory")

    def set_inventory(self, listing_id: str, body: dict) -> dict:
        return self.call("PUT", f"/listings/{listing_id}/inventory", json=body)

    def ship(self, receipt_id: str, tracking: str, carrier: str) -> dict:
        return self.call("POST", f"/shops/{self.shop.etsy_shop_id}/receipts/{receipt_id}/tracking",
                         json={"tracking_code": tracking, "carrier_name": carrier})


# ---- public (key only) endpoints -----------------------------------------------------------------
def market_snapshot(db: Session, keyword: str) -> tuple[int, list[Decimal], str]:
    """Total result count and the price sample of the first page. Nothing about individual listings is retained."""
    cred = require_credential(db, "etsy")
    r = request("Etsy", "GET", f"{BASE}/listings/active", headers={"x-api-key": api_key_header(cred)},
                params={"keywords": keyword, "limit": 100, "sort_on": "score"}).json()
    by: dict[str, list[Decimal]] = {}
    for x in r.get("results", []):
        p = x.get("price") or {}
        if p.get("divisor"):
            by.setdefault(p.get("currency_code", "USD"), []).append(Decimal(p["amount"]) / Decimal(p["divisor"]))
    cur = max(by, key=lambda k: len(by[k])) if by else "USD"
    return int(r.get("count", 0)), by.get(cur, []), cur


def taxonomy(db: Session, search: str) -> list[dict]:
    cred = require_credential(db, "etsy")
    r = request("Etsy", "GET", f"{BASE}/seller-taxonomy/nodes", headers={"x-api-key": api_key_header(cred)}).json()
    out: list[dict] = []

    def walk(nodes, trail):
        for n in nodes:
            path = [*trail, n["name"]]
            full = " > ".join(path)
            if search.lower() in full.lower():
                out.append({"id": n["id"], "path": full})
            walk(n.get("children") or [], path)
    walk(r.get("results", []), [])
    return out[:50]


def test_key(db: Session) -> str:
    cred = require_credential(db, "etsy")
    r = request("Etsy", "GET", f"{BASE}/openapi-ping", headers={"x-api-key": api_key_header(cred)}).json()
    return f"Key accepted (application {r.get('application_id', '?')})"
