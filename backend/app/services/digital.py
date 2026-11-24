"""Generators for original digital deliverables: planners, budget workbooks, print sets, invitations, ZIP bundles.

These are functional layouts produced by code, not AI-written instructions (which Etsy prohibits).
"""
import calendar
import io
import zipfile
from datetime import date
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4, A5, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from ..core.errors import AppError
from .imaging import FONT_DIR, FONTS, color, open_image, to_jpeg

PAPER = {"a4": A4, "a5": A5, "letter": letter}


def _fonts() -> None:
    for k in ("poppins", "poppins_bold", "abril"):
        if k not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(k, str(FONT_DIR / FONTS[k])))


def _hex(v: str, default: str) -> HexColor:
    return HexColor("#%02x%02x%02x" % color(v, default))


def planner_pdf(p: dict[str, Any]) -> bytes:
    """Dated or undated planner with cover, year view, monthly, weekly and optional habit/notes pages. Hyperlinked."""
    _fonts()
    size = PAPER.get(str(p.get("paper", "a4")), A4)
    W, H = size
    year = int(p.get("year") or date.today().year + 1)
    if not 2020 <= year <= 2100:
        raise AppError("bad_year", "Year must be between 2020 and 2100")
    acc, ink = _hex(p.get("accent", "#b45309"), "#b45309"), _hex(p.get("ink", "#1f2937"), "#1f2937")
    title, sections = str(p.get("title") or "Planner")[:60], set(p.get("sections") or ["monthly", "weekly", "habits", "notes"])
    first = 6 if p.get("week_start") == "sunday" else 0
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setTitle(title)
    m = W * 0.07
    grid = HexColor("#d4d4d4")

    def head(text: str, mark: str | None = None):
        if mark:
            c.bookmarkPage(mark)
            c.addOutlineEntry(text, mark, 0)
        c.setFillColor(acc)
        c.rect(0, H - m * 0.35, W, m * 0.35, stroke=0, fill=1)
        c.setFillColor(ink)
        c.setFont("abril", W * 0.045)
        c.drawString(m, H - m * 1.5, text)
        c.setFont("poppins", 7)
        x = W - m
        for label, dest in (("Year", "year"), *([("Notes", "notes")] if "notes" in sections else [])):
            c.drawRightString(x, H - m * 1.45, label)
            w = c.stringWidth(label, "poppins", 7)
            c.linkRect("", dest, (x - w - 3, H - m * 1.45 - 4, x + 3, H - m * 1.45 + 9), thickness=0)
            x -= w + 16

    c.setFillColor(acc)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(white)
    fs = min(W * 0.11, W * 0.86 / max(c.stringWidth(title, "abril", 1), 1))
    c.setFont("abril", fs)
    c.drawCentredString(W / 2, H * 0.56, title)
    c.setFont("poppins", W * 0.035)
    c.drawCentredString(W / 2, H * 0.56 - fs * 0.9, str(p.get("subtitle") or year)[:60])
    c.showPage()

    cal = calendar.Calendar(first)
    names = [calendar.month_name[i] for i in range(1, 13)]
    dn = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    dn = dn[first:] + dn[:first]
    head(str(year), "year")
    cw, ch = (W - 2 * m) / 3, (H - 3.2 * m) / 4
    for i in range(12):
        x, y = m + (i % 3) * cw, H - 2.2 * m - (i // 3) * ch
        c.setFont("poppins_bold", 9)
        c.setFillColor(acc)
        c.drawString(x, y, names[i])
        if "monthly" in sections:
            c.linkRect("", f"m{i + 1}", (x, y - ch * 0.85, x + cw * 0.9, y + 12), thickness=0)
        c.setFillColor(ink)
        c.setFont("poppins", 6)
        for r, wk in enumerate(cal.monthdayscalendar(year, i + 1)):
            for k, d in enumerate(wk):
                if d:
                    c.drawRightString(x + (k + 1) * cw * 0.12, y - 14 - r * ch * 0.12, str(d))
    c.showPage()

    if "monthly" in sections:
        for i in range(12):
            head(f"{names[i]} {year}", f"m{i + 1}")
            weeks = cal.monthdayscalendar(year, i + 1)
            gw, top = (W - 2 * m) / 7, H - 2.2 * m
            gh = (top - m * 1.6) / len(weeks)
            c.setFont("poppins_bold", 7)
            for k, n in enumerate(dn):
                c.drawString(m + k * gw + 3, top + 4, n)
            c.setStrokeColor(grid)
            for r, wk in enumerate(weeks):
                for k, d in enumerate(wk):
                    c.rect(m + k * gw, top - (r + 1) * gh, gw, gh, fill=0)
                    if d:
                        c.setFont("poppins", 8)
                        c.drawString(m + k * gw + 4, top - r * gh - 12, str(d))
            c.showPage()
    if "weekly" in sections:
        seen = set()
        for mo in range(1, 13):
            for wk in cal.monthdatescalendar(year, mo):
                if wk[0] in seen or (wk[0].year != year and wk[-1].year != year):
                    continue
                seen.add(wk[0])
                head(f"{wk[0].day} {calendar.month_abbr[wk[0].month]} – {wk[-1].day} {calendar.month_abbr[wk[-1].month]}")
                top, rh = H - 2.1 * m, (H - 3.4 * m) / 4
                for k, d in enumerate(wk):
                    x, y = m + (k % 2) * (W / 2 - m + 4), top - (k // 2) * rh
                    bw = W / 2 - m - 8
                    c.setFillColor(acc)
                    c.setFont("poppins_bold", 9)
                    c.drawString(x, y - 10, f"{dn[k]} {d.day}")
                    c.setStrokeColor(grid)
                    for ln in range(1, 7):
                        yy = y - 12 - ln * (rh - 22) / 6.5
                        c.line(x, yy, x + bw, yy)
                x, y = m + W / 2 - m + 4, top - 3 * rh
                c.setFillColor(acc)
                c.setFont("poppins_bold", 9)
                c.drawString(x, y - 10, "Priorities")
                c.setStrokeColor(acc)
                for ln in range(1, 6):
                    c.rect(x, y - 10 - ln * (rh - 22) / 5.6, 8, 8, fill=0)
                c.showPage()
    if "habits" in sections:
        for i in range(12):
            head(f"Habits · {names[i]}")
            days = calendar.monthrange(year, i + 1)[1]
            lw = (W - 2 * m) * 0.26
            cell = (W - 2 * m - lw) / days
            top = H - 2.4 * m
            c.setFont("poppins", 5)
            c.setFillColor(ink)
            c.setStrokeColor(grid)
            for d in range(days):
                c.drawCentredString(m + lw + (d + 0.5) * cell, top + 4, str(d + 1))
            rows = 14
            rh = (top - m * 1.6) / rows
            for r in range(rows):
                c.line(m, top - (r + 1) * rh, m + lw - 6, top - (r + 1) * rh)
                for d in range(days):
                    s = min(cell, rh) * 0.82
                    c.roundRect(m + lw + d * cell + (cell - s) / 2, top - (r + 1) * rh + (rh - s) / 2, s, s, s * 0.2, fill=0)
            c.showPage()
    if "notes" in sections:
        for i in range(max(1, min(30, int(p.get("note_pages") or 6)))):
            head("Notes", "notes" if i == 0 else None)
            c.setFillColor(grid)
            step = 14
            y = H - 2.2 * m
            while y > m:
                x = m
                while x < W - m:
                    c.circle(x, y, 0.5, stroke=0, fill=1)
                    x += step
                y -= step
            c.showPage()
    c.save()
    return buf.getvalue()


def budget_xlsx(p: dict[str, Any]) -> bytes:
    """Working monthly budget workbook with live formulas."""
    cur = str(p.get("currency") or "USD")[:3].upper()
    acc = "%02X%02X%02X" % color(p.get("accent", "#0f766e"), "#0f766e")
    cats = [str(x)[:40].lstrip("=+-@") for x in (p.get("categories") or
            ["Housing", "Food", "Transport", "Utilities", "Health", "Savings", "Fun", "Other"])][:20]
    wb = Workbook()
    s = wb.active
    s.title = "Summary"
    hd, thin = PatternFill("solid", fgColor=acc), Side(style="thin", color="D4D4D4")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wf = Font(color="FFFFFF", bold=True)
    s["A1"] = str(p.get("title") or "Monthly Budget")[:60].lstrip("=+-@")
    s["A1"].font = Font(size=20, bold=True, color=acc)
    for j, h in enumerate(("Month", "Income", "Planned", "Spent", "Left"), 1):
        x = s.cell(3, j, h)
        x.fill, x.font, x.border = hd, wf, box
    last = 10 + len(cats)
    for i in range(1, 13):
        mn = calendar.month_name[i]
        ws = wb.create_sheet(mn[:3])
        ws["A1"], ws["A3"], ws["B3"] = mn, "Income", 0
        ws["A1"].font = Font(size=16, bold=True, color=acc)
        for j, h in enumerate(("Category", "Planned", "Spent", "Left"), 1):
            x = ws.cell(10, j, h)
            x.fill, x.font, x.border = hd, wf, box
        for r, cat in enumerate(cats, 11):
            ws.cell(r, 1, cat)
            ws.cell(r, 2, 0)
            ws.cell(r, 3, f"=SUMIF($G$11:$G$500,A{r},$H$11:$H$500)")
            ws.cell(r, 4, f"=B{r}-C{r}")
            for j in range(1, 5):
                ws.cell(r, j).border = box
                if j > 1:
                    ws.cell(r, j).number_format = f'#,##0.00 "{cur}"'
        for j, h in enumerate(("Date", "Category", "Amount", "Note"), 6):
            x = ws.cell(10, j, h)
            x.fill, x.font = hd, wf
        ws["B3"].number_format = f'#,##0.00 "{cur}"'
        for k, w in {"A": 18, "B": 16, "C": 16, "D": 16, "F": 13, "G": 18, "H": 14, "I": 28}.items():
            ws.column_dimensions[k].width = w
        ws.freeze_panes = "A11"
        a = mn[:3]
        for j, v in enumerate((mn, f"={a}!B3", f"=SUM({a}!B11:B{last})", f"=SUM({a}!C11:C{last})", f"=B{3 + i}-D{3 + i}"), 1):
            x = s.cell(3 + i, j, v)
            x.border = box
            if j > 1:
                x.number_format = f'#,##0.00 "{cur}"'
    for j in range(1, 6):
        s.column_dimensions[get_column_letter(j)].width = 18
        s.cell(16, j, "Total" if j == 1 else f"=SUM({get_column_letter(j)}4:{get_column_letter(j)}15)").font = Font(bold=True)
        s.cell(3, j).alignment = Alignment(horizontal="center")
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


RATIOS = {"2x3 (24x36in)": (2, 3), "3x4 (18x24in)": (3, 4), "4x5 (16x20in)": (4, 5), "11x14in": (11, 14), "ISO A": (5000, 7071)}


def wall_art_set(art: bytes, background: str = "#ffffff") -> list[tuple[str, bytes, dict]]:
    """Print-ratio set. Never upsamples beyond the source: reports the real DPI instead of claiming 300."""
    im = open_image(art).convert("RGBA")
    flat = Image.new("RGB", im.size, color(background, "#ffffff"))
    flat.paste(im, (0, 0), im)
    out = []
    inches = {"2x3 (24x36in)": 24, "3x4 (18x24in)": 18, "4x5 (16x20in)": 16, "11x14in": 11, "ISO A": 16.5}
    for label, (a, b) in RATIOS.items():
        w = min(flat.width, int(flat.height * a / b))
        h = int(w * b / a)
        x, y = (flat.width - w) // 2, (flat.height - h) // 2
        cut = flat.crop((x, y, x + w, y + h))
        dpi = round(w / inches[label])
        out.append((label.split(" ")[0].replace("/", "-") + ".jpg", to_jpeg(cut, 95), {"ratio": label, "dpi_at_size": dpi}))
    return out


def image_pdf(art: bytes, paper: str = "a4", background: str = "#ffffff") -> bytes:
    size = PAPER.get(paper, A4)
    im = open_image(art).convert("RGBA")
    flat = Image.new("RGB", im.size, color(background, "#ffffff"))
    flat.paste(im, (0, 0), im)
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=size)
    k = min(size[0] / flat.width, size[1] / flat.height)
    w, h = flat.width * k, flat.height * k
    c.drawImage(ImageReader(flat), (size[0] - w) / 2, (size[1] - h) / 2, w, h)
    c.showPage()
    c.save()
    return b.getvalue()


def bundle(files: list[tuple[str, bytes]]) -> bytes:
    b = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            n, i = name, 2
            while n in used:
                stem, dot, ext = name.rpartition(".")
                n, i = f"{stem or ext}-{i}{dot}{ext if stem else ''}", i + 1
            used.add(n)
            z.writestr(n, data)
    return b.getvalue()


def pdf_preview(kind: str, params: dict[str, Any]) -> bytes:
    """Cover artwork for listing images of generated planners/workbooks."""
    from .imaging import feature_graphic
    pts = {"planner": ["Hyperlinked year view", "Monthly pages", "Weekly pages", "Habit trackers", "Dotted notes"],
           "budget": ["12 monthly sheets", "Automatic totals", "Spending log", "Yearly summary"]}.get(kind, [])
    if kind == "planner":
        want = params.get("sections") or ["monthly", "weekly", "habits", "notes"]
        keep = {"monthly": "Monthly pages", "weekly": "Weekly pages", "habits": "Habit trackers", "notes": "Dotted notes"}
        pts = ["Hyperlinked year view"] + [v for k, v in keep.items() if k in want]
    return feature_graphic(str(params.get("title") or "Digital download"), pts)
