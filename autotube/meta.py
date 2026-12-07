"""Títulos, descripciones y capítulos."""
from __future__ import annotations

import re
from urllib.parse import quote

from .sources import Release, Track


def hms(sec: float) -> str:
    s = int(sec)
    h, m, s = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "x"


def bandcamp_link(cfg: dict, release: Release | None, medium: str, campaign: str) -> str:
    base = (release.bandcamp_url if release and release.bandcamp_url else cfg["label"]["bandcamp_url"]).rstrip("/")
    sep = "&" if "?" in base else "?"
    return (f"{base}{sep}utm_source={cfg['label']['utm_source']}&utm_medium={medium}"
            f"&utm_campaign={quote(campaign)}")


def _title(template: str, **kw) -> str:
    t = template.format(**kw)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 100:  # YouTube corta en 100: recortamos sin partir una palabra
        t = t[:99].rsplit(" ", 1)[0].rstrip(" |—-·") + "…"
    return t


def pick_template(options: list[str], n: int) -> str:
    return options[n % len(options)]


def compilation_meta(kind: str, tracks_with_start: list[tuple[float, Track]], releases: list[Release],
                     total_seconds: float, cfg: dict, counter: int) -> dict:
    label, artist = cfg["label"]["name"], cfg["label"]["artist"]
    minutes = int(total_seconds // 60 // 5 * 5) or int(total_seconds // 60)   # hacia abajo: nunca prometer de más
    main = releases[0]
    campaign = slug(main.title if kind == "album" else f"mix-{counter}")
    link = bandcamp_link(cfg, main if kind == "album" else None, "compilation", campaign)

    tmpl = pick_template(cfg["meta"]["title_templates"][kind], counter)
    title = _title(tmpl, title=main.title, artist=main.artists if kind == "album" else artist,
                   label=label, minutes=minutes)

    lab = cfg["label"]
    ig, web = lab.get("instagram_url", "https://instagram.com/wamirecords"), lab.get("web_url", "https://wamirecords.com")
    bc = lab["bandcamp_url"].rstrip("/")
    lines = [
        f"🎧 Bandcamp → {bc}",
        f"📸 Instagram → {ig}",
        f"🌐 {web}",
        "",
        "🎧 EN · Support the artists: buy the music on Bandcamp (link above).",
        "🎧 ES · Apoyá a los artistas: comprá la música en Bandcamp (link arriba).",
        "🎧 FR · Soutenez les artistes : achetez la musique sur Bandcamp (lien ci-dessus).",
        "",
        "🔔 EN · Subscribe, share this mix with a friend who loves dub, and follow us. Want to collaborate, "
        "send a demo or play with us? Message us on Instagram or the website.",
        "🔔 ES · Suscribite, compartí este mix con alguien que ama el dub y seguinos. ¿Querés colaborar, "
        "mandarnos un demo o tocar con nosotros? Escribinos por Instagram o la web.",
        "🔔 FR · Abonnez-vous, partagez ce mix avec un ami qui aime le dub et suivez-nous. Envie de collaborer, "
        "d'envoyer une démo ou de jouer avec nous ? Écrivez-nous sur Instagram ou sur le site.",
        "",
        "Wami Records — independent dub & soundsystem label from Santa Fe, Argentina.",
        "Wami Records — sello independiente de dub y soundsystem desde Santa Fe, Argentina.",
        "Wami Records — label indépendant de dub et soundsystem de Santa Fe, Argentine.",
        "",
    ]
    if kind == "album":
        lines += [f"{main.title} — {main.artists}", ""]
    lines.append("⏱ Tracklist / Lista de temas / Liste des morceaux:")
    for start, tr in tracks_with_start:
        rel = tr.release_title if kind == "mix" else ""
        lines.append(f"{hms(start)} {tr.title}" + (f" — {rel}" if rel else ""))
    if kind == "mix":
        names = ", ".join(dict.fromkeys(r.title for r in releases))
        lines += ["", f"💿 Releases / Lanzamientos / Sorties: {names}"]
    lines += ["", f"© {label} — Music from the {label} catalogue / Música del catálogo / Musique du catalogue.", "",
              " ".join(cfg["meta"]["hashtags"])]
    desc = "\n".join(lines)
    return {
        "title": title, "description": desc[:4900], "tags": cfg["meta"]["tags"], "link": link,
        "headline": main.title if kind == "album" else f"{minutes} min of heavy dub",
        "sub": f"{artist} · {label}" if kind == "mix" else f"{main.artists} · {label}",
    }


def short_meta(track: Track, release: Release, cfg: dict, counter: int, url: str = "") -> dict:
    label = cfg["label"]["name"]
    artist = release.artists or cfg["label"]["artist"]       # crédito real del tema (no siempre es Micronomade)
    if url:
        release = Release(id=release.id, folder_name=release.folder_name, title=release.title,
                          artists=release.artists, bandcamp_url=url)
    link = bandcamp_link(cfg, release, "short", slug(track.title))
    direct = bool(release.bandcamp_url)
    tmpl = pick_template(cfg["meta"]["title_templates"]["short"], counter)
    title = _title(tmpl, track=track.title, artist=artist, label=label)
    buy = (f"💿 Comprá «{track.title}» en Bandcamp / Buy it on Bandcamp → {link}" if direct
           else f"💿 Tema completo en Bandcamp / Full track on Bandcamp → {link}")
    desc = "\n".join([
        buy, "",
        f"🎧 {track.title} — {release.title}",
        f"{artist} · {label}", "",
        cfg["label"].get("tagline_es", ""), cfg["label"].get("tagline_en", ""), "",
        " ".join(cfg["meta"]["hashtags"] + ["#shorts"]),
    ])
    desc = re.sub(r"\n{3,}", "\n\n", desc)
    domain = re.sub(r"^https?://", "", cfg["label"]["bandcamp_url"]).rstrip("/")
    ig_tags = (cfg.get("publish", {}).get("instagram") or {}).get("hashtags") or cfg["meta"]["hashtags"]
    ig_caption = "\n".join([
        f"{track.title} — {artist}",
        "",
        f"💿 Full track on Bandcamp → link in bio ({domain})",
        f"💿 Tema completo en Bandcamp → link en la bio",
        "",
        f"{label} · {cfg['label'].get('tagline_en', '')}".rstrip(" ·"),
        "",
        " ".join(ig_tags),
    ])
    story_link = bandcamp_link(cfg, release, "ig_story", slug(track.title))
    return {"title": title, "description": desc, "ig_caption": ig_caption, "story_link": story_link, "tags": cfg["meta"]["tags"], "link": link,
            "bandcamp_direct": direct, "cta": f"Full track on Bandcamp · {domain}"}
