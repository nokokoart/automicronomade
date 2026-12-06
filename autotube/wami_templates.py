"""Plantillas de Reel/Short con el design system de Wami Records.

Cada plantilla tiene dos partes:
  base(cover, base_size, size)  -> el fondo + la portada; es lo que late con el bajo (zoom).
  overlay(size, title, artist, cta, out) -> el texto fijo encima (PNG transparente).

Todas respetan la zona segura de Reels/Shorts (visuals.SAFE) y usan solo la paleta de marca
(negro #111111, naranja #FF4A2E, blanco, papel #F4F2ED) más las texturas e íconos sacados de las
piezas de Wami (assets/brand/).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import visuals as V

BRAND = V.ROOT_DIR / "assets" / "brand"
CREAM = (232, 220, 200)          # crema de los textos secundarios de las piezas "Out now"
PAPER_INK = (17, 17, 17)
PAPER_MUTED = (92, 92, 92)
TEMPLATES = ("trama", "catalogo", "papel", "blueprint", "soundsystem")
ALIASES = {"outnow": "catalogo"}   # nombre viejo de "catalogo"


# ----------------------------------------------------------------- utilidades
def mono(size: int, weight: int = 500):
    p = V.ROOT_DIR / "assets" / "fonts" / f"ibm-plex-mono-latin-{weight}-normal.woff"
    return V.ImageFont.truetype(str(p), size) if p.exists() else V.font(size)


def texture(name: str, size: tuple[int, int]) -> Image.Image:
    p = BRAND / "textures" / f"tex_{name}.jpg"
    if not p.exists():
        return Image.new("RGB", size, V.WAMI_BLACK)
    return V._cover_fill(Image.open(p).convert("RGB"), size)


def icon(name: str, height: int, color=None) -> Image.Image | None:
    p = BRAND / "icons" / f"{name}.png"
    if not p.exists():
        return None
    im = Image.open(p).convert("RGBA")
    im = im.resize((max(1, int(im.width * height / im.height)), height), Image.LANCZOS)
    if color:
        solid = Image.new("RGBA", im.size, color + (255,))
        solid.putalpha(im.getchannel("A"))
        im = solid
    return im


def mark(height: int) -> Image.Image | None:
    p = BRAND / "wami-mark.png"
    if not p.exists():
        return None
    m = Image.open(p).convert("RGBA")
    return m.resize((int(m.width * height / m.height), height), Image.LANCZOS)


def centered(g: ImageDraw.ImageDraw, y: int, text: str, fnt, fill, w: int, tracking: float = 0.0) -> int:
    tw = V._spaced_width(g, text, fnt, tracking) if tracking else int(g.textlength(text, font=fnt))
    x = (w - tw) // 2
    if tracking:
        V._spaced(g, (x, y), text, fnt, fill, tracking)
    else:
        g.text((x, y), text, font=fnt, fill=fill)
    return tw


def fit_lines(g, text: str, maker, start: int, min_size: int, max_w: int, max_lines: int = 2):
    """Un renglón si entra (achicando hasta ~70%); si no, dos renglones a 3/4 del tamaño, y sigue achicando."""
    size = start
    while size >= max(min_size, int(start * 0.7)):
        f = maker(size)
        if g.textlength(text, font=f) <= max_w:
            return f, [text]
        size -= 4
    size = min(int(start * 0.75), size) if max_lines > 1 else size
    while True:
        f = maker(size)
        if g.textlength(text, font=f) <= max_w:
            return f, [text]
        if " (" in text:
            head, tail = text.split(" (", 1)
            lines = [head, "(" + tail]
        else:
            lines = V.wrap(g, text, f, max_w)
        if (len(lines) <= max_lines and all(g.textlength(l, font=f) <= max_w for l in lines)) or size <= min_size:
            return f, lines[:max_lines]
        size -= 4


def paste_cover(base: Image.Image, cover: Path, box: tuple[int, int, int], shadow: bool = True) -> None:
    """Portada cuadrada (x, y, lado) con sombra suave, en coordenadas de la base."""
    x, y, side = box
    art = V._cover_fill(Image.open(cover).convert("RGB"), (side, side))
    if shadow:
        sh = Image.new("L", base.size, 0)
        ImageDraw.Draw(sh).rectangle((x + side * 0.02, y + side * 0.04, x + side * 1.02, y + side * 1.05), fill=170)
        sh = sh.filter(ImageFilter.GaussianBlur(side * 0.035))
        base.paste(Image.new("RGB", base.size, (0, 0, 0)), (0, 0), sh)
    base.paste(art, (int(x), int(y)))


def scaled_box(size, base_size, x, y, side):
    sx, sy = base_size[0] / size[0], base_size[1] / size[1]
    return (x * sx, y * sy, int(side * sx))


# El robot re-promociona catálogo: nunca "OUT NOW / NEW RELEASE", que mentiría sobre temas viejos.
CATALOG_LABELS = ["FROM THE WAMI CATALOG", "STILL ON REPEAT", "WAMI CLASSIC", "DIG THE CATALOG"]


def _norm(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c)).lower()


def label_for(title: str, release_title: str = "", labels: dict | None = None) -> str:
    """Rótulo de la pieza: uno destacado si el tema figura en labels.highlight (p. ej. el más vendido),
    si no, uno de catálogo elegido de forma estable por título."""
    labels = labels or {}
    hay = _norm(f"{title} {release_title}")
    for key, text in (labels.get("highlight") or {}).items():
        if _norm(key) in hay:
            return text.upper()
    opts = [o.upper() for o in (labels.get("catalog") or CATALOG_LABELS)]
    return opts[int(hashlib.md5(title.encode()).hexdigest(), 16) % len(opts)]


# ----------------------------------------------------------------- CATÁLOGO (papel negro)
def base_catalogo(cover, base_size, size):
    b = texture("paper_black", base_size)
    paste_cover(b, cover, scaled_box(size, base_size, 220, 470, 640))
    return b


def overlay_catalogo(size, title, artist, cta, out, label="WAMI CLASSIC"):
    w, h = size
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    m = mark(84)
    if m:
        ov.alpha_composite(m, ((w - m.width) // 2, V.SAFE["top"] - 6))
    fl = 40
    while fl > 26 and V._spaced_width(g, label, V.montserrat(fl, 800), 0.06) > 780:
        fl -= 2
    centered(g, 372 + (40 - fl) // 2, label, V.montserrat(fl, 800), V.WAMI_WHITE + (255,), w, 0.06)
    f, lines = fit_lines(g, title.upper(), lambda s: V.montserrat(s, 800), 72, 44, 780)
    y = 1160
    for ln in lines:
        centered(g, y, ln, f, V.WAMI_ORANGE + (255,), w)
        y += int(f.size * 1.02)
    fa, la = fit_lines(g, artist, lambda s: V.montserrat(s, 600), 34, 24, 780, 1)
    centered(g, y + 10, la[0], fa, CREAM + (255,), w)
    # botón contorno redondeado (forma de las piezas de lanzamiento), con texto de compra
    bw, bh_ = 560, 84
    bx, by = (w - bw) // 2, 1350
    g.rounded_rectangle((bx, by, bx + bw, by + bh_), radius=bh_ // 2, outline=V.WAMI_ORANGE + (255,), width=4)
    fb = V.montserrat(28, 700)
    centered(g, by + (bh_ - 28) // 2 - 4, "BUY ON BANDCAMP", fb, V.WAMI_ORANGE + (255,), w, 0.04)
    sub = cta.partition(" · ")[2] or "wami.bandcamp.com"
    centered(g, by + bh_ + 16, sub.lower(), V.montserrat(22, 500), CREAM + (255,), w)
    ov.save(out)


# ----------------------------------------------------------------- PAPEL (claro, modo día)
def base_papel(cover, base_size, size):
    b = texture("paper_light", base_size)
    paste_cover(b, cover, scaled_box(size, base_size, 220, 470, 640))
    return b


def overlay_papel(size, title, artist, cta, out):
    w, h = size
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    m = mark(84)
    if m:
        ov.alpha_composite(m, ((w - m.width) // 2, V.SAFE["top"] - 6))
    centered(g, 372, "WAMI RECORDS · SOUND SYSTEM CULTURE", mono(22, 500), PAPER_MUTED + (255,), w, 0.08)
    f, lines = fit_lines(g, title.upper(), lambda s: V.montserrat(s, 800), 68, 42, 780)
    y = 1160
    for ln in lines:
        centered(g, y, ln, f, PAPER_INK + (255,), w)
        y += int(f.size * 1.02)
    fa, la = fit_lines(g, artist, lambda s: V.montserrat(s, 600), 34, 24, 780, 1)
    centered(g, y + 10, la[0], fa, (196, 42, 18, 255), w)      # naranja oscurecido: se lee sobre papel claro
    bw, bh_ = 620, 84
    bx, by = (w - bw) // 2, 1350
    g.rectangle((bx, by, bx + bw, by + bh_), fill=V.WAMI_ORANGE + (255,))
    centered(g, by + (bh_ - 28) // 2 - 4, "FULL TRACK ON BANDCAMP", V.montserrat(28, 800), V.WAMI_BLACK + (255,), w, 0.06)
    sub = cta.partition(" · ")[2] or "wami.bandcamp.com"
    centered(g, by + bh_ + 16, sub.upper(), mono(20, 500), PAPER_MUTED + (255,), w, 0.08)
    ov.save(out)


# ----------------------------------------------------------------- BLUEPRINT (lienzo negro, mono, flechas)
def base_blueprint(cover, base_size, size):
    b = texture("canvas_black", base_size)
    paste_cover(b, cover, scaled_box(size, base_size, 270, 560, 540), shadow=False)
    return b


def _corner_arrows(g, box, color, arm=56, gap=34, width=6):
    """Las flechas de esquina de las piezas de Wami: un ángulo en cada esquina y una diagonal hacia afuera."""
    x0, y0, x1, y1 = box
    for cx, cy, dx, dy in ((x0, y0, -1, -1), (x1, y0, 1, -1), (x0, y1, -1, 1), (x1, y1, 1, 1)):
        px, py = cx + dx * gap, cy + dy * gap                  # punta de la flecha (afuera)
        g.line((px, py, px - dx * arm, py), fill=color, width=width)
        g.line((px, py, px, py - dy * arm), fill=color, width=width)
        g.line((px, py, px - dx * arm * 1.15, py - dy * arm * 1.15), fill=color, width=width - 1)


def overlay_blueprint(size, title, artist, cta, out):
    w, h = size
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    top = V.SAFE["top"]
    centered(g, top - 8, "W.", mono(34, 600), V.WAMI_ORANGE + (255,), w)
    # ticker con viñetas naranjas: • WAMI RECORDS • SOUND SYSTEM CULTURE • SANTA FE AR •
    parts = ["WAMI RECORDS", "SOUND SYSTEM CULTURE", "SANTA FE AR"]
    f = mono(19, 500)
    dot = "•"
    seq = [dot] + sum(([p, dot] for p in parts), [])
    widths = [g.textlength(" " + s + " ", font=f) for s in seq]
    x = (w - sum(widths)) // 2
    for s, sw in zip(seq, widths):
        g.text((x, top + 44), " " + s + " ", font=f, fill=(V.WAMI_ORANGE if s == dot else V.WAMI_WHITE) + (255,))
        x += sw
    centered(g, top + 84, "WAMI.BANDCAMP.COM", mono(22, 400), (200, 200, 200, 255), w, 0.04)
    _corner_arrows(g, (270, 560, 810, 1100), (240, 240, 240, 255))
    ft, lines = fit_lines(g, title.upper(), lambda s: mono(s, 600), 46, 30, 780)
    y = 1215
    for ln in lines:
        centered(g, y, ln, ft, V.WAMI_WHITE + (255,), w)
        y += int(ft.size * 1.15)
    fa, la = fit_lines(g, artist.upper(), lambda s: mono(s, 500), 26, 18, 780, 1)
    centered(g, y + 4, la[0], fa, V.WAMI_ORANGE + (255,), w, 0.04)
    # íconos de línea (ccc · ojo · globo) en gris
    icons = [i for i in (icon("ccc", 40, (190, 190, 190)), icon("eye", 40, (190, 190, 190)),
                         icon("globe", 40, (190, 190, 190))) if i]
    if icons:
        gap = 46
        tot = sum(i.width for i in icons) + gap * (len(icons) - 1)
        x = (w - tot) // 2
        for i in icons:
            ov.alpha_composite(i, (x, 1352))
            x += i.width + gap
    fc = mono(26, 600)
    tw = V._spaced_width(g, "FULL TRACK ON BANDCAMP", fc, 0.04)
    x0 = (w - tw - 56) // 2
    V._spaced(g, (x0, 1428), "FULL TRACK ON BANDCAMP", fc, V.WAMI_ORANGE + (255,), 0.04)
    ax, ay = x0 + tw + 18, 1428 + 17                           # flecha dibujada (la mono no trae →)
    g.line((ax, ay, ax + 30, ay), fill=V.WAMI_ORANGE + (255,), width=4)
    g.polygon([(ax + 38, ay), (ax + 26, ay - 9), (ax + 26, ay + 9)], fill=V.WAMI_ORANGE + (255,))
    ov.save(out)


# ----------------------------------------------------------------- SOUND SYSTEM (foto de bafles que late)
# Fotos de las piezas de Wami, recortadas sin logos ni textos. offset = dónde cae el borde de arriba
# de la foto (en px del cuadro 1080x1920) para que los bafles queden en la parte de arriba.
PHOTOS = {"ss_stack.jpg": 320, "ss_bw.jpg": 110, "ss_siren.jpg": -20}


def photo_for(title: str) -> str:
    names = sorted(PHOTOS)
    return names[int(hashlib.md5(("ss" + title).encode()).hexdigest(), 16) % len(names)]


def base_soundsystem(cover, base_size, size, title=""):
    w, h = size
    name = photo_for(title)
    ph = Image.open(BRAND / "photos" / name).convert("RGB")
    ph = ph.resize((w, int(ph.height * w / ph.width)), Image.LANCZOS)
    off = PHOTOS[name]
    edge = 140                                                 # funde los bordes de la foto con negro
    mask = Image.new("L", ph.size, 255)
    md = ImageDraw.Draw(mask)
    for i in range(edge):
        a = int(255 * i / edge)
        if off > 0:
            md.line((0, i, ph.width, i), fill=a)
        md.line((0, ph.height - 1 - i, ph.width, ph.height - 1 - i), fill=a)
    b = Image.new("RGB", size, (8, 8, 8))
    b.paste(ph, (0, off), mask)
    return b.resize(base_size, Image.LANCZOS)


def overlay_soundsystem(size, title, artist, cta, out, cover=None, label="WAMI CLASSIC"):
    w, h = size
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    shade = Image.new("L", (1, h), 0)                          # oscuro arriba (rótulo) y abajo (texto)
    for y in range(h):
        top = max(0.0, 1 - y / 560) * 0.85
        bot = min(1.0, max(0.0, (y - 860) / 300)) * 0.93
        shade.putpixel((0, y), int(255 * max(top, bot)))
    ov.paste(Image.new("RGBA", size, (0, 0, 0, 255)), (0, 0), shade.resize(size))
    g = ImageDraw.Draw(ov)
    m = mark(84)
    if m:
        ov.alpha_composite(m, ((w - m.width) // 2, V.SAFE["top"] - 6))
    fl = 40
    while fl > 26 and V._spaced_width(g, label, V.montserrat(fl, 800), 0.06) > 780:
        fl -= 2
    centered(g, 372 + (40 - fl) // 2, label, V.montserrat(fl, 800), V.WAMI_WHITE + (255,), w, 0.06)
    L, R, top = 150, 930, 1100
    side = 236
    if cover:
        art = Image.open(cover).convert("RGB")
        c = min(art.size)
        art = art.crop(((art.width - c) // 2, (art.height - c) // 2, (art.width + c) // 2, (art.height + c) // 2))
        ov.paste(art.resize((side, side), Image.LANCZOS), (L, top))
    tx = L + side + 34
    f, lines = fit_lines(g, title.upper(), lambda s: V.montserrat(s, 800), 54, 30, R - tx)
    y = top + 4
    for ln in lines:
        g.text((tx, y), ln, font=f, fill=V.WAMI_WHITE + (255,))
        y += int(f.size * 1.08)
    fa, la = fit_lines(g, artist, lambda s: V.montserrat(s, 600), 28, 20, R - tx, 2)
    for ln in la:
        g.text((tx, y + 8), ln, font=fa, fill=V.WAMI_ORANGE + (255,))
        y += int(fa.size * 1.2)
    by, bh_ = 1378, 82                                         # botón recto de compra
    g.rectangle((L, by, R, by + bh_), fill=V.WAMI_ORANGE + (255,))
    fb = V.montserrat(30, 800)
    tw = V._spaced_width(g, "BUY ON BANDCAMP", fb, 0.1)
    x0 = (w - tw - 66) // 2
    V._spaced(g, (x0, by + (bh_ - 30) // 2 - 4), "BUY ON BANDCAMP", fb, V.WAMI_BLACK + (255,), 0.1)
    ax, ay = x0 + tw + 26, by + bh_ // 2
    g.line((ax, ay, ax + 34, ay), fill=V.WAMI_BLACK + (255,), width=5)
    g.polygon([(ax + 40, ay), (ax + 26, ay - 11), (ax + 26, ay + 11)], fill=V.WAMI_BLACK + (255,))
    sub = cta.partition(" · ")[2] or "wami.bandcamp.com"
    centered(g, by + bh_ + 16, sub.lower(), mono(22, 500), CREAM + (255,), w, 0.04)
    ov.save(out)


# ----------------------------------------------------------------- despacho
def build(template: str, cover: Path, base_size, size, title, artist, cta, overlay_out: Path,
          label: str | None = None, **kw):
    template = ALIASES.get(template, template)
    if template == "catalogo":
        base = base_catalogo(cover, base_size, size)
        overlay_catalogo(size, title, artist, cta, overlay_out, label or label_for(title))
    elif template == "soundsystem":
        base = base_soundsystem(cover, base_size, size, title)
        overlay_soundsystem(size, title, artist, cta, overlay_out, cover, label or label_for(title))
    elif template == "papel":
        base = base_papel(cover, base_size, size)
        overlay_papel(size, title, artist, cta, overlay_out)
    elif template == "blueprint":
        base = base_blueprint(cover, base_size, size)
        overlay_blueprint(size, title, artist, cta, overlay_out)
    else:                                                       # "trama": la trama de puntos naranja
        base = V.wami_base(cover, base_size, size, **kw)
        V.wami_overlay(size, title, artist, cta, overlay_out)
    return base
