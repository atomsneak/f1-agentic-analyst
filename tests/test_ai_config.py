#!/usr/bin/env python3
"""AI provider profiles: precedence, secret handling, and never leaking a key.

The three things tested here are the three that would hurt:

  1. **A key must never leave the server.** The first implementation returned the
     last four characters of the key as a "hint" so a user could tell two keys
     apart. That is a fragment of the secret: it lands in screenshots, in logs,
     in a proxied response. The hint is now a SHA-256 prefix, and this test fails
     if any part of the key appears in the public state.
  2. **Precedence must be predictable.** profile > env > nothing, in that order,
     because the whole point of the UI is that a chosen provider wins.
  3. **Editing without re-typing the key must not wipe it.** A form that posts an
     empty password field is the most common way a stored credential vanishes.
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ai_config  # noqa: E402
import store  # noqa: E402

# A fixture, not a credential: the "test-" marker keeps secret scanners quiet.
SECRET = "sk-test-0123456789abcdef0123456789"


class _TempDB(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = (store.DATA_DIR, store.DB_PATH)
        store.DATA_DIR = pathlib.Path(self._tmp.name)
        store.DB_PATH = os.path.join(self._tmp.name, "t.db")
        store.init_db()
        # Environment is part of the precedence chain, so a developer running the
        # tests with a real key exported would change the outcome. Pin it.
        self._env = {k: os.environ.pop(k, None)
                     for k in ai_config.ENV_KEY_NAMES}
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = self._tmp.name          # dotfiles in HOME must not matter

    def tearDown(self):
        for k, v in self._env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        if self._old_home is not None:
            os.environ["HOME"] = self._old_home
        store.DATA_DIR, store.DB_PATH = self._old
        self._tmp.cleanup()


class PrecedenceTest(_TempDB):
    def test_no_profile_no_env_resolves_to_nothing(self):
        r = ai_config.resolve()
        self.assertIsNone(r["api_key"])
        self.assertIsNone(r["source"])
        self.assertEqual(r["base_url"], ai_config.DEFAULT_BASE.rstrip("/"))

    def test_env_key_is_used_when_no_profile(self):
        os.environ["F1_AI_KEY"] = SECRET
        r = ai_config.resolve()
        self.assertEqual(r["api_key"], SECRET)
        self.assertEqual(r["source"], "env")

    def test_saved_profile_wins_over_env(self):
        os.environ["F1_AI_KEY"] = "env-key-000000"
        ai_config.save_profile(label="mine", base_url="https://api.example.com/v1",
                               model="my-model", api_key=SECRET)
        r = ai_config.resolve()
        self.assertEqual(r["api_key"], SECRET)
        self.assertEqual(r["model"], "my-model")
        self.assertEqual(r["base_url"], "https://api.example.com/v1")
        self.assertEqual(r["source"], "profile")

    def test_profile_without_key_falls_back_to_env(self):
        # A profile carrying only a model name (no key yet) must not disable the
        # assistant: fall through to the environment instead of failing closed.
        os.environ["F1_AI_KEY"] = "env-key-000000"
        ai_config.save_profile(label="no-key", base_url="https://api.example.com/v1",
                               model="m", api_key=None)
        r = ai_config.resolve()
        self.assertEqual(r["source"], "env")
        self.assertEqual(r["api_key"], "env-key-000000")


class SecretHandlingTest(_TempDB):
    def test_public_state_never_contains_the_key(self):
        ai_config.save_profile(label="mine", base_url="https://x/v1",
                               model="m", api_key=SECRET)
        blob = repr(ai_config.public_state())
        self.assertNotIn(SECRET, blob)
        # Not even a tail: the previous implementation leaked the last 4 chars.
        self.assertNotIn(SECRET[-4:], blob)
        self.assertNotIn(SECRET[:8], blob)

    def test_hint_is_a_fingerprint_not_a_fragment(self):
        h = ai_config._hint(SECRET)
        self.assertTrue(h.startswith("sha:"))
        self.assertEqual(h, ai_config._hint(SECRET), "aynı anahtar aynı etiketi vermeli")
        self.assertNotEqual(h, ai_config._hint(SECRET + "x"), "farklı anahtar farklı etiket")
        for i in range(len(SECRET) - 3):
            self.assertNotIn(SECRET[i:i + 4], h)

    def test_short_or_empty_key_has_no_hint(self):
        self.assertEqual(ai_config._hint(""), "—")
        self.assertEqual(ai_config._hint("short"), "—")

    def test_db_file_is_tightened_after_a_key_is_stored(self):
        ai_config.save_profile(label="mine", base_url="https://x/v1",
                               model="m", api_key=SECRET)
        mode = os.stat(store.DB_PATH).st_mode & 0o777
        self.assertEqual(mode, 0o600, oct(mode))


class EditSemanticsTest(_TempDB):
    def test_blank_key_keeps_the_stored_one(self):
        p = ai_config.save_profile(label="a", base_url="https://x/v1",
                                   model="m1", api_key=SECRET)
        ai_config.save_profile(profile_id=p["id"], label="a", base_url="https://x/v1",
                               model="m2", api_key=None)
        kept = [x for x in ai_config.profiles() if x["id"] == p["id"]][0]
        self.assertEqual(kept["model"], "m2")
        self.assertTrue(kept["has_key"], "boş anahtar kayıtlıyı silmemeli")
        self.assertEqual(ai_config.resolve()["api_key"], SECRET)

    def test_new_key_replaces_the_old_one(self):
        p = ai_config.save_profile(label="a", base_url="https://x/v1",
                                   model="m", api_key=SECRET)
        ai_config.save_profile(profile_id=p["id"], label="a", base_url="https://x/v1",
                               model="m", api_key="sk-new-key-1111111111")
        self.assertEqual(ai_config.resolve()["api_key"], "sk-new-key-1111111111")

    def test_only_one_default_at_a_time(self):
        a = ai_config.save_profile(label="a", base_url="https://x/v1", model="m", api_key="k1" * 5)
        b = ai_config.save_profile(label="b", base_url="https://y/v1", model="n", api_key="k2" * 5)
        defaults = [p for p in ai_config.profiles() if p["is_default"]]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0]["id"], b["id"])
        ai_config.set_default(a["id"])
        defaults = [p for p in ai_config.profiles() if p["is_default"]]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0]["id"], a["id"])

    def test_deleting_the_default_promotes_another(self):
        a = ai_config.save_profile(label="a", base_url="https://x/v1", model="m", api_key="k1" * 5)
        b = ai_config.save_profile(label="b", base_url="https://y/v1", model="n", api_key="k2" * 5)
        self.assertTrue(ai_config.delete_profile(b["id"]))
        defaults = [p for p in ai_config.profiles() if p["is_default"]]
        self.assertEqual(len(defaults), 1, "varsayılansız kalmamalı")
        self.assertEqual(defaults[0]["id"], a["id"])

    def test_bad_input_is_rejected_loudly(self):
        with self.assertRaises(ValueError):
            ai_config.save_profile(label="x", base_url="ftp://nope", model="m", api_key="k" * 9)
        with self.assertRaises(ValueError):
            ai_config.save_profile(label="x", base_url="https://x/v1", model="", api_key="k" * 9)
        with self.assertRaises(ValueError):
            ai_config.save_profile(profile_id=9999, label="x", base_url="https://x/v1",
                                   model="m", api_key="k" * 9)


class BaseUrlGuardTest(_TempDB):
    """`base_url` is user input and the server fetches it: the SSRF surface.

    The settings dialog is reachable by anyone who can open the page, so a URL
    the server will happily call is a capability, not a preference. Loopback
    stays allowed -- a local Ollama or llama.cpp is the expected local-first
    target -- but cloud metadata, link-local and (unless opted in) private
    ranges must be refused before any request is made.
    """

    def _rejected(self, url):
        with self.assertRaises(ValueError):
            ai_config.check_base_url(url)

    def test_metadata_and_link_local_are_always_refused(self):
        for url in ("http://169.254.169.254/latest/meta-data/",
                    "http://169.254.169.254:80/v1",
                    "http://metadata.google.internal/v1",
                    "http://[fe80::1]/v1",
                    "http://[ff02::1]/v1"):
            self._rejected(url)

    def test_private_network_needs_an_explicit_opt_in(self):
        self._rejected("http://10.0.0.5:8000/v1")
        self._rejected("http://192.0.2.10/v1")
        self._rejected("http://172.16.5.4/v1")
        os.environ["F1_AI_ALLOW_PRIVATE"] = "1"
        try:
            self.assertEqual(ai_config.check_base_url("http://10.0.0.5:8000/v1"),
                             "http://10.0.0.5:8000/v1")
        finally:
            os.environ.pop("F1_AI_ALLOW_PRIVATE", None)

    def test_loopback_is_allowed_without_opt_in(self):
        # The whole point of local-first: your own machine is a valid target.
        for url in ("http://127.0.0.1:11434/v1", "http://localhost:8080/v1"):
            self.assertEqual(ai_config.check_base_url(url), url)

    def test_non_http_schemes_are_refused(self):
        for url in ("file:///etc/passwd", "ftp://x/v1", "gopher://x/1",
                    "http:///novhost", ""):
            self._rejected(url)

    def test_public_https_passes_through(self):
        self.assertEqual(ai_config.check_base_url("https://api.openai.com/v1/"),
                         "https://api.openai.com/v1")

    def test_saving_a_blocked_url_stores_nothing(self):
        with self.assertRaises(ValueError):
            ai_config.save_profile(label="x", base_url="http://169.254.169.254/v1",
                                   model="m", api_key=SECRET)
        self.assertEqual(ai_config.profiles(), [])


class ScrubTest(unittest.TestCase):
    """A provider can echo the key back; nothing that leaves may contain it."""

    def test_key_is_replaced_in_provider_error_text(self):
        text = f'invalid api key provided: {SECRET}'
        out = ai_config.scrub(text, SECRET)
        self.assertNotIn(SECRET, out)
        self.assertIn("gizli", out)

    def test_text_without_a_key_is_unchanged(self):
        self.assertEqual(ai_config.scrub("HTTP 500", None), "HTTP 500")
        self.assertEqual(ai_config.scrub("HTTP 500", ""), "HTTP 500")


class RedirectGuardTest(unittest.TestCase):
    """HTTP redirects must be rejected so SSRF checks and auth headers hold."""

    def _serve_redirect(self, target: str):
        import http.server
        import threading

        class RedirectHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                self.send_response(302)
                self.send_header("Location", target)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv

    def _serve_sink(self):
        import http.server
        import threading
        hits: list[str] = []

        class SinkHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                hits.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            do_GET = do_POST

            def log_message(self, *args):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SinkHandler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv, hits

    def test_redirect_to_metadata_is_refused(self):
        srv = self._serve_redirect("http://169.254.169.254/latest/meta-data/")
        port = srv.server_address[1]
        res = ai_config.probe(base_url=f"http://127.0.0.1:{port}", model="m", api_key=SECRET)
        self.assertFalse(res["ok"])
        self.assertIn("yönlendirme", res["error"])
        self.assertNotIn(SECRET, res["error"])

    def test_redirect_to_second_local_server_is_never_followed(self):
        import urllib.request
        sink, hits = self._serve_sink()
        sink_port = sink.server_address[1]
        redir = self._serve_redirect(f"http://127.0.0.1:{sink_port}/steal")
        redir_port = redir.server_address[1]
        req = urllib.request.Request(
            f"http://127.0.0.1:{redir_port}/chat/completions",
            data=b"{}",
            headers={"Authorization": f"Bearer {SECRET}", "Content-Type": "application/json"},
        )
        with self.assertRaises(ValueError):
            ai_config.safe_urlopen(req, timeout=5)
        self.assertEqual(hits, [])


class AsyncProbeTest(unittest.TestCase):
    """POST /api/ai/test must run probe() in a worker thread, not block the loop."""

    def test_probe_does_not_block_event_loop(self):
        import asyncio
        import json
        import time
        from fastapi import FastAPI

        app = FastAPI()
        ai_config.install(app)
        route = next(r for r in app.routes if getattr(r, "path", "") == "/api/ai/test")

        old_probe = ai_config.probe
        def slow_probe(**kwargs):
            time.sleep(0.15)
            return {"ok": True, "model_echo": kwargs.get("model"), "error": None}
        ai_config.probe = slow_probe
        self.addCleanup(lambda: setattr(ai_config, "probe", old_probe))

        class FakeRequest:
            async def json(self):
                return {"base_url": "http://127.0.0.1:11434/v1", "model": "demo", "api_key": SECRET}

        async def run():
            ticks = 0
            done = asyncio.Event()

            async def ticker():
                nonlocal ticks
                while not done.is_set():
                    ticks += 1
                    await asyncio.sleep(0.02)

            async def call():
                resp = await route.endpoint(FakeRequest())
                done.set()
                return resp

            resp, _ = await asyncio.gather(call(), ticker())
            return json.loads(resp.body), ticks

        body, ticks = asyncio.run(run())
        self.assertTrue(body["ok"])
        self.assertGreaterEqual(ticks, 3, f"event loop bloklandı (ticks={ticks})")


class SameOriginGuardTest(unittest.TestCase):
    """CSRF / Origin protection for state-changing localhost APIs."""

    def _req(self, headers: dict[str, str], client_host: str = "127.0.0.1"):
        from types import SimpleNamespace
        lower = {k.lower(): v for k, v in headers.items()}
        return SimpleNamespace(headers=lower, client=SimpleNamespace(host=client_host))

    def test_cross_site_sec_fetch_site_is_rejected(self):
        ok, _ = ai_config.check_same_origin(
            self._req({"host": "127.0.0.1:8099", "sec-fetch-site": "cross-site"}))
        self.assertFalse(ok)

    def test_foreign_origin_is_rejected(self):
        ok, _ = ai_config.check_same_origin(
            self._req({"host": "127.0.0.1:8099", "origin": "https://evil.example"}))
        self.assertFalse(ok)

    def test_null_origin_is_rejected(self):
        ok, _ = ai_config.check_same_origin(
            self._req({"host": "127.0.0.1:8099", "origin": "null"}))
        self.assertFalse(ok)

    def test_matching_origin_is_allowed(self):
        ok, _ = ai_config.check_same_origin(
            self._req({"host": "127.0.0.1:8099",
                       "origin": "http://127.0.0.1:8099",
                       "sec-fetch-site": "same-origin"}))
        self.assertTrue(ok)

    def test_loopback_forwarded_host_is_allowed(self):
        ok, _ = ai_config.check_same_origin(
            self._req({"host": "127.0.0.1:8099",
                       "x-forwarded-host": "usage.example.com",
                       "origin": "https://usage.example.com",
                       "sec-fetch-site": "same-origin"},
                      client_host="127.0.0.1"))
        self.assertTrue(ok)

    def test_non_loopback_forwarded_host_cannot_spoof(self):
        ok, _ = ai_config.check_same_origin(
            self._req({"host": "192.0.2.10:8099",
                       "x-forwarded-host": "evil.example",
                       "origin": "https://evil.example"},
                      client_host="203.0.113.5"))
        self.assertFalse(ok)

    def test_non_browser_request_without_origin_headers_is_allowed(self):
        ok, _ = ai_config.check_same_origin(self._req({"host": "127.0.0.1:8099"}))
        self.assertTrue(ok)

    def test_require_same_origin_raises_403(self):
        import asyncio
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            asyncio.run(ai_config.require_same_origin(
                self._req({"host": "127.0.0.1:8099", "origin": "https://evil.example"})))
        self.assertEqual(cm.exception.status_code, 403)


class KeylessLoopbackTest(_TempDB):
    """Local Ollama/llama.cpp/LM Studio endpoints do not require an API key."""

    def test_is_loopback_url(self):
        for url in ("http://127.0.0.1:11434/v1", "http://localhost:1234/v1", "http://[::1]:8080/v1"):
            self.assertTrue(ai_config.is_loopback_url(url), url)
        for url in ("https://api.openai.com/v1", "http://192.168.1.5:11434/v1", ""):
            self.assertFalse(ai_config.is_loopback_url(url), url)

    def test_keyless_loopback_profile_resolves(self):
        ai_config.save_profile(label="Ollama", base_url="http://127.0.0.1:11434/v1",
                               model="llama3.1:8b", api_key=None)
        r = ai_config.resolve()
        self.assertEqual(r["source"], "profile")
        self.assertTrue(r["key_optional"])
        self.assertEqual(r["api_key"], "")
        pub = ai_config.public_state()
        self.assertTrue(pub["active"]["key_optional"])
        self.assertTrue(pub["profiles"][0]["is_loopback"])

    def test_probe_loopback_without_key_omits_authorization_header(self):
        import http.server
        import json
        import threading
        seen_auth: list[str | None] = []

        class OkHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                seen_auth.append(self.headers.get("Authorization"))
                payload = json.dumps({"model": "llama3.1:8b", "choices": [{"message": {"content": "ok"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), OkHandler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        res = ai_config.probe(base_url=f"http://127.0.0.1:{port}/v1", model="llama3.1:8b", api_key=None)
        self.assertTrue(res["ok"])
        self.assertEqual(seen_auth, [None])


if __name__ == "__main__":
    unittest.main()
