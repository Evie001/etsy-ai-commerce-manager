"""Supplier adapters. A new supplier implements SupplierAdapter and is added to REGISTRY.

Endpoint status is declared per adapter:
  Printify, Printful - paths checked against the vendors' published OpenAPI documents on 2026-11-24.
  Gelato             - order endpoints from Gelato's docs index; request bodies could not be verified automatically.
None has been exercised with real credentials in this repository.
"""
import base64
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from ...core.errors import AppError, ExternalError
from ...models import new_id
from ..http import request
from ..platform import require_credential


@dataclass
class Offer:
    external_id: str
    title: str
    variant: str = ""
    print_provider: str = ""
    currency: str = "USD"
    production_cost: Decimal | None = None
    shipping_cost: Decimal | None = None
    regions: list[str] = field(default_factory=list)
    days_min: int | None = None
    days_max: int | None = None
    in_stock: bool | None = None
    specs: dict[str, Any] = field(default_factory=dict)


@dataclass
class OrderStatus:
    status: str  # submitted | in_production | shipped | delivered | cancelled | failed
    tracking_code: str = ""
    carrier: str = ""
    cost: Decimal | None = None
    currency: str = "USD"
    raw_status: str = ""


class SupplierAdapter(ABC):
    name: str
    verification: str = "Verified against the vendor's published API description; not yet run with real credentials"
    # What the API cannot do; the UI shows these as manual steps.
    manual_steps: list[str] = []

    @abstractmethod
    def test(self) -> str: ...
    @abstractmethod
    def search(self, text: str) -> list[dict]: ...
    @abstractmethod
    def offers(self, external_id: str, country: str) -> list[Offer]: ...
    @abstractmethod
    def create_product(self, product: dict, art: bytes) -> dict: ...
    @abstractmethod
    def order_payload(self, reference: str, items: list[dict], address: dict) -> dict: ...
    @abstractmethod
    def create_draft_order(self, payload: dict) -> str: ...
    @abstractmethod
    def quote(self, payload: dict) -> tuple[Decimal, str] | None: ...
    @abstractmethod
    def confirm_order(self, external_id: str) -> None: ...
    @abstractmethod
    def status(self, external_id: str) -> OrderStatus: ...

    def mockups(self, ref: dict) -> list[str]:
        return []


def split_name(full: str) -> tuple[str, str]:
    a, _, b = full.strip().partition(" ")
    return a, b or "-"


class Printify(SupplierAdapter):
    name = "printify"
    BASE = "https://api.printify.com"
    manual_steps = ["The catalogue API does not return production prices. They are read after a product is created, or "
                    "entered by hand."]

    def __init__(self, db: Session):
        c = require_credential(db, "printify")
        self.shop, self.h = c["shop_id"], {"Authorization": f"Bearer {c['api_token']}"}

    def _r(self, m: str, path: str, **kw) -> Any:
        r = request("Printify", m, self.BASE + path, headers=self.h, **kw)
        return r.json() if r.content else {}

    def test(self) -> str:
        shops = self._r("GET", "/v1/shops.json")
        if str(self.shop) not in {str(s["id"]) for s in shops}:
            raise ExternalError("Printify", "The token works but the shop id was not found in this account")
        return f"Connected. {len(shops)} shop(s)."

    def search(self, text: str) -> list[dict]:
        rows = self._r("GET", "/v1/catalog/blueprints.json")
        return [{"external_id": str(b["id"]), "title": f"{b.get('brand', '')} {b['title']}".strip(), "model": b.get("model", "")}
                for b in rows if text.lower() in f"{b.get('brand', '')} {b['title']}".lower()][:60]

    def offers(self, external_id: str, country: str) -> list[Offer]:
        bp = self._r("GET", f"/v1/catalog/blueprints/{external_id}.json")
        out = []
        for pp in self._r("GET", f"/v1/catalog/blueprints/{external_id}/print_providers.json")[:8]:
            b = f"/v1/catalog/blueprints/{external_id}/print_providers/{pp['id']}"
            ship = self._r("GET", b + "/shipping.json")
            variants = self._r("GET", b + "/variants.json").get("variants", [])
            cost = cur = None
            regions: set[str] = set()
            for pr in ship.get("profiles", []):
                regions |= set(pr.get("countries", []))
                if country in pr.get("countries", []) or (cost is None and "REST_OF_THE_WORLD" in pr.get("countries", [])):
                    cost, cur = Decimal(pr["first_item"]["cost"]) / 100, pr["first_item"]["currency"]
            ph = variants[0]["placeholders"][0] if variants and variants[0].get("placeholders") else {}
            ht = ship.get("handling_time") or {}
            days = int(ht["value"]) if ht.get("unit") == "day" and ht.get("value") else None
            out.append(Offer(external_id=f"{external_id}:{pp['id']}", title=bp.get("title", ""), print_provider=pp["title"],
                             currency=cur or "USD", shipping_cost=cost, regions=sorted(r for r in regions if len(r) == 2),
                             days_max=None, in_stock=bool(variants),
                             specs={"variants": [{"id": v["id"], "title": v["title"]} for v in variants[:200]],
                                    "handling_days": days,
                                    "print_spec": {"width": ph.get("width"), "height": ph.get("height")}}))
        return out

    def create_product(self, product: dict, art: bytes) -> dict:
        up = self._r("POST", "/v1/uploads/images.json", retries=1,
                     json={"file_name": "design.png", "contents": base64.b64encode(art).decode()})
        bp, pp = product["external_id"].split(":")
        body = {"title": product["title"], "description": product["description"], "blueprint_id": int(bp),
                "print_provider_id": int(pp),
                "variants": [{"id": int(v), "price": int(product["price_cents"]), "is_enabled": True}
                             for v in product["variant_ids"]],
                "print_areas": [{"variant_ids": [int(v) for v in product["variant_ids"]], "placeholders": [
                    {"position": "front", "images": [{"id": up["id"], "x": 0.5, "y": 0.5, "scale": 1, "angle": 0}]}]}]}
        r = self._r("POST", f"/v1/shops/{self.shop}/products.json", json=body, retries=1)
        chosen = {int(v) for v in product["variant_ids"]}
        costs = [Decimal(v["cost"]) / 100 for v in r.get("variants", []) if v.get("cost") and v["id"] in chosen]
        return {"product_id": r["id"], "variant_ids": product["variant_ids"],
                "production_cost": str(max(costs)) if costs else None, "currency": "USD",
                "images": [i["src"] for i in r.get("images", [])][:12]}

    def mockups(self, ref: dict) -> list[str]:
        r = self._r("GET", f"/v1/shops/{self.shop}/products/{ref['product_id']}.json")
        return [i["src"] for i in r.get("images", [])][:12]

    def order_payload(self, reference: str, items: list[dict], a: dict) -> dict:
        first, last = split_name(a["name"])
        return {"external_id": reference, "label": reference[:20], "send_shipping_notification": False, "shipping_method": 1,
                "line_items": [{"product_id": i["product_id"], "variant_id": int(i["variant_id"]), "quantity": i["quantity"]}
                               for i in items],
                "address_to": {"first_name": first, "last_name": last, "country": a["country"], "region": a.get("state", ""),
                               "address1": a["line1"], "address2": a.get("line2", ""), "city": a["city"], "zip": a["zip"],
                               "email": "", "phone": ""}}

    def quote(self, payload: dict) -> tuple[Decimal, str] | None:
        r = self._r("POST", f"/v1/shops/{self.shop}/orders/shipping.json",
                    json={"line_items": payload["line_items"], "address_to": payload["address_to"]})
        ship = Decimal(r["standard"]) / 100
        prod = Decimal(0)
        for li in payload["line_items"]:
            p = self._r("GET", f"/v1/shops/{self.shop}/products/{li['product_id']}.json")
            v = next((v for v in p["variants"] if v["id"] == li["variant_id"]), None)
            if not v:
                raise AppError("variant_missing", f"Variant {li['variant_id']} no longer exists at Printify")
            prod += Decimal(v["cost"]) / 100 * li["quantity"]
        return prod + ship, "USD"

    def create_draft_order(self, payload: dict) -> str:
        return str(self._r("POST", f"/v1/shops/{self.shop}/orders.json", json=payload, retries=1)["id"])

    def confirm_order(self, external_id: str) -> None:
        self._r("POST", f"/v1/shops/{self.shop}/orders/{external_id}/send_to_production.json", retries=1)

    def status(self, external_id: str) -> OrderStatus:
        r = self._r("GET", f"/v1/shops/{self.shop}/orders/{external_id}.json")
        raw = str(r.get("status", "")).lower()
        m = {"fulfilled": "shipped", "partially-fulfilled": "in_production", "in-production": "in_production",
             "canceled": "cancelled", "cancelled": "cancelled", "has-issues": "failed", "payment-not-received": "failed"}
        s = (r.get("shipments") or [{}])[0]
        st = "delivered" if s.get("delivered_at") else m.get(raw, "submitted")
        cost = Decimal(r.get("total_price", 0) + r.get("total_shipping", 0)) / 100 if r.get("total_price") else None
        return OrderStatus(st, str(s.get("number") or ""), str(s.get("carrier") or ""), cost, "USD", raw)


class Printful(SupplierAdapter):
    name = "printful"
    BASE = "https://api.printful.com"
    manual_steps = ["Mockups use Printful's Mockup Generator; import the finished images here."]

    def __init__(self, db: Session):
        c = require_credential(db, "printful")
        self.h = {"Authorization": f"Bearer {c['api_token']}"}
        if c.get("store_id"):
            self.h["X-PF-Store-Id"] = c["store_id"]

    def _r(self, m: str, path: str, **kw) -> Any:
        r = request("Printful", m, self.BASE + path, headers=self.h, **kw)
        return r.json().get("result") if r.content else {}

    def test(self) -> str:
        return f"Connected. {len(self._r('GET', '/stores') or [])} store(s)."

    def search(self, text: str) -> list[dict]:
        return [{"external_id": str(p["id"]), "title": p.get("title") or p.get("model"), "model": p.get("model", "")}
                for p in self._r("GET", "/products")
                if text.lower() in f"{p.get('title', '')} {p.get('model', '')} {p.get('type_name', '')}".lower()][:60]

    def offers(self, external_id: str, country: str) -> list[Offer]:
        r = self._r("GET", f"/products/{external_id}")
        out = []
        for v in r["variants"][:40]:
            out.append(Offer(external_id=external_id, variant=str(v["id"]), title=v["name"], print_provider="Printful",
                             production_cost=Decimal(str(v["price"])), currency=r["product"].get("currency", "USD"),
                             in_stock=v.get("in_stock"), regions=[], specs={"size": v.get("size"), "color": v.get("color")}))
        if out:
            try:
                rates = self._r("POST", "/shipping/rates", json={"recipient": {"country_code": country}, "currency": "USD",
                                                                "items": [{"variant_id": out[0].variant, "quantity": 1}]})
                best = min(rates, key=lambda x: Decimal(str(x["rate"])))
                for o in out:
                    o.shipping_cost = Decimal(str(best["rate"]))
                    o.days_min, o.days_max = best.get("minDeliveryDays"), best.get("maxDeliveryDays")
            except (ExternalError, KeyError, ValueError):
                pass  # shipping stays unknown and is displayed as such
        return out

    def create_product(self, product: dict, art: bytes) -> dict:
        raise AppError("manual_step", "Printful needs a public URL for artwork. Upload the exported design in Printful, "
                       "then enter the sync variant id here.")

    def order_payload(self, reference: str, items: list[dict], a: dict) -> dict:
        return {"external_id": reference, "recipient": {
            "name": a["name"], "address1": a["line1"], "address2": a.get("line2", ""), "city": a["city"],
            "state_code": a.get("state", ""), "country_code": a["country"], "zip": a["zip"]},
            "items": [{"sync_variant_id": int(i["variant_id"]), "quantity": i["quantity"]} for i in items]}

    def quote(self, payload: dict) -> tuple[Decimal, str] | None:
        c = self._r("POST", "/orders/estimate-costs", json=payload)["costs"]
        return Decimal(str(c["total"])), c.get("currency", "USD")

    def create_draft_order(self, payload: dict) -> str:
        return str(self._r("POST", "/orders", json=payload, retries=1)["id"])  # draft unless confirmed separately

    def confirm_order(self, external_id: str) -> None:
        self._r("POST", f"/orders/{external_id}/confirm", retries=1)

    def status(self, external_id: str) -> OrderStatus:
        r = self._r("GET", f"/orders/{external_id}")
        m = {"draft": "submitted", "pending": "submitted", "failed": "failed", "canceled": "cancelled", "inprocess": "in_production",
             "onhold": "failed", "partial": "in_production", "fulfilled": "shipped"}
        s = (r.get("shipments") or [{}])[0]
        c = r.get("costs") or {}
        return OrderStatus(m.get(r["status"], "submitted"), str(s.get("tracking_number") or ""), str(s.get("carrier") or ""),
                           Decimal(str(c["total"])) if c.get("total") else None, c.get("currency", "USD"), r["status"])


class Gelato(SupplierAdapter):
    name = "gelato"
    ORDERS = "https://order.gelatoapis.com"
    verification = ("Order endpoints follow Gelato's public docs index. Request bodies could not be checked automatically "
                    "(docs refuse automated reading). Treat as experimental.")
    manual_steps = ["Catalogue prices and product setup: enter offers by hand.", "Artwork needs a public file URL."]

    def __init__(self, db: Session):
        self.h = {"X-API-KEY": require_credential(db, "gelato")["api_key"]}

    def _r(self, m: str, path: str, **kw) -> Any:
        r = request("Gelato", m, self.ORDERS + path, headers=self.h, **kw)
        return r.json() if r.content else {}

    def test(self) -> str:
        self._r("POST", "/v4/orders:search", json={"limit": 1})
        return "Key accepted"

    def search(self, text: str) -> list[dict]:
        raise AppError("manual_step", "Gelato catalogue search is not implemented. Enter offers by hand.")

    def offers(self, external_id: str, country: str) -> list[Offer]:
        raise AppError("manual_step", "Enter Gelato offers by hand")

    def create_product(self, product: dict, art: bytes) -> dict:
        raise AppError("manual_step", "Create the product in Gelato and enter its productUid and file URL here")

    def order_payload(self, reference: str, items: list[dict], a: dict) -> dict:
        first, last = split_name(a["name"])
        return {"orderType": "draft", "orderReferenceId": reference, "customerReferenceId": reference, "currency": "USD",
                "items": [{"itemReferenceId": f"{reference}-{n}", "productUid": i["variant_id"], "quantity": i["quantity"],
                           "files": [{"type": "default", "url": i["file_url"]}]} for n, i in enumerate(items, 1)],
                "shippingAddress": {"firstName": first, "lastName": last, "addressLine1": a["line1"], "addressLine2":
                                    a.get("line2", ""), "city": a["city"], "postCode": a["zip"], "state": a.get("state", ""),
                                    "country": a["country"], "email": ""}}

    def quote(self, payload: dict) -> tuple[Decimal, str] | None:
        return None

    def create_draft_order(self, payload: dict) -> str:
        return str(self._r("POST", "/v4/orders", json=payload, retries=1)["id"])

    def confirm_order(self, external_id: str) -> None:
        self._r("PATCH", f"/v4/orders/{external_id}", json={"orderType": "order"}, retries=1)

    def status(self, external_id: str) -> OrderStatus:
        r = self._r("GET", f"/v4/orders/{external_id}")
        raw = str(r.get("fulfillmentStatus", "")).lower()
        m = {"shipped": "shipped", "delivered": "delivered", "canceled": "cancelled", "failed": "failed", "printed": "in_production",
             "in_production": "in_production"}
        return OrderStatus(m.get(raw, "submitted"), raw_status=raw)


class Simulated(SupplierAdapter):
    """Local stand-in for the simulation workspace. Makes no network calls."""
    name = "simulated"
    verification = "Simulation only"
    _state: dict[str, int] = {}

    def __init__(self, db: Session | None = None):
        pass

    def test(self) -> str:
        return "Simulated supplier ready"

    def search(self, text: str) -> list[dict]:
        return [{"external_id": "SIM-1", "title": f"[Simulated] {text or 'product'}", "model": "SIM"}]

    def offers(self, external_id: str, country: str) -> list[Offer]:
        return [Offer(external_id, "[Simulated] Product", "standard", "Simulated print house", "USD", Decimal("9.50"),
                      Decimal("4.75"), ["US", "GB"], 4, 9, True, {})]

    def create_product(self, product: dict, art: bytes) -> dict:
        return {"product_id": f"SIM-{new_id()[:8]}", "variant_ids": ["1"], "production_cost": None, "images": []}

    def order_payload(self, reference: str, items: list[dict], address: dict) -> dict:
        return {"external_id": reference, "items": items, "address": address}

    def quote(self, payload: dict) -> tuple[Decimal, str] | None:
        return None

    def create_draft_order(self, payload: dict) -> str:
        return f"SIM-{payload['external_id'][-12:]}"

    def confirm_order(self, external_id: str) -> None:
        self._state[external_id] = 0

    def status(self, external_id: str) -> OrderStatus:
        n = self._state[external_id] = self._state.get(external_id, 0) + 1
        st = ["in_production", "shipped", "delivered"][min(n - 1, 2)]
        return OrderStatus(st, f"SIMTRACK{external_id[-6:]}" if n > 1 else "", "simulated" if n > 1 else "", raw_status=st)


REGISTRY: dict[str, type[SupplierAdapter]] = {a.name: a for a in (Printify, Printful, Gelato)}


def get_adapter(db: Session, name: str, env: str) -> SupplierAdapter:
    if env == "simulation":
        return Simulated()
    if name not in REGISTRY:
        raise AppError("unknown_supplier", f"No integration exists for supplier '{name}'. Fulfil this order manually.")
    return REGISTRY[name](db)
