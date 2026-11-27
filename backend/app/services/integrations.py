"""Integration diagnostics: what is implemented, what is configured, and what has really been verified.

Implementation status (code exists and is tested with documented contracts and fixtures) is kept apart from live
verification status (a real, free, read-only request to the real service succeeded, with its date). A connection is
never reported as working because it is configured: only a successful real call records a verification.
"""
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Setting, Shop, utcnow
from .platform import get_credential

# Etsy OAuth scopes the app asks for, and what each enables. Read scopes are enough for Phase B's read-only sync.
SCOPES = {"listings_r": "Read your listings (import, status, views)", "listings_w": "Create drafts and publish (Commercial Mode only)",
          "shops_r": "Read shop settings and shipping profiles", "shops_w": "Not used for writing today",
          "transactions_r": "Read orders and the payment ledger", "transactions_w": "Send tracking numbers (Commercial Mode only)"}
READ_ONLY = ("listings_r", "shops_r", "transactions_r")

CATALOG: list[dict[str, Any]] = [
    {"key": "etsy", "label": "Etsy", "implemented": "OAuth with PKCE, token refresh, read-only listing import and status sync, order sync, payment ledger sync, "
     "statement CSV import; drafts and publishing exist but are locked in Development Mode", "credential": "etsy",
     "setup": ["Create a free app at etsy.com/developers (needs an Etsy account, no payment)", "Enter the keystring and shared secret in Settings > Etsy",
               "Click Connect, approve on Etsy, paste the address you are sent back to", "Click Check connection, then Import listings"],
     "fallback": "Without API access: export listings as CSV or a package and create them by hand in Shop Manager; download the monthly statement CSV "
                 "(Shop Manager > Finances > Monthly statements) and import it in Finance & Risk; enter visits from Shop Manager > Stats."},
    {"key": "printify", "label": "Printify", "implemented": "Catalogue and prices, shipping quotes, unpublished product creation; orders locked in Development Mode",
     "credential": "printify", "setup": ["Create a free Printify account", "Create a personal access token", "Enter it and your shop id in Settings > Suppliers"],
     "fallback": "Enter supplier prices by hand in Product Studio > Suppliers."},
    {"key": "printful", "label": "Printful", "implemented": "Catalogue, prices and shipping quotes; product creation is a manual step; orders locked",
     "credential": "printful", "setup": ["Create a free Printful account", "Create a private token", "Enter it in Settings > Suppliers"],
     "fallback": "Enter supplier prices by hand."},
    {"key": "gelato", "label": "Gelato", "implemented": "Experimental: order payloads only", "credential": "gelato", "setup": ["Not recommended yet"],
     "fallback": "Use Printify or Printful."},
    {"key": "alura", "label": "Alura (free plan)", "implemented": "Etsy keyword volumes, competition and prices within 100 free credits a month",
     "credential": "alura", "setup": ["Create a free Alura account", "Enter the API key in Settings > Data sources"],
     "fallback": "Import Etsy Marketplace Insights or other research files in Opportunity Intelligence > Research Inbox."},
    {"key": "pinterest", "label": "Pinterest Trends", "implemented": "Trend direction for keywords (free developer app)", "credential": "pinterest",
     "setup": ["Create a free Pinterest developer app", "Enter the token in Settings > Data sources"], "fallback": "Import trend files in the Research Inbox."},
    {"key": "ollama", "label": "Local AI (Ollama)", "implemented": "Free local model for writing and analysis", "credential": None,
     "setup": ["Install Ollama", "Run: ollama pull qwen2.5:7b (or the model suggested in Costs & Free Mode)"], "fallback": "Built-in rules write the text."},
    {"key": "fx", "label": "Exchange rates", "implemented": "Free open feed including MAD, or manual entry", "credential": None,
     "setup": ["Finance & Risk > Exchange rates > Get today's rate"], "fallback": "Type the rate yourself."},
]


def record_verification(db: Session, key: str, what: str, ok: bool, detail: str = "") -> None:
    """Called only after a real request to the real service; mocked tests never reach real hosts."""
    sk = f"verify:{key}"
    row = db.scalar(select(Setting).where(Setting.key == sk))
    v = {"ok": ok, "what": what, "detail": detail[:300], "at": utcnow().isoformat()}
    hist = ((row.value or {}).get("history") or [])[-9:] if row else []
    val = {**v, "history": [*hist, v], "last_ok_at": v["at"] if ok else ((row.value or {}).get("last_ok_at") if row else None)}
    if row:
        row.value = val
    else:
        db.add(Setting(key=sk, value=val))
    db.flush()


def verification(db: Session, key: str) -> dict[str, Any] | None:
    row = db.scalar(select(Setting).where(Setting.key == f"verify:{key}"))
    return row.value if row else None


def active_shop_id(db: Session, env: str) -> str | None:
    row = db.scalar(select(Setting).where(Setting.key == f"active_shop:{env}"))
    return (row.value or {}).get("shop_id") if row else None


def select_shop(db: Session, shop: Shop) -> None:
    sk = f"active_shop:{shop.environment}"
    row = db.scalar(select(Setting).where(Setting.key == sk))
    if row:
        row.value = {"shop_id": shop.id}
    else:
        db.add(Setting(key=sk, value={"shop_id": shop.id}))
    db.flush()


def scope_report(shop: Shop) -> dict[str, Any]:
    have = set((shop.scopes or "").split())
    return {"granted": sorted(have), "missing": [s for s in SCOPES if s not in have],
            "read_only_ok": all(s in have for s in READ_ONLY), "explain": SCOPES,
            "token_expires_at": shop.token_expires_at, "status": shop.status}


def diagnostics(db: Session) -> list[dict[str, Any]]:
    from . import business
    dev = business.development(db)
    shops = list(db.scalars(select(Shop).where(Shop.environment == "live").order_by(Shop.created_at)))
    active = active_shop_id(db, "live")
    from .ai import local
    out = []
    for c in CATALOG:
        k = c["key"]
        if c["credential"]:
            configured = bool(get_credential(db, c["credential"]))
        elif k == "ollama":
            configured = bool(local.installed())
        else:
            configured = True
        v = verification(db, k)
        live = ("verified" if v and v.get("ok") else "failed" if v else "never")
        proof = {"verified": "verified_real", "failed": "real_check_failed"}.get(live, "simulated_only")
        item = {"key": k, "label": c["label"], "implementation": "implemented", "implemented": c["implemented"], "proof": proof,
                "writes_proof": "Drafts, publishing and orders: tested with simulated responses only" if k in ("etsy", "printify", "printful", "gelato") else None,
                "configured": configured, "live_verification": live, "verification": v, "setup": c["setup"], "fallback": c["fallback"],
                "writes_locked": dev and k in ("etsy", "printify", "printful", "gelato")}
        if k == "etsy":
            item["shops"] = [{"id": s.id, "name": s.name, "status": s.status, "active": s.id == active or (active is None and i == 0),
                              "scopes": scope_report(s), "listings_synced_at": s.config.get("listings_synced_at"),
                              "orders_synced_at": s.last_sync_at, "ledger_window": s.config.get("ledger_window")} for i, s in enumerate(shops)]
            if not configured:
                item["next"] = "Enter the free Etsy developer key in Settings > Etsy."
            elif not shops:
                item["next"] = "Connect your shop (read access is enough to start)."
            elif live == "never":
                item["next"] = "Click Check connection to verify read access for real."
        elif not configured and k not in ("fx",):
            item["next"] = c["setup"][0]
        out.append(item)
    return out


def check(db: Session, key: str) -> dict[str, Any]:
    """A real, free, read-only request. Records the outcome as a live verification (success or failure)."""
    from ..core.errors import AppError
    try:
        if key == "etsy":
            from .etsy import client as etsy
            from .etsy.publishing import pick_shop
            msg = etsy.test_key(db)
            shop = pick_shop(db, "live")
            if shop and shop.status == "connected":
                me = etsy.EtsyClient(db, shop).call("GET", f"/shops/{shop.etsy_shop_id}")
                msg += f"; shop {me.get('shop_name', shop.name)} readable"
        elif key == "ollama":
            from .ai import local
            models = local.installed(force=True)
            if not models:
                raise AppError("not_running", "Ollama is not running or has no model")
            msg = f"{len(models)} local model(s): " + ", ".join(m["name"] for m in models[:3])
        elif key == "fx":
            from . import finance
            rows = finance.refresh_open_rates(db)
            msg = f"{len(rows)} rates fetched"
        elif key in ("alura", "pinterest"):
            from .market.sources import test as test_market
            msg = test_market(db, key)
        else:
            from .suppliers.adapters import get_adapter
            msg = get_adapter(db, key, "live").test()
    except AppError as e:
        record_verification(db, key, "Read-only check", False, e.message)
        db.commit()
        return {"ok": False, "message": e.message}
    record_verification(db, key, "Read-only check", True, msg)
    db.commit()
    return {"ok": True, "message": msg}

