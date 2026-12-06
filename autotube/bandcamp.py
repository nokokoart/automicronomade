"""Links directos a Bandcamp: empareja cada release/tema del Drive con su página en la tienda.

Lee una sola vez por corrida la página pública `/music` del sello (todos los releases, incluidos los
que Bandcamp carga aparte en `data-client-items`) y busca el mejor parecido por nombre. Si Bandcamp
no responde o nada se parece lo suficiente, se usa el link que ya hubiera (releases.yaml o el general).
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

import requests

UA = "Mozilla/5.0 (automicronomade; +https://github.com/nokokoart/automicronomade)"
STOP = {"wami", "records", "feat", "ft", "the", "and", "y", "&", "remix", "rmx", "mix", "dub", "version"}


@dataclass
class Item:
    title: str
    url: str
    kind: str            # album | track

    @property
    def norm(self) -> str:
        return norm(self.title)


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\b(feat|ft)\b\.?", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> set[str]:
    return {w for w in norm(text).split() if w not in STOP and len(w) > 1}


def parse_music_page(page: str, base_url: str) -> list[Item]:
    base = base_url.rstrip("/")
    items: dict[str, Item] = {}

    def add(href: str, title: str) -> None:
        href = html.unescape(href or "").split("?")[0]
        m = re.search(r"/(album|track)/[^/\s\"']+", href)
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", title or ""))).strip()
        if not m or not title:
            return
        url = href if href.startswith("http") else base + m.group(0)
        items.setdefault(url, Item(title=title, url=url, kind=m.group(1)))

    # Grilla visible: <a href="/album/x"> ... <p class="title">Título <span class="artist-override">…</span></p>
    for m in re.finditer(r'<a\s+href="([^"]*/(?:album|track)/[^"]+)"[^>]*>(.*?)</a>', page, flags=re.S | re.I):
        t = re.search(r'<p class="title">(.*?)</p>', m.group(2), flags=re.S | re.I)
        if t:
            add(m.group(1), re.sub(r'<span class="artist-override">.*?</span>', "", t.group(1), flags=re.S))

    # Resto del catálogo (Bandcamp lo manda como JSON en el atributo data-client-items)
    for m in re.finditer(r'data-client-items="([^"]+)"', page):
        try:
            for it in json.loads(html.unescape(m.group(1))):
                add(it.get("page_url", ""), it.get("title", ""))
        except (ValueError, TypeError):
            continue
    return list(items.values())


def fetch_catalog(base_url: str, timeout: float = 20) -> list[Item]:
    r = requests.get(base_url.rstrip("/") + "/music", headers={"User-Agent": UA}, timeout=timeout)
    r.raise_for_status()
    return parse_music_page(r.text, base_url)


def score(query: str, item: Item) -> float:
    q, t = norm(query), item.norm
    if not q or not t:
        return 0.0
    if q == t:
        return 1.0
    ratio = SequenceMatcher(None, q, t).ratio()
    if len(q) >= 4 and (t.startswith(q + " ") or t.startswith(q)):
        return 0.9 + 0.1 * ratio                     # "prakaash" → "prakaash wallar scratch b"
    qt, tt = _tokens(query), _tokens(item.title)
    if qt and qt <= tt:
        return max(ratio, 0.8 if len(qt) >= 2 else 0.65)
    return ratio


def best_match(queries: list[str], catalog: list[Item], kinds: tuple[str, ...] = ("album", "track"),
               threshold: float = 0.72) -> Item | None:
    best, best_s = None, 0.0
    for it in catalog:
        if it.kind not in kinds:
            continue
        for q in queries:
            s = score(q, it)
            if s > best_s:
                best, best_s = it, s
    return best if best_s >= threshold else None


def release_url(title: str, artists: str, catalog: list[Item]) -> str:
    it = best_match([title, f"{title} {artists}".strip()], catalog)
    return it.url if it else ""


def track_url(track_title: str, catalog: list[Item]) -> str:
    """Solo si el tema existe como single en Bandcamp (página /track/ propia)."""
    it = best_match([track_title], catalog, kinds=("track",), threshold=0.85)
    return it.url if it else ""
