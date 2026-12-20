"""Typesets the assembly manual as a PDF (reportlab). The images must be rendered first
(render_manual.py). The manual itself is in Czech, so all printed strings here are Czech.

    pip install reportlab pillow
    python3 manual/build_pdf.py          # -> variants/original/Vila_Blazenka_navod.pdf
    python3 manual/build_pdf.py light    # -> variants/light/Vila_Blazenka_navod_lehky.pdf
    python3 manual/build_pdf.py light_detail
                                  # -> variants/light_detail/Vila_Blazenka_navod_lehky_detail.pdf

The images come from manual/img/<variant>/ (render_manual.py).

Every build runs a text-overflow check (text outside the page, overlapping text, text across
a card edge or an image, lines wider than their column) and prints the result.
"""
import json
import os
import re
import sys

from PIL import Image
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

HERE = os.path.dirname(os.path.abspath(__file__))
VARIANT = sys.argv[1] if len(sys.argv) > 1 else "original"
if VARIANT not in ("original", "light", "light_detail"):
    sys.exit(f"unknown variant {VARIANT!r} (use original, light or light_detail)")
LIGHT = VARIANT in ("light", "light_detail")       # hollow parts
DETAIL = VARIANT == "light_detail"                 # richer facade
KIT = os.path.join(os.path.dirname(HERE), "variants", VARIANT)
KIT_REL = f"variants/{VARIANT}"
sys.path.insert(0, HERE)
import manual_data as MD  # noqa: E402

IMG = os.path.join(HERE, "img", VARIANT)
CACHE = os.path.join(HERE, "img_pdf", VARIANT)
OUT = os.path.join(KIT, {"original": "Vila_Blazenka_navod.pdf", "light": "Vila_Blazenka_navod_lehky.pdf",
                         "light_detail": "Vila_Blazenka_navod_lehky_detail.pdf"}[VARIANT])
VNAME = {"original": "", "light": " · lehká verze", "light_detail": " · lehká verze s detaily"}[VARIANT]

# Filament and time of the variants, PrusaSlicer 2.9.4, Original Prusa MK4, 0.20mm QUALITY,
# Generic PLA, default settings (2 perimeters, 15 % infill), every part sliced on its own:
# (kind, full g, light g, light with details g)
SLICED = [("Kostky (74)", 770, 564, 562), ("Střechy (2)", 357, 120, 177),
          ("Okna a dveře (12)", 110, 110, 114), ("Okna arkýře, stříšky, schody", 30, 30, 31)]
SLICED_TOTAL = (1267, 824, 885)     # g
SLICED_HOURS = (86.1, 86.4, 94.3)   # sum of single-part prints
COL = 3 if DETAIL else 2                    # which column is this variant's
KG = "≈ " + f"{SLICED_TOTAL[COL - 1] / 1000:.2f}".replace(".", ",") + " kg" if LIGHT else "≈ 1,5 kg"
os.makedirs(CACHE, exist_ok=True)

W, H = landscape(A4)
M = 36  # okraj

# ---------------------------------------------------------------- colours and fonts
PAPER = HexColor("#F5F1EA")
CARD = HexColor("#FBF9F5")
INK = HexColor("#1F2A2E")
INK2 = HexColor("#4A5458")
MUTED = HexColor("#8A8F8C")
LINE = HexColor("#DDD5C9")
ACC = HexColor("#C8553D")
ACC_L = HexColor("#F1D9CF")
SAGE = HexColor("#7C9A82")
SAGE_L = HexColor("#DCE6DD")
OCHRE = HexColor("#D9A441")
DARK = HexColor("#1F2A2E")
PAPER_RGB = (245, 241, 234)
CARD_RGB = (251, 249, 245)

FD = os.path.join(HERE, "fonts")
for name, f in [("Disp", "Fraunces-Display-SemiBold.ttf"), ("DispL", "Fraunces-Display-Light.ttf"),
                ("Serif", "Fraunces-Text-Regular.ttf"), ("Sans", "Inter-Regular.ttf"),
                ("SansL", "Inter-Light.ttf"), ("SansM", "Inter-Medium.ttf"), ("SansSB", "Inter-SemiBold.ttf"),
                ("SansB", "Inter-Bold.ttf")]:
    pdfmetrics.registerFont(TTFont(name, os.path.join(FD, f)))

from reportlab.pdfbase.pdfmetrics import registerFontFamily  # noqa: E402
registerFontFamily("Sans", normal="Sans", bold="SansSB", italic="Sans", boldItalic="SansSB")
registerFontFamily("SansL", normal="SansL", bold="SansM", italic="SansL", boldItalic="SansM")
registerFontFamily("Serif", normal="Serif", bold="Disp", italic="Serif", boldItalic="Disp")

ST = {
    "body": ParagraphStyle("body", fontName="Sans", fontSize=9.6, leading=14.2, textColor=INK2),
    "bodyL": ParagraphStyle("bodyL", fontName="SansL", fontSize=11.5, leading=17, textColor=INK2),
    "small": ParagraphStyle("small", fontName="Sans", fontSize=7.6, leading=10.4, textColor=INK2),
    "tip": ParagraphStyle("tip", fontName="Serif", fontSize=10.5, leading=15, textColor=INK),
    "lead": ParagraphStyle("lead", fontName="Serif", fontSize=14, leading=20.5, textColor=INK),
}

TYPES = json.load(open(os.path.join(KIT, "catalog", "types.json"), encoding="utf-8"))
# Czech part-type names for the catalogue pages (types.json has English names plus the shape data)
CZ_SHAPE = {"straight": "Rovná kostka 1×{n}", "L": "Kostka do L ({n} + 1)", "U": "Kostka do U ({n} výstupky na délku)",
            "thick_middle": "Kostka se zesíleným středem", "cranked": "Lomená kostka (roh se zalomením)"}
CZ_OTHER = {"window_1": "Okno 1 výstupek", "window_2": "Okno 2 výstupky", "window_3": "Okno 3 výstupky",
            "porch_door": "Dveře zádveří", "bay_windows": "Okna arkýře", "stairs": "Schody",
            "porch_canopy": "Stříška zádveří", "bay_canopy": "Stříška arkýře", "wing_roof": "Střecha křídla",
            "tower_roof": "Střecha věže"}


def cz_name(g):
    if g["kind"] != "brick":
        return CZ_OTHER[g["key"]]
    name = CZ_SHAPE[g["shape"]].format(n=g["length"])
    if g["variant"] == "A":
        name += " · A"
    elif g["variant"] == "B":
        name += " · B zrcadl."
    return name


TYPE_OF = {u: g for g in TYPES for u in g["ids"]}
ALL = sorted(TYPE_OF)
STEPS = MD.steps(ALL)
assert sorted(u for s in STEPS for u in s["ids"]) == ALL, "the steps do not cover all parts"


# ---------------------------------------------------------------- images
def img(name, bg=PAPER_RGB, trim=True, pad=0.02, maxw=2200):
    """Transparent PNG -> JPEG on the given background, trimmed to content. Returns (path, w, h)."""
    key = f"{name.replace('/', '_').replace('.', '')}_{'%02x%02x%02x' % bg}_{int(trim)}.jpg"
    out = os.path.join(CACHE, key)
    src = os.path.join(IMG, name + ".png")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
        im = Image.open(src).convert("RGBA")
        if trim:
            thr = 30 if name.startswith("typ_") else 6
            a = im.getchannel("A").point(lambda v: 255 if v > thr else 0)
            bb = a.getbbox()
            if bb:
                p = int(pad * max(im.size))
                bb = (max(0, bb[0] - p), max(0, bb[1] - p), min(im.width, bb[2] + p), min(im.height, bb[3] + p))
                im = im.crop(bb)
        if im.width > maxw:
            im = im.resize((maxw, int(im.height * maxw / im.width)), Image.LANCZOS)
        # fade the ground shadow out towards the edges (no visible rectangle)
        a = im.getchannel("A")
        fw = max(8, int(0.10 * min(im.size)))
        mask = Image.new("L", im.size, 255)
        md = mask.load()
        for xx in range(im.width):
            for yy in (list(range(fw)) + list(range(im.height - fw, im.height))):
                d = min(yy, im.height - 1 - yy) / fw
                md[xx, yy] = min(md[xx, yy], int(255 * d))
        for yy in range(im.height):
            for xx in (list(range(fw)) + list(range(im.width - fw, im.width))):
                d = min(xx, im.width - 1 - xx) / fw
                md[xx, yy] = min(md[xx, yy], int(255 * d))
        from PIL import ImageChops
        solid = a.point(lambda v: 255 if v >= 250 else 0)      # fade only the shadow, never the model itself
        im.putalpha(ImageChops.lighter(ImageChops.multiply(a, mask), solid))
        base = Image.new("RGBA", im.size, (*bg, 255))
        base.alpha_composite(im)
        base.convert("RGB").save(out, quality=90, optimize=True)
    w, h = Image.open(out).size
    return out, w, h


def accent_pixels(name):
    im = Image.open(os.path.join(IMG, name + ".png")).convert("RGBA").resize((450, 340))
    n = 0
    for r, g, b, a in im.get_flattened_data() if hasattr(im, 'get_flattened_data') else im.getdata():
        if a > 200 and r > 150 and g < 120 and b < 100:
            n += 1
    return n


def draw_img(c, name, x, y, w, h, bg=PAPER_RGB, align="center", valign="middle", trim=True, pad=0.02):
    """Draw an image into the box (x, y, w, h), keeping its aspect ratio. Returns the actual box."""
    p, iw, ih = img(name, bg, trim, pad)
    s = min(w / iw, h / ih)
    dw, dh = iw * s, ih * s
    dx = x + {"left": 0, "center": (w - dw) / 2, "right": w - dw}[align]
    dy = y + {"bottom": 0, "middle": (h - dh) / 2, "top": h - dh}[valign]
    c.drawImage(p, dx, dy, dw, dh)
    IMGS.append((dx, dy, dx + dw, dy + dh, name))
    return dx, dy, dw, dh


# ---------------------------------------------------------------- drawing helpers
def bg(c, col=PAPER):
    c.setFillColor(col)
    c.rect(0, 0, W, H, stroke=0, fill=1)


BOXES, CARDS, PROBLEMS, IMGS = [], [], [], []


def note_box(x0, y0, x1, y1, label):
    BOXES.append((x0, y0, x1, y1, label[:40]))


def check_page(page):
    """Overflow check: text outside the page, two texts overlapping, text across a card edge."""
    eps = 0.8
    for b in BOXES:
        if b[0] < 6 or b[2] > W - 6 or b[1] < 4 or b[3] > H - 4:
            PROBLEMS.append(f"str. {page}: mimo stránku: '{b[4]}'")
    for i in range(len(BOXES)):
        a = BOXES[i]
        for j in range(i + 1, len(BOXES)):
            b = BOXES[j]
            if min(a[2], b[2]) - max(a[0], b[0]) > eps and min(a[3], b[3]) - max(a[1], b[1]) > eps:
                PROBLEMS.append(f"str. {page}: překryv '{a[4]}' × '{b[4]}'")
        for cd in CARDS:
            inter = min(a[2], cd[2]) - max(a[0], cd[0]) > eps and min(a[3], cd[3]) - max(a[1], cd[1]) > eps
            inside = a[0] >= cd[0] - eps and a[2] <= cd[2] + eps and a[1] >= cd[1] - eps and a[3] <= cd[3] + eps
            if inter and not inside:
                PROBLEMS.append(f"str. {page}: text přes okraj karty: '{a[4]}'")
    for a in BOXES:
        for im in IMGS:
            if min(a[2], im[2]) - max(a[0], im[0]) > eps and min(a[3], im[3]) - max(a[1], im[1]) > eps:
                PROBLEMS.append(f"str. {page}: text přes obrázek {im[4]}: '{a[4]}'")
    BOXES.clear()
    CARDS.clear()
    IMGS.clear()


def text(c, x, y, s, font="Sans", size=10, col=INK, anchor="left", spacing=0):
    c.setFillColor(col)
    if spacing:
        t = c.beginText()
        t.setFont(font, size)
        t.setCharSpace(spacing)
        wdt = pdfmetrics.stringWidth(s, font, size) + spacing * (len(s) - 1)
        x0 = {"left": x, "center": x - wdt / 2, "right": x - wdt}[anchor]
        t.setTextOrigin(x0, y)
        t.textOut(s)
        t.setCharSpace(0)          # Tc persists after ET, reset it to 0
        c.drawText(t)
        note_box(x0, y - size * 0.22, x0 + wdt, y + size * 0.74, s)
        return wdt
    c.setFont(font, size)
    {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[anchor](x, y, s)
    wdt = pdfmetrics.stringWidth(s, font, size)
    x0 = {"left": x, "center": x - wdt / 2, "right": x - wdt}[anchor]
    note_box(x0, y - size * 0.22, x0 + wdt, y + size * 0.74, s)
    return wdt


def para(c, s, x, ytop, w, style="body"):
    p = Paragraph(s, ST[style] if isinstance(style, str) else style)
    _, h = p.wrap(w, 1000)
    p.drawOn(c, x, ytop - h)
    lw = max(p.getActualLineWidths0() or [0])
    if lw > w + 3:
        PROBLEMS.append(f"slovo delší než sloupec: '{re.sub('<[^>]+>', '', s)[:40]}'")
    note_box(x, ytop - h, x + lw, ytop, re.sub("<[^>]+>", "", s))
    return h


def card(c, x, y, w, h, fill=CARD, r=10, stroke=None):
    CARDS.append((x, y, x + w, y + h))
    c.setFillColor(fill)
    if stroke:
        c.setStrokeColor(stroke)
        c.setLineWidth(0.6)
    c.roundRect(x, y, w, h, r, stroke=1 if stroke else 0, fill=1)


def overline(c, x, y, s, col=ACC):
    return text(c, x, y, s.upper(), "SansSB", 7.5, col, spacing=1.6)


PAGE_NO = [0]


def footer(c, section, dark=False):
    PAGE_NO[0] += 1
    col = HexColor("#9AA3A6") if dark else MUTED
    c.setStrokeColor(HexColor("#3A464B") if dark else LINE)
    c.setLineWidth(0.5)
    c.line(M, 26, W - M, 26)
    text(c, M, 14, "VILA BLAŽENKA", "SansSB", 6.8, col, spacing=1.4)
    text(c, M + 82, 14, section.upper(), "Sans", 6.8, col, spacing=1.2)
    text(c, W - M, 14, f"{PAGE_NO[0]:02d}", "SansSB", 7.5, col, anchor="right")


def studs_icon(c, cells, x, y, s, fill=ACC_L, stroke=ACC, top_left=True):
    """Stud diagram (top view). (x, y) = lower-left corner."""
    wt = max(a for a, _ in cells) + 1
    for cx, cy in cells:
        bx, by = x + cx * s, y + cy * s
        c.setFillColor(fill)
        c.setStrokeColor(stroke)
        c.setLineWidth(0.6)
        c.rect(bx, by, s, s, stroke=1, fill=1)
        c.circle(bx + s / 2, by + s / 2, s * 0.3, stroke=1, fill=0)
    return wt * s


# ---------------------------------------------------------------- layer plans
def load_plans():
    plans = {}
    for k in range(7):
        p = os.path.join(KIT, "guide", f"layer_plan_{k}.svg")
        cur = []
        units = {}
        for line in open(p, encoding="utf-8"):
            m = re.match(r'<rect x="([\d.]+)" y="([\d.]+)" width="24".*?(stroke-dasharray)?', line)
            if m:
                x, y = float(m.group(1)), float(m.group(2))
                i = round((x - 21) / 26) - 1
                j = 13 - round((y - 51) / 26)
                cur.append((i, j, bool(m.group(3))))
                continue
            m = re.match(r'<text x="[\d.]+" y="[\d.]+" font-size="9" text-anchor="middle">(.+?)</text>', line)
            if m:
                units[m.group(1)] = dict(cells=[(i, j) for i, j, _ in cur], cont=any(d for _, _, d in cur))
                cur = []
        plans[k] = units
    return plans


PLANS = load_plans()


def shade_units(units):
    """Greedy colouring of adjacent parts (3 shades) so brick boundaries are visible."""
    owner = {}
    for u, d in units.items():
        for cl in d["cells"]:
            owner[cl] = u
    col = {}
    for u in sorted(units, key=lambda v: -len(units[v]["cells"])):
        nb = set()
        for i, j in units[u]["cells"]:
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                o = owner.get((i + di, j + dj))
                if o and o != u and o in col:
                    nb.add(col[o])
        col[u] = next(k for k in range(8) if k not in nb)
    return col


NEW_SH = [HexColor("#C8553D"), HexColor("#E0806A"), HexColor("#A8432E"), HexColor("#EBA08E")]
OLD_SH = [HexColor("#D3CABD"), HexColor("#BFB5A6"), HexColor("#E0D9CE"), HexColor("#B0A697")]


def draw_plan(c, x, y, size, layer_no, new_ids, placed=None, title=True):
    """Layer plan: new parts in terracotta, other parts of the layer grey, the layer below faint."""
    xs = range(-1, 16)
    ys = range(-3, 14)
    s = size / 17.0
    X = lambda i: x + (i + 1) * s
    Y = lambda j: y + (j + 3) * s
    # stud grid
    c.setFillColor(HexColor("#E4DDD2"))
    for i in xs:
        for j in ys:
            c.circle(X(i) + s / 2, Y(j) + s / 2, 0.55, stroke=0, fill=1)
    below = PLANS.get(layer_no - 1, {})
    c.setFillColor(HexColor("#ECE6DC"))
    for u, d in below.items():
        for i, j in d["cells"]:
            c.rect(X(i) + 0.5, Y(j) + 0.5, s - 1, s - 1, stroke=0, fill=1)
    new = set(new_ids)
    units = {u: d for u, d in PLANS.get(layer_no, {}).items() if placed is None or u in placed or u in new}
    shade = shade_units(units)
    labels = []
    for u, d in units.items():
        isnew = u in new
        cells = set(d["cells"])
        fill = (NEW_SH if isnew else OLD_SH)[shade[u] % 4]
        c.setFillColor(fill)
        for i, j in cells:
            c.rect(X(i) + 0.6, Y(j) + 0.6, s - 1.2, s - 1.2, stroke=0, fill=1)
            # join adjacent cells of the same part
            if (i + 1, j) in cells:
                c.rect(X(i) + s - 0.8, Y(j) + 0.6, 1.6, s - 1.2, stroke=0, fill=1)
            if (i, j + 1) in cells:
                c.rect(X(i) + 0.6, Y(j) + s - 0.8, s - 1.2, 1.6, stroke=0, fill=1)
        for i, j in cells:
            c.setFillColor(HexColor("#FFFFFF") if isnew else HexColor("#B5AB9C"))
            c.circle(X(i) + s / 2, Y(j) + s / 2, s * 0.22, stroke=0, fill=1)
        ci = sum(i for i, _ in cells) / len(cells)
        cj = sum(j for _, j in cells) / len(cells)
        tw = pdfmetrics.stringWidth(u, "SansB", 5.4) + 3
        # label on the cell nearest the centroid that does not collide with another label
        cands = sorted(cells, key=lambda t: (t[0] - ci) ** 2 + (t[1] - cj) ** 2)
        spots = [(X(i) + s / 2, Y(j) + s / 2) for i, j in cands]
        spots += [(X(i) + s / 2, Y(j) - s * 0.45) for i, j in cands]       # below the cell
        spots += [(X(i) + s / 2, Y(j) + s * 1.45) for i, j in cands]       # above the cell
        for lx, ly in spots:
            r = (lx - tw / 2 - 0.8, ly - 4.2, lx + tw / 2 + 0.8, ly + 4.2)
            if all(min(r[2], q[2]) <= max(r[0], q[0]) or min(r[3], q[3]) <= max(r[1], q[1]) for q in labels):
                break
        labels.append(r)
        c.setFillColor(INK if isnew else HexColor("#8C8376"))
        c.roundRect(lx - tw / 2, ly - 3.4, tw, 6.8, 2, stroke=0, fill=1)
        text(c, lx, ly - 1.9, u, "SansB", 5.4, HexColor("#FFFFFF"), anchor="center")
    # north arrow
    text(c, x + size - 2, y + size - 2, "↑ S · ulice", "SansM", 6.5, MUTED, anchor="right")
    if title:
        text(c, x, y + size + 16, f"PLÁNEK VRSTVY {layer_no}", "SansSB", 7, INK2, spacing=1.3)


# ---------------------------------------------------------------- pages
def page_cover(c):
    bg(c)
    # right side: large render on a soft field
    c.setFillColor(HexColor("#EEE7DC"))
    c.rect(W * 0.40, 0, W * 0.60, H, stroke=0, fill=1)
    draw_img(c, "hero_color", W * 0.40 + 10, 40, W * 0.60 - 30, H - 70, bg=(238, 231, 220))
    # left side: title
    x = M + 8
    c.setFillColor(ACC)
    c.rect(x, H - 92, 26, 3.2, stroke=0, fill=1)
    overline(c, x, H - 112, "Stavebnice kompatibilní s Duplo®" + (VNAME))
    text(c, x - 2, H - 205, "Vila", "Disp", 76, INK)
    text(c, x - 2, H - 282, "Blaženka", "Disp", 76, INK)
    para(c, "Rodinný dům z Dobřichovic jako stavebnice pro 3D tisk. 92 dílů z jediného filamentu, "
            "které do sebe zacvaknou stejně jako Duplo kostky."
         + {"original": "", "light": " Lehká verze s dutými díly.",
            "light_detail": " Lehká verze s dutými díly a bohatší fasádou podle fotografií."}[VARIANT],
         x, H - 312, 250, "lead")
    # numbers
    y = 128
    stats = [("92", "dílů"), ("12", "kroků"), ("1 : 52", "měřítko")]
    cx = x
    for big, small in stats:
        wbig = text(c, cx, y, big, "Disp", 26, ACC)
        text(c, cx, y - 16, small.upper(), "SansSB", 6.8, INK2, spacing=1.3)
        cx += max(wbig, 40) + 30
    c.setStrokeColor(LINE)
    c.setLineWidth(0.6)
    c.line(x, 86, W * 0.40 - 40, 86)
    text(c, x, 64, "Návod ke stavbě a tisku" + (VNAME), "SansSB", 9, INK)
    text(c, x, 50, "Dobřichovice · model domu v měřítku 1 : 52", "Sans", 8, MUTED)
    PAGE_NO[0] += 1


def page_intro(c):
    bg(c)
    x = M
    overline(c, x, H - 58, "O stavebnici")
    text(c, x, H - 96, "Dům, který se dá", "Disp", 30, INK)
    text(c, x, H - 130, "postavit znovu", "Disp", 30, INK)
    para(c, "Model věrně kopíruje skutečný dům: kamenný sokl, římsy, vikýře, komíny, nápis "
            "<b>BLAŽENKA</b> na věži i arkýř na východní straně. Rozměry jsou zaokrouhlené na mřížku Duplo, "
            "takže jedna kostka na výšku odpovídá jednomu metru.", x, H - 152, 250, "bodyL")
    para(c, "Všechny díly se tisknou bez podpěr z jednoho filamentu a pasují i na originální Duplo "
            "kostky a podložky. Uvnitř je dům dutý a obě střechy jdou sundat.", x, H - 262, 250, "bodyL")
    # key figures
    stats = [("92", "dílů ve 24 typech"), ("7", "vrstev kostek"), ("4", "tiskové desky"),
             ("23 cm", "výška hotového domu"), (KG, "PLA" + (", díly duté" if LIGHT else "")), ("15 × 14", "výstupků půdorys")]
    y0 = 172
    for k, (big, small) in enumerate(stats):
        cx = x + (k % 2) * 135
        cy = y0 - (k // 2) * 50
        text(c, cx, cy, big, "Disp", 21, ACC)
        text(c, cx, cy - 14, small, "Sans", 7.8, INK2)
    # four views
    gx, gy = 330, 44
    gw, gh = W - M - gx, H - 80 - gy
    cw, ch = (gw - 12) / 2, (gh - 12) / 2
    views = [("view_nw", "Z ulice · severozápad"), ("view_ne", "Z ulice · severovýchod"),
             ("view_sw", "Ze zahrady · jihozápad"), ("view_se", "Východ · arkýř")]
    for k, (nm, cap) in enumerate(views):
        cx = gx + (k % 2) * (cw + 12)
        cy = gy + (1 - k // 2) * (ch + 12)
        card(c, cx, cy, cw, ch, HexColor("#EEE7DC"), 12)
        draw_img(c, nm, cx + 8, cy + 20, cw - 16, ch - 26, bg=(238, 231, 220))
        text(c, cx + 14, cy + 12, cap.upper(), "SansSB", 6.6, INK2, spacing=1.2)
    footer(c, "O stavebnici")


def tint_hex(k):
    tints = ["#9C8F80", "#C2A98A", "#D9B98F", "#E3C9A1", "#D0603F", "#8FAE95", "#7E9BA6", "#5E7380", "#4A5A63"]
    return HexColor(tints[min(k * len(tints) // len(STEPS), len(tints) - 1)])


def page_exploded(c):
    bg(c)
    draw_img(c, "exploded", 40, 34, 400, H - 60)
    x = 470
    overline(c, x, H - 66, "Rozložený pohled")
    text(c, x, H - 104, "Jak dům roste", "Disp", 30, INK)
    para(c, "Dům se staví po vrstvách odspodu nahoru ve dvanácti krocích. Každá vrstva kostek je "
            "vysoká 19,2 mm. Okna se vkládají dřív než kostky kolem nich a střecha křídla přijde "
            "dřív než patro věže.", x, H - 124, 320, "body")
    y = H - 210
    for k, s in enumerate(STEPS):
        yy = y - k * 26.5
        c.setFillColor(tint_hex(k))
        c.roundRect(x, yy - 4, 16, 16, 4, stroke=0, fill=1)
        text(c, x + 8, yy + 0.5, f"{k + 1}", "SansB", 7.5, HexColor("#FFFFFF"), anchor="center")
        text(c, x + 28, yy + 1, s["title"], "SansSB", 9.5, INK)
        text(c, x + 160, yy + 1, s["sub"].split(" · ")[0], "Sans", 8.2, MUTED)
        text(c, W - M, yy + 1, f"{len(s['ids'])} {'díl' if len(s['ids']) == 1 else 'díly' if len(s['ids']) < 5 else 'dílů'}",
             "SansM", 8.2, INK2, anchor="right")
        c.setStrokeColor(LINE)
        c.setLineWidth(0.4)
        c.line(x + 28, yy - 8, W - M, yy - 8)
    footer(c, "Rozložený pohled")


def page_print(c):
    bg(c)
    x = M
    overline(c, x, H - 58, "Než začneš")
    text(c, x, H - 96, "Tisk dílů", "Disp", 30, INK)
    # 1 calibration
    y = H - 130
    def num(n, yy):
        c.setFillColor(ACC)
        c.circle(x + 9, yy + 3, 9, stroke=0, fill=1)
        text(c, x + 9, yy, str(n), "SansB", 9, HexColor("#FFFFFF"), anchor="center")
    num(1, y)
    text(c, x + 26, y, "Kalibrace", "SansSB", 11.5, INK)
    para(c, f"Nejdřív vytiskni 4 zkušební kostky ze složky <b>{KIT_REL}/calibration/</b>. Číslo kostky poznáš podle počtu "
            "svislých zářezů. "
         + ("Zkus je nacvaknout na Duplo a nasadit na ně Duplo. " if DETAIL else
            "Zkus je nacvaknout na originální Duplo kostku a nasadit na ně originální Duplo. ")
         + 
            "Výchozí je varianta 3 (dutina 9,5 mm, výstupek Ø 9,4 mm). Když sedí líp jiná, uprav "
            "<font name='SansSB'>SOCKET_W</font> a <font name='SansSB'>STUD_D</font> v kit/build_kit.py.",
         x + 26, y - 8, 270, "body")
    card(c, x + 26, y - 192, 270, 92, HexColor("#EEE7DC"), 10)
    draw_img(c, "calib", x + 34, y - 187, 254, 82, bg=(238, 231, 220))
    # 2 printer settings
    y2 = y - 222
    num(2, y2)
    text(c, x + 26, y2, "Nastavení tiskárny", "SansSB", 11.5, INK)
    rows = [("Materiál", "PLA, jedna barva"), ("Tryska / vrstva", "0,4 mm / 0,2 mm"),
            ("Stěny", "2 perimetry (výchozí), díly jsou duté") if LIGHT else
            ("Stěny", "3 perimetry, 4–5 horních a spodních vrstev"),
            ("Výplň", "15 % (jen v plných místech)" if LIGHT else "15 %"),
            ("Podpěry", "žádné"), ("Sloní noha", "kompenzace zapnutá")]
    yy = y2 - 22
    for k, (a, b) in enumerate(rows):
        if k % 2 == 0:
            c.setFillColor(CARD)
            c.rect(x + 26, yy - 5, 280, 17, stroke=0, fill=1)
        text(c, x + 34, yy, a, "SansM", 8.4, INK2)
        text(c, x + 118, yy, b, "Sans", 8.4, INK)
        yy -= 17
    # 3 plates
    x3 = 350
    num_x = x3
    c.setFillColor(ACC)
    c.circle(num_x + 9, H - 127, 9, stroke=0, fill=1)
    text(c, num_x + 9, H - 130, "3", "SansB", 9, HexColor("#FFFFFF"), anchor="center")
    text(c, x3 + 26, H - 130, "Čtyři tiskové desky", "SansSB", 11.5, INK)
    para(c, f"Ve složce <b>{KIT_REL}/plates_dense/</b> je celá stavebnice na 4 deskách 240 × 240 mm (mezera aspoň "
            "4 mm). Díly jsou natočené tak, aby se tiskly bez podpěr, okna leží lícem nahoru.",
         x3 + 26, H - 138, 420, "body")
    counts = {}
    for line in open(os.path.join(KIT, "plates_dense", "contents.txt"), encoding="utf-8"):
        m = re.match(r"plate_(\d+)\.stl \((\d+) parts", line)
        if m:
            counts[int(m.group(1))] = int(m.group(2))
    cw = (W - M - x3 - 12) / 2
    chh = 168
    notes = {1: "obě střechy · nejvyšší, tiskne se nejdéle", 2: "kostky, okna, stříška zádveří, schody",
             3: "kostky, 8 oken, dveře zádveří", 4: "zbytek kostek, okna arkýře, stříška arkýře"}
    for k in range(1, 5):
        cx = x3 + ((k - 1) % 2) * (cw + 12)
        cy = H - 182 - ((k - 1) // 2 + 1) * (chh + 12) + 12
        card(c, cx, cy, cw, chh, HexColor("#EEE7DC"), 12)
        draw_img(c, f"plate_{k}", cx + 6, cy + 30, cw - 12, chh - 36, bg=(238, 231, 220))
        text(c, cx + 12, cy + 16, f"Deska {k}", "SansSB", 9, INK)
        text(c, cx + 60, cy + 16, f"{counts.get(k, '?')} dílů", "SansM", 8, ACC)
        text(c, cx + 12, cy + 6, notes[k], "Sans", 6.8, MUTED)
    footer(c, "Tisk")


def fmt(v, d=0):
    return f"{v:,.{d}f}".replace(",", " ").replace(".", ",")


def page_light(c):
    """Light variant: what is different, the numbers and the test bricks."""
    bg(c)
    x = M
    overline(c, x, H - 58, "Lehká verze")
    text(c, x, H - 96, "Zvenku stejná, uvnitř dutá", "Disp", 30, INK)
    para(c, "Všechny kostky, arkýř a obě střechy jsou uvnitř duté. Zvenku se nezměnilo nic: stejné "
            "kameny, římsy, okna, nápisy i výstupky. Stěny kostek mají 0,9 mm, tedy přesně dva "
            "perimetry trysky 0,4 mm, strop pod výstupky také 0,9 mm. Výstupky drží žebra na "
            "stěnách a duté čepy, střechy jsou skořepiny s trubkami pro výstupky. Okna a dveře "
            "zůstaly plné, protože jsou skoro celé z otvorů.", x, H - 116, 330, "body")
    # numbers
    y = H - 250
    text(c, x, y, "FILAMENT PODLE PRUSASLICERU", "SansSB", 6.8, INK2, spacing=1.3)
    text(c, x + 200, y, "PLNÁ", "SansSB", 6.8, INK2, spacing=1.3, anchor="right")
    text(c, x + 265, y, "S DETAILY" if DETAIL else "LEHKÁ", "SansSB", 6.8, ACC, spacing=1.3, anchor="right")
    text(c, x + 330, y, "ÚSPORA", "SansSB", 6.8, INK2, spacing=1.3, anchor="right")
    yy = y - 20
    for k, row in enumerate(SLICED):
        name, a, b = row[0], row[1], row[COL]
        if k % 2 == 0:
            c.setFillColor(CARD)
            c.rect(x, yy - 6, 335, 18, stroke=0, fill=1)
        text(c, x + 6, yy, name, "Sans", 8.4, INK)
        text(c, x + 200, yy, f"{a} g", "Sans", 8.4, INK2, anchor="right")
        text(c, x + 265, yy, f"{b} g", "SansM", 8.4, INK, anchor="right")
        text(c, x + 330, yy, f"{round(100 * (a - b) / a)} %" if a > b else "–", "Sans", 8.4, INK2,
             anchor="right")
        yy -= 18
    c.setStrokeColor(INK2)
    c.setLineWidth(0.6)
    c.line(x, yy + 10, x + 335, yy + 10)
    a, b = SLICED_TOTAL[0], SLICED_TOTAL[COL - 1]
    yy -= 6
    text(c, x + 6, yy, "Celkem", "SansSB", 9.5, INK)
    text(c, x + 200, yy, f"{fmt(a)} g", "SansSB", 9.5, INK2, anchor="right")
    text(c, x + 265, yy, f"{b} g", "SansB", 9.5, ACC, anchor="right")
    text(c, x + 330, yy, f"{round(100 * (a - b) / a)} %", "SansSB", 9.5, INK, anchor="right")
    para(c, f"Original Prusa MK4, tryska 0,4 mm, profil 0,20 mm QUALITY, Generic PLA, výchozí nastavení "
            "(2 perimetry, výplň 15 %). "
         + (f"Proti lehké verzi bez detailů je to o {SLICED_TOTAL[2] - SLICED_TOTAL[1]} g víc "
            "(hlavně tašky, hřebenáče a žlaby na střechách) a tisk trvá asi "
            f"{fmt(SLICED_HOURS[2])} h místo {fmt(SLICED_HOURS[1])} h: tašky, kameny a římsy mají "
            "mnohem víc obrysů." if DETAIL else
            f"Čas tisku se skoro nezmění, asi {fmt(SLICED_HOURS[1])} h: tiskárna objíždí stejné "
            "obrysy a dutina má vlastní vnitřní stěny."),
         x, yy - 14, 335, "small")
    # test bricks
    yt = 166
    text(c, x, yt, "Zkušební kostky", "SansSB", 11.5, INK)
    para(c, f"Nejdřív vytiskni 6 dutých kostek ze složky <b>variants/light/test_bricks/</b>: 2×2, 2×3 "
            "a 2×4 se stěnou 0,9 mm (jako stavebnice) a 1,3 mm (3 perimetry). Tloušťka je vyrytá "
            "na boku. Zkus, jak drží na Duplo a jak jsou pevné.", x, yt - 8, 205, "body")
    card(c, x + 215, 44, 120, 128, HexColor("#EEE7DC"), 10)
    draw_img(c, "test_bricks", x + 219, 48, 112, 120, bg=(238, 231, 220))
    # pictures: undersides, original left, light right
    x2 = 400
    cw = W - M - x2
    ch = (H - 84 - 40 - 12) / 2
    for k, (nm, cap) in enumerate((("hollow_brick", "Kostka zespodu · plná a lehká"),
                                   ("hollow_roof", "Střecha věže zespodu · plná a lehká"))):
        cy = 40 + (1 - k) * (ch + 12)
        card(c, x2, cy, cw, ch, HexColor("#EEE7DC"), 12)
        draw_img(c, nm, x2 + 8, cy + 22, cw - 16, ch - 28, bg=(238, 231, 220))
        text(c, x2 + 14, cy + 12, cap.upper(), "SansSB", 6.6, INK2, spacing=1.2)
    footer(c, "Lehká verze")


def photo(c, path, x, y, w, h, focus=(0.5, 0.5)):
    """A photograph cropped to fill the box (x, y, w, h); focus = the point kept in view (0..1)."""
    key = os.path.join(CACHE, "photo_" + os.path.basename(path).split(".")[0] + f"_{int(w)}x{int(h)}.jpg")
    if not os.path.exists(key) or os.path.getmtime(key) < os.path.getmtime(path):
        im = Image.open(path).convert("RGB")
        r = w / h
        if im.width / im.height > r:
            cw, chh = int(im.height * r), im.height
        else:
            cw, chh = im.width, int(im.width / r)
        x0 = int(min(max(focus[0] * im.width - cw / 2, 0), im.width - cw))
        y0 = int(min(max(focus[1] * im.height - chh / 2, 0), im.height - chh))
        im.crop((x0, y0, x0 + cw, y0 + chh)).save(key, quality=88, optimize=True)
    c.drawImage(key, x, y, w, h)
    IMGS.append((x, y, x + w, y + h, os.path.basename(path)))


PHOTOS = os.path.join(os.path.dirname(HERE), "docs", "photos")


def render_cover(c, path, x, y, w, h, focus, key):
    """A render (transparent PNG) on the card colour, cropped to fill the box."""
    out = os.path.join(CACHE, f"cover_{key}_{int(w)}x{int(h)}.jpg")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(path):
        im = Image.open(path).convert("RGBA")
        base = Image.new("RGBA", im.size, (238, 231, 220, 255))
        base.alpha_composite(im)
        im = base.convert("RGB")
        r = w / h
        if im.width / im.height > r:
            cw, chh = int(im.height * r), im.height
        else:
            cw, chh = im.width, int(im.width / r)
        x0 = int(min(max(focus[0] * im.width - cw / 2, 0), im.width - cw))
        y0 = int(min(max(focus[1] * im.height - chh / 2, 0), im.height - chh))
        im.crop((x0, y0, x0 + cw, y0 + chh)).save(out, quality=88, optimize=True)
    c.drawImage(out, x, y, w, h)
    IMGS.append((x, y, x + w, y + h, key))


def page_detail(c):
    """light_detail: what the facade gained, with a photograph of the house."""
    bg(c)
    x = M
    overline(c, x, H - 58, "Podle fotografií")
    text(c, x, H - 96, "Víc detailů na fasádě", "Disp", 30, INK)
    para(c, "Tahle verze je stejně lehká a skládá se ze stejných 92 dílů jako lehká verze. Fasáda "
            "ale dostala to, co je na domě vidět na fotkách a co zjednodušený model vynechal. Všechno "
            "nové má spodní plochy nejvýš 45° od svislice, takže se dál tiskne bez podpěr.",
         x, H - 116, 330, "body")
    items = [("Střechy", "pálené tašky v řadách s vystupujícími hranami, spáry mezi taškami, "
                         "hřebenáče na hřebenech a nárožích, podokapní žlaby"),
             ("Sokl", "menší kameny se zkosenými hranami, cihlové nárožní kvádry, cihlová "
                      "římsa s maltovými spárami"),
             ("Římsy", "profilované kordonové římsy, hlubší hlavní římsa křídla, na věži vlys "
                       "a třístupňová římsa"),
             ("Okna", "šambrány ve dvou stupních, parapety, nad okny přízemí vlys a nadokenní "
                      "římsa, příčky v nadsvětlících, mříže, kazetové dveře, prkenné sklepní dveře"),
             ("Detaily", "dešťové svody s objímkami, komín s cihlovými spárami a krakorcovou hlavou, "
                         "orámované slepé okno mezi okny do ulice")]
    yy = H - 205
    for k, (a, b) in enumerate(items):
        c.setFillColor(ACC)
        c.circle(x + 4, yy + 3, 2.2, stroke=0, fill=1)
        text(c, x + 14, yy, a, "SansSB", 9, INK)
        para(c, b, x + 78, yy + 8.5, 252, "body")
        yy -= 52
    # right: photograph of the street front and the same view of the model
    x2 = 380
    cw = W - M - x2
    hh = (H - 84 - 40 - 12) / 2
    card(c, x2, 40 + hh + 12, cw, hh, HexColor("#EEE7DC"), 12)
    photo(c, os.path.join(PHOTOS, "photo_4.jpg"), x2 + 8, 40 + hh + 12 + 22, cw - 16, hh - 30, (0.62, 0.42))
    text(c, x2 + 14, 40 + hh + 12 + 12, "DŮM Z ULICE · FOTOGRAFIE", "SansSB", 6.6, INK2, spacing=1.2)
    card(c, x2, 40, cw, hh, HexColor("#EEE7DC"), 12)
    draw_img(c, "detail_street", x2 + 8, 40 + 22, cw - 16, hh - 30, bg=(238, 231, 220))
    text(c, x2 + 14, 52, "MODEL · LEHKÁ VERZE S DETAILY", "SansSB", 6.6, INK2, spacing=1.2)
    footer(c, "Detaily")


def page_compare(c):
    """light_detail: the same close-ups of the plain and of the detailed model."""
    bg(c)
    x = M
    overline(c, x, H - 58, "Dřív a teď")
    text(c, x, H - 96, "Stejný dům, víc řemesla", "Disp", 30, INK)
    rows = [("detail_street", "Okna do ulice", (0.5, 0.5)), ("detail_roof", "Střechy a komín", (0.5, 0.62)),
            ("detail_plinth", "Kamenný sokl", (0.5, 0.45))]
    cw = (W - 2 * M - 12) / 2
    top = H - 134
    rh = (top - 40 - 2 * 10) / 3
    text(c, x + 6, top + 6, "LEHKÁ VERZE", "SansSB", 6.8, INK2, spacing=1.3)
    text(c, x + cw + 18, top + 6, "LEHKÁ VERZE S DETAILY", "SansSB", 6.8, ACC, spacing=1.3)
    for k, (nm, cap, focus) in enumerate(rows):
        cy = top - (k + 1) * rh - k * 10
        for j, d in enumerate((os.path.join(HERE, "img", "original"), IMG)):
            cx = x + j * (cw + 12)
            card(c, cx, cy, cw, rh, HexColor("#EEE7DC"), 10)
            render_cover(c, os.path.join(d, nm + ".png"), cx + 6, cy + 20, cw - 12, rh - 26, focus,
                         ("orig_" if j == 0 else "") + nm)
            text(c, cx + 12, cy + 8, cap.upper(), "SansSB", 6.6, INK2, spacing=1.2)
    footer(c, "Detaily")


def page_catalog(c, items, part, nparts):
    bg(c)
    x = M
    overline(c, x, H - 58, f"Přehled dílů · {part}/{nparts}")
    nb = sum(len(g["ids"]) for g in TYPES if g["kind"] == "brick")
    if part == 1:
        text(c, x, H - 96, "Kostky", "Disp", 30, INK)
        text(c, x + 128, H - 96, f"{nb} kusů ve 14 tvarech", "SansL", 12, INK2)
    else:
        text(c, x, H - 96, "Kostky a ostatní díly", "Disp", 30, INK)
    cols, rows = 4, 3
    gx, gy = M, 40
    gw, gh = W - 2 * M, H - 120 - gy
    cw, ch = (gw - (cols - 1) * 10) / cols, (gh - (rows - 1) * 10) / rows
    for k, g in enumerate(items):
        cx = gx + (k % cols) * (cw + 10)
        cy = gy + (rows - 1 - k // cols) * (ch + 10)
        card(c, cx, cy, cw, ch, CARD, 10)
        # picture
        draw_img(c, f"type_{g['type']}", cx + 10, cy + 50, cw * 0.58, ch - 50 - 26, bg=(251, 249, 245),
                 align="left")
        # count
        text(c, cx + cw - 10, cy + ch - 34, f"×{len(g['ids'])}", "Disp", 24, ACC, anchor="right")
        text(c, cx + cw - 10, cy + ch - 46, "KS", "SansSB", 6, MUTED, anchor="right", spacing=1)
        # stud diagram
        if g["kind"] == "brick":
            cells = [tuple(a) for a in g["cells"]]
            wt = max(a for a, _ in cells) + 1
            ht = max(b for _, b in cells) + 1
            s = min(7.5, (cw * 0.30) / wt)
            studs_icon(c, cells, cx + cw - 10 - wt * s, cy + 52, s)
        text(c, cx + 10, cy + ch - 16, f"TYP {g['type']}", "SansSB", 6.2, MUTED, spacing=1.2)
        name = cz_name(g)
        para(c, f"<font name='SansSB' size='9'>{name}</font>", cx + 10, cy + 40, cw - 20,
             ParagraphStyle("n", fontName="SansSB", fontSize=9, leading=11, textColor=INK))
        ids = ", ".join(g["ids"])
        para(c, ids, cx + 10, cy + 20, cw - 20,
             ParagraphStyle("i", fontName="Sans", fontSize=6.2, leading=7.6, textColor=MUTED))
    footer(c, "Přehled dílů")


def page_parts(c, items, part, nparts):
    """All parts one by one, in build order, each turned with its facade to the reader."""
    bg(c)
    x = M
    overline(c, x, H - 58, f"Všechny díly · {part}/{nparts}")
    if part == 1:
        text(c, x, H - 96, "Díl po dílu", "Disp", 30, INK)
        text(c, x + 156, H - 96, f"{len(ALL)} dílů v pořadí stavby, fasádou k tobě", "SansL", 12, INK2)
        text(c, W - M, H - 96, "Kostky stejného typu mají stejné výstupky a liší se fasádou. Poznáš je podle čísla.",
             "Sans", 7.6, MUTED, anchor="right")
    else:
        text(c, x, H - 96, "Díl po dílu", "Disp", 30, INK)
    cols, rows = 8, 4
    gx, gy = M, 40
    gw, gh = W - 2 * M, H - 116 - gy
    cw, ch = (gw - (cols - 1) * 8) / cols, (gh - (rows - 1) * 8) / rows
    for k, (u, step) in enumerate(items):
        cx = gx + (k % cols) * (cw + 8)
        cy = gy + (rows - 1 - k // cols) * (ch + 8)
        card(c, cx, cy, cw, ch, CARD, 8)
        draw_img(c, f"part_{u}", cx + 4, cy + 20, cw - 8, ch - 22, bg=(251, 249, 245), trim=False)
        text(c, cx + 8, cy + 8, u, "SansB", 8.4, INK)
        text(c, cx + cw - 8, cy + 8, f"krok {step}", "Sans", 6.2, MUTED, anchor="right")
    footer(c, "Přehled dílů")


def page_step(c, k, s):
    bg(c)
    n = len(STEPS)
    # header
    text(c, M - 3, H - 92, f"{k:02d}", "Disp", 64, ACC)
    tx = M + 92
    overline(c, tx, H - 52, f"Krok {k} z {n}", INK2)
    text(c, tx, H - 80, s["title"], "Disp", 26, INK)
    text(c, tx, H - 97, s["sub"], "Sans", 9.5, MUTED)
    # step progress
    px = W - M - n * 15
    for i in range(1, n + 1):
        col = ACC if i == k else (INK2 if i < k else LINE)
        c.setFillColor(col)
        if i == k:
            c.roundRect(px + (i - 1) * 15 - 3, H - 58, 16, 6, 3, stroke=0, fill=1)
        else:
            c.circle(px + (i - 1) * 15 + 5, H - 55, 2.6, stroke=0, fill=1)
    # main render (the view showing more new parts), second view inset
    a, b = f"step_{k:02d}_a", f"step_{k:02d}_b"
    main, other = (a, b) if accent_pixels(a) >= accent_pixels(b) else (b, a)
    labels = {"a": "Ze zahrady (jihozápad)", "b": "Z ulice (severovýchod)"}
    rx, ry, rw, rh = M, 40, 500, H - 160
    card(c, rx, ry, rw, rh, HexColor("#EEE7DC"), 14)
    draw_img(c, main, rx + 10, ry + 10, rw - 20, rh - 34, bg=(238, 231, 220))
    text(c, rx + 16, ry + rh - 18, labels[main[-1]].upper(), "SansSB", 6.6, INK2, spacing=1.2)
    iw, ih = 150, 112
    ix, iy = rx + rw - iw - 10, ry + 10
    card(c, ix, iy, iw, ih, CARD, 10, stroke=LINE)
    draw_img(c, other, ix + 5, iy + 14, iw - 10, ih - 18, bg=(251, 249, 245))
    text(c, ix + 8, iy + 6, labels[other[-1]], "SansM", 6, MUTED)
    # right column
    cx = rx + rw + 24
    cw = W - M - cx
    yy = H - 122
    lay = None
    if s["ids"][0][0].isdigit():
        lay = int(s["ids"][0][0])
    elif s["ids"][0].startswith("O-") or s["ids"][0] == "A-01":
        lay = 2 if "O-01" in s["ids"] else 5
    if lay is not None:
        size = min(cw - 20, 190)
        before = {u for st in STEPS[:k - 1] for u in st["ids"]}
        card(c, cx, yy - size - 16, cw, size + 20, CARD, 10)
        draw_plan(c, cx + (cw - size) / 2, yy - size - 6, size, lay, s["ids"], placed=before, title=False)
        text(c, cx, yy + 6, f"PLÁNEK VRSTVY {lay}", "SansSB", 6.8, INK2, spacing=1.3)
        yy -= size + 36
    else:
        hh = 150
        card(c, cx, yy - hh, cw, hh, CARD, 10)
        g = TYPE_OF[s["ids"][0]]
        draw_img(c, f"type_{g['type']}", cx + 8, yy - hh + 8, cw - 16, hh - 16, bg=(251, 249, 245))
        text(c, cx, yy + 6, "NOVÝ DÍL", "SansSB", 6.8, INK2, spacing=1.3)
        yy -= hh + 26
    # parts needed
    groups = {}
    for u in s["ids"]:
        groups.setdefault(TYPE_OF[u]["type"], []).append(u)
    text(c, cx, yy, f"POTŘEBUJEŠ · {len(s['ids'])} {'DÍL' if len(s['ids']) == 1 else 'DÍLY' if len(s['ids']) < 5 else 'DÍLŮ'}",
         "SansSB", 6.8, INK2, spacing=1.3)
    yy -= 10
    rowh = 25 if len(groups) <= 5 else 21
    for t, ids in sorted(groups.items()):
        g = TYPES[int(t) - 1]
        card(c, cx, yy - rowh + 3, cw, rowh - 3, CARD, 6)
        draw_img(c, f"type_{t}", cx + 3, yy - rowh + 4, 32, rowh - 5, bg=(251, 249, 245))
        text(c, cx + 40, yy - rowh / 2 - 1, f"×{len(ids)}", "SansB", 9, ACC)
        stx = ParagraphStyle("x", fontName="SansM", fontSize=6.8, leading=8, textColor=INK)
        _, ph = Paragraph(", ".join(ids), stx).wrap(cw - 72, 100)
        para(c, ", ".join(ids), cx + 64, yy - rowh / 2 + 1 + ph / 2, cw - 72, stx)
        yy -= rowh
    # tip
    tst = ParagraphStyle("t", fontName="Serif", fontSize=8.8, leading=12, textColor=INK)
    _, th = Paragraph(s["tip"], tst).wrap(cw - 14, 500)
    tip_h = th + 22
    ty = 40
    if yy - 10 > ty + tip_h:
        c.setFillColor(ACC)
        c.rect(cx, ty, 2.2, tip_h, stroke=0, fill=1)
        text(c, cx + 12, ty + tip_h - 9, "TIP", "SansB", 6.8, ACC, spacing=1.5)
        para(c, s["tip"], cx + 12, ty + tip_h - 16, cw - 14, tst)
    else:
        para(c, "<font name='SansB' size='6.8' color='#C8553D'>TIP&nbsp;&nbsp;</font>" + s["tip"],
             rx + 16, ry + rh - 24, 300, ParagraphStyle(
            "t2", fontName="Serif", fontSize=8.5, leading=11.5, textColor=INK2))
    footer(c, f"Stavba · krok {k}")


def page_done(c):
    bg(c, DARK)
    draw_img(c, "hero_filament", 20, 30, W * 0.60, H - 50, bg=(31, 42, 46))
    x = W * 0.63
    overline(c, x, H - 80, "Hotovo", HexColor("#E08A70"))
    text(c, x, H - 122, "Vila stojí.", "Disp", 34, HexColor("#F5F1EA"))
    para(c, "Takhle vypadá dům vytištěný z jediného filamentu. Obě střechy se dají sundat, uvnitř "
            "je dům dutý a dá se v něm hrát. Kostky pasují i na originální Duplo, takže k domu "
            "můžeš přistavět zahradu, plot nebo garáž.", x, H - 140, W - M - x,
         ParagraphStyle("d", fontName="SansL", fontSize=10.5, leading=16, textColor=HexColor("#C9D0D2")))
    card(c, x, 50, W - M - x, 200, HexColor("#2A373C"), 12)
    draw_img(c, "open_roofs", x + 8, 74, W - M - x - 16, 170, bg=(42, 55, 60))
    text(c, x + 14, 60, "STŘECHY JDOU SUNDAT", "SansSB", 6.6, HexColor("#9AA3A6"), spacing=1.2)
    footer(c, "Hotovo", dark=True)


def brick_diagram(c, x, y, k=4.2):
    """Technical side view of a 1×2 brick with dimensions (mm). (x, y) = lower-left corner of the brick."""
    Wb, Hb, sd, sh, cav = 31.8, 19.2, 9.4, 4.5, 5.0
    c.setLineWidth(1.1)
    c.setStrokeColor(INK)
    c.setFillColor(HexColor("#F2ECE0"))
    p = c.beginPath()
    p.moveTo(x, y)
    p.lineTo(x + Wb * k, y)
    p.lineTo(x + Wb * k, y + Hb * k)
    for cxm in (24.0 - 0.1, 8.0 - 0.1):
        p.lineTo(x + (cxm + sd / 2) * k, y + Hb * k)
        p.lineTo(x + (cxm + sd / 2) * k, y + (Hb + sh) * k)
        p.lineTo(x + (cxm - sd / 2) * k, y + (Hb + sh) * k)
        p.lineTo(x + (cxm - sd / 2) * k, y + Hb * k)
    p.lineTo(x, y + Hb * k)
    p.close()
    c.drawPath(p, stroke=1, fill=1)
    # socket underneath (dashed)
    c.setDash(3, 2)
    c.setLineWidth(0.7)
    c.setStrokeColor(INK2)
    c.rect(x + 2.0 * k, y, (Wb - 4.0) * k, cav * k, stroke=1, fill=0)
    c.setDash()
    def dim_h(x0, x1, yy, label, above=True):
        c.setStrokeColor(ACC)
        c.setLineWidth(0.6)
        c.line(x0, yy, x1, yy)
        for xx in (x0, x1):
            c.line(xx, yy - 3, xx, yy + 3)
        text(c, (x0 + x1) / 2, yy + (4 if above else -9), label, "SansSB", 7, ACC, anchor="center")
    def dim_v(xx, y0, y1, label, right=True):
        c.setStrokeColor(ACC)
        c.setLineWidth(0.6)
        c.line(xx, y0, xx, y1)
        for yy in (y0, y1):
            c.line(xx - 3, yy, xx + 3, yy)
        text(c, xx + (5 if right else -5), (y0 + y1) / 2 - 2.5, label, "SansSB", 7, ACC,
             anchor="left" if right else "right")
    dim_h(x + 7.9 * k, x + 23.9 * k, y + (Hb + sh) * k + 30, "rozteč 16,0")
    dim_h(x + (24 - 0.1 - sd / 2) * k, x + (24 - 0.1 + sd / 2) * k, y + (Hb + sh) * k + 12, "Ø 9,4")
    dim_v(x + Wb * k + 10, y, y + Hb * k, "19,2")
    dim_v(x + Wb * k + 10, y + Hb * k, y + (Hb + sh) * k, "4,5")
    dim_v(x - 10, y, y + cav * k, "5,0", right=False)
    dim_h(x, x + Wb * k, y - 12, "2 × 16 − 0,2 = 31,8", above=False)


def page_specs(c):
    bg(c)
    x = M
    overline(c, x, H - 58, "Technické údaje")
    text(c, x, H - 96, "Rozměry kompatibilní s Duplo", "Disp", 26, INK)
    rows = [("Rozteč výstupků", "16,0 mm"), ("Výška kostky", "19,2 mm"),
            ("Výstupek", "Ø 9,4 mm, výška 4,5 mm, dutý Ø 6,5 mm"),
            ("Dutina zespodu", "šířka 9,5 mm, hloubka 5,0 mm, čepy Ø 6 mm"),
            ("Díry ve střechách a oknech", "Ø 9,6 mm"),
            ("Vůle mezi díly", "0,1 mm na stranu (kostka N výstupků = N·16 − 0,2 mm)"),
            ("Měřítko", "1 : 52, jedna kostka na výšku = 1 m"),
            ("Hotový dům", "asi 23 × 23 × 22 cm, půdorys 15 × 14 výstupků"),
            ("Materiál", f"{KG} PLA, díly duté, stěny 0,9 mm" if LIGHT
             else "≈ 1,5 kg PLA, objem dílů 2,9 l")]
    yy = H - 130
    for k, (a, b) in enumerate(rows):
        if k % 2 == 0:
            c.setFillColor(CARD)
            c.rect(x, yy - 6, 420, 20, stroke=0, fill=1)
        text(c, x + 10, yy, a, "SansM", 8.8, INK2)
        text(c, x + 160, yy, b, "Sans", 8.8, INK)
        yy -= 20
    brick_diagram(c, x + 50, 112, 4.8)
    text(c, x + 10, 62, "KOSTKA 1 × 2 Z BOKU · ROZMĚRY V MM", "SansSB", 6.6, INK2, spacing=1.2)
    para(c, "Kontroly, které prošly všechny díly: uzavřená síť z jednoho kusu, žádné kolize v sestavě, "
            "každý díl jde nasadit shora v uvedeném pořadí, každý výstupek je zakrytý a každý díl drží "
            "aspoň na jednom výstupku, žádná kostka nemá méně než 3 výstupky.", x + 240, 200, 180, "small")
    # simplifications
    x2 = 500
    overline(c, x2, H - 58, "Zjednodušení proti skutečnosti", INK2)
    items = ["Rozměry jsou zaokrouhlené na mřížku 0,83 m: věž 6 × 12 výstupků, křídlo 7 × 11.",
             "Věž vystupuje do ulice jen o 1 mm místo 30 cm, aby spodní vrstva nenarážela do podložky.",
             "Okna mají silnější spodní vlys, aby nad dírami pro výstupky zůstalo plno.",
             "Rohy arkýře nemají výstupky, protože tam šikmé stěny protínají mřížku.",
             "Okno na západní stěně křídla je o 0,4 m posunuté k jihu."]
    yy = H - 82
    for it in items:
        c.setFillColor(ACC)
        c.circle(x2 + 3, yy - 4, 1.8, stroke=0, fill=1)
        yy -= para(c, it, x2 + 12, yy, W - M - x2 - 12, "body") + 8
    card(c, x2, 44, W - M - x2, 200, HexColor("#EEE7DC"), 12)
    draw_img(c, "view_sw", x2 + 8, 52, W - M - x2 - 16, 184, bg=(238, 231, 220))
    para(c, "LEGO® a DUPLO® jsou ochranné známky skupiny LEGO. Tato stavebnice s nimi nesouvisí.",
         x + 240, 60, 180, ParagraphStyle("l", fontName="Sans", fontSize=6.6, leading=9, textColor=MUTED))
    footer(c, "Technické údaje")


def build():
    c = canvas.Canvas(OUT, pagesize=(W, H))
    _show = c.showPage
    def show():
        check_page(c.getPageNumber())
        _show()
    c.showPage = show
    c.setTitle("Vila Blaženka – návod ke stavebnici"
               + {"original": "", "light": " (lehká verze)", "light_detail": " (lehká verze s detaily)"}[VARIANT])
    c.setAuthor("Vila Blaženka")
    c.setSubject("Stavebnice kompatibilní s Duplo pro 3D tisk")
    c.setCreator("manual/build_pdf.py")
    page_cover(c)
    c.showPage()
    page_intro(c)
    c.showPage()
    page_exploded(c)
    c.showPage()
    page_print(c)
    c.showPage()
    if LIGHT:
        page_light(c)
        c.showPage()
    if DETAIL:
        page_detail(c)
        c.showPage()
        page_compare(c)
        c.showPage()
    page_catalog(c, TYPES[:12], 1, 2)
    c.showPage()
    page_catalog(c, TYPES[12:], 2, 2)
    c.showPage()
    order = [(u, k) for k, st in enumerate(STEPS, 1) for u in st["ids"]]
    per = 32
    chunks = [order[i:i + per] for i in range(0, len(order), per)]
    for i, ch in enumerate(chunks, 1):
        page_parts(c, ch, i, len(chunks))
        c.showPage()
    for k, s in enumerate(STEPS, 1):
        page_step(c, k, s)
        c.showPage()
    page_done(c)
    c.showPage()
    page_specs(c)
    c.showPage()
    c.save()
    print("Text overflow check:", "OK" if not PROBLEMS else "")
    for pr in PROBLEMS:
        print("  ", pr)
    print("PDF:", OUT, f"{os.path.getsize(OUT) / 1e6:.1f} MB, {PAGE_NO[0]} pages")


if __name__ == "__main__":
    build()
