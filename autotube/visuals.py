"""Visuales: tarjetas con la portada, respiración lenta, zoom al bajo y miniaturas."""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .audio import FFmpegError, run

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
]


def font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


# --------------------------------------------------------------------------- #
# Composición de imagen
# --------------------------------------------------------------------------- #
def _cover_fill(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Escala y recorta para llenar `size` (como CSS object-fit: cover)."""
    w, h = size
    r = max(w / img.width, h / img.height)
    big = img.resize((math.ceil(img.width * r), math.ceil(img.height * r)), Image.LANCZOS)
    x, y = (big.width - w) // 2, (big.height - h) // 2
    return big.crop((x, y, x + w, y + h))


def cover_card(cover: Path, size: tuple[int, int], fg_ratio: float = 0.80, dim: float = 0.42,
               cy: float = 0.5) -> Image.Image:
    """Portada nítida (centrada en la fracción `cy` de la altura) sobre su versión desenfocada y oscurecida."""
    src = Image.open(cover).convert("RGB")
    bg = _cover_fill(src, size).filter(ImageFilter.GaussianBlur(radius=max(size) / 40))
    bg = Image.blend(bg, Image.new("RGB", size, (0, 0, 0)), dim)
    side = int(min(size) * fg_ratio)
    r = min(side / src.width, side / src.height)
    fg = src.resize((max(int(src.width * r), 1), max(int(src.height * r), 1)), Image.LANCZOS)
    shadow = Image.new("RGBA", (fg.width + 120, fg.height + 120), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle((60, 60, 60 + fg.width, 60 + fg.height), fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    px, py = (size[0] - fg.width) // 2, int(size[1] * cy - fg.height / 2)
    bg.paste(shadow, (px - 60, py - 60), shadow)
    bg.paste(fg, (px, py))
    return bg


def fill_image(path: Path, size: tuple[int, int]) -> Image.Image:
    return _cover_fill(Image.open(path).convert("RGB"), size)


def fit_font(draw: ImageDraw.ImageDraw, text: str, max_w: int, start: int, minimum: int = 22):
    """Achica la tipografía hasta que el texto entre en una línea."""
    size = start
    while size > minimum:
        f = font(size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return font(minimum)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def thumbnail(base: Image.Image, headline: str, sub: str, out: Path) -> None:
    """Miniatura 1280x720 legible; JPEG < 2 MB (límite de YouTube)."""
    img = _cover_fill(base, (1280, 720)).convert("RGBA")
    grad = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(720):
        a = int(max(0, (y - 260) / 460) * 215)
        gd.line((0, y, 1280, y), fill=(0, 0, 0, a))
    img = Image.alpha_composite(img, grad)
    d = ImageDraw.Draw(img)
    f1, f2 = font(78), font(34)
    lines = wrap(d, headline.upper(), f1, 1140)[:2]
    y = 720 - 64 - 34 - 12 - len(lines) * 88
    for ln in lines:
        d.text((70, y), ln, font=f1, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        y += 88
    d.text((72, 720 - 78), sub.upper(), font=f2, fill=(255, 214, 90, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    quality = 90
    while True:
        img.convert("RGB").save(out, "JPEG", quality=quality, optimize=True)
        if out.stat().st_size < 1_900_000 or quality <= 60:
            break
        quality -= 8


def thumbnail_split(cover: Path, headline: str, sub: str, out: Path) -> None:
    """Miniatura con la portada a la izquierda y el texto a la derecha (sin pisar el arte)."""
    W, H = 1280, 720
    src = Image.open(cover).convert("RGB")
    bg = _cover_fill(src, (W, H)).filter(ImageFilter.GaussianBlur(30))
    img = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.52).convert("RGBA")
    side = H - 140
    r = min(side / src.width, side / src.height)
    fg = src.resize((max(int(src.width * r), 1), max(int(src.height * r), 1)), Image.LANCZOS)
    sh = Image.new("RGBA", (fg.width + 100, fg.height + 100), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle((50, 50, 50 + fg.width, 50 + fg.height), fill=(0, 0, 0, 170))
    sh = sh.filter(ImageFilter.GaussianBlur(22))
    x0, y0 = 70, (H - fg.height) // 2
    img.alpha_composite(sh, (x0 - 50, y0 - 50))
    img.paste(fg, (x0, y0))
    d = ImageDraw.Draw(img)
    tx, tw = x0 + fg.width + 56, W - (x0 + fg.width + 56) - 56
    lines, f1 = [headline.upper()], font(44)
    for size in range(92, 43, -4):
        f1 = font(size)
        lines = wrap(d, headline.upper(), f1, tw)
        if len(lines) <= 3 and all(d.textlength(ln, font=f1) <= tw for ln in lines):
            break
    f2 = font(32)
    sub_lines = wrap(d, sub.upper(), f2, tw)[:3]
    lh1, lh2 = int(f1.size * 1.12), 42
    block = len(lines) * lh1 + 22 + len(sub_lines) * lh2
    y = (H - block) // 2
    for ln in lines:
        d.text((tx, y), ln, font=f1, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        y += lh1
    y += 22
    for ln in sub_lines:
        d.text((tx, y), ln, font=f2, fill=(255, 214, 90, 255))
        y += lh2
    out.parent.mkdir(parents=True, exist_ok=True)
    quality = 90
    while True:
        img.convert("RGB").save(out, "JPEG", quality=quality, optimize=True)
        if out.stat().st_size < 1_900_000 or quality <= 60:
            break
        quality -= 8


def short_overlay(size: tuple[int, int], title: str, artist: str, cta: str, out: Path) -> None:
    w, h = size
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    for y in range(int(h * 0.58), h):
        a = int(max((y - h * 0.58) / (h * 0.42), 0.0) ** 1.4 * 225)
        g.line((0, y, w, y), fill=(0, 0, 0, a))
    f_t, f_a = font(70), font(40)
    f_c = fit_font(g, cta, w - 144, 38)
    lines = wrap(g, title, f_t, w - 140)[:3]
    y = int(h * 0.70)
    for ln in lines:
        g.text((70, y), ln, font=f_t, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        y += 82
    g.text((72, y + 6), artist.upper(), font=f_a, fill=(255, 214, 90, 255))
    g.text((72, int(h * 0.90)), cta, font=f_c, fill=(235, 235, 235, 255))
    ov.save(out)


# --------------------------------------------------------------------------- #
# Animación → ffmpeg
# --------------------------------------------------------------------------- #
def _encoder(size, fps, out: Path, audio: Path | None = None, overlay: Path | None = None,
             crf: int = 21, preset: str = "medium") -> subprocess.Popen:
    w, h = size
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"]
    if audio:
        cmd += ["-i", str(audio)]
    if overlay:
        cmd += ["-loop", "1", "-framerate", str(fps), "-i", str(overlay)]
        cmd += ["-filter_complex", f"[0:v][{2 if audio else 1}:v]overlay=0:0:format=auto,format=yuv420p[v]",
                "-map", "[v]"]
        if audio:
            cmd += ["-map", "1:a"]
    else:
        cmd += ["-vf", "format=yuv420p"]
        if audio:
            cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-r", str(fps), "-g", str(fps * 2),
            "-bf", "2", "-movflags", "+faststart"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        cmd += ["-an"]
    cmd.append(str(out))
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def _pump(proc: subprocess.Popen, frames: Iterable[bytes]) -> None:
    try:
        for fr in frames:
            proc.stdin.write(fr)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise FFmpegError(f"ffmpeg (pipe) falló:\n{err[-1500:]}")


def _zoom_frame(base: Image.Image, size: tuple[int, int], z: float, drift: tuple[float, float] = (0, 0)) -> bytes:
    """Recorte centrado con zoom `z` (>=1) sobre una base más grande que la salida."""
    bw, bh = base.size
    cw, ch = bw / z, bh / z
    cx, cy = bw / 2 + drift[0] * bw, bh / 2 + drift[1] * bh
    x0 = min(max(cx - cw / 2, 0), bw - cw)
    y0 = min(max(cy - ch / 2, 0), bh - ch)
    return base.resize(size, Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch)).tobytes()


def breathing_clip(base: Image.Image, size, fps: int, seconds: float, amp: float, out: Path) -> None:
    """Clip que respira (zoom ida y vuelta): el último frame empalma con el primero → loop sin salto."""
    n = int(seconds * fps)

    def gen():
        for i in range(n):
            ph = i / n
            z = 1 + amp * 0.5 * (1 - math.cos(2 * math.pi * ph))
            drift = (0.004 * math.sin(2 * math.pi * ph), 0.003 * math.sin(4 * math.pi * ph))
            yield _zoom_frame(base, size, z, drift)

    proc = _encoder(size, fps, out)
    _pump(proc, gen())


def bass_clip(base: Image.Image, size, fps: int, env: np.ndarray, amp: float, audio: Path,
              overlay: Path, out: Path) -> None:
    """Short: la imagen late con el bajo; el texto va por encima y no se mueve."""
    def gen():
        for i, e in enumerate(env):
            z = 1 + amp * float(e) + 0.015 * (i / max(len(env), 1))   # deriva lenta + pulso
            yield _zoom_frame(base, size, z)

    proc = _encoder(size, fps, out, audio=audio, overlay=overlay, crf=20)
    _pump(proc, gen())


def normalize_loop(src: Path, size, fps: int, out: Path, pingpong: bool = True, max_seconds: float = 8.0) -> None:
    """Loop de video externo (Kie/Magnific) → mismos parámetros que el resto, listo para concatenar."""
    w, h = size
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},format=yuv420p"
    if pingpong:
        vf += ",split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0"
    run(["ffmpeg", "-v", "error", "-y", "-t", f"{max_seconds}", "-i", str(src), "-an", "-vf", vf,
         "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-r", str(fps), "-g", str(fps * 2),
         "-bf", "2", "-movflags", "+faststart", str(out)])


# --------------------------------------------------------------------------- #
# Estilo Wami Records (design system "Wami Records": negro #111111, naranja #FF4A2E, Montserrat)
# --------------------------------------------------------------------------- #
ROOT_DIR = Path(__file__).resolve().parent.parent
WAMI_ORANGE, WAMI_BLACK, WAMI_WHITE, WAMI_MUTED = (255, 74, 46), (17, 17, 17), (255, 255, 255), (163, 163, 163)
# Zona segura de Reels/Shorts (1080×1920): nada de texto arriba de y=250, abajo de y=1500 ni a la derecha de x=930.
SAFE = {"top": 250, "bottom": 1500, "left": 90, "right": 930}


def montserrat(size: int, weight: int = 700) -> ImageFont.FreeTypeFont:
    p = ROOT_DIR / "assets" / "fonts" / f"montserrat-latin-{weight}-normal.woff"
    return ImageFont.truetype(str(p), size) if p.exists() else font(size)


def _spaced(draw: ImageDraw.ImageDraw, xy, text: str, fnt, fill, tracking: float) -> int:
    """Texto con letter-spacing (tracking en em). Devuelve el ancho dibujado."""
    x, y = xy
    gap = fnt.size * tracking
    for ch in text:
        draw.text((x, y), ch, font=fnt, fill=fill)
        x += draw.textlength(ch, font=fnt) + gap
    return int(x - xy[0] - gap)


def _spaced_width(draw, text: str, fnt, tracking: float) -> int:
    return int(sum(draw.textlength(c, font=fnt) for c in text) + fnt.size * tracking * max(len(text) - 1, 0))


def wami_layout(size: tuple[int, int]) -> dict:
    w, h = size
    side = 720
    return {"cover_x": (w - side) // 2, "cover_y": 370, "side": side}


def _fade_to_black(img: Image.Image, start: float = 0.38, end: float = 0.72) -> Image.Image:
    """Degradé a wami-black: la textura se ve arriba y se apaga hacia abajo, donde va el texto."""
    w, h = img.size
    col = Image.new("L", (1, h))
    for y in range(h):
        t = min(max((y / h - start) / (end - start), 0.0), 1.0)
        col.putpixel((0, y), int(255 * t ** 1.2))
    out = img.copy()
    out.paste(Image.new("RGB", img.size, WAMI_BLACK), (0, 0), col.resize(img.size))
    return out


def wami_base(cover: Path, base_size: tuple[int, int], size: tuple[int, int], dim: float = 0.35,
              blur: float = 10, texture: str = "halftone") -> Image.Image:
    """Fondo animado hecho con la portada; late con el bajo y el texto va aparte, encima.

    texture="halftone": la portada convertida en trama de puntos wami-orange (la trama del brandbook).
    texture="blur": la portada entera, desenfocada y oscurecida.
    """
    src = Image.open(cover).convert("RGB")
    bw, bh = base_size
    if texture == "halftone":
        gray = np.asarray(_cover_fill(src, base_size).convert("L")).astype(float) / 255
        bg = Image.new("RGB", base_size, WAMI_BLACK)
        d = ImageDraw.Draw(bg)
        step = 18 * bw / size[0]
        half = step / 2
        y = 0.0
        while y < bh:
            x = 0.0
            yc = min(int(y + half), bh - 1)
            while x < bw:
                v = gray[yc, min(int(x + half), bw - 1)]
                r = (v ** 0.9) * step * 0.62
                if r > 0.8:
                    d.ellipse((x + half - r, y + half - r, x + half + r, y + half + r), fill=WAMI_ORANGE)
                x += step
            y += step
    else:
        bg = _cover_fill(src, base_size)
        if blur:
            bg = bg.filter(ImageFilter.GaussianBlur(radius=blur * bw / 1080))
    bg = Image.blend(bg, Image.new("RGB", base_size, WAMI_BLACK), dim)
    return _fade_to_black(bg)


def wami_overlay(size: tuple[int, int], title: str, artist: str, cta: str, out: Path) -> None:
    """Texto fijo del Reel con el design system de Wami: marca arriba, título y artistas, botón de compra."""
    w, h = size
    lay = wami_layout(size)
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    L, R = SAFE["left"], SAFE["right"]

    # Cabecera: la W. + WAMI RECORDS / SOUND SYSTEM CULTURE
    mark_p = ROOT_DIR / "assets" / "brand" / "wami-mark.png"
    x = L
    if mark_p.exists():
        mark = Image.open(mark_p).convert("RGBA")
        mh = 56
        mark = mark.resize((int(mark.width * mh / mark.height), mh), Image.LANCZOS)
        ov.alpha_composite(mark, (x, SAFE["top"] - 10))
        x += mark.width + 22
    _spaced(g, (x, SAFE["top"] - 8), "WAMI RECORDS", montserrat(26, 700), WAMI_WHITE + (255,), 0.32)
    _spaced(g, (x, SAFE["top"] + 26), "SOUND SYSTEM CULTURE", montserrat(15, 500), WAMI_MUTED + (255,), 0.3)

    # Título (hasta 2 líneas) y artistas, bajo la portada
    y = lay["cover_y"] + lay["side"] + 60          # deja lugar al pulso del bajo (zoom ~8%)
    t = title.upper()
    size_t = 64
    f_t = montserrat(size_t, 800)

    def split(text: str, fnt) -> list[str]:
        if g.textlength(text, font=fnt) <= R - L:
            return [text]
        if " (" in text:                                 # "PRAKAASH (WALLAR MIX)" → nombre / versión
            head, tail = text.split(" (", 1)
            return [head, "(" + tail]
        return wrap(g, text, fnt, R - L)

    lines = split(t, f_t)
    if len(lines) > 1:
        size_t = 54
        f_t = montserrat(size_t, 800)
        lines = split(t, f_t)
    while (len(lines) > 2 or any(g.textlength(l, font=f_t) > R - L for l in lines)) and size_t > 36:
        size_t -= 4
        f_t = montserrat(size_t, 800)
        lines = split(t, f_t)
    for ln in lines[:2]:
        g.text((L, y), ln, font=f_t, fill=WAMI_WHITE + (255,))
        y += int(size_t * 1.05)
    a = artist.upper()
    f_a = montserrat(30, 600)
    while _spaced_width(g, a, f_a, 0.12) > R - L and f_a.size > 20:
        f_a = montserrat(f_a.size - 2, 600)
    _spaced(g, (L, y + 8), a, f_a, WAMI_ORANGE + (255,), 0.12)
    y += 8 + f_a.size + 22
    g.rectangle((L, y, L + 64, y + 5), fill=WAMI_ORANGE + (255,))

    # Botón de compra (BuyButton del design system): naranja, texto negro, esquinas rectas
    main, _, sub = cta.partition(" · ")
    bh_ = 86
    by = max(SAFE["bottom"] - bh_ - 44, y + 5 + 30)          # nunca encima de la raya
    by = min(by, SAFE["bottom"] - bh_ - 36)
    g.rectangle((L, by, R, by + bh_), fill=WAMI_ORANGE + (255,))
    f_b = montserrat(30, 800)
    label = (main or "Full track on Bandcamp").upper()
    while _spaced_width(g, label, f_b, 0.1) > (R - L) - 130 and f_b.size > 20:
        f_b = montserrat(f_b.size - 2, 800)
    ty = by + (bh_ - f_b.size) // 2 - 4
    tw = _spaced(g, (L + 30, ty), label, f_b, WAMI_BLACK + (255,), 0.1)
    ax, ay = L + 30 + tw + 26, by + bh_ // 2                 # flecha dibujada (la fuente no trae →)
    g.line((ax, ay, ax + 34, ay), fill=WAMI_BLACK + (255,), width=5)
    g.polygon([(ax + 40, ay), (ax + 26, ay - 11), (ax + 26, ay + 11)], fill=WAMI_BLACK + (255,))
    if sub:
        _spaced(g, (L, by + bh_ + 14), sub.lower(), montserrat(22, 500), WAMI_MUTED + (255,), 0.06)
    ov.save(out)


# --------------------------------------------------------------------------- #
# Compilado 16:9 con estilo Wami: fondo animado con el bajo + tarjeta del tema que cambia
# --------------------------------------------------------------------------- #
def comp_overlay(size: tuple[int, int], title: str, artists: str, position: str, cta: str,
                 cover: Path | None, out: Path, label: str = "NOW PLAYING") -> None:
    """Capa fija de un tema: W arriba, título y artistas a la izquierda, portada a la derecha,
    botón de compra abajo. Se re-renderiza por tema; el fondo es el que late."""
    from . import wami_templates as T
    w, h = size
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    ov.paste(Image.new("RGBA", size, (8, 8, 8, 255)), (0, 0), _hshade(size))   # oscurece la izquierda
    g = ImageDraw.Draw(ov)
    ov.alpha_composite(T.mark(96), (150, 96))
    g.text((150, 214), "WAMI RECORDS · SOUND SYSTEM CULTURE", font=T.mono(22, 500), fill=WAMI_CREAM + (255,))
    g.text((150, 300), label, font=montserrat(30, 800), fill=WAMI_ORANGE + (255,))
    f, lines = _fit(g, title.upper(), 96, 46, 1000)
    y = 350
    for ln in lines:
        g.text((150, y), ln, font=f, fill=(255, 255, 255, 255))
        y += int(f.size * 1.06)
    fa = montserrat(38, 600)
    g.text((150, y + 14), artists, font=fa, fill=WAMI_ORANGE + (255,))
    if cover is not None:
        art = Image.open(cover).convert("RGB")
        c = min(art.size)
        art = art.crop(((art.width - c) // 2, (art.height - c) // 2, (art.width + c) // 2, (art.height + c) // 2))
        side = 400
        sh = Image.new("RGBA", (side + 60, side + 60), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rectangle((30, 36, side + 30, side + 36), fill=(0, 0, 0, 180))
        from PIL import ImageFilter
        sh = sh.filter(ImageFilter.GaussianBlur(14))
        ov.alpha_composite(sh, (w - side - 150 - 30, 330 - 4))
        ov.paste(art.resize((side, side), Image.LANCZOS), (w - side - 150, 330))
    by, bh_ = 880, 96
    g.rounded_rectangle((150, by, 150 + 560, by + bh_), radius=bh_ // 2, outline=WAMI_ORANGE + (255,), width=4)
    fb = montserrat(30, 700)
    tw = _spaced_width(g, "BUY ON BANDCAMP", fb, 0.06)
    _spaced(g, (150 + (560 - tw) // 2, by + (bh_ - 30) // 2 - 4), "BUY ON BANDCAMP", fb, (255, 255, 255, 255), 0.06)
    sub = cta.partition(" · ")[2] or "wami.bandcamp.com"
    g.text((150, by + bh_ + 18), sub.lower(), font=T.mono(24, 500), fill=WAMI_CREAM + (255,))
    g.text((w - 150 - 260, h - 110), position, font=T.mono(26, 600), fill=WAMI_CREAM + (255,))
    ov.save(out)


WAMI_CREAM = (232, 220, 200)


def _hshade(size: tuple[int, int]) -> Image.Image:
    w, h = size
    row = Image.new("L", (w, 1), 0)
    for x in range(w):
        row.putpixel((x, 0), int(255 * max(0.0, min(1.0, (w * 0.62 - x) / (w * 0.5))) * 0.8))
    return row.resize((w, h))


def _fit(g, text: str, start: int, min_size: int, max_w: int):
    size = start
    while size > min_size:
        f = montserrat(size, 800)
        if g.textlength(text, font=f) <= max_w:
            return f, [text]
        size -= 4
    f = montserrat(min_size, 800)
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if g.textlength(t, font=f) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur); cur = wd
    lines.append(cur)
    return f, lines[:2]


def comp_track_clip(cover: Path, wav: Path, out: Path, overlay: Path, size: tuple[int, int], fps: int,
                    env: np.ndarray, zoom: float) -> None:
    """Un tema del compilado: fondo animado (trama de la portada) que late con su bajo + capa fija."""
    base_size = (int(size[0] * 1.18), int(size[1] * 1.18))
    base = wami_base(cover, base_size, size, dim=0.45, blur=10, texture="halftone")
    bass_clip(base, size, fps, env, zoom, wav, overlay, out)
