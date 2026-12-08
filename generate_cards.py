#!/usr/bin/env python3
"""
PDFify - Facebook card + caption generator.

Offline batch (30 days of cards + captions):   python generate_cards.py --batch 30
Card for one date:                             python generate_cards.py --date 2026-12-09
Card for one tool:                             python generate_cards.py --tool merge-pdf
"""
import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
TOOLS = json.loads((ROOT / "tools.json").read_text(encoding="utf-8"))
OUT_DIR = ROOT / "out"

W, H = 1080, 1350          # design size (4:5 portrait, best for Facebook feed)
SS = 3                     # supersampling for smooth edges
OUT_W = 2160               # final HD width (2160 x 2700)

# category -> (light accent, dark accent)
PAL = {
    "convert":  ("#e5322d", "#6e0f0c"),
    "organize": ("#7c3aed", "#2e1065"),
    "optimize": ("#059669", "#022c22"),
    "edit":     ("#2563eb", "#172554"),
    "security": ("#ea580c", "#431407"),
    "ai":       ("#db2777", "#500724"),
    "utility":  ("#0891b2", "#083344"),
}
FMT = {
    "PDF": "#e5322d", "DOC": "#2b579a", "XLS": "#1d6f42", "PPT": "#d24726",
    "JPG": "#f59e0b", "PNG": "#0d9488", "TXT": "#64748b", "HTML": "#e44d26",
    "MD": "#334155", "PDFA": "#b91c1c", "JSON": "#d97706", "XML": "#7c3aed",
}
FONT_FILES = {
    "regular": "Poppins-Regular.ttf",
    "medium": "Poppins-Medium.ttf",
    "bold": "Poppins-Bold.ttf",
}
FALLBACKS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]
_font_cache = {}


def rgb(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def font(weight, size):
    key = (weight, size)
    if key not in _font_cache:
        path = ROOT / "fonts" / FONT_FILES[weight]
        candidates = [str(path)] + FALLBACKS
        for c in candidates:
            try:
                _font_cache[key] = ImageFont.truetype(c, int(size * SS))
                break
            except OSError:
                continue
        else:
            _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]


class Canvas:
    def __init__(self, top, bottom, h=H):
        size = (W * SS, h * SS)
        mask = Image.linear_gradient("L").resize(size)
        a = Image.new("RGBA", size, rgb(top))
        b = Image.new("RGBA", size, rgb(bottom))
        self.im = Image.composite(b, a, mask)   # top -> bottom

    # ---- layers with transparency -------------------------------------
    def layer(self, fn, blur=0):
        lay = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        fn(ImageDraw.Draw(lay))
        if blur:
            lay = lay.filter(ImageFilter.GaussianBlur(blur * SS))
        self.im = Image.alpha_composite(self.im, lay)

    def draw(self):
        return ImageDraw.Draw(self.im)


def P(*xy):
    return [v * SS for v in xy]


def rr(d, box, r, fill=None, outline=None, width=0):
    d.rounded_rectangle(P(*box), radius=r * SS, fill=fill, outline=outline, width=int(width * SS))


def text(d, x, y, s, f, fill, anchor="la"):
    d.text((x * SS, y * SS), s, font=f, fill=fill, anchor=anchor)


def tw(d, s, f):
    return d.textlength(s, font=f) / SS


def fit(d, s, weight, start, minimum, maxw):
    size = start
    while size > minimum and tw(d, s, font(weight, size)) > maxw:
        size -= 2
    return font(weight, size), size


def wrap(d, s, f, maxw, max_lines):
    words, lines, cur = s.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if tw(d, t, f) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:max_lines]


# ---------------------------------------------------------------- icons
def doc_badge(c, cx, top, label, color, w=170, h=210):
    x0, x1, y1 = cx - w / 2, cx + w / 2, top + h
    fold = 46

    def shadow(d):
        rr(d, (x0 + 4, top + 14, x1 + 4, y1 + 14), 22, fill=(0, 0, 0, 70))
    c.layer(shadow, blur=10)

    d = c.draw()
    body = [(x0, top), (x1 - fold, top), (x1, top + fold), (x1, y1), (x0, y1)]
    d.polygon([(x * SS, y * SS) for x, y in body], fill=rgb(color))
    # soften corners
    d.polygon([(p[0] * SS, p[1] * SS) for p in
               [(x1 - fold, top), (x1, top + fold), (x1 - fold, top + fold)]],
              fill=(255, 255, 255, 120))
    f, _ = fit(d, label, "bold", 52, 30, w - 28)
    text(d, cx, top + h * 0.56, label, f, (255, 255, 255, 255), "mm")
    for i, ln in enumerate((0.74, 0.84)):
        d.rounded_rectangle(P(x0 + 26, top + h * ln, x1 - 26 - (i * 34), top + h * ln + 7),
                            radius=4 * SS, fill=(255, 255, 255, 150))


def glyph(c, kind, cx, cy, r, col=(255, 255, 255, 255)):
    d = c.draw()
    a = r * 0.55
    wd = int(9 * SS)

    def L(pts, w=wd):
        d.line([(x * SS, y * SS) for x, y in pts], fill=col, width=w, joint="curve")

    def poly(pts):
        d.polygon([(x * SS, y * SS) for x, y in pts], fill=col)

    if kind == "arrow":
        L([(cx - a, cy), (cx + a * 0.9, cy)])
        L([(cx + a * 0.1, cy - a * 0.85), (cx + a, cy), (cx + a * 0.1, cy + a * 0.85)])
    elif kind == "plus":
        L([(cx - a, cy), (cx + a, cy)])
        L([(cx, cy - a), (cx, cy + a)])
    elif kind == "minus":
        L([(cx - a, cy), (cx + a, cy)])
    elif kind == "check":
        L([(cx - a, cy + a * 0.05), (cx - a * 0.25, cy + a * 0.75), (cx + a, cy - a * 0.65)])
    elif kind in ("lock", "unlock"):
        d.rounded_rectangle(P(cx - a * 0.95, cy - a * 0.05, cx + a * 0.95, cy + a * 1.0),
                            radius=6 * SS, fill=col)
        box = P(cx - a * 0.6, cy - a * 1.05, cx + a * 0.6, cy + a * 0.2)
        if kind == "lock":
            d.arc(box, 180, 360, fill=col, width=int(8 * SS))
        else:
            d.arc(P(cx - a * 0.1, cy - a * 1.05, cx + a * 1.1, cy + a * 0.2), 180, 360,
                  fill=col, width=int(8 * SS))
    elif kind == "rotate":
        d.arc(P(cx - a * 0.85, cy - a * 0.85, cx + a * 0.85, cy + a * 0.85), 30, 320,
              fill=col, width=int(9 * SS))
        poly([(cx + a * 1.05, cy - a * 0.95), (cx + a * 1.0, cy - a * 0.05),
              (cx + a * 0.2, cy - a * 0.55)])
    elif kind == "compress":
        L([(cx, cy - a), (cx, cy - a * 0.25)])
        poly([(cx - a * 0.5, cy - a * 0.55), (cx + a * 0.5, cy - a * 0.55), (cx, cy)])
        L([(cx, cy + a), (cx, cy + a * 0.25)])
        poly([(cx - a * 0.5, cy + a * 0.55), (cx + a * 0.5, cy + a * 0.55), (cx, cy)])
    elif kind == "split":
        L([(cx, cy + a), (cx, cy)])
        L([(cx, cy), (cx - a * 0.85, cy - a * 0.85)])
        L([(cx, cy), (cx + a * 0.85, cy - a * 0.85)])
    elif kind == "pen":
        L([(cx - a * 0.7, cy + a * 0.7), (cx + a * 0.75, cy - a * 0.75)], int(16 * SS))
        poly([(cx - a * 1.0, cy + a * 1.0), (cx - a * 0.95, cy + a * 0.35), (cx - a * 0.35, cy + a * 0.95)])
    elif kind == "search":
        d.ellipse(P(cx - a * 0.95, cy - a * 0.95, cx + a * 0.3, cy + a * 0.3),
                  outline=col, width=int(8 * SS))
        L([(cx + a * 0.25, cy + a * 0.25), (cx + a * 1.0, cy + a * 1.0)], int(11 * SS))
    elif kind == "spark":
        poly([(cx, cy - a * 1.1), (cx + a * 0.3, cy - a * 0.3), (cx + a * 1.1, cy),
              (cx + a * 0.3, cy + a * 0.3), (cx, cy + a * 1.1), (cx - a * 0.3, cy + a * 0.3),
              (cx - a * 1.1, cy), (cx - a * 0.3, cy - a * 0.3)])
    elif kind == "hash":
        L([(cx - a * 0.35, cy - a), (cx - a * 0.35, cy + a)], int(7 * SS))
        L([(cx + a * 0.35, cy - a), (cx + a * 0.35, cy + a)], int(7 * SS))
        L([(cx - a, cy - a * 0.35), (cx + a, cy - a * 0.35)], int(7 * SS))
        L([(cx - a, cy + a * 0.35), (cx + a, cy + a * 0.35)], int(7 * SS))
    elif kind == "crop":
        L([(cx - a * 0.55, cy - a), (cx - a * 0.55, cy + a * 0.55), (cx + a, cy + a * 0.55)])
        L([(cx - a, cy - a * 0.55), (cx + a * 0.55, cy - a * 0.55), (cx + a * 0.55, cy + a)])
    elif kind == "grid":
        s = a * 0.85
        for gx in (-1, 1):
            for gy in (-1, 1):
                d.rounded_rectangle(P(cx + gx * s * 0.55 - s * 0.42, cy + gy * s * 0.55 - s * 0.42,
                                      cx + gx * s * 0.55 + s * 0.42, cy + gy * s * 0.55 + s * 0.42),
                                    radius=4 * SS, fill=col)


# ---------------------------------------------------------------- the card
def render_card(tool, day_label, out_path):
    light, dark = PAL.get(tool["cat"], PAL["convert"])
    c = Canvas(light, dark)
    WHITE = (255, 255, 255, 255)

    # decorative soft circles
    def deco(d):
        d.ellipse(P(700, -260, 1280, 320), fill=(255, 255, 255, 30))
        d.ellipse(P(-260, 880, 330, 1470), fill=(255, 255, 255, 22))
        d.ellipse(P(820, 960, 1240, 1380), fill=(255, 255, 255, 16))
    c.layer(deco)
    d = c.draw()

    # header: logo + FREE pill
    rr(d, (60, 50, 124, 114), 18, fill=WHITE)
    text(d, 92, 83, "P", font("bold", 44), rgb(light), "mm")
    text(d, 142, 83, "PDFify", font("bold", 42), WHITE, "lm")
    f = font("bold", 26)
    pw = tw(d, "100% FREE", f) + 56
    rr(d, (1020 - pw, 58, 1020, 108), 25, fill=WHITE)
    text(d, 1020 - pw / 2, 83, "100% FREE", f, rgb(light), "mm")

    # tag chip + day chip
    tag = tool["tag"].upper()
    f = font("medium", 24)
    cw = tw(d, tag, f) + 48

    def chips(dd):
        rr(dd, (60, 152, 60 + cw, 202), 25, fill=(255, 255, 255, 52))
        dl = font("medium", 24)
        dw = tw(dd, day_label, dl) + 48
        rr(dd, (1020 - dw, 152, 1020, 202), 25, fill=(0, 0, 0, 55))
    c.layer(chips)
    d = c.draw()
    text(d, 60 + cw / 2, 177, tag, f, WHITE, "mm")
    dw = tw(d, day_label, f) + 48
    text(d, 1020 - dw / 2, 177, day_label, f, WHITE, "mm")

    # title
    tf, tsize = fit(d, tool["name"], "bold", 112, 62, 960)
    text(d, 60, 222, tool["name"], tf, WHITE, "la")
    y = 222 + tsize * 1.45

    # description (English)
    ef = font("regular", 42)
    for ln in wrap(d, tool["en"], ef, 940, 3):
        text(d, 60, y, ln, ef, (255, 255, 255, 240))
        y += 58

    # white feature card
    cy0 = max(y + 30, 596)
    cy1 = cy0 + 412

    def sh(dd):
        rr(dd, (60, cy0 + 16, 1020, cy1 + 16), 46, fill=(0, 0, 0, 110))
    c.layer(sh, blur=22)
    d = c.draw()
    rr(d, (60, cy0, 1020, cy1), 46, fill=WHITE)

    # icon row: [src badge] (glyph) [dst badge]
    top = cy0 + 34
    doc_badge(c, 300, top, tool["src"], FMT.get(tool["src"], "#64748b"))
    doc_badge(c, 780, top, tool["dst"], FMT.get(tool["dst"], "#64748b"))
    d = c.draw()
    gy = top + 105
    # connector dots
    for gx in (390, 420, 450, 630, 660, 690):
        d.ellipse(P(gx - 5, gy - 5, gx + 5, gy + 5), fill=rgb("#cbd5e1"))
    d.ellipse(P(540 - 64, gy - 64, 540 + 64, gy + 64), fill=rgb("#f1f5f9"))
    d.ellipse(P(540 - 52, gy - 52, 540 + 52, gy + 52), fill=rgb(light))
    glyph(c, tool["glyph"], 540, gy, 52)
    d = c.draw()

    # how it works
    ly = top + 252
    text(d, 100, ly, "HOW IT WORKS", font("bold", 24), rgb(light), "lm")
    d.line(P(300, ly, 980, ly), fill=rgb("#e2e8f0"), width=int(3 * SS))
    sy = ly + 52
    sf = font("medium", 26)
    for i, step in enumerate(tool["steps"]):
        x = 100 + i * 300
        d.ellipse(P(x, sy - 24, x + 48, sy + 24), fill=rgb(light))
        text(d, x + 24, sy, str(i + 1), font("bold", 26), WHITE, "mm")
        lines = wrap(d, step, sf, 205, 2)
        off = -(len(lines) - 1) * 17
        for j, ln in enumerate(lines):
            text(d, x + 62, sy + off + j * 34, ln, sf, rgb("#1f2937"), "lm")

    # feature chips
    chip_y = cy1 + 40
    items = ["100% Free", "Fast & Secure", "Mobile + PC"]
    cf = font("medium", 26)
    widths = [tw(d, s, cf) + 78 for s in items]
    gap = 18
    x = 540 - (sum(widths) + gap * 2) / 2

    def chip_bg(dd):
        xx = x
        for wdt in widths:
            rr(dd, (xx, chip_y, xx + wdt, chip_y + 52), 26, fill=(255, 255, 255, 48))
            xx += wdt + gap
    c.layer(chip_bg)
    d = c.draw()
    xx = x
    for s, wdt in zip(items, widths):
        d.ellipse(P(xx + 16, chip_y + 13, xx + 42, chip_y + 39), fill=WHITE)
        d.line(P(xx + 23, chip_y + 26, xx + 27.5, chip_y + 31, xx + 36, chip_y + 20),
               fill=rgb(light), width=int(3 * SS), joint="curve")
        text(d, xx + 52, chip_y + 26, s, cf, WHITE, "lm")
        xx += wdt + gap

    # CTA bar
    by0 = chip_y + 82
    by1 = by0 + 108
    rr(d, (60, by0, 1020, by1), 54, fill=WHITE)
    url_txt = f"pdfify.online/{tool['slug']}"
    uf2, _ = fit(d, url_txt, "bold", 36, 24, 600)
    text(d, 100, (by0 + by1) / 2 - 15, url_txt, uf2, rgb("#111827"), "lm")
    text(d, 100, (by0 + by1) / 2 + 26, "Open the tool - free, no install", font("regular", 22),
         rgb("#64748b"), "lm")
    rr(d, (740, by0 + 14, 1006, by1 - 14), 40, fill=rgb(light))
    text(d, 855, (by0 + by1) / 2, "TRY NOW", font("bold", 32), WHITE, "mm")
    glyph(c, "arrow", 960, (by0 + by1) / 2, 34)
    d = c.draw()

    text(d, 540, by1 + 36, "A new free tool every day  -  Follow PDFify", font("medium", 25),
         (255, 255, 255, 190), "mm")

    out = c.im.convert("RGB").resize((OUT_W, int(OUT_W * H / W)), Image.LANCZOS)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path, "JPEG", quality=92, optimize=True, subsampling=0)
    return out_path


# ---------------------------------------------------------------- Instagram story (9:16)
STORY_H = 1920


def render_story(card_path, tool, out_path):
    """1080x1920 story: the feed card centred on a branded background, safe zones respected."""
    light, dark = PAL.get(tool["cat"], PAL["convert"])
    c = Canvas(light, dark, STORY_H)
    WHITE = (255, 255, 255, 255)

    def deco(d):
        d.ellipse(P(600, -300, 1300, 400), fill=(255, 255, 255, 28))
        d.ellipse(P(-300, 1450, 450, 2200), fill=(255, 255, 255, 20))
    c.layer(deco)
    d = c.draw()

    rr(d, (60, 190, 124, 254), 18, fill=WHITE)
    text(d, 92, 223, "P", font("bold", 44), rgb(light), "mm")
    text(d, 142, 223, "PDFify", font("bold", 42), WHITE, "lm")
    f = font("bold", 26)
    label = "NEW FREE TOOL"
    pw = tw(d, label, f) + 56
    rr(d, (1020 - pw, 198, 1020, 248), 25, fill=WHITE)
    text(d, 1020 - pw / 2, 223, label, f, rgb(light), "mm")

    cw, ch, cx, cy = 960, 1200, 60, 300
    card = Image.open(card_path).convert("RGBA").resize((cw * SS, ch * SS), Image.LANCZOS)
    mask = Image.new("L", card.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, card.size[0], card.size[1]], radius=40 * SS, fill=255)

    def sh(dd):
        rr(dd, (cx, cy + 14, cx + cw, cy + ch + 14), 40, fill=(0, 0, 0, 120))
    c.layer(sh, blur=20)
    c.im.paste(card, (cx * SS, cy * SS), mask)
    d = c.draw()
    rr(d, (cx, cy, cx + cw, cy + ch), 40, outline=(255, 255, 255, 110), width=4)

    by0 = cy + ch + 50
    rr(d, (60, by0, 1020, by0 + 110), 55, fill=WHITE)
    url = f"pdfify.online/{tool['slug']}"
    uf, _ = fit(d, url, "bold", 38, 24, 860)
    text(d, 540, by0 + 40, url, uf, rgb("#111827"), "mm")
    text(d, 540, by0 + 83, "Link in bio", font("medium", 24), rgb("#64748b"), "mm")

    out = c.im.convert("RGB").resize((W, STORY_H), Image.LANCZOS)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path, "JPEG", quality=92, optimize=True, subsampling=0)
    return out_path


# ---------------------------------------------------------------- captions
HOOKS = [
    "🔥 Tool of the day: {name}!",
    "📄 Need {name}? Done in seconds!",
    "✨ Today on PDFify: {name}",
    "⚡ Quick & free: {name}",
    "💡 Did you know? You can use {name} for free on PDFify!",
    "🚀 Save time today with {name}",
    "✅ {name} - free, fast, no hassle",
]
CAT_TAGS = {
    "convert": "#PDFConverter #OnlineTools",
    "organize": "#PDFTools #Productivity",
    "optimize": "#PDFTools #SmartTools",
    "edit": "#PDFEditor #OnlineTools",
    "security": "#PDFSecurity #Privacy",
    "ai": "#AITools #Productivity",
    "utility": "#FreeTools #DevTools",
}


def name_hashtag(name):
    return "#" + "".join(w.capitalize() if w.islower() else w for w in re.findall(r"[A-Za-z0-9]+", name))


def build_caption(tool, n, platform="facebook"):
    """n = 0-based day number since start. platform: facebook | instagram | telegram | threads"""
    hook = HOOKS[n % len(HOOKS)].format(name=tool["name"])
    url = f"{CFG['site']}/{tool['slug']}/"
    steps = "  ".join(f"{i+1}\ufe0f\u20e3 {s}" for i, s in enumerate(tool["steps"]))
    name_tag = name_hashtag(tool["name"])
    tags = " ".join(dict.fromkeys(
        f"#PDFify #FreePDFTools #PDF {name_tag} {CAT_TAGS.get(tool['cat'], '')}".split()))

    if platform == "threads":      # 500 character limit
        return f"{hook}\n\n{tool['en']}\n\n\U0001F449 {url}\n\n#PDFify #FreePDFTools"
    if platform == "instagram":    # links in captions are not clickable on Instagram
        ig_tags = " ".join(dict.fromkeys((tags + " #OnlineTools #Productivity #Students").split()))
        return (
            f"{hook}\n\n{tool['en']}\n\n"
            f"How it works: {steps}\n\n"
            "\u2705 100% Free   \u2705 Fast & secure   \u2705 Works on mobile & PC\n\n"
            "\U0001F517 Tap the link in our bio \u2192 pdfify.online\n\n"
            + ig_tags
        )
    extra = f"\U0001F310 All tools: {CFG['tools_page']}\n\n" if platform == "facebook" else "\n"
    return (
        f"{hook}\n\n{tool['en']}\n\n"
        f"How it works: {steps}\n\n"
        "\u2705 100% Free   \u2705 Fast & secure   \u2705 Works on mobile & PC\n\n"
        f"\U0001F449 Try it now: {url}\n"
        f"{extra}{tags}"
    )


def start_date():
    return date.fromisoformat(CFG["start_date"])


def today_local():
    return datetime.now(ZoneInfo(CFG["timezone"])).date()


def tool_for(n):
    return TOOLS[n % len(TOOLS)]


def day_label(n):
    plan = CFG.get("plan_days", 30)
    return f"DAY {n+1:02d} / {plan}" if n < plan else f"DAY {n+1}"


def make_post(n, out_dir=OUT_DIR):
    """Creates the card image for day n (0-based) and returns (tool, image_path, caption)."""
    tool = tool_for(n)
    img = render_card(tool, day_label(n), Path(out_dir) / f"day-{n+1:02d}-{tool['slug']}.jpg")
    return tool, img, build_caption(tool, n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, help="make N days of cards + captions (offline method)")
    ap.add_argument("--date", help="YYYY-MM-DD, make the post for that date")
    ap.add_argument("--tool", help="make a card for one tool slug (preview)")
    a = ap.parse_args()

    if a.tool:
        t = next(t for t in TOOLS if t["slug"] == a.tool)
        p = render_card(t, "DAY 01 / 30", OUT_DIR / f"preview-{t['slug']}.jpg")
        print("saved", p)
    elif a.date:
        n = (date.fromisoformat(a.date) - start_date()).days
        if n < 0:
            raise SystemExit("That date is before start_date in config.json")
        t, p, cap = make_post(n)
        print("saved", p)
        print(cap)
    elif a.batch:
        rows = []
        for n in range(a.batch):
            t, p, cap = make_post(n)
            d = start_date() + timedelta(days=n)
            rows.append([n + 1, d.isoformat(), t["name"], p.name, cap])
            print(f"day {n+1:02d}  {d}  {t['name']}")
        with open(OUT_DIR / "schedule.csv", "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["day", "date", "tool", "image", "caption"])
            w.writerows(rows)
        with open(OUT_DIR / "captions.txt", "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(f"===== DAY {r[0]} | {r[1]} | 4 PM | image: {r[3]} =====\n{r[4]}\n\n")
        print("done ->", OUT_DIR)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
