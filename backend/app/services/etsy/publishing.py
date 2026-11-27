"""Draft creation and publishing. In the simulation workspace the same workflow runs against a local stand-in."""
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import AppError, Blocked
from ...models import DigitalFile, Listing, Product, ProductImage, Shop, new_id, utcnow
from .. import compliance, guard, listings
from .. import settings as S
from ..platform import audit, read_asset
from ..studio import refresh_stage
from .client import EtsyClient


def pick_shop(db: Session, env: str, shop_id: str | None = None) -> Shop | None:
    stmt = select(Shop).where(Shop.environment == env)
    if shop_id:
        return db.get(Shop, shop_id)
    from ..integrations import active_shop_id
    if (sel := active_shop_id(db, env)) and (s := db.get(Shop, sel)):  # the owner's chosen shop
        return s
    return db.scalar(stmt.order_by(Shop.created_at).limit(1))


def draft_fields(li: Listing, shop: Shop) -> dict[str, Any]:
    if li.currency != shop.currency and shop.environment == "live":
        raise AppError("currency_mismatch", f"Listing is priced in {li.currency} but the shop uses {shop.currency}")
    f: dict[str, Any] = {
        "quantity": li.quantity, "title": li.title, "description": listings.full_description(li), "price": f"{li.price:.2f}",
        "who_made": li.who_made, "when_made": li.when_made, "taxonomy_id": li.taxonomy_id, "type": li.listing_type,
        "is_supply": str(li.is_supply).lower(), "tags": ",".join(li.tags), "should_auto_renew": "false"}
    if li.materials:
        f["materials"] = ",".join(li.materials)
    if li.listing_type == "physical":
        for k in ("shipping_profile_id", "readiness_state_id", "return_policy_id"):
            if shop.config.get(k):
                f[k] = shop.config[k]
        if li.production_partner.get("name") and shop.config.get("production_partner_id"):
            f["production_partner_ids"] = shop.config["production_partner_id"]
    return {k: v for k, v in f.items() if v is not None}


def preflight(db: Session, li: Listing, shop: Shop | None) -> list[str]:
    """What still prevents a real Etsy draft. Empty means ready."""
    out = []
    if shop is None:
        return ["No Etsy shop is connected"]
    if not li.taxonomy_id:
        out.append("Etsy category (taxonomy id) is not set")
    if shop.environment == "live" and li.listing_type == "physical":
        for k, label in (("shipping_profile_id", "shipping profile"), ("readiness_state_id", "processing profile"),
                         ("return_policy_id", "return policy")):
            if not shop.config.get(k):
                out.append(f"Choose a default {label} for the shop")
        if li.production_partner.get("name") and not shop.config.get("production_partner_id"):
            out.append("Choose the production partner registered in your Etsy shop")
    if li.currency != shop.currency and shop.environment == "live":
        out.append(f"Listing currency {li.currency} differs from shop currency {shop.currency}")
    return out


def create_draft(db: Session, li: Listing, actor: str, shop_id: str | None = None) -> Listing:
    p = listings.assert_publishable(db, li)
    if li.etsy_listing_id and li.etsy_state.get("complete"):
        raise AppError("draft_exists", "A draft already exists for this listing")
    guard.authorize(db, "etsy.create_draft", environment=p.environment, actor=actor)
    shop = pick_shop(db, p.environment, shop_id)
    if p.environment == "simulation":
        li.etsy_listing_id = li.etsy_listing_id or f"SIM-{new_id()[:10]}"
        li.etsy_state = {"complete": True, "simulated": True, "at": utcnow().isoformat()}
    else:
        if problems := preflight(db, li, shop):
            raise Blocked("preflight", "; ".join(problems), problems)
        c = EtsyClient(db, shop)
        # Each remote step has its own idempotency key, so a retry resumes instead of creating a second draft.
        res = guard.once(db, f"etsy:draft:{li.id}", "etsy.create_draft",
                         lambda: {"listing_id": str(c.create_draft(draft_fields(li, shop))["listing_id"])})
        lid = res["listing_id"]
        li.etsy_listing_id = lid
        db.commit()
        imgs = db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status == "approved")
                          .order_by(ProductImage.rank).limit(compliance.IMAGES_MAX)).all()
        for rank, i in enumerate(imgs, 1):
            a = i.asset
            guard.once(db, f"etsy:image:{li.id}:{i.id}:{a.sha256[:12]}", "etsy.upload_image",
                       lambda a=a, i=i, rank=rank: {"id": c.upload_image(lid, read_asset(a), a.filename, a.mime, rank,
                                                                        i.alt_text).get("listing_image_id")})
        if li.listing_type == "download":
            for rank, f in enumerate(db.scalars(select(DigitalFile).where(DigitalFile.product_id == p.id)).all(), 1):
                a = f.asset
                guard.once(db, f"etsy:file:{li.id}:{f.id}", "etsy.upload_file",
                           lambda a=a, rank=rank: {"id": c.upload_file(lid, read_asset(a), a.filename, a.mime, rank)
                                                   .get("listing_file_id")})
        if li.personalization:
            qs = [{"question_type": "text_input", "question_text": x["question_text"],
                   "instructions": x.get("instructions") or "", "required": bool(x.get("required")),
                   "max_allowed_characters": int(x.get("max_allowed_characters") or 100)} for x in li.personalization]
            guard.once(db, f"etsy:personalization:{li.id}:{li.approved_hash[:12]}", "etsy.personalization",
                       lambda: {"ok": bool(c.set_personalization(lid, qs) or True)})
        if li.variations:
            guard.once(db, f"etsy:inventory:{li.id}:{li.approved_hash[:12]}", "etsy.inventory",
                       lambda: {"ok": bool(c.set_inventory(lid, inventory_body(li, p.sku, shop)) or True)})
        li.etsy_state = {"complete": True, "shop": shop.name, "at": utcnow().isoformat()}
    li.status, p.etsy_listing_id = "etsy_draft", li.etsy_listing_id
    audit(db, "etsy", "create_draft", actor=actor, entity=li, summary=f"{li.title} → {li.etsy_listing_id}",
          details={"environment": p.environment})
    refresh_stage(db, p)
    db.commit()
    return li


def inventory_body(li: Listing, sku: str, shop: Shop) -> dict:
    """One custom property with explicit values: [{"name","values":[{"value","price"}]}]."""
    v = li.variations[0]
    rs = shop.config.get("readiness_state_id")
    products = [{"sku": f"{sku}-{i}", "property_values": [{"property_id": 513, "property_name": v["name"],
                                                            "values": [x["value"]]}],
                 "offerings": [{"price": float(x.get("price") or li.price), "quantity": li.quantity, "is_enabled": True,
                                **({"readiness_state_id": rs} if rs else {})}]}
                for i, x in enumerate(v["values"], 1)]
    return {"products": products, "price_on_property": [513], "sku_on_property": [513], "quantity_on_property": []}


def publish(db: Session, li: Listing, actor: str, confirm: bool) -> Listing:
    p = listings.assert_publishable(db, li)
    if li.status != "etsy_draft":
        raise AppError("draft_required", "Create the Etsy draft first")
    if S.load(db, S.Automation).require_publish_confirmation and not confirm:
        raise Blocked("confirm_publish", "Publishing charges the Etsy listing fee and makes the item public. Confirm to "
                      "continue.")
    guard.authorize(db, "etsy.publish", environment=p.environment, actor=actor)
    if p.environment == "live":
        shop = pick_shop(db, "live")
        if shop is None:
            raise Blocked("no_shop", "No Etsy shop is connected")
        c = EtsyClient(db, shop)
        guard.once(db, f"etsy:publish:{li.id}:{li.approved_hash[:12]}", "etsy.publish",
                   lambda: {"state": c.update_listing(li.etsy_listing_id, {"state": "active"}).get("state")})
    li.status, li.etsy_state = "published", {**li.etsy_state, "published_at": utcnow().isoformat()}
    audit(db, "etsy", "publish", actor=actor, entity=li, summary=li.title, details={"environment": p.environment})
    refresh_stage(db, p)
    db.commit()
    return li


def update_price(db: Session, li: Listing, price, actor: str) -> Listing:
    p = db.get(Product, li.product_id)
    if li.status not in ("etsy_draft", "published"):
        raise AppError("not_on_etsy", "This listing is not on Etsy")
    guard.authorize(db, "etsy.update_price", environment=p.environment, actor=actor)
    if p.environment == "live":
        shop = pick_shop(db, "live")
        c = EtsyClient(db, shop)
        inv = c.inventory(li.etsy_listing_id)
        body = {"products": [], **{k: inv.get(k) or [] for k in ("price_on_property", "quantity_on_property",
                                                                 "sku_on_property")}}
        if len(inv.get("products", [])) > 1 and inv.get("price_on_property"):
            raise AppError("variant_prices", "This listing has per-variation prices. Change them in Shop Manager.")
        for x in inv.get("products", []):
            body["products"].append({"sku": x.get("sku", ""), "property_values": [
                {k: pv.get(k) for k in ("property_id", "property_name", "scale_id", "value_ids", "values")}
                for pv in x.get("property_values", [])], "offerings": [
                {"quantity": o["quantity"], "is_enabled": o["is_enabled"], "price": float(price),
                 **({"readiness_state_id": o["readiness_state_id"]} if o.get("readiness_state_id") else {})}
                for o in x.get("offerings", [])]})
        guard.once(db, f"etsy:price:{li.id}:{price}:{utcnow():%Y%m%d%H%M}", "etsy.update_price",
                   lambda: {"ok": bool(c.set_inventory(li.etsy_listing_id, body) or True)})
    old = li.price
    li.price = p.price = price
    li.approved_hash = li.content_hash = compliance.state_hash(db, p, li)  # the owner authorised exactly this change
    audit(db, "etsy", "update_price", actor=actor, entity=li, summary=f"{old} → {price}")
    db.commit()
    return li


def payload_preview(db: Session, li: Listing, shop: Shop | None) -> str:
    return json.dumps(draft_fields(li, shop or Shop(environment="simulation", currency=li.currency, config={})), indent=2)
