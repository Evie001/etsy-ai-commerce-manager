"""Deterministic image work: typography composer, print validation, resize, background removal, illustrations."""
import io
import math
from functools import lru_cache
from typing import Any

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from ..core.config import BACKEND_DIR
from ..core.errors import AppError
from .catalog import ProductType

FONT_DIR = BACKEND_DIR / "app" / "assets" / "fonts"
# All fonts are SIL Open Font License, which permits commercial use in products. Licences ship next to the files.
FONTS = {"bebas": "BebasNeue-Regular.ttf", "pacifico": "Pacifico-Regular.ttf", "poppins": "Poppins-Regular.ttf",
         "poppins_bold": "Poppins-Bold.ttf", "abril": "AbrilFatface-Regular.ttf", "cardo": "Cardo-Regular.ttf"}


@lru_cache(maxsize=128)
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / FONTS.get(name, FONTS["poppins"])), max(size, 8))


def color(value: str, default: str = "#222222") -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(value)[:3]
    except (ValueError, AttributeError, TypeError):
        return ImageColor.getrgb(default)


def to_png(im: Image.Image, dpi: int = 300) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG", dpi=(dpi, dpi))
    return b.getvalue()


def to_jpeg(im: Image.Image, quality: int = 92) -> bytes:
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=quality)
    return b.getvalue()


def open_image(data: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(data))
    im.load()
    return im


# ---- typography composer -------------------------------------------------------------------------
LAYOUTS = ("stacked", "arch", "badge", "frame")


def _fit(draw: ImageDraw.ImageDraw, text: str, fname: str, max_w: int, max_h: int) -> ImageFont.FreeTypeFont:
    lo, hi = 8, 2400
    while lo < hi:
        mid = (lo + hi + 1) // 2
        box = draw.multiline_textbbox((0, 0), text, font=font(fname, mid), spacing=mid // 8, align="center")
        if box[2] - box[0] <= max_w and box[3] - box[1] <= max_h:
            lo = mid
        else:
            hi = mid - 1
    return font(fname, lo)


def _wrap(text: str, width: int) -> str:
    out, line = [], ""
    for w in text.split():
        if line and len(line) + 1 + len(w) > width:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    return "\n".join([*out, line])


def _arc_text(im: Image.Image, text: str, fname: str, size: int, cx: int, cy: int, radius: int, fill) -> None:
    f = font(fname, size)
    widths = [f.getlength(c) + size * 0.06 for c in text]
    span = sum(widths) / radius
    ang = -math.pi / 2 - span / 2
    for c, w in zip(text, widths, strict=True):
        a = ang + w / 2 / radius
        ang += w / radius
        if c == " ":
            continue
        g = Image.new("RGBA", (size * 3, size * 3))
        ImageDraw.Draw(g).text((size * 1.5, size * 1.5), c, font=f, fill=fill, anchor="mm")
        g = g.rotate(-math.degrees(a + math.pi / 2), resample=Image.Resampling.BICUBIC)
        im.alpha_composite(g, (int(cx + radius * math.cos(a) - size * 1.5), int(cy + radius * math.sin(a) - size * 1.5)))


def compose_typography(t: ProductType, params: dict[str, Any]) -> bytes:
    """Original type-led artwork at full print resolution. Uses no AI and no stock elements."""
    text = str(params.get("text", "")).strip()[:160]
    if not text:
        raise AppError("text_required", "Enter the text for the design")
    sub = str(params.get("subtext", "")).strip()[:120]
    layout = params.get("layout") if params.get("layout") in LAYOUTS else "stacked"
    f1, f2 = params.get("font", "bebas"), params.get("font2", "poppins")
    c1 = color(params.get("color", "#1f2937"))
    c2 = color(params.get("color2", "#b45309"))
    W, H = t.width or 3000, t.height or 3000
    bg = (0, 0, 0, 0) if t.transparent else (*color(params.get("background", "#faf7f2"), "#faf7f2"), 255)
    im = Image.new("RGBA", (W, H), bg)
    d = ImageDraw.Draw(im)
    m = int(min(W, H) * 0.08)
    cx, cy = W // 2, H // 2
    if layout == "stacked":
        wrapped = _wrap(text, max(8, int(math.sqrt(len(text)) * 1.9 * W / H)))
        area_h = int(H * (0.62 if sub else 0.8))
        f = _fit(d, wrapped, f1, W - 2 * m, area_h)
        d.multiline_text((cx, int(H * 0.42) if sub else cy), wrapped, font=f, fill=c1, anchor="mm", align="center",
                         spacing=f.size // 8)
        if sub:
            y = int(H * 0.8)
            lw = max(6, W // 300)
            d.line((cx - W // 6, y, cx + W // 6, y), fill=c2, width=lw)
            fs = _fit(d, sub, f2, int(W * 0.7), int(H * 0.08))
            d.text((cx, y + int(H * 0.07)), sub, font=fs, fill=c2, anchor="mm")
    elif layout == "arch":
        r = int(min(W, H) * 0.36)
        size = min(int(2.4 * r / max(len(text), 4) * 1.35), r // 2)
        _arc_text(im, text.replace("\n", " "), f1, size, cx, cy + r // 4, r, c1)
        _rays(d, cx, cy + r // 4, int(r * 0.22), int(r * 0.42), 24, c2, max(8, W // 260))
        if sub:
            fs = _fit(d, sub, f2, int(r * 1.7), int(r * 0.22))
            d.text((cx, cy + int(r * 0.95)), sub, font=fs, fill=c1, anchor="mm")
    elif layout == "badge":
        r = int(min(W, H) * 0.44)
        lw = max(10, r // 40)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=c1, width=lw)
        d.ellipse((cx - r + 3 * lw, cy - r + 3 * lw, cx + r - 3 * lw, cy + r - 3 * lw), outline=c2, width=max(4, lw // 2))
        wrapped = _wrap(text, max(6, int(math.sqrt(len(text)) * 1.8)))
        f = _fit(d, wrapped, f1, int(r * 1.35), int(r * (0.85 if sub else 1.1)))
        d.multiline_text((cx, cy - (r // 10 if sub else 0)), wrapped, font=f, fill=c1, anchor="mm", align="center",
                         spacing=f.size // 8)
        if sub:
            fs = _fit(d, sub, f2, int(r * 1.0), int(r * 0.14))
            d.text((cx, cy + int(r * 0.58)), sub, font=fs, fill=c2, anchor="mm")
    else:
        lw = max(12, W // 220)
        d.rectangle((m, m, W - m, H - m), outline=c1, width=lw)
        d.rectangle((m + 3 * lw, m + 3 * lw, W - m - 3 * lw, H - m - 3 * lw), outline=c2, width=max(4, lw // 3))
        wrapped = _wrap(text, max(8, int(math.sqrt(len(text)) * 1.9 * W / H)))
        f = _fit(d, wrapped, f1, int((W - 2 * m) * 0.78), int(H * 0.5))
        d.multiline_text((cx, cy), wrapped, font=f, fill=c1, anchor="mm", align="center", spacing=f.size // 8)
        if sub:
            fs = _fit(d, sub, f2, int(W * 0.55), int(H * 0.05))
            d.text((cx, H - m - int(H * 0.09)), sub, font=fs, fill=c2, anchor="mm")
    return to_png(im, t.dpi)


def _rays(d, cx, cy, r1, r2, n, fill, width) -> None:
    for i in range(n // 2 + 1):
        a = math.pi + i * math.pi / (n // 2)
        d.line((cx + r1 * math.cos(a), cy + r1 * math.sin(a), cx + r2 * math.cos(a), cy + r2 * math.sin(a)),
               fill=fill, width=width)
    d.pieslice((cx - r1 * 0.75, cy - r1 * 0.75, cx + r1 * 0.75, cy + r1 * 0.75), 180, 360, fill=fill)


def typography_svg(t: ProductType, params: dict[str, Any]) -> bytes:
    """Editable SVG of the stacked layout. Text is escaped; no script or external references are emitted."""
    from xml.sax.saxutils import escape, quoteattr
    W, H = t.width or 3000, t.height or 3000
    text = str(params.get("text", ""))[:160].strip()
    if not text:
        raise AppError("text_required", "Enter the text for the design")
    lines = _wrap(text, max(8, int(math.sqrt(len(text)) * 1.9 * W / H))).split("\n")
    d = ImageDraw.Draw(Image.new("L", (8, 8)))
    f = _fit(d, "\n".join(lines), params.get("font", "bebas"), int(W * 0.84), int(H * 0.62))
    fam = {"bebas": "Bebas Neue", "pacifico": "Pacifico", "poppins": "Poppins", "poppins_bold": "Poppins",
           "abril": "Abril Fatface", "cardo": "Cardo"}.get(params.get("font", "bebas"), "Poppins")
    c1 = "#%02x%02x%02x" % color(params.get("color", "#1f2937"))
    y0 = H / 2 - (len(lines) - 1) * f.size * 0.55
    spans = "".join(f'<tspan x="{W / 2:.0f}" y="{y0 + i * f.size * 1.1:.0f}">{escape(x)}</tspan>'
                    for i, x in enumerate(lines))
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            f'width="{W}" height="{H}"><text font-family={quoteattr(fam)} font-size="{f.size}" fill="{c1}" '
            f'text-anchor="middle" dominant-baseline="middle">{spans}</text></svg>').encode()


# ---- validation & transforms ---------------------------------------------------------------------
def validate_print(data: bytes, t: ProductType, spec: dict | None = None) -> dict[str, Any]:
    im = open_image(data)
    tw, th = int((spec or {}).get("width") or t.width), int((spec or {}).get("height") or t.height)
    checks = []

    def add(name, status, msg):
        checks.append({"name": name, "status": status, "message": msg})
    if tw and th:
        # Largest size this artwork can fill inside the print area without distortion.
        scale = min(tw / im.width, th / im.height)
        eff = t.dpi / scale
        st = "pass" if eff >= t.dpi * 0.98 else "warn" if eff >= t.min_dpi else "fail"
        add("Resolution", st, f"{im.width}×{im.height}px gives about {eff:.0f} DPI at full print size "
                              f"(target {t.dpi}, minimum {t.min_dpi})")
        ratio = (im.width / im.height) / (tw / th)
        add("Aspect ratio", "pass" if 0.9 <= ratio <= 1.1 else "warn",
            f"Artwork {im.width / im.height:.2f}, print area {tw / th:.2f}")
    if im.mode in ("RGBA", "LA", "PA"):
        a = im.getchannel("A")
        lo, hi = a.getextrema()
        cover = sum(a.histogram()[1:]) / (im.width * im.height)
        if t.transparent:
            add("Transparency", "pass" if lo < 250 else "warn",
                "Transparent background present" if lo < 250 else "Background is opaque and will print as a rectangle")
        elif lo < 250:
            add("Transparency", "warn", "This product prints edge to edge; transparent areas will be unprinted")
        add("Coverage", "pass" if cover > 0.005 else "fail", f"{cover * 100:.1f}% of the canvas carries ink")
        if hi == 0:
            add("Content", "fail", "The image is fully transparent")
        hist = a.histogram()
        visible = max(1, sum(hist[1:]))
        soft = sum(hist[10:100]) / visible
        if t.transparent and soft > 0.25:
            add("Soft edges", "warn", "Large semi-transparent areas often print poorly on fabric")
    elif t.transparent:
        add("Transparency", "warn", "No transparency: the background will print as a rectangle")
    add("Colour mode", "pass" if im.mode in ("RGB", "RGBA") else "warn", f"{im.mode} (suppliers expect sRGB)")
    st = "fail" if any(c["status"] == "fail" for c in checks) else \
        "warn" if any(c["status"] == "warn" for c in checks) else "pass"
    return {"status": st, "checks": checks, "width": im.width, "height": im.height, "target": [tw, th],
            "summary": "; ".join(c["message"] for c in checks if c["status"] != "pass") or "All print checks passed"}


def fit_to_print(data: bytes, t: ProductType, spec: dict | None = None, mode: str = "contain") -> bytes:
    tw, th = int((spec or {}).get("width") or t.width), int((spec or {}).get("height") or t.height)
    if not tw or not th:
        raise AppError("no_print_spec", "This product has no print dimensions")
    im = open_image(data).convert("RGBA")
    scale = (min if mode == "contain" else max)(tw / im.width, th / im.height)
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.Resampling.LANCZOS)
    bg = (0, 0, 0, 0) if t.transparent else (255, 255, 255, 255)
    out = Image.new("RGBA", (tw, th), bg)
    x, y = (tw - im.width) // 2, (th - im.height) // 2
    if mode == "contain":
        out.alpha_composite(im, (x, y))
    else:
        out.alpha_composite(im.crop((-x, -y, -x + tw, -y + th)))
    return to_png(out, t.dpi)


def remove_background(data: bytes, tolerance: int = 32) -> bytes:
    """Flood fill from the border: suits flat backgrounds. Interior areas of the same colour are kept."""
    im = open_image(data).convert("RGBA")
    rgb = im.convert("RGB")
    W, H = im.size
    k = max(1, max(W, H) // 1400)
    small = rgb.resize((max(2, W // k), max(2, H // k)), Image.Resampling.BILINEAR)
    sw, sh = small.size
    work = small.copy()
    marker = (255, 0, 254)
    for x, y in [(0, 0), (sw - 1, 0), (0, sh - 1), (sw - 1, sh - 1), (sw // 2, 0), (sw // 2, sh - 1), (0, sh // 2),
                 (sw - 1, sh // 2)]:
        if work.getpixel((x, y)) != marker:
            ImageDraw.floodfill(work, (x, y), marker, thresh=tolerance)
    diff = ImageChops.difference(work, Image.new("RGB", (sw, sh), marker)).convert("L").point(lambda v: 255 if v else 0)
    if sum(diff.histogram()[128:]) < sw * sh * 0.005:
        raise AppError("background_removal_failed", "The subject could not be separated. Lower the tolerance.")
    mask = diff.filter(ImageFilter.MinFilter(3)).resize((W, H), Image.Resampling.BILINEAR)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    return to_png(im)


def recolor(data: bytes, target: str) -> bytes:
    """Single-colour version (for one-ink printing or dark garments)."""
    im = open_image(data).convert("RGBA")
    out = Image.new("RGBA", im.size, (*color(target), 255))
    out.putalpha(im.getchannel("A"))
    return to_png(out)


def simulated_artwork(seed_text: str, t: ProductType) -> bytes:
    import hashlib
    h = hashlib.sha256(seed_text.encode()).digest()
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0) if t.transparent else (245, 240, 232, 255))
    d = ImageDraw.Draw(im)
    for i in range(7):
        x, y, r = 120 + h[i] * 3, 120 + h[i + 8] * 3, 50 + h[i + 16] // 2
        d.ellipse((x - r, y - r, x + r, y + r), fill=(h[i + 3], h[i + 5], h[i + 9], 220))
    d.text((512, 960), "SIMULATED", font=font("poppins_bold", 90), fill=(200, 30, 30, 255), anchor="mm")
    return to_png(im)


# ---- illustrations, guides & previews ------------------------------------------------------------
S2 = 2000


def _canvas(bg: str) -> Image.Image:
    """Soft vertical gradient studio backdrop."""
    top, base = color(bg, "#eef0f2"), tuple(max(0, c - 18) for c in color(bg, "#eef0f2"))
    strip = Image.new("RGB", (1, S2))
    for y in range(S2):
        k = y / S2
        strip.putpixel((0, y), tuple(int(a + (b - a) * k) for a, b in zip(top, base, strict=True)))
    return strip.resize((S2, S2)).convert("RGBA")


def _shadow(im: Image.Image, draw_fn, blur: int = 40, offset: int = 24) -> None:
    sh = Image.new("RGBA", im.size)
    draw_fn(ImageDraw.Draw(sh), (0, 0, 0, 90))
    im.alpha_composite(ImageChops.offset(sh.filter(ImageFilter.GaussianBlur(blur)), 0, offset))


def _shade(c: tuple, k: float) -> tuple:
    return tuple(max(0, min(255, int(v * k))) for v in c[:3])


def illustrate(kind: str, art: bytes | None, product_color: str = "#ffffff", backdrop: str = "#e9ecef") -> bytes:
    """Flat product drawing with the artwork in its print position. Labelled as an illustration, never as a photo."""
    im = _canvas(backdrop)
    pc = color(product_color, "#ffffff")
    edge = _shade(pc, 0.82) if sum(pc) > 160 else tuple(min(255, v + 45) for v in pc)
    if kind in ("tshirt", "sweatshirt", "hoodie"):
        long = kind != "tshirt"
        body = [(640, 330), (820, 280), (880, 340), (1000, 370), (1120, 340), (1180, 280), (1360, 330)]
        right = ([(1640, 620), (1740, 1420), (1580, 1440), (1480, 780)] if long else [(1720, 640), (1560, 800), (1470, 720)])
        hem = 1660 if long else 1580
        left = [(S2 - x, y) for x, y in reversed(right)]
        poly = [*body, *right, (1480, hem), (520, hem), *left]

        def shape(d, fill):
            d.polygon(poly, fill=fill)
        _shadow(im, shape)
        d = ImageDraw.Draw(im)
        shape(d, pc)
        d.line([*poly, poly[0]], fill=edge, width=6, joint="curve")
        d.arc((860, 230, 1140, 400), 20, 160, fill=edge, width=16)
        if kind == "hoodie":
            d.polygon([(800, 300), (1000, 180), (1200, 300), (1110, 400), (1000, 420), (890, 400)], fill=_shade(pc, 0.93),
                      outline=edge)
            d.rounded_rectangle((740, 1330, 1260, 1560), 40, outline=edge, width=6)
        box = (700, 500, 1300, 1220)
    elif kind == "mug":
        def shape(d, fill):
            d.rounded_rectangle((560, 560, 1320, 1520), 60, fill=fill)
            d.arc((1060, 760, 1580, 1320), 270, 90, fill=fill, width=80)
        _shadow(im, shape)
        d = ImageDraw.Draw(im)
        d.arc((1060, 760, 1580, 1320), 270, 90, fill=_shade(pc, 0.9), width=80)
        d.rounded_rectangle((560, 560, 1320, 1520), 60, fill=pc, outline=edge, width=5)
        d.ellipse((560, 510, 1320, 620), fill=_shade(pc, 0.8), outline=edge, width=5)
        box = (620, 760, 1260, 1380)
    elif kind == "tote":
        def shape(d, fill):
            d.polygon([(520, 720), (1480, 720), (1540, 1760), (460, 1760)], fill=fill)
            d.arc((720, 220, 1280, 1200), 180, 360, fill=fill, width=44)
        _shadow(im, shape)
        d = ImageDraw.Draw(im)
        d.arc((720, 220, 1280, 1200), 180, 360, fill=_shade(pc, 0.86), width=44)
        d.polygon([(520, 720), (1480, 720), (1540, 1760), (460, 1760)], fill=pc, outline=edge)
        d.line((520, 800, 1480, 800), fill=edge, width=4)
        box = (680, 900, 1320, 1600)
    elif kind == "poster":
        def shape(d, fill):
            d.rectangle((500, 260, 1500, 1660), fill=fill)
        _shadow(im, shape)
        d = ImageDraw.Draw(im)
        d.rectangle((500, 260, 1500, 1660), fill=(52, 44, 38))
        d.rectangle((528, 288, 1472, 1632), fill=(252, 251, 248))
        box = (560, 320, 1440, 1600)
    elif kind == "paper":
        def shape(d, fill):
            d.rectangle((540, 240, 1460, 1720), fill=fill)
        _shadow(im, shape)
        ImageDraw.Draw(im).rectangle((540, 240, 1460, 1720), fill=(255, 255, 255))
        box = (560, 260, 1440, 1700)
    else:
        box = (300, 300, 1700, 1700)
    if art:
        a = open_image(art).convert("RGBA")
        a.thumbnail((box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS)
        top = box[1] + (0 if kind in ("tshirt", "sweatshirt", "hoodie") else (box[3] - box[1] - a.height) // 2)
        im.alpha_composite(a, (box[0] + (box[2] - box[0] - a.width) // 2, top))
    return to_jpeg(im)


def closeup(art: bytes, bg: str = "#ffffff") -> bytes:
    a = open_image(art).convert("RGBA")
    bbox = a.getchannel("A").getbbox() or (0, 0, *a.size)
    a = a.crop(bbox)
    if max(a.size) > min(a.size) * 1.6:  # a long line of text: a square crop would cut words in half
        a.thumbnail((int(S2 * 0.94), int(S2 * 0.94)), Image.Resampling.LANCZOS) if max(a.size) > S2 * 0.94 else None
        out = Image.new("RGBA", (S2, S2), (*color(bg, "#ffffff"), 255))
        out.alpha_composite(a, ((S2 - a.width) // 2, (S2 - a.height) // 2))
        return to_jpeg(out)
    side = int(min(a.size) * 0.72)
    x, y = (a.width - side) // 2, (a.height - side) // 2
    c = a.crop((x, y, x + side, y + side)).resize((S2, S2), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (S2, S2), (*color(bg, "#ffffff"), 255))
    out.alpha_composite(c)
    return to_jpeg(out)


def feature_graphic(title: str, points: list[str], bg: str = "#f7f5f0", fg: str = "#1f2937") -> bytes:
    im = Image.new("RGB", (S2, S2), color(bg))
    d = ImageDraw.Draw(im)
    wrapped = _wrap(title[:80], 22)
    f = _fit(d, wrapped, "abril", 1640, 420)
    d.multiline_text((1000, 360), wrapped, font=f, fill=color(fg), anchor="mm", align="center", spacing=20)
    y = 740
    for p in points[:6]:
        t = _wrap(p[:90], 44)
        d.ellipse((200, y - 14, 228, y + 14), fill=color(fg))
        d.multiline_text((280, y - 36), t, font=font("poppins", 60), fill=color(fg), spacing=14)
        y += 110 + 80 * t.count("\n") + 40
    return to_jpeg(im)


def size_guide(title: str, rows: list[list[str]], note: str = "") -> bytes:
    """Renders measurements the user or supplier supplied. It never fills in sizes itself."""
    if len(rows) < 2 or len({len(r) for r in rows}) != 1 or not 1 < len(rows[0]) <= 7 or len(rows) > 14:
        raise AppError("bad_table", "Provide a header row and 1-13 rows with the same 2-7 columns")
    im = Image.new("RGB", (S2, S2), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.text((1000, 220), title[:60], font=_fit(d, title[:60], "abril", 1600, 120), fill=(31, 41, 55), anchor="mm")
    cols, rh = len(rows[0]), min(120, 1300 // len(rows))
    cw = 1600 // cols
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            x, y = 200 + c * cw, 400 + r * rh
            d.rectangle((x, y, x + cw, y + rh), outline=(209, 213, 219), width=3,
                        fill=(243, 244, 246) if r == 0 else None)
            v = str(v)[:24]
            d.text((x + cw // 2, y + rh // 2), v, font=_fit(d, v, "poppins_bold" if r == 0 else "poppins", cw - 24,
                   rh // 2), fill=(31, 41, 55), anchor="mm")
    if note:
        d.multiline_text((1000, 1840), _wrap(note[:160], 70), font=font("poppins", 44), fill=(107, 114, 128), anchor="mm",
                         align="center")
    return to_jpeg(im)


def composite_quad(template: bytes, art: bytes, quad: list[list[float]], multiply: bool = True) -> bytes:
    """Place artwork into a template photo the user owns or licensed. quad: four [x,y] fractions, TL TR BR BL."""
    base = open_image(template).convert("RGBA")
    if max(base.size) > 4000:
        base.thumbnail((4000, 4000), Image.Resampling.LANCZOS)
    if len(quad) != 4 or any(len(p) != 2 or not all(-0.2 <= v <= 1.2 for v in p) for p in quad):
        raise AppError("bad_quad", "Four corner points between 0 and 1 are required")
    dst = [(x * base.width, y * base.height) for x, y in quad]
    a = open_image(art).convert("RGBA")
    a.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
    src = [(0, 0), (a.width, 0), (a.width, a.height), (0, a.height)]
    warped = a.transform(base.size, Image.Transform.PERSPECTIVE, _coeffs(dst, src), Image.Resampling.BICUBIC)
    # PIL clamps outside pixels to transparent for RGBA; restrict to the quad as well.
    mask = Image.new("L", base.size)
    ImageDraw.Draw(mask).polygon(dst, fill=255)
    alpha = ImageChops.multiply(warped.getchannel("A"), mask)
    if multiply:  # lets fabric texture and shadows show through
        blended = ImageChops.multiply(base.convert("RGB"), warped.convert("RGB"))
        base.paste(Image.blend(warped.convert("RGB"), blended, 0.6), (0, 0), alpha)
    else:
        base.paste(warped.convert("RGB"), (0, 0), alpha)
    return to_jpeg(base)


def _coeffs(dst, src) -> list[float]:
    """Solve the 8-parameter homography with Gaussian elimination (avoids a numpy dependency)."""
    m = []
    for (x, y), (u, v) in zip(dst, src, strict=True):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    n = 8
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        if abs(m[p][i]) < 1e-12:
            raise AppError("bad_quad", "The corner points do not form a valid shape")
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                k = m[r][i] / m[i][i]
                m[r] = [a - k * b for a, b in zip(m[r], m[i], strict=True)]
    return [m[i][n] / m[i][i] for i in range(n)]


def watermark(data: bytes, text: str = "PREVIEW") -> bytes:
    """Diagonal, semi-transparent text across a listing preview, so the picture is not a usable copy of the download."""
    im = open_image(data).convert("RGBA")
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    size = max(24, min(im.size) // 9)
    f = font("poppins_bold", size)
    w = d.textlength(text, font=f)
    step = int(w * 1.6)
    for y in range(-im.height, im.height * 2, size * 4):
        for x in range(-im.width, im.width * 2, step):
            d.text((x, y), text, font=f, fill=(255, 255, 255, 70), stroke_width=max(1, size // 30), stroke_fill=(0, 0, 0, 50))
    layer = layer.rotate(30, resample=Image.Resampling.BICUBIC, center=(im.width / 2, im.height / 2))
    out = Image.alpha_composite(im, layer).convert("RGB")
    return to_jpeg(out, 90)
