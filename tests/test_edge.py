"""edge.py testleri — yol öneki yönlendirmesi.

Burada gerçek ağ kullanılıyor ama gerçek yüzeyler değil: üç sahte hedef sunucu
(her biri kendi portunda) ayağa kalkıyor ve kenar katmanı onlara yönlendiriyor.
Böylece test ne veritabanına ne de 8099/8100/8101'in çalışıyor olmasına bağlı --
CI'da ya da yarış ortasında koşabilir.

Sınanan şey "HTTP çalışıyor" değil, öneğin doğru kırpıldığı: arşiv yüzeyi
`/f1/arsiv/api/races` isteğini `/api/races` olarak görmeli, `/f1/arsiv/api/races`
olarak değil. Bu ayrım bozulursa sayfa açılır ama bütün veri istekleri 404 döner.
"""
from __future__ import annotations

import contextlib
import json
import socket
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import edge


# ---- sahte hedef yüzeyler -------------------------------------------------
class Echo(BaseHTTPRequestHandler):
    """Ne istendiğini olduğu gibi JSON olarak döndürür."""
    protocol_version = "HTTP/1.1"

    def _reply(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        payload = json.dumps({
            "path": self.path,
            "method": self.command,
            "body": body.decode("utf-8", "replace"),
            "host": self.headers.get("Host"),
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    do_GET = do_POST = do_DELETE = _reply

    def log_message(self, *a):
        pass


class Sse(BaseHTTPRequestHandler):
    """Sonsuz akan bir text/event-stream taklidi."""
    protocol_version = "HTTP/1.1"

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        # Gerçek SSE yanıtı gibi: gövde sonu = bağlantı sonu. Bu satır olmadan
        # http.server bağlantıyı keep-alive'da tutar, akış hiç bitmez ve vekil
        # de haklı olarak beklemeye devam eder.
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for i in range(50):
                self.wfile.write(b"data: %d\n\n" % i)
                self.wfile.flush()
                time.sleep(0.02)
        except (BrokenPipeError, ConnectionResetError):
            # Sınama ilk olayı okuyup bağlantıyı kapatıyor; bu beklenen son.
            pass


def _serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class EdgeRouting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.echo = [_serve(Echo) for _ in range(3)]
        cls.sse = _serve(Sse)
        # 8099/8100/8101 sırası edge.ROUTES ile aynı olmalı.
        cls.saved = edge.ROUTES
        cls.edge_port = _free_port()
        edge.ROUTES = (
            ("/f1/arsiv", "Arşiv", cls.echo[1].server_address[1]),
            ("/f1/puan", "Puan Durumu", cls.echo[2].server_address[1]),
            ("/f1", "Canlı", cls.echo[0].server_address[1]),
        )
        cls.edge = ThreadingHTTPServer(("127.0.0.1", cls.edge_port), edge.Handler)
        cls.edge.daemon_threads = True
        threading.Thread(target=cls.edge.serve_forever, daemon=True).start()
        time.sleep(0.15)
        cls.base = "http://127.0.0.1:%d" % cls.edge_port

    @classmethod
    def tearDownClass(cls):
        cls.edge.shutdown()
        cls.edge.server_close()
        for s in cls.echo + [cls.sse]:
            s.shutdown()
            s.server_close()
        edge.ROUTES = cls.saved

    # ---- yardımcı ----
    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return r.status, r.read()

    def json_at(self, path):
        return json.loads(self.get(path)[1])

    # ---- sınamalar ----
    def test_prefix_is_stripped_for_each_surface(self):
        """Önek kırpılmalı: hedef yüzey kendi kökünü görmeli."""
        cases = {
            "/f1/": "/",
            "/f1/api/stream": "/api/stream",
            "/f1/arsiv/": "/",
            "/f1/arsiv/api/races": "/api/races",
            "/f1/puan/api/standings": "/api/standings",
        }
        for edge_path, expect in cases.items():
            with self.subTest(edge_path=edge_path):
                self.assertEqual(self.json_at(edge_path)["path"], expect)

    def test_query_string_survives(self):
        """Sorgu dizesi önek kırpmasından etkilenmemeli."""
        got = self.json_at("/f1/puan/api/standings?season=2026&refresh=1")
        self.assertEqual(got["path"], "/api/standings?season=2026&refresh=1")

    def test_routes_reach_different_ports(self):
        """Üç önek üç ayrı hedefe gitmeli -- aynı hedefe değil."""
        # Echo her yüzeyde aynı yanıtı verir, ama ayrımı Host başlığı gösterir
        # (kenar hedefin gerçek portunu yazar).
        ports = {self.json_at(p)["host"] for p in ("/f1/", "/f1/arsiv/", "/f1/puan/")}
        self.assertEqual(len(ports), 3, ports)

    def test_unknown_prefix_is_404(self):
        """Kök ve tanınmayan yollar 404 -- başka bir yüzeye sızmamalı."""
        for path in ("/", "/api/races", "/f1x/", "/kullanici"):
            with self.subTest(path=path):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    self.get(path)
                with contextlib.closing(cm.exception) as err:
                    self.assertEqual(err.code, 404)
                    body = err.read().decode("utf-8", "replace")
                for token in ("/f1/", "/f1/canli/", "/f1/arsiv/", "/f1/puan/",
                              "8103", "8099", "8100", "8101"):
                    self.assertIn(token, body)

    def test_missing_slash_redirects(self):
        """Eğik çizgisiz önek 301 ile düzeltilmeli.

        Göreli adresler sayfanın dizinine göre çözülür: `/f1/arsiv` altında
        `api/races` isteği `/f1/api/races` olur ve yanlış yüzeye gider. Bu
        yüzden yönlendirme bir kolaylık değil, doğruluk şartı.
        """
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None

        opener = urllib.request.build_opener(NoRedirect)
        for path in ("/f1", "/f1/arsiv", "/f1/puan"):
            with self.subTest(path=path):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    opener.open(self.base + path, timeout=5)
                with contextlib.closing(cm.exception) as err:
                    self.assertEqual(err.code, 301)
                    self.assertEqual(err.headers["Location"], path + "/")

    def test_redirect_keeps_query(self):
        """`/f1/arsiv?x=1` -> `/f1/arsiv/?x=1` (sorgu kaybolmamalı)."""
        req = urllib.request.Request(self.base + "/f1/arsiv?rid=7")
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.build_opener(NoRedirect).open(req, timeout=5)
        with contextlib.closing(cm.exception) as err:
            self.assertEqual(err.headers["Location"], "/f1/arsiv/?rid=7")

    def test_post_body_and_method_pass_through(self):
        """Yazma uçları çalışmalı: gövde ve metot hedefe ulaşmalı."""
        req = urllib.request.Request(
            self.base + "/f1/arsiv/api/chat",
            data=b'{"q":"merhaba"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            got = json.loads(r.read())
        self.assertEqual(got["method"], "POST")
        self.assertEqual(got["body"], '{"q":"merhaba"}')
        self.assertEqual(got["path"], "/api/chat")

    def test_delete_passes_through(self):
        req = urllib.request.Request(self.base + "/f1/api/chat?race=x", method="DELETE")
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(json.loads(r.read())["method"], "DELETE")

    def test_no_duplicate_server_or_date_headers(self):
        """send_response() kullanılırsa her yanıt iki Server/Date taşıyordu."""
        with urllib.request.urlopen(self.base + "/f1/api/x", timeout=5) as r:
            self.assertEqual(len(r.headers.get_all("Server") or []), 1)
            self.assertEqual(len(r.headers.get_all("Date") or []), 1)

    def test_sse_is_streamed_not_buffered(self):
        """SSE parça parça gelmeli: ilk olay, akış bitmeden okunabilmeli.

        Tamponlansaydı (resp.read() ile) 50 olayın hepsi bitene kadar -- yani
        1 saniye -- hiçbir bayt gelmezdi ve canlı tablo donmuş görünürdü.
        """
        saved = edge.ROUTES
        edge.ROUTES = (("/f1", "Canlı", self.sse.server_address[1]),)
        try:
            t0 = time.monotonic()
            resp = urllib.request.urlopen(self.base + "/f1/stream", timeout=5)
            first = resp.readline()
            elapsed = time.monotonic() - t0
            resp.close()
        finally:
            edge.ROUTES = saved
        self.assertEqual(first, b"data: 0\n")
        self.assertLess(elapsed, 0.5, "ilk olay %.2f sn'de geldi: tamponlanıyor" % elapsed)


class EdgeMatch(unittest.TestCase):
    """match() saf fonksiyon: sınır durumları."""

    def test_longest_prefix_wins(self):
        self.assertEqual(edge.match("/f1/arsiv/x")[2], 8100)
        self.assertEqual(edge.match("/f1/puan/x")[2], 8101)
        # The live timing table moved off the bare prefix when the welcome grid
        # took it over. Without this assertion a regression that re-points
        # /f1/canli/ at the welcome page would be invisible.
        self.assertEqual(edge.match("/f1/canli/x")[2], 8099)
        self.assertEqual(edge.match("/f1/canli")[2], 8099)
        self.assertEqual(edge.match("/f1/x")[2], 8103)
        self.assertEqual(edge.match("/f1/")[2], 8103)

    def test_prefix_must_end_at_boundary(self):
        """`/f1abc` bir önek eşleşmesi değildir."""
        self.assertIsNone(edge.match("/f1abc"))
        self.assertIsNone(edge.match("/f1x/y"))

    def test_bare_prefix_matches(self):
        self.assertEqual(edge.match("/f1")[0], "/f1")
        self.assertEqual(edge.match("/f1/arsiv")[0], "/f1/arsiv")


if __name__ == "__main__":
    unittest.main()
