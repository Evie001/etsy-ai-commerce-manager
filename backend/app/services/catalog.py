"""Product-type reference: print dimensions, defaults and listing attributes.

Dimensions are common industry defaults in pixels at the stated DPI. The supplier's own template always wins:
`supplier_ref.print_spec` on a product overrides these.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProductType:
    key: str
    label: str
    model: str  # pod | digital | craft_supply
    width: int = 0
    height: int = 0
    dpi: int = 300
    min_dpi: int = 150
    transparent: bool = False
    mockup: str = "flat"
    materials: tuple[str, ...] = ()
    etsy_category: str = ""
    formats: tuple[str, ...] = field(default=("png",))

    @property
    def print_inches(self) -> tuple[float, float]:
        return self.width / self.dpi, self.height / self.dpi


TYPES = {t.key: t for t in [
    ProductType("tshirt", "T-shirt", "pod", 4500, 5400, transparent=True, mockup="tshirt", materials=("Cotton",),
                etsy_category="Clothing > Tops & Tees > T-shirts"),
    ProductType("hoodie", "Hoodie", "pod", 4500, 5400, transparent=True, mockup="hoodie",
                materials=("Cotton", "Polyester"), etsy_category="Clothing > Hoodies & Sweatshirts > Hoodies"),
    ProductType("sweatshirt", "Sweatshirt", "pod", 4500, 5400, transparent=True, mockup="sweatshirt",
                materials=("Cotton", "Polyester"), etsy_category="Clothing > Hoodies & Sweatshirts > Sweatshirts"),
    ProductType("mug", "Mug (11oz)", "pod", 2700, 1050, transparent=True, mockup="mug", materials=("Ceramic",),
                etsy_category="Home & Living > Kitchen & Dining > Drink & Barware > Mugs"),
    ProductType("tote", "Tote bag", "pod", 3000, 3000, transparent=True, mockup="tote",
                materials=("Cotton canvas",), etsy_category="Bags & Purses > Totes"),
    ProductType("poster", "Poster (18x24)", "pod", 5400, 7200, mockup="poster", materials=("Matte paper",),
                etsy_category="Art & Collectibles > Prints"),
    ProductType("wall_art", "Printable wall art", "digital", 5400, 7200, mockup="poster",
                etsy_category="Art & Collectibles > Prints > Digital Prints", formats=("png", "pdf", "zip")),
    ProductType("gift", "Personalized gift", "pod", 2700, 2700, transparent=True, mockup="flat",
                etsy_category="Home & Living > Home Decor"),
    ProductType("planner", "Digital planner", "digital", 2480, 3508, mockup="paper",
                etsy_category="Paper & Party Supplies > Paper > Calendars & Planners", formats=("pdf", "xlsx", "zip")),
    ProductType("template", "Printable template", "digital", 2480, 3508, mockup="paper",
                etsy_category="Paper & Party Supplies > Paper > Stationery > Design & Templates",
                formats=("pdf", "png", "svg", "xlsx", "zip")),
    ProductType("invitation", "Invitation", "digital", 1500, 2100, mockup="paper",
                etsy_category="Paper & Party Supplies > Paper > Invitations & Announcements",
                formats=("pdf", "png", "svg", "zip")),
    ProductType("craft_supply", "Craft supply", "craft_supply", mockup="flat",
                etsy_category="Craft Supplies & Tools"),
]}


def get_type(key: str) -> ProductType:
    return TYPES.get(key) or ProductType(key, key.replace("_", " ").title(), "pod", 3000, 3000)
