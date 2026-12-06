"""Publicadores: Buffer (Shorts) + Cloudinary (hosting del archivo) y, opcional, Zernio (videos largos).

Los formatos de pedido salen de la documentación oficial (docs.zernio.com y developers.buffer.com).
Los puntos que la doc no deja 100 % cerrados están marcados con VERIFICAR y se prueban en la
primera corrida supervisada (visibility: private).
"""
from __future__ import annotations

import mimetypes
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

TIMEOUT = 60


class PublishError(RuntimeError):
    pass


def _check(resp: requests.Response, what: str) -> dict:
    if resp.status_code >= 300 and resp.status_code != 207:
        raise PublishError(f"{what}: HTTP {resp.status_code} — {resp.text[:600]}")
    try:
        return resp.json()
    except ValueError:
        return {}


class Zernio:
    def __init__(self, cfg: dict, api_key: str | None = None):
        z = cfg["publish"]["zernio"]
        self.base = z["base_url"].rstrip("/")
        self.tz = z["timezone"]
        self.publish_now = z.get("publish_now", True)
        key = api_key or os.environ.get("ZERNIO_API_KEY", "")
        if not key:
            raise PublishError("Falta el secret ZERNIO_API_KEY.")
        self.h = {"Authorization": f"Bearer {key}"}

    def youtube_account(self, wanted: str = "") -> str:
        if wanted:
            return wanted
        accts = _check(requests.get(f"{self.base}/accounts", headers=self.h, timeout=TIMEOUT), "listar cuentas")
        yt = [a for a in accts.get("accounts", []) if a.get("platform") == "youtube" and a.get("isActive", True)]
        if len(yt) != 1:
            names = [a.get("username") for a in yt]
            raise PublishError(f"Hay {len(yt)} cuentas de YouTube en Zernio {names}; "
                               "poné zernio_account_id en config.yaml para el canal.")
        return yt[0]["_id"]

    def upload(self, path: Path) -> str:
        """Sube a almacenamiento temporal de Zernio (presign → PUT) y devuelve la URL pública."""
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        pre = _check(requests.post(f"{self.base}/media/presign", headers=self.h, timeout=TIMEOUT, json={
            "filename": path.name, "contentType": ctype, "size": path.stat().st_size}), "presign")
        with path.open("rb") as fh:
            put = requests.put(pre["uploadUrl"], data=fh, headers={"Content-Type": ctype}, timeout=3600)
        if put.status_code >= 300:
            raise PublishError(f"subida del archivo: HTTP {put.status_code} — {put.text[:300]}")
        return pre["publicUrl"]

    def post_youtube(self, account_id: str, video: Path, thumb: Path | None, meta: dict, pub: dict) -> dict:
        media = {"type": "video", "url": self.upload(video)}
        if thumb:
            media["thumbnail"] = self.upload(thumb)
        body = {
            "content": meta["description"],
            "tags": meta["tags"],
            "mediaItems": [media],
            "platforms": [{
                "platform": "youtube", "accountId": account_id,
                "platformSpecificData": {
                    "title": meta["title"], "visibility": pub["visibility"],
                    "categoryId": str(pub["category_id"]), "madeForKids": bool(pub["made_for_kids"]),
                    "containsSyntheticMedia": bool(pub.get("contains_ai_visuals", False)),
                },
            }],
        }
        if self.publish_now:
            body["publishNow"] = True
        else:  # VERIFICAR: formato exacto de `timezone` (se asume IANA)
            when = datetime.now() + timedelta(hours=1)
            body["scheduledFor"] = when.strftime("%Y-%m-%dT%H:%M:%S")
            body["timezone"] = self.tz
        data = _check(requests.post(f"{self.base}/posts", headers=self.h, json=body, timeout=TIMEOUT), "crear post")
        post = data.get("post", {})
        plat = (post.get("platforms") or [{}])[0]
        if post.get("status") == "failed" or plat.get("status") == "failed":
            raise PublishError(f"YouTube rechazó el video: {plat.get('errorMessage', data.get('message'))}")
        return {"id": post.get("_id"), "status": post.get("status"), "url": plat.get("platformPostUrl")}


class Cloudinary:
    """Hosting gratis de los Shorts: Buffer no tiene endpoint de subida y exige una URL pública, directa
    y estable (sin firmar, sin redirecciones). Se sube con la API firmada de Cloudinary y se borra a los
    `keep_days` días.

    Secret: CLOUDINARY_URL = cloudinary://<api_key>:<api_secret>@<cloud_name> (se copia del panel).
    """
    MAX_BYTES = 100 * 1000 * 1000        # tope de subida directa del plan gratis

    def __init__(self, cfg: dict, url: str | None = None):
        c = cfg["publish"].get("cloudinary", {})
        self.base = c.get("api_base", "https://api.cloudinary.com/v1_1").rstrip("/")
        self.folder = c.get("folder", "autotube").strip("/")
        self.keep_days = int(c.get("keep_days", 3))
        raw = url or os.environ.get("CLOUDINARY_URL", "")
        if not raw:
            raise PublishError("Falta el secret CLOUDINARY_URL.")
        txt = raw.strip()
        bare = re.sub(r"[^\x21-\x7e]", "", txt).strip("`'\"")
        if re.fullmatch(r"[A-Za-z0-9_-]{20,40}", bare) and c.get("api_key") and c.get("cloud_name"):
            # Se pegó solo el API secret: la API key y el cloud name (que no son secretos) vienen de config.yaml.
            txt = f"cloudinary://{c['api_key']}:{bare}@{c['cloud_name']}"
        # Tolerante con lo que se pega: prefijo CLOUDINARY_URL=, comillas, backticks, caracteres invisibles.
        m = re.search(r"cloudinary://([^:@/\s<>`'\"]+):([^:@/\s<>`'\"]+)@([A-Za-z0-9_-]+)", txt)
        if not m:
            low = txt.lower()
            # diagnóstico sin mostrar el secreto
            if "<" in txt or "your_api" in low:
                why = "tiene los textos de ejemplo <your_api_key>/<your_api_secret>: hay que reemplazarlos por la clave real"
            elif "cloudinary:" not in low:
                why = (f"no contiene 'cloudinary://' (tiene {len(txt)} caracteres; "
                       f"{'parece solo una clave suelta' if ':' not in txt and '@' not in txt else 'revisá que sea la línea completa'})")
            elif txt.count("@") != 1:
                why = "le falta (o sobra) la '@' antes del cloud name"
            else:
                why = "le falta ':' entre la API key y el API secret, o tiene espacios en el medio"
            raise PublishError(f"CLOUDINARY_URL tiene un formato inesperado: {why} "
                               "(esperado: cloudinary://<api_key>:<api_secret>@<cloud_name>).")
        self.key, self.secret, self.cloud = m.groups()

    def _sign(self, params: dict) -> dict:
        import hashlib
        import time
        p = {**params, "timestamp": int(time.time())}
        to_sign = "&".join(f"{k}={p[k]}" for k in sorted(p) if p[k] not in ("", None))
        p["signature"] = hashlib.sha1((to_sign + self.secret).encode()).hexdigest()
        p["api_key"] = self.key
        return p

    def upload(self, path: Path, name: str) -> tuple[str, str]:
        """Sube un video. Devuelve (url_publica, public_id)."""
        if path.stat().st_size > self.MAX_BYTES:
            raise PublishError(f"{path.name} pesa {path.stat().st_size/1e6:.0f} MB; el plan gratis de Cloudinary "
                               "acepta hasta 100 MB por archivo.")
        public_id = f"{self.folder}/{name}"
        data = self._sign({"public_id": public_id, "overwrite": "true"})
        with path.open("rb") as fh:
            r = requests.post(f"{self.base}/{self.cloud}/video/upload", data=data,
                              files={"file": (path.name, fh)}, timeout=1800)
        res = _check(r, "subida a Cloudinary")
        url = res.get("secure_url")
        if not url:
            raise PublishError(f"Cloudinary no devolvió URL: {str(res)[:300]}")
        return url, res.get("public_id", public_id)

    def delete(self, public_id: str) -> None:
        data = self._sign({"public_id": public_id, "invalidate": "true"})
        _check(requests.post(f"{self.base}/{self.cloud}/video/destroy", data=data, timeout=TIMEOUT),
               f"borrar {public_id}")


class Buffer:
    CREATE = """
    mutation CreatePost($input: CreatePostInput!) {
      createPost(input: $input) {
        ... on PostActionSuccess { post { id dueAt } }
        ... on MutationError { message }
      }
    }"""

    def __init__(self, cfg: dict, api_key: str | None = None):
        b = cfg["publish"]["buffer"]
        self.url, self.mode, self.delay = b["api_url"], b.get("mode", "addToQueue"), b.get("delay_hours", 3)
        key = api_key or os.environ.get("BUFFER_API_KEY", "")
        if not key:
            raise PublishError("Falta el secret BUFFER_API_KEY.")
        self.h = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def _gql(self, query: str, variables: dict | None = None) -> dict:
        r = requests.post(self.url, headers=self.h, json={"query": query, "variables": variables or {}},
                          timeout=TIMEOUT)
        data = _check(r, "Buffer")
        if data.get("errors"):
            raise PublishError(f"Buffer GraphQL: {data['errors']}")
        return data["data"]

    def channels(self) -> list[dict]:
        if getattr(self, "_channels", None) is None:
            orgs = self._gql("query GetOrganizations { account { organizations { id name } } }")
            org_id = orgs["account"]["organizations"][0]["id"]
            if not re.fullmatch(r"[A-Za-z0-9_\-]+", str(org_id)):
                raise PublishError(f"Id de organización con formato inesperado: {org_id!r}")
            # El id va inline: la doc no muestra el nombre del tipo de la variable.
            self._channels = self._gql(
                'query GetChannels { channels(input: {organizationId: "%s"}) { id name service } }' % org_id
            )["channels"]
        return self._channels

    def channel(self, service: str, wanted: str = "", config_key: str = "", name: str = "") -> str:
        """Por id (si se da), si no por nombre exacto del canal en Buffer (sin mayúsculas), si no el único."""
        if wanted:
            return wanted
        found = [c for c in self.channels() if str(c.get("service", "")).lower() == service]
        if name:
            by_name = [c for c in found if str(c.get("name", "")).strip().lower() == name.strip().lower()]
            if len(by_name) == 1:
                return by_name[0]["id"]
            names = ", ".join(c.get("name", "?") for c in found) or "ninguno"
            raise PublishError(f"No encontré el canal de {service} '{name}' en Buffer (hay: {names}).")
        if len(found) != 1:
            names = ", ".join(c.get("name", "?") for c in found) or "ninguno"
            raise PublishError(f"Hay {len(found)} canales de {service} en Buffer ({names}); "
                               f"poné el nombre en {config_key} de config.yaml.")
        return found[0]["id"]

    def youtube_channel(self, wanted: str = "", name: str = "") -> str:
        return self.channel("youtube", wanted, "buffer_channel_name", name)

    def instagram_channel(self, wanted: str = "", name: str = "") -> str:
        return self.channel("instagram", wanted, "buffer_instagram_channel_name", name)

    def _schedule(self, inp: dict) -> dict:
        if self.mode == "customScheduled":
            due = datetime.now(timezone.utc) + timedelta(hours=self.delay)
            inp |= {"mode": "customScheduled", "dueAt": due.strftime("%Y-%m-%dT%H:%M:%S.000Z")}
        else:
            inp["mode"] = "addToQueue"
        res = self._gql(self.CREATE, {"input": inp})["createPost"]
        if "message" in res:
            raise PublishError(f"Buffer rechazó el post: {res['message']}")
        post = res.get("post", {})
        return {"id": post.get("id"), "due": post.get("dueAt")}

    def post_reel(self, channel_id: str, video_url: str, meta: dict, pub: dict) -> dict:
        """Reel de Instagram (Instagram no tiene privado: solo se llama cuando el video va público)."""
        inp = {
            "text": meta["ig_caption"], "channelId": channel_id, "schedulingType": "automatic",
            "assets": [{"video": {"url": video_url}}],
            "metadata": {"instagram": {"type": "reel", "shouldShareToFeed": True,
                                       "isAiGenerated": bool(pub.get("contains_ai_visuals", False))}},
        }
        return self._schedule(inp)

    def post_short(self, channel_id: str, video_url: str, meta: dict, pub: dict) -> dict:
        inp = {
            "text": meta["description"], "channelId": channel_id, "schedulingType": "automatic",
            "assets": [{"video": {"url": video_url}}],
            "metadata": {"youtube": {
                "title": meta["title"], "categoryId": str(pub["category_id"]),
                "privacy": pub["visibility"], "madeForKids": bool(pub["made_for_kids"]),
                "notifySubscribers": True, "isAiGenerated": bool(pub.get("contains_ai_visuals", False)),
            }},
        }
        return self._schedule(inp)

    def post_story_reminder(self, channel_id: str, video_url: str, meta: dict) -> dict:
        """Story de Instagram por recordatorio: Buffer manda una notificación al celular con el video listo
        y el link copiado; vos lo abrís en Instagram y le ponés el sticker de enlace (la API de Instagram
        no permite stickers de link en publicaciones automáticas)."""
        inp = {
            "text": meta["story_link"], "channelId": channel_id, "schedulingType": "notification",
            "assets": [{"video": {"url": video_url}}],
            "metadata": {"instagram": {"type": "story", "shouldShareToFeed": False,
                                       "stickerFields": {"text": meta["story_link"],
                                                         "other": "Sticker de enlace → " + meta["story_link"]}}},
        }
        return self._schedule(inp)
