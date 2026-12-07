"""Pruebas: parseo de nombres reales, metadata, selección, estado y publicadores (contra un servidor falso).

  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import email
import hashlib
import json
import os
import random
import sys
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from autotube import bandcamp, meta
from autotube.publish import Buffer, Cloudinary, PublishError, Zernio
from autotube.run import (main as run_main, boost_for, order_by_freshness, publish_short_via_buffer,
                          spread_by_release)
from autotube.sources import FileRef, Release, Track, parse_release_name, parse_track_name, build_release
from autotube.state import State

CFG = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8"))


class Parsing(unittest.TestCase):
    def test_release_names_from_real_drive(self):
        self.assertEqual(parse_release_name("Wami - Galaxias - Micronomade & Wallar"),
                         ("Galaxias", "Micronomade & Wallar"))
        self.assertEqual(parse_release_name("Wami - Tune Up Di Sound - Wallar ft. Benjaminz"),
                         ("Tune Up Di Sound", "Wallar ft. Benjaminz"))
        self.assertEqual(parse_release_name("Wami - Faça Você Mesmo"), ("Faça Você Mesmo", ""))
        self.assertEqual(parse_release_name("Wami - Prakaash (Wallar & Scratch B)"), ("Prakaash", "Wallar & Scratch B"))
        self.assertEqual(parse_release_name("Wami - Mr. Fox Remixes (Various Artists)"),
                         ("Mr. Fox Remixes (Various Artists)", ""))

    def test_track_names(self):
        folder = "Wami - Galaxias - Micronomade & Wallar"
        self.assertEqual(parse_track_name(f"{folder} - 01 Andrómeda.wav", folder), (1, "Andrómeda"))
        self.assertEqual(parse_track_name(f"{folder} - 06 Vía Láctea.wav", folder), (6, "Vía Láctea"))
        self.assertEqual(parse_track_name("YUNGA - Micronomae ft. Gaspar Om - Genaub.wav", "x"),
                         (0, "YUNGA - Micronomae ft. Gaspar Om - Genaub"))

    def test_build_release_filters_and_orders(self):
        folder = "Wami - Galaxias - Micronomade & Wallar"
        files = [FileRef("1", f"{folder} - 02 Bode.wav", 10), FileRef("2", f"{folder} - 01 Andrómeda.wav", 10),
                 FileRef("3", "cover.jpg", 99), FileRef("4", "desktop.ini", 1),
                 FileRef("5", f"{folder} - stem kick.wav", 10)]
        rel = build_release("rid", folder, files, CFG, {})
        self.assertEqual([t.title for t in rel.tracks], ["Andrómeda", "Bode"])   # sin stem, ordenado
        self.assertEqual(rel.cover.name, "cover.jpg")

    def test_overrides_can_disable_and_retitle(self):
        folder = "Wami - X - Y"
        files = [FileRef("1", f"{folder} - 01 A.wav", 10)]
        self.assertIsNone(build_release("r", folder, files, CFG, {folder: {"enabled": False}}))
        rel = build_release("r", folder, files, CFG, {folder: {"title": "Nuevo", "bandcamp_url": "https://x.bandcamp.com/album/n"}})
        self.assertEqual((rel.title, rel.bandcamp_url), ("Nuevo", "https://x.bandcamp.com/album/n"))


class Metadata(unittest.TestCase):
    def setUp(self):
        self.rel = Release("r1", "Wami - Galaxias - Micronomade & Wallar", "Galaxias", "Micronomade & Wallar")
        self.tracks = [Track(FileRef(str(i), f"{i}.wav"), "r1", "Galaxias", i, t) for i, t in enumerate(["A", "B", "C"], 1)]

    def test_chapters_start_at_zero_and_link_is_first_line(self):
        m = meta.compilation_meta("album", [(0, self.tracks[0]), (95.4, self.tracks[1]), (3700, self.tracks[2])],
                                  [self.rel], 3900, CFG, 0)
        lines = m["description"].splitlines()
        self.assertTrue(lines[0].startswith("🎧"))
        self.assertIn("https://wami.bandcamp.com", lines[0])
        self.assertNotIn("utm_", lines[0])                          # link limpio: YouTube no lo corta
        self.assertIn("00:00 A", m["description"])
        self.assertIn("01:35 B", m["description"])
        self.assertIn("1:01:40 C", m["description"])

    def test_title_never_exceeds_100_chars_and_minutes_round_down(self):
        m = meta.compilation_meta("mix", [(0, self.tracks[0])], [self.rel], 58 * 60, CFG, 0)
        self.assertIn("55 Min", m["title"])
        self.assertLessEqual(len(m["title"]), 100)
        long_rel = Release("r", "f", "Un título larguísimo " * 6, "Artista")
        m2 = meta.compilation_meta("album", [(0, self.tracks[0])], [long_rel], 3000, CFG, 0)
        self.assertLessEqual(len(m2["title"]), 100)

    def test_titles_rotate(self):
        titles = {meta.compilation_meta("mix", [(0, self.tracks[0])], [self.rel], 3600, CFG, n)["title"] for n in range(4)}
        self.assertEqual(len(titles), 4)

    def test_bandcamp_override_used(self):
        self.rel.bandcamp_url = "https://wami.bandcamp.com/album/galaxias"
        link = meta.bandcamp_link(CFG, self.rel, "short", "x")
        self.assertTrue(link.startswith("https://wami.bandcamp.com/album/galaxias?utm_source=youtube"))


class Selection(unittest.TestCase):
    def test_spread_avoids_long_runs(self):
        ts = [Track(FileRef(str(i), "a.wav"), "A" if i < 6 else "B", "t", i, str(i)) for i in range(9)]
        out = spread_by_release(ts, 2)
        self.assertEqual(len(out), 9)
        for i in range(2, len(out)):
            if all(t.release_id == out[i].release_id for t in out[i - 2:i]):
                # solo es aceptable cuando ya no queda otro release para intercalar
                self.assertEqual({t.release_id for t in out[i:]}, {out[i].release_id})

    def test_state_roundtrip_and_freshness(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            s = State(p)
            self.assertEqual(s.last_used("tracks", "a"), "")
            s.mark("tracks", "a", "A"); s.bump("short"); s.save()
            s2 = State(p)
            self.assertNotEqual(s2.last_used("tracks", "a"), "")
            self.assertEqual(s2.counter("short"), 1)
            p.write_text("{no es json", encoding="utf-8")
            State(p)                                    # un estado corrupto no debe romper
            self.assertTrue(p.with_suffix(".corrupt.json").exists())


# Recorte real (simplificado) de wami.bandcamp.com/music: grilla visible + resto en data-client-items.
BC_PAGE = """
<ol id="music-grid" data-client-items="[{&quot;title&quot;:&quot;Africa - Wallar &amp; Scratch B&quot;,&quot;page_url&quot;:&quot;/album/africa-wallar-scratch-b&quot;},
 {&quot;title&quot;:&quot;Dub &amp; Reggae Compilation #1 by WAMI&quot;,&quot;page_url&quot;:&quot;/album/dub-reggae-compilation-1-by-wami&quot;}]">
<li class="music-grid-item"><a href="/album/prakaash-wallar-scratch-b"><div class="art"></div>
  <p class="title">Prakaash (Wallar &amp; Scratch B)</p></a></li>
<li class="music-grid-item"><a href="/track/prendo-one-micronomade-ft-danka-desh"><div class="art"></div>
  <p class="title">Prendo One - Micronomade ft. Danka Desh <span class="artist-override">Wami</span></p></a></li>
<li class="music-grid-item"><a href="/album/galaxias"><p class="title">Galaxias</p></a></li>
</ol>"""


class BandcampLinks(unittest.TestCase):
    def setUp(self):
        self.cat = bandcamp.parse_music_page(BC_PAGE, "https://wami.bandcamp.com")

    def test_parses_grid_and_client_items(self):
        urls = {i.url for i in self.cat}
        self.assertIn("https://wami.bandcamp.com/album/prakaash-wallar-scratch-b", urls)
        self.assertIn("https://wami.bandcamp.com/album/africa-wallar-scratch-b", urls)
        self.assertIn("https://wami.bandcamp.com/track/prendo-one-micronomade-ft-danka-desh", urls)
        self.assertEqual(len(self.cat), 5)
        prendo = next(i for i in self.cat if "prendo" in i.url)
        self.assertEqual(prendo.title, "Prendo One - Micronomade ft. Danka Desh")   # sin el "Wami" del override

    def test_release_matching(self):
        self.assertEqual(bandcamp.release_url("Prakaash", "Wallar & Scratch B", self.cat),
                         "https://wami.bandcamp.com/album/prakaash-wallar-scratch-b")
        self.assertEqual(bandcamp.release_url("Galaxias", "Micronomade & Wallar", self.cat),
                         "https://wami.bandcamp.com/album/galaxias")
        self.assertEqual(bandcamp.release_url("Algo Que No Está", "Nadie", self.cat), "")

    def test_track_matching_only_singles(self):
        self.assertTrue(bandcamp.track_url("Prendo One", self.cat).endswith("/track/prendo-one-micronomade-ft-danka-desh"))
        self.assertEqual(bandcamp.track_url("Prakaash (Scratch B Mix)", self.cat), "")   # está dentro de un álbum

    def test_short_meta_puts_buy_link_first_and_credits_real_artists(self):
        rel = Release("r", "Wami - Prakaash - Wallar & Scratch B", "Prakaash", "Wallar & Scratch B",
                      bandcamp_url="https://wami.bandcamp.com/album/prakaash-wallar-scratch-b")
        tr = Track(FileRef("t", "x.wav"), "r", "Prakaash", 1, "Prakaash (Scratch B Mix)")
        m = meta.short_meta(tr, rel, CFG, 0)
        first = m["description"].splitlines()[0]
        self.assertTrue(first.startswith("💿 Comprá"))
        self.assertIn("/album/prakaash-wallar-scratch-b?utm_source=youtube", first)
        self.assertIn("Wallar & Scratch B", m["title"])
        self.assertNotIn("Micronomade Dub", m["title"])
        self.assertTrue(m["bandcamp_direct"])

    def test_short_meta_track_url_overrides(self):
        rel = Release("r", "f", "Prendo One", "Micronomade ft. Danka Desh")
        tr = Track(FileRef("t", "x.wav"), "r", "Prendo One", 1, "Prendo One")
        m = meta.short_meta(tr, rel, CFG, 0, url="https://wami.bandcamp.com/track/prendo-one")
        self.assertIn("https://wami.bandcamp.com/track/prendo-one?utm_source", m["link"])
        self.assertEqual(rel.bandcamp_url, "")                  # no ensucia el release original

    def test_instagram_caption_says_link_in_bio(self):
        rel = Release("r", "f", "Prakaash", "Wallar & Scratch B")
        tr = Track(FileRef("t", "x.wav"), "r", "Prakaash", 1, "Prakaash (Wallar Mix)")
        c = meta.short_meta(tr, rel, CFG, 0)["ig_caption"]
        self.assertTrue(c.startswith("Prakaash (Wallar Mix) — Wallar & Scratch B"))
        self.assertIn("link in bio", c)
        self.assertNotIn("http", c)                                # en Instagram los links no son clickeables
        self.assertIn("#steppa", c)


class Boost(unittest.TestCase):
    def test_boost_rules(self):
        self.assertEqual(boost_for(CFG, "Prakaash Dub (Wallar Cut)", "Prakaash"), 3.0)
        self.assertEqual(boost_for(CFG, "PRAKÁASH", ""), 3.0)
        self.assertEqual(boost_for(CFG, "Galaxias", "Galaxias"), 1.0)

    def test_boosted_goes_first_when_unused_and_returns_sooner(self):
        from datetime import datetime, timedelta, timezone
        with tempfile.TemporaryDirectory() as d:
            s = State(Path(d) / "s.json")
            items = ["normal", "prakaash"]
            order = order_by_freshness(items, lambda x: x, s, "tracks", random.Random(1),
                                       boost_fn=lambda x: 3 if x == "prakaash" else 1)
            self.assertEqual(order[0], "prakaash")
            now = datetime.now(timezone.utc)
            s.data["tracks"]["prakaash"] = {"last": (now - timedelta(days=20)).isoformat()}
            s.data["tracks"]["normal"] = {"last": (now - timedelta(days=50)).isoformat()}
            order = order_by_freshness(items, lambda x: x, s, "tracks", random.Random(1),
                                       boost_fn=lambda x: 3 if x == "prakaash" else 1)
            self.assertEqual(order[0], "prakaash")              # 20 días × 3 > 50 días × 1


class ServiceAccountSecret(unittest.TestCase):
    def test_rejects_key_id_and_accepts_real_json(self):
        import base64
        from autotube.sources import parse_sa_json
        with self.assertRaisesRegex(RuntimeError, "no tiene el contenido"):
            parse_sa_json("3a7b92dda8cf278890c59687794fe230012a9624")
        good = '{"type": "service_account", "private_key": "x", "client_email": "a@b"}'
        self.assertEqual(parse_sa_json("\ufeff  " + good + "\n")["client_email"], "a@b")
        self.assertEqual(parse_sa_json(base64.b64encode(good.encode()).decode())["type"], "service_account")


class CloudinarySecret(unittest.TestCase):
    def test_accepts_dashboard_paste_and_explains_errors(self):
        c = Cloudinary(CFG, url='CLOUDINARY_URL=cloudinary://123:abc@demo')
        self.assertEqual((c.key, c.secret, c.cloud), ("123", "abc", "demo"))
        c = Cloudinary(CFG, url=' "cloudinary://123:abc@demo" ')
        self.assertEqual(c.cloud, "demo")
        with self.assertRaisesRegex(PublishError, "textos de ejemplo"):
            Cloudinary(CFG, url="cloudinary://<your_api_key>:<your_api_secret>@demo")
        with self.assertRaisesRegex(PublishError, "no contiene"):
            Cloudinary(CFG, url="123:abc@demo")
        self.assertEqual(Cloudinary(CFG, url="\u200b`cloudinary://1:2@demo`").cloud, "demo")
        c = Cloudinary(CFG, url=" Abc123_secret-ThatIs27chars ")
        self.assertEqual((c.key, c.cloud), (CFG["publish"]["cloudinary"]["api_key"], CFG["publish"]["cloudinary"]["cloud_name"]))


class FakeServer(BaseHTTPRequestHandler):
    log: list = []
    fail_post = False
    buffer_error = False
    SECRET = "secret"

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(n)

    def _send(self, code, obj=None):
        data = json.dumps(obj or {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        FakeServer.log.append(("GET", self.path, self.headers.get("Authorization")))
        self._send(200, {"accounts": [{"_id": "acc1", "platform": "youtube", "isActive": True}]})

    def do_PUT(self):
        body = self._body()
        FakeServer.log.append(("PUT", self.path, len(body), self.headers.get("Content-Type")))
        self._send(200)

    def _sig_ok(self, fields: dict) -> bool:
        p = {k: v for k, v in fields.items() if k not in ("signature", "api_key")}
        to_sign = "&".join(f"{k}={p[k]}" for k in sorted(p)) + self.SECRET
        return fields.get("signature") == hashlib.sha1(to_sign.encode()).hexdigest()

    def _cloudinary(self, raw: bytes, port: int):
        if self.path.endswith("/video/upload"):
            msg = email.message_from_bytes(f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode() + raw)
            fields, size = {}, 0
            for part in msg.get_payload():
                name = part.get_param("name", header="content-disposition")
                payload = part.get_payload(decode=True) or b""
                if name == "file":
                    size = len(payload)
                else:
                    fields[name] = payload.decode()
            FakeServer.log.append(("CLD_UP", self.path, fields, size))
            if not self._sig_ok(fields):
                return self._send(401, {"error": {"message": "Invalid Signature"}})
            pid = fields["public_id"]
            self._send(200, {"public_id": pid, "secure_url": f"http://127.0.0.1:{port}/res/{pid}.mp4"})
        elif self.path.endswith("/video/destroy"):
            fields = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
            FakeServer.log.append(("CLD_DEL", self.path, fields))
            if not self._sig_ok(fields):
                return self._send(401, {"error": {"message": "Invalid Signature"}})
            self._send(200, {"result": "ok"})
        else:
            self._send(404)

    def do_POST(self):
        raw = self._body()
        port = self.server.server_address[1]
        if self.path.startswith("/cld/"):
            return self._cloudinary(raw, port)
        body = json.loads(raw or b"{}")
        if self.path == "/v1/media/presign":
            FakeServer.log.append(("PRESIGN", body))
            self._send(200, {"uploadUrl": f"http://127.0.0.1:{port}/put/{body['filename']}",
                             "publicUrl": f"http://127.0.0.1:{port}/pub/{body['filename']}", "expiresIn": 3600})
        elif self.path == "/v1/posts":
            FakeServer.log.append(("POST", body))
            if FakeServer.fail_post:
                self._send(207, {"message": "Post created but publishing failed", "post": {
                    "status": "failed", "platforms": [{"status": "failed", "errorMessage": "quota"}]}})
            else:
                self._send(201, {"post": {"_id": "p1", "status": "published", "platforms": [
                    {"status": "published", "platformPostUrl": "https://youtu.be/xyz"}]}})
        elif self.path == "/":                       # Buffer GraphQL
            FakeServer.log.append(("GQL", body))
            if "GetOrganizations" in body["query"]:
                self._send(200, {"data": {"account": {"organizations": [{"id": "org1", "name": "o"}]}}})
            elif "GetChannels" in body["query"]:
                self._send(200, {"data": {"channels": [{"id": "ch1", "name": "c", "service": "youtube"},
                                                       {"id": "ch2", "name": "i", "service": "instagram"}]}})
            elif FakeServer.buffer_error:
                self._send(200, {"data": {"createPost": {"message": "Channel not connected"}}})
            else:
                self._send(200, {"data": {"createPost": {"post": {"id": "b1", "dueAt": "2026-10-18T12:00:00Z"}}}})
        else:
            self._send(404)

    def log_message(self, *a):
        pass


class Publishers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeServer)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.cfg = json.loads(json.dumps(CFG))
        cls.cfg["publish"]["zernio"]["base_url"] = f"http://127.0.0.1:{cls.port}/v1"
        cls.cfg["publish"]["buffer"]["api_url"] = f"http://127.0.0.1:{cls.port}/"
        cls.cfg["publish"]["cloudinary"]["api_base"] = f"http://127.0.0.1:{cls.port}/cld"
        cls.cld_url = "cloudinary://key:secret@democloud"
        cls.tmp = tempfile.TemporaryDirectory()
        cls.video = Path(cls.tmp.name) / "v.mp4"; cls.video.write_bytes(b"x" * 5000)
        cls.thumb = Path(cls.tmp.name) / "t.jpg"; cls.thumb.write_bytes(b"y" * 100)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.tmp.cleanup()

    def setUp(self):
        FakeServer.log = []; FakeServer.fail_post = False; FakeServer.buffer_error = False
        self.md = {"title": "T", "description": "D", "tags": ["dub"]}
        self.pub = self.cfg["publish"]

    def test_zernio_long_video(self):
        z = Zernio(self.cfg, api_key="k")
        acc = z.youtube_account()
        res = z.post_youtube(acc, self.video, self.thumb, self.md, self.pub)
        self.assertEqual(res["url"], "https://youtu.be/xyz")
        post = next(x[1] for x in FakeServer.log if x[0] == "POST")
        yt = post["platforms"][0]
        self.assertEqual(yt["accountId"], "acc1")
        self.assertEqual(yt["platformSpecificData"]["visibility"], CFG["publish"]["visibility"])
        self.assertEqual(yt["platformSpecificData"]["categoryId"], "10")
        self.assertTrue(post["publishNow"])
        media = post["mediaItems"][0]
        self.assertTrue(media["url"].endswith("/pub/v.mp4") and media["thumbnail"].endswith("/pub/t.jpg"))
        puts = [x for x in FakeServer.log if x[0] == "PUT"]
        self.assertEqual([p[2] for p in puts], [5000, 100])
        self.assertEqual(puts[0][3], "video/mp4")
        self.assertTrue(all(x[2] == "Bearer k" for x in FakeServer.log if x[0] == "GET"))

    def test_zernio_failure_is_reported(self):
        FakeServer.fail_post = True
        z = Zernio(self.cfg, api_key="k")
        with self.assertRaisesRegex(PublishError, "quota"):
            z.post_youtube("acc1", self.video, None, self.md, self.pub)

    def test_buffer_short_queue(self):
        cfg = json.loads(json.dumps(self.cfg)); cfg["publish"]["buffer"]["mode"] = "addToQueue"
        b = Buffer(cfg, api_key="k")
        self.assertEqual(b.youtube_channel(), "ch1")            # elige solo el canal de YouTube
        res = b.post_short("ch1", "http://x/pub/s.mp4", self.md, self.pub)
        self.assertEqual(res["id"], "b1")
        inp = next(x[1] for x in FakeServer.log if x[0] == "GQL" and "CreatePost" in x[1]["query"])["variables"]["input"]
        self.assertEqual(inp["channelId"], "ch1")
        self.assertEqual(inp["mode"], "addToQueue")
        self.assertEqual(inp["assets"], [{"video": {"url": "http://x/pub/s.mp4"}}])
        self.assertEqual(inp["metadata"]["youtube"]["privacy"], CFG["publish"]["visibility"])
        self.assertEqual(inp["metadata"]["youtube"]["title"], "T")

    def test_buffer_custom_schedule_sends_dueAt(self):
        self.assertEqual(self.cfg["publish"]["buffer"]["mode"], "customScheduled")      # es el modo por defecto
        cfg = self.cfg
        Buffer(cfg, api_key="k").post_short("ch1", "http://x/s.mp4", self.md, self.pub)
        inp = next(x[1] for x in FakeServer.log if x[0] == "GQL")["variables"]["input"]
        self.assertEqual(inp["mode"], "customScheduled")
        self.assertRegex(inp["dueAt"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.000Z$")

    def test_buffer_error_is_reported(self):
        FakeServer.buffer_error = True
        with self.assertRaisesRegex(PublishError, "Channel not connected"):
            Buffer(self.cfg, api_key="k").post_short("ch1", "http://x/s.mp4", self.md, self.pub)

    def test_missing_keys_fail_clearly(self):
        import os
        os.environ.pop("ZERNIO_API_KEY", None); os.environ.pop("BUFFER_API_KEY", None)
        with self.assertRaisesRegex(PublishError, "ZERNIO_API_KEY"):
            Zernio(self.cfg)
        with self.assertRaisesRegex(PublishError, "BUFFER_API_KEY"):
            Buffer(self.cfg)
        os.environ.pop("CLOUDINARY_URL", None)
        with self.assertRaisesRegex(PublishError, "CLOUDINARY_URL"):
            Cloudinary(self.cfg)
        with self.assertRaisesRegex(PublishError, "formato"):
            Cloudinary(self.cfg, url="https://nope")

    # -- Cloudinary --------------------------------------------------------------
    def test_cloudinary_upload_is_signed_and_returns_public_url(self):
        c = Cloudinary(self.cfg, url=self.cld_url)
        url, pid = c.upload(self.video, "2026-10-17-short-1")
        self.assertEqual(pid, "autotube/2026-10-17-short-1")
        self.assertTrue(url.endswith("/res/autotube/2026-10-17-short-1.mp4"))
        up = next(x for x in FakeServer.log if x[0] == "CLD_UP")
        self.assertIn("/democloud/video/upload", up[1])
        self.assertEqual(up[3], 5000)                               # el archivo viajó completo
        self.assertEqual(up[2]["api_key"], "key")

    def test_cloudinary_bad_secret_is_reported(self):
        c = Cloudinary(self.cfg, url="cloudinary://key:otro@democloud")
        with self.assertRaisesRegex(PublishError, "Invalid Signature"):
            c.upload(self.video, "x")

    def test_cloudinary_delete_is_signed(self):
        Cloudinary(self.cfg, url=self.cld_url).delete("autotube/viejo")
        d = next(x for x in FakeServer.log if x[0] == "CLD_DEL")
        self.assertEqual(d[2]["public_id"], "autotube/viejo")

    def test_cloudinary_rejects_files_over_plan_limit(self):
        big = Path(self.tmp.name) / "big.mp4"; big.write_bytes(b"z" * 10)
        c = Cloudinary(self.cfg, url=self.cld_url); c.MAX_BYTES = 5
        with self.assertRaisesRegex(PublishError, "100 MB"):
            c.upload(big, "big")


class ShortViaBuffer(unittest.TestCase):
    """Flujo completo del Short: hosting → Buffer, con limpieza de lo viejo y sin dejar basura si falla."""

    @classmethod
    def setUpClass(cls):
        Publishers.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        Publishers.tearDownClass.__func__(cls)

    def setUp(self):
        FakeServer.log = []; FakeServer.buffer_error = False
        os.environ["CLOUDINARY_URL"] = self.cld_url
        os.environ["BUFFER_API_KEY"] = "k"
        self.state = State(Path(self.tmp.name) / f"st-{id(self)}.json")
        self.md = {"title": "T", "description": "D", "ig_caption": "IG", "tags": []}

    def tearDown(self):
        os.environ.pop("CLOUDINARY_URL", None); os.environ.pop("BUFFER_API_KEY", None)

    def test_buffer_gets_the_cloudinary_url_and_state_tracks_it(self):
        res = publish_short_via_buffer(self.cfg, {}, self.state, self.video, "2026-10-17-short-1",
                                       self.md, self.cfg["publish"])
        self.assertEqual(res["hosted"], "autotube/2026-10-17-short-1")
        inp = next(x[1] for x in FakeServer.log if x[0] == "GQL" and "CreatePost" in x[1]["query"])["variables"]["input"]
        self.assertTrue(inp["assets"][0]["video"]["url"].endswith("/res/autotube/2026-10-17-short-1.mp4"))
        self.assertEqual([h["id"] for h in self.state.data["hosted"]], ["autotube/2026-10-17-short-1"])

    def test_old_hosted_files_are_deleted_and_recent_ones_kept(self):
        self.state.data["hosted"] = [{"id": "autotube/viejo", "at": "2020-01-01T00:00:00+00:00"},
                                     {"id": "autotube/reciente", "at": meta_now()}]
        publish_short_via_buffer(self.cfg, {}, self.state, self.video, "nuevo", self.md, self.cfg["publish"])
        deleted = [x[2]["public_id"] for x in FakeServer.log if x[0] == "CLD_DEL"]
        self.assertEqual(deleted, ["autotube/viejo"])
        self.assertEqual(sorted(h["id"] for h in self.state.data["hosted"]), ["autotube/nuevo", "autotube/reciente"])

    def test_buffer_rejection_cleans_the_upload(self):
        FakeServer.buffer_error = True
        with self.assertRaisesRegex(PublishError, "Channel not connected"):
            publish_short_via_buffer(self.cfg, {}, self.state, self.video, "fallido", self.md, self.cfg["publish"])
        self.assertEqual([x[2]["public_id"] for x in FakeServer.log if x[0] == "CLD_DEL"], ["autotube/fallido"])
        self.assertEqual(self.state.data["hosted"], [])

    def test_instagram_skipped_while_private(self):
        pub = {**self.cfg["publish"], "visibility": "private"}
        md = {**self.md, "ig_caption": "IG"}
        res = publish_short_via_buffer(self.cfg, {}, self.state, self.video, "priv", md, pub)
        creates = [x[1] for x in FakeServer.log if x[0] == "GQL" and "CreatePost" in x[1]["query"]]
        self.assertEqual(len(creates), 1)
        self.assertIn("omitido", res["instagram"])

    def test_public_short_also_goes_to_instagram_as_reel(self):
        import copy
        self.cfg = copy.deepcopy(self.cfg)
        self.cfg["publish"]["instagram"]["reel"] = True
        pub = {**self.cfg["publish"], "visibility": "public"}
        md = {**self.md, "ig_caption": "IG caption", "story_link": "https://x/b?utm_medium=ig_story"}
        res = publish_short_via_buffer(self.cfg, {}, self.state, self.video, "pub", md, pub)
        creates = [x[1]["variables"]["input"] for x in FakeServer.log if x[0] == "GQL" and "CreatePost" in x[1]["query"]]
        self.assertEqual([c["channelId"] for c in creates][:2], ["ch1", "ch2"])
        ig = creates[1]
        self.assertEqual(ig["text"], "IG caption")
        self.assertEqual(ig["metadata"]["instagram"]["type"], "reel")
        self.assertTrue(ig["metadata"]["instagram"]["shouldShareToFeed"])
        self.assertEqual(ig["assets"], creates[0]["assets"])          # el mismo video
        self.assertEqual(res["instagram"]["id"], "b1")
        if self.cfg["publish"]["instagram"].get("story_reminder"):
            st = creates[2]
            self.assertEqual(st["schedulingType"], "notification")
            self.assertEqual(st["metadata"]["instagram"]["type"], "story")
            self.assertEqual(st["metadata"]["instagram"]["stickerFields"]["text"], "https://x/b?utm_medium=ig_story")

    def test_youtube_still_publishes_if_instagram_not_connected(self):
        pub = {**self.cfg["publish"], "visibility": "public"}
        md = {**self.md, "ig_caption": "IG"}
        import autotube.publish as P
        orig = P.Buffer.instagram_channel
        P.Buffer.instagram_channel = lambda self, wanted="", name="": (_ for _ in ()).throw(P.PublishError("Hay 0 canales de instagram"))
        try:
            res = publish_short_via_buffer(self.cfg, {}, self.state, self.video, "noig", md, pub)
        finally:
            P.Buffer.instagram_channel = orig
        self.assertEqual(res["id"], "b1")
        self.assertIn("Hay 0 canales de instagram", res["instagram"])

    def test_channel_by_name_with_two_youtubes(self):
        from autotube.publish import Buffer
        b = Buffer(self.cfg, api_key="k")
        b._channels = [{"id": "y1", "name": "Micronomade Dub", "service": "youtube"},
                       {"id": "y2", "name": "WAMI Records", "service": "youtube"},
                       {"id": "f1", "name": "Wami Records", "service": "facebook"}]
        self.assertEqual(b.youtube_channel(name="wami records"), "y2")
        with self.assertRaisesRegex(PublishError, "Micronomade Dub, WAMI Records"):
            b.youtube_channel()
        with self.assertRaisesRegex(PublishError, "ninguno"):
            b.instagram_channel()

    def test_instagram_only_story_when_reel_off(self):
        import copy
        self.cfg = copy.deepcopy(self.cfg)
        self.cfg["publish"]["instagram"].update({"reel": False, "story_reminder": True})
        pub = {**self.cfg["publish"], "visibility": "public"}
        md = {**self.md, "story_link": "https://x/b?utm_medium=ig_story"}
        res = publish_short_via_buffer(self.cfg, {}, self.state, self.video, "solo-story", md, pub)
        creates = [x[1]["variables"]["input"] for x in FakeServer.log if x[0] == "GQL" and "CreatePost" in x[1]["query"]]
        types = [c.get("metadata", {}).get("instagram", {}).get("type") for c in creates]
        self.assertNotIn("reel", types)
        self.assertIn("story", types)
        self.assertIn("sin Reel", res["instagram"])


def meta_now() -> str:
    from autotube.state import now_iso
    return now_iso()


class LongVideosDisabled(unittest.TestCase):
    def test_compilation_stops_early_without_zernio_key(self):
        self.assertEqual(CFG["publish"]["long_publisher"], "zernio")
        old = os.environ.pop("ZERNIO_API_KEY", None)
        try:
            self.assertEqual(run_main(["compilation"]), 2)         # frena antes de listar música
        finally:
            if old is not None:
                os.environ["ZERNIO_API_KEY"] = old


if __name__ == "__main__":
    unittest.main()


class RepromoLabels(unittest.TestCase):
    def test_no_launch_wording(self):
        from autotube import wami_templates as T
        labels = {"highlight": {"prakaash": "Top seller on Bandcamp"}}
        self.assertEqual(T.label_for("Prakaash (Wallar Mix)", "Prakaash", labels), "TOP SELLER ON BANDCAMP")
        for t in ["Sun is Shining", "Pipón", "Prendo One", "Ekilibra la Balanza", "Africa"]:
            lab = T.label_for(t, "", labels)
            self.assertNotIn("NEW", lab); self.assertNotIn("OUT NOW", lab)
        self.assertEqual(T.ALIASES["outnow"], "catalogo")


class SoundsystemTemplate(unittest.TestCase):
    def test_photos_exist_and_build(self):
        import tempfile
        from PIL import Image
        from autotube import wami_templates as T
        for name in T.PHOTOS:
            self.assertTrue((T.BRAND / "photos" / name).exists(), name)
        with tempfile.TemporaryDirectory() as d:
            cov = Path(d) / "c.jpg"; Image.new("RGB", (600, 600), (200, 80, 40)).save(cov)
            base = T.build("soundsystem", cov, (1274, 2265), (1080, 1920), "Prakaash (Wallar Mix)",
                           "Wallar & Scratch B", "Full track on Bandcamp · wami.bandcamp.com", Path(d) / "o.png")
            self.assertEqual(base.size, (1274, 2265))
            self.assertEqual(Image.open(Path(d) / "o.png").size, (1080, 1920))


class ScheduleGuard(unittest.TestCase):
    def test_backup_trigger_skips_if_already_published_today(self):
        from datetime import datetime, timezone
        hist = [{"mode": "short", "dry_run": False, "title": "x", "at": datetime.now(timezone.utc).isoformat()}]
        with mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule"}), \
                mock.patch("autotube.run.cfg_state_history", return_value=hist):
            self.assertEqual(run_main(["short"]), 0)               # sale antes de tocar Drive
