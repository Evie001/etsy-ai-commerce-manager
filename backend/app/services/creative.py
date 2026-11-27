"""Creative brief and ready-to-copy ChatGPT image prompts for one product.

The owner makes the pictures in ChatGPT themselves, so no paid image API is required. Everything here is built from
facts on record (product type, print size, supplier print area, the idea's audience and keywords). An AI model may
refine the *creative* fields of the brief; factual parts (sizes, transparency, what the product is) always come from
code. Every version is kept.
"""
import hashlib
import json
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..models import Design, DesignVersion, DigitalFile, Product, ProductImage, PromptSet
from .ai import router
from .catalog import get_type
from .platform import audit

# Etsy shows listing photos cropped to a square thumbnail; 2000 px on the shortest side is Etsy's recommendation.
LISTING_PX = (2700, 2025)
SQUARE_PX = (2400, 2400)
SOCIAL_PX = (1000, 1500)  # Pinterest 2:3

PALETTES = {
    "christmas": ("deep pine green #1F4D3A, berry red #B3263E, warm cream #F4EBDD, antique gold #C9A14A", "festive, cosy"),
    "halloween": ("pumpkin orange #E46B1F, ink black #1B1B1F, bone white #EFE8DA, moss green #5E6B3A", "playful, spooky but friendly"),
    "valentine": ("rose pink #E8899A, deep red #A61E3C, blush #F6DCDC, cream #FFF8F0", "romantic, warm"),
    "mother": ("sage green #9CAF88, dusty rose #D8A7A0, linen #F3ECE2, terracotta #C46F4E", "tender, grateful"),
    "father": ("navy #1E3A5F, rust #B5562B, sand #E5D6BC, charcoal #3A3A3A", "warm, understated humour"),
    "teacher": ("chalkboard green #2F4F3E, pencil yellow #F2B632, apple red #C8372D, paper #F7F2E7", "appreciative, cheerful"),
    "dog": ("caramel #C68B59, cream #F5EBDD, forest green #3E5F44, soft black #2B2B2B", "friendly, devoted"),
    "cat": ("ginger #D9822B, cream #F6EFE4, slate blue #5B6C8F, soft black #2B2B2B", "witty, cosy"),
    "plant": ("leaf green #4F7942, terracotta #C9693C, sand #E9DCC5, deep olive #3B4A2F", "calm, earthy"),
    "wedding": ("ivory #FBF7EF, champagne #E7D3B0, sage #A3B18A, charcoal #3D3D3D", "elegant, timeless"),
    "baby": ("powder blue #BFD7EA, butter yellow #F6E7A8, blush #F3D1D1, warm white #FFFDF8", "gentle, soft"),
    "birthday": ("confetti teal #2BA39B, sunshine yellow #F7C548, coral #F2765F, white #FFFFFF", "joyful, bright"),
    "planner": ("oat #EFE7DA, sage #A8B5A2, clay #C98E73, graphite #4A4A4A", "calm, organised"),
}
DEFAULT_PALETTES = [
    ("terracotta #C46F4E, sand #E9DCC5, olive #6B7A4B, off-black #222222", "warm, handmade"),
    ("navy #1E3A5F, mustard #D9A441, cream #F5EFE3, brick #A9472F", "confident, retro"),
    ("sage #9CAF88, blush #E8C3B9, linen #F4EEE6, charcoal #3A3A3A", "calm, modern"),
    ("cobalt #2849A8, tangerine #F28C28, ivory #FAF6EE, ink #1C1C1C", "bold, graphic"),
]
AVOID = [
    "Brand names, logos, trademarks, sports teams, film or TV characters, celebrities and real people.",
    "Copying the style of a named living artist or an existing artwork.",
    "Text other than the exact wording given for the design; no slogans, prices, badges, ratings or 'bestseller' labels.",
    "Factual claims that are not confirmed: materials, sizes, eco or organic claims, guarantees, delivery times.",
    "Watermarks, signatures, frames with brand names, the Etsy logo or interface elements.",
    "Showing anything that is not part of what the buyer receives (extra items, accessories, other colours not offered).",
]


class BriefAI(BaseModel):
    visual_concept: str = Field(max_length=600)
    art_direction: str = Field(max_length=600)
    composition: str = Field(max_length=400)
    typography: str = Field(max_length=300)
    mood: str = Field(max_length=200)
    positioning: str = Field(max_length=400)


def _pick_palette(p: Product, direction: str) -> tuple[str, str]:
    hay = " ".join([p.name, str(p.meta.get("concept", "")), " ".join(map(str, p.meta.get("keywords", []))), direction]).lower()
    for k, v in PALETTES.items():
        if k in hay:
            return v
    n = int(hashlib.sha256(p.id.encode()).hexdigest(), 16)
    return DEFAULT_PALETTES[n % len(DEFAULT_PALETTES)]


def _print_spec(p: Product) -> tuple[int, int, int, bool]:
    t = get_type(p.product_type)
    spec = p.supplier_ref.get("print_spec") or {}
    w, h = int(spec.get("width") or t.width or 3000), int(spec.get("height") or t.height or 3000)
    return w, h, t.dpi, t.transparent


def _design_text(db: Session, p: Product) -> str:
    v = db.scalar(select(DesignVersion).join(Design, Design.id == DesignVersion.design_id).where(Design.product_id == p.id)
                  .order_by(DesignVersion.created_at.desc()).limit(1))
    return str(v.params.get("text", "")) if v else str(p.meta.get("design_text", ""))


def rules_brief(db: Session, p: Product, direction: str = "") -> dict[str, Any]:
    t = get_type(p.product_type)
    palette, mood = _pick_palette(p, direction)
    w, h, dpi, transparent = _print_spec(p)
    concept = str(p.meta.get("concept") or p.name)
    audience = str(p.meta.get("audience") or "buyers looking for an original, giftable design")
    text = _design_text(db, p)
    digital = p.business_model == "digital"
    style = direction.strip() or ("clean flat vector illustration with hand-drawn character" if not digital else "minimal, airy and well organised")
    return {
        "product": f"{t.label}: {p.name}", "visual_concept": concept, "audience": audience,
        "art_direction": f"{style}. Original artwork, simple shapes that stay readable when small, consistent line weight.",
        "composition": ("One centred motif with generous empty space around it, nothing touching the edges." if not digital
                        else "Balanced layout on a clear grid, generous margins, nothing important near the edges."),
        "palette": palette, "mood": mood,
        "typography": (f"Only the words “{text}”, in one bold, legible display typeface paired with at most one simple sans-serif."
                       if text else "No text in the artwork unless the creative direction asks for it."),
        "positioning": str(p.meta.get("differentiation") or "An original design with a clear, specific idea instead of a generic slogan."),
        "identity": "Every image uses the same artwork, palette, light and background family so the listing looks like one collection.",
        "technical": [f"Production artwork: {w} × {h} px at {dpi} DPI ({w / dpi:.1f} × {h / dpi:.1f} in)",
                      "Transparent background (PNG with alpha), no background colour, no shadow" if transparent else
                      "Full-bleed composition, no transparent areas, sRGB colour",
                      f"Listing images: {LISTING_PX[0]} × {LISTING_PX[1]} px (4:3), subject centred so Etsy's square thumbnail still works",
                      "PNG for artwork, high-quality JPG or PNG for listing images"],
        "avoid": AVOID, "design_text": text, "direction": direction, "product_type": t.key,
    }


def ai_brief(db: Session, p: Product, base: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Lets an AI model refine the creative fields only. Falls back to the rules brief on any problem."""
    if not router.ai_on(db):
        return base, "rules"
    try:
        r = router.run(db, agent="design_generation", task="creative brief", tier="standard", prompt="creative_brief",
                       variables={"product": base["product"], "direction": base["direction"] or "none given"}, schema=BriefAI,
                       untrusted={"product-facts": json.dumps({k: base[k] for k in ("visual_concept", "audience", "positioning", "design_text")},
                                                              ensure_ascii=False)},
                       simulate=lambda: BriefAI(**{k: str(base.get(k, "")) for k in BriefAI.model_fields}))
    except AppError:
        return base, "rules"
    if r.simulated:
        return base, "rules"
    v = r.value.model_dump()
    return {**base, **{k: s for k, s in v.items() if s.strip()}}, "ai"


# ---- the list of images this product needs -------------------------------------------------------
def checklist(db: Session, p: Product) -> list[dict[str, Any]]:
    """What has to be supplied before publishing, and what is only recommended. Depends on the product type."""
    t = get_type(p.product_type)
    w, h, dpi, transparent = _print_spec(p)
    digital, pod = p.business_model == "digital", p.business_model == "pod"
    art_needed = pod or t.key in ("wall_art", "invitation", "template")
    out: list[dict[str, Any]] = []

    def add(key, title, *, target, required, production=False, size=LISTING_PX, transp=False, why=""):
        out.append({"key": key, "title": title, "target": target, "required": required, "production": production,
                    "width": size[0], "height": size[1], "transparent": transp, "why": why, "file": f"{len(out) + 1:02d}-{key}.png"})
    if art_needed:
        add("artwork", "Production artwork (print file)" if pod else "Artwork buyers download", target="design", required=True, production=True,
            size=(w, h), transp=transparent, why="This exact file is printed or delivered. It must be full size.")
    if digital and t.key == "planner":
        out.append({"key": "deliverable", "title": "Planner PDF (made by the app)", "target": "file", "required": True, "production": True,
                    "width": 0, "height": 0, "transparent": False, "file": "", "generated": True,
                    "why": "The app builds the real planner file. ChatGPT pictures alone are not a product."})
    elif digital:
        out.append({"key": "deliverable", "title": "Files buyers download (PDF, PNG, ZIP…)", "target": "file", "required": True, "production": True,
                    "width": 0, "height": 0, "transparent": False, "file": "", "generated": art_needed,
                    "why": "Made by the app from your artwork, or upload your own. Never only preview pictures."})
    add("main", "Main listing image", target="image", required=True, why="The first picture buyers see in search.")
    if pod:
        add("mockup", "Front view on the product", target="image", required=False, why="Shows exactly what arrives.")
    add("lifestyle", "Lifestyle picture", target="image", required=False, why="Helps buyers imagine using it.")
    add("closeup", "Close-up of the design", target="image", required=False, why="Shows detail and quality.")
    if digital:
        add("contents", "What is included", target="image", required=False, why="Shows every page or file the buyer receives.")
    if p.personalization:
        add("personalization", "Personalization example", target="image", required=False, why="Shows how a name or date will look.")
    if p.meta.get("variations"):
        add("variation", "Colour or option preview", target="image", required=False, why="Shows the options buyers can choose.")
    add("social", "Social media picture (Pinterest)", target="social", required=False, size=SOCIAL_PX,
        why="For promotion only. Not used in the listing.")
    return out


# ---- prompts -------------------------------------------------------------------------------------
def _header(b: dict[str, Any]) -> str:
    return (f"Product: {b['product']}\nFor: {b['audience']}\nConcept: {b['visual_concept']}\nStyle: {b['art_direction']}\n"
            f"Colour palette (use only these): {b['palette']}\nMood: {b['mood']}\nTypography: {b['typography']}")


SCENES = {
    "tshirt": "folded on a light wooden surface beside a few simple everyday objects", "hoodie": "worn by an adult in soft daylight, face out of frame",
    "sweatshirt": "worn by an adult in soft daylight, face out of frame", "mug": "on a kitchen table in morning light with a plain plate nearby",
    "tote": "carried over a shoulder on a calm street, face out of frame", "poster": "framed on a plain wall above a simple sideboard",
    "wall_art": "framed on a plain wall in a calm living room", "planner": "shown on a tablet and as printed pages on a tidy desk",
    "template": "printed on a desk beside a pen", "invitation": "printed card on a table with a few soft flowers", "gift": "as a gift on a table in soft light",
}


def build_prompts(p: Product, b: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    t = get_type(p.product_type)
    scene = SCENES.get(t.key, "in a calm, natural setting")
    head = _header(b)
    same = "Use exactly the same artwork as the production file: same drawing, colours and wording. Do not redesign it."
    texts = {
        "artwork": (f"Create the original production artwork.\n{head}\nTechnical: {b['technical'][0]}. {b['technical'][1]}.\n"
                    "Output one single design only, not a mockup, not on a product, no background scene. "
                    + ("Keep every edge of the design fully inside the canvas with a clear margin." if b["product_type"] != "poster" else "")),
        "main": (f"Create the main Etsy listing image.\n{head}\nShow the {t.label.lower()} with the design clearly visible, {scene}. "
                 f"{same} Size {LISTING_PX[0]} × {LISTING_PX[1]} px (4:3), subject centred so a square crop still shows the whole design. "
                 "No added text."),
        "mockup": (f"Create a clean front-view product mockup.\n{head}\nThe {t.label.lower()} seen straight on, plain light background, even soft light. "
                   f"{same} Size {LISTING_PX[0]} × {LISTING_PX[1]} px. No added text."),
        "lifestyle": (f"Create a lifestyle photo-style image.\n{head}\nThe {t.label.lower()} {scene}, natural light, realistic. {same} "
                      f"Size {LISTING_PX[0]} × {LISTING_PX[1]} px. No added text, no recognisable faces."),
        "closeup": (f"Create a close-up image of the design.\n{head}\nA tight crop on the artwork as it appears on the {t.label.lower()}, showing detail. "
                    f"{same} Size {SQUARE_PX[0]} × {SQUARE_PX[1]} px. No added text."),
        "contents": (f"Create a 'what is included' preview image.\n{head}\nShow the pages or files of the {t.label.lower()} fanned out or in a neat grid. "
                     "Show only pages that really exist in the product; leave page content simple and generic. "
                     f"Size {LISTING_PX[0]} × {LISTING_PX[1]} px. No added text except short page names if needed."),
        "personalization": (f"Create a personalization example image.\n{head}\nShow the design with the sample name “Alex” in place of the personal text, "
                            f"on the {t.label.lower()}. {same} Size {LISTING_PX[0]} × {LISTING_PX[1]} px."),
        "variation": (f"Create a colour or option preview.\n{head}\nShow the same design on each available option side by side: "
                      f"{', '.join(str(v) for x in p.meta.get('variations', []) for v in x.get('values', []))[:200] or 'the options you offer'}. "
                      f"{same} Size {LISTING_PX[0]} × {LISTING_PX[1]} px."),
        "social": (f"Create a vertical promotional image for Pinterest.\n{head}\nThe {t.label.lower()} {scene}, with empty space at the top for a title "
                   f"that will be added later. {same} Size {SOCIAL_PX[0]} × {SOCIAL_PX[1]} px (2:3). No text."),
    }
    out = []
    for it in items:
        if it["key"] not in texts:
            continue
        avoid = "Avoid: " + " ".join(b["avoid"])
        out.append({"key": it["key"], "title": it["title"], "production": it["production"], "transparent": it["transparent"],
                    "size": f"{it['width']} × {it['height']} px", "file": it["file"],
                    "prompt": f"{texts[it['key']]}\n{avoid}\nSave this image as {it['file']}."})
    return out


def master_prompt(p: Product, b: dict[str, Any], prompts: list[dict[str, Any]]) -> str:
    t = get_type(p.product_type)
    lines = [
        f"I am creating an original {t.label.lower()} to sell on Etsy. Please generate the images listed below, each as a separate image "
        "(one image per reply, never a collage or grid of several images). Wait for me to say “next” before starting the following image.",
        "", "CREATIVE BRIEF", _header(b), f"Positioning: {b['positioning']}", f"Visual identity: {b['identity']}", "",
        "TECHNICAL REQUIREMENTS", *[f"- {x}" for x in b["technical"]], "",
        "IMAGES TO CREATE (in this order)"]
    for n, x in enumerate(prompts, 1):
        kind = "PRODUCTION ARTWORK (printed or delivered as-is)" if x["production"] else "Marketing only, not in the listing" if x["key"] == "social" else "Listing picture"
        lines.append(f"{n}. {x['title']} - {x['size']}{', transparent background' if x['transparent'] else ''} - {kind}. Save as {x['file']}.")
    lines += ["", "CONSISTENCY", "- Image 1 is the master design. Every later image must show exactly that design, unchanged.",
              "- Same palette, light direction and background family in every picture.", "", "NEVER INCLUDE", *[f"- {x}" for x in b["avoid"]], "",
              "DETAILS FOR EACH IMAGE"]
    for n, x in enumerate(prompts, 1):
        body = x["prompt"].split("\nAvoid:")[0]
        lines += [f"--- Image {n}: {x['title']} ---", body]
    lines += ["", "Start with image 1 now."]
    return "\n".join(lines)


def current(db: Session, p: Product) -> PromptSet | None:
    return db.scalar(select(PromptSet).where(PromptSet.product_id == p.id, PromptSet.active).order_by(PromptSet.version.desc()).limit(1))


def generate(db: Session, p: Product, direction: str = "", actor: str = "system", use_ai: bool = True) -> PromptSet:
    """Makes a new version and keeps the old ones. The brief is rebuilt only when the direction changes or none exists."""
    old = current(db, p)
    if old and old.direction == direction.strip() and old.brief:
        brief, origin = dict(old.brief), old.origin
        brief["technical"] = rules_brief(db, p, direction)["technical"]  # sizes always follow the latest supplier data
    else:
        brief = rules_brief(db, p, direction.strip())
        brief, origin = ai_brief(db, p, brief) if use_ai else (brief, "rules")
    items = checklist(db, p)
    prompts = build_prompts(p, brief, items)
    n = (db.scalar(select(func.max(PromptSet.version)).where(PromptSet.product_id == p.id)) or 0) + 1
    for x in db.scalars(select(PromptSet).where(PromptSet.product_id == p.id, PromptSet.active)):
        x.active = False
    ps = PromptSet(product_id=p.id, version=n, direction=direction.strip(), brief=brief, prompts=prompts, checklist=items,
                   master=master_prompt(p, brief, prompts), origin=origin, active=True, author=actor)
    db.add(ps)
    db.flush()
    audit(db, "creative", "prompts", actor=actor, entity=p, summary=f"Prompt set v{n} ({origin})")
    return ps


def regenerate_one(db: Session, p: Product, key: str, actor: str) -> PromptSet:
    """A fresh wording for one image, same brief. Saved as a new version so the previous wording is kept."""
    old = current(db, p)
    if old is None:
        return generate(db, p, actor=actor)
    variants = ["Try a slightly different camera angle.", "Use a different but related setting.", "Simplify the composition further.",
                "Use warmer, softer light."]
    prompts = []
    for x in old.prompts:
        if x["key"] == key:
            k = old.version % len(variants)
            base = x["prompt"].split("\nSave this image as")[0].split("\nVariation:")[0]
            x = {**x, "prompt": f"{base}\nVariation: {variants[k]}\nSave this image as {x['file']}."}
        prompts.append(x)
    old.active = False
    ps = PromptSet(product_id=p.id, version=old.version + 1, direction=old.direction, brief=old.brief, prompts=prompts,
                   checklist=old.checklist, master=master_prompt(p, old.brief, prompts), origin=old.origin, active=True, author=actor)
    db.add(ps)
    db.flush()
    return ps


def progress(db: Session, p: Product, ps: PromptSet | None = None) -> list[dict[str, Any]]:
    """The checklist with what has been supplied so far."""
    items = (ps or current(db, p)).checklist if (ps or current(db, p)) else checklist(db, p)
    imgs = list(db.scalars(select(ProductImage).where(ProductImage.product_id == p.id, ProductImage.status != "rejected")))
    has_art = db.scalar(select(DesignVersion.id).join(Design, Design.id == DesignVersion.design_id).where(Design.product_id == p.id).limit(1))
    files = db.scalar(select(func.count()).select_from(DigitalFile).where(DigitalFile.product_id == p.id)) or 0
    out = []
    for it in items:
        if it["target"] == "design":
            done = bool(has_art)
        elif it["target"] == "file":
            done = files > 0
        else:
            done = any(i.kind == it["key"] or (it["key"] == "main" and i.rank == 1 and i.kind != "social") for i in imgs)
        out.append({**it, "done": done})
    return out
