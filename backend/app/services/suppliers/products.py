"""Creating the product at the print supplier, shared by the Suppliers page and the one-click publish."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import AppError, Blocked
from ...models import Listing, Product, SupplierItem
from .. import finance, guard, studio
from ..platform import audit, read_asset
from .adapters import get_adapter


def create_supplier_product(db: Session, p: Product, item: SupplierItem, variant_ids: list[int], actor: str) -> Product:
    """Creates an unpublished product at the supplier from the approved design. Never twice for the same design."""
    from ..listings import full_description
    if item.environment != p.environment:
        raise AppError("environment", "Offer and product belong to different workspaces")
    v = studio.approved_version(db, p)
    if v is None:
        raise AppError("design_required", "Approve a design first")
    if v.simulated and p.environment == "live":
        raise Blocked("simulated", "Simulated designs cannot be sent to a supplier")
    guard.authorize(db, "supplier.create_product", environment=p.environment, actor=actor)
    ad = get_adapter(db, item.provider, p.environment)
    variants = variant_ids or [x["id"] for x in item.specs.get("variants", [])][:50] or [1]
    li = db.scalar(select(Listing).where(Listing.product_id == p.id, Listing.status.in_(("approved", "etsy_draft", "published"))).limit(1))
    req = {"external_id": item.external_id, "title": p.name, "description": full_description(li) if li else p.name,
           "variant_ids": variants, "price_cents": int((p.price or Decimal(20)) * 100)}
    art, iid, pid = read_asset(v.asset), item.id, p.id
    res = guard.once(db, f"supplier:product:{p.id}:{iid}:{v.id}", "supplier.create_product", lambda: ad.create_product(req, art))
    p = db.get(Product, pid)
    item = db.get(SupplierItem, iid)
    p.supplier, p.supplier_ref = item.provider, {**p.supplier_ref, **res, "offer_id": item.id, "print_spec": item.specs.get("print_spec")}
    if res.get("production_cost"):
        p.production_cost, p.cost_nature, p.cost_source = Decimal(res["production_cost"]), "actual", f"{item.provider} API"
    if item.shipping_cost is not None:
        p.shipping_cost = finance.convert(db, item.shipping_cost, item.currency, p.currency)
    audit(db, "supplier", "create_product", actor=actor, entity=p, summary=f"{item.provider} {res.get('product_id')}")
    db.commit()
    return p
