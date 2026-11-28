"""Read-only Etsy synchronisation: import existing listings, keep their status in step, record views and favourites.

Only GET requests (getListingsByShop). Nothing is written to Etsy, so it runs in Development Mode too.
`views` and `num_favorers` are cumulative counters in Etsy's listing object: the difference between two snapshots is
recorded as that day's views and favourites. Views are page views, not visits: Etsy's API offers no visits figure, so
visits stay unknown until the owner enters them from Shop Manager. The first snapshot only sets the baseline; no figure is invented for
the days before it.
"""
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Listing, ListingStat, Product, Shop, utcnow
from .. import guard
from ..platform import audit
from .client import EtsyClient

STATES = ("active", "draft", "inactive", "expired", "sold_out")
STATUS = {"active": "published", "draft": "etsy_draft"}  # other states keep the app's status; the Etsy state is recorded


def _price(x: dict) -> tuple[Decimal | None, str]:
    p = x.get("price") or {}
    if p.get("divisor"):
        return (Decimal(p["amount"]) / Decimal(p["divisor"])).quantize(Decimal("0.01")), p.get("currency_code", "USD")
    return None, "USD"


def apply(db: Session, shop: Shop, rows: list[dict], today=None) -> dict[str, Any]:
    """Pure state change for a batch of Etsy listing objects (separated from HTTP so fixtures can drive it)."""
    today = today or utcnow().date()
    out = {"imported": 0, "updated": 0, "state_changes": [], "stats": 0, "baselines": 0}
    env = shop.environment
    for x in rows:
        lid = str(x["listing_id"])
        li = db.scalar(select(Listing).where(Listing.etsy_listing_id == lid))
        state = x.get("state", "")
        price, cur = _price(x)
        if li is None:
            digital = x.get("listing_type") == "download" or x.get("type") == "download"
            p = Product(environment=env, name=(x.get("title") or f"Etsy listing {lid}")[:200], business_model="digital" if digital else "pod",
                        product_type="template" if digital else "gift", sku=f"ETSY-{lid}"[:40], price=price, currency=cur,
                        stage="published" if state == "active" else "etsy_draft", etsy_listing_id=lid, supplier_ref={}, personalization=[],
                        meta={"imported": True, "imported_at": utcnow().isoformat(), "etsy_state": state,
                              "note": "Imported read-only from Etsy. Costs are unknown until you enter them."})
            db.add(p)
            db.flush()
            li = Listing(product_id=p.id, title=x.get("title", "")[:2000], description=x.get("description", ""), tags=list(x.get("tags") or []),
                         materials=list(x.get("materials") or []), price=price, currency=cur, quantity=int(x.get("quantity") or 1),
                         status=STATUS.get(state, "etsy_draft"), etsy_listing_id=lid, origin="imported",
                         listing_type="download" if digital else "physical", etsy_state={"state": state, "imported": True})
            db.add(li)
            db.flush()
            out["imported"] += 1
            audit(db, "etsy", "import_listing", entity=p, summary=p.name)
        else:
            p = db.get(Product, li.product_id)
            old = (li.etsy_state or {}).get("state")
            if old != state:
                out["state_changes"].append({"listing_id": lid, "from": old, "to": state, "title": li.title[:80]})
            if state in STATUS and li.status in ("approved", "etsy_draft", "published"):
                li.status = STATUS[state]
                p.stage = "published" if state == "active" else "etsy_draft"
            out["updated"] += 1
        # cumulative counters -> daily differences
        views, favs = x.get("views"), x.get("num_favorers")
        prev = (li.etsy_state or {}).get("counters")
        li.etsy_state = {**(li.etsy_state or {}), "state": state, "synced_at": utcnow().isoformat(), "url": x.get("url"),
                         "counters": {"views": views, "favorites": favs, "on": today.isoformat()}}
        p.meta = {**p.meta, "etsy_state": state, "etsy_url": x.get("url") or p.meta.get("etsy_url")}
        if views is None:
            continue
        if not prev or prev.get("views") is None:
            out["baselines"] += 1
            continue
        dv, df = max(0, int(views) - int(prev["views"])), max(0, int(favs or 0) - int(prev.get("favorites") or 0))
        if prev.get("on") == today.isoformat() and not dv and not df:
            continue
        s = db.scalar(select(ListingStat).where(ListingStat.environment == env, ListingStat.product_id == p.id, ListingStat.day == today))
        if s is None:
            s = ListingStat(environment=env, product_id=p.id, day=today, views=0, favorites=0, source="Etsy API (views since last sync)",
                            nature="actual" if env == "live" else "simulated")
            db.add(s)
        s.views = (s.views or 0) + dv
        s.favorites = (s.favorites or 0) + df
        out["stats"] += 1
    db.flush()
    return out


def sync_listings(db: Session, shop: Shop) -> dict[str, Any]:
    guard.check_not_stopped(db)
    c = EtsyClient(db, shop)
    rows: list[dict] = []
    for st in STATES:
        rows += c.listings(st)
    out = apply(db, shop, rows)
    shop.config = {**shop.config, "listings_synced_at": utcnow().isoformat(), "listings_seen": len(rows)}
    if shop.environment == "live":  # only a real shop's real answer counts as live verification
        from ..integrations import record_verification
        record_verification(db, "etsy", "Read your shop's listings", True)
    db.commit()
    return out


def stale(shop: Shop, hours: int = 24) -> bool:
    at = shop.config.get("listings_synced_at")
    from datetime import datetime
    return not at or datetime.fromisoformat(at) < utcnow() - timedelta(hours=hours)
