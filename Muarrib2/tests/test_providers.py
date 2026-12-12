"""Translation providers: batches by count and characters, reading replies, keys rotated on 429,
fallback providers, «keep going», an OpenAI-compatible service and DeepL against a local fake
server, and keys encrypted with DPAPI."""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import secrets  # noqa: E402
from muarrib.core.cache import TranslationCache  # noqa: E402
from muarrib.core.providers import registry  # noqa: E402
from muarrib.core.providers.base import Provider, ProviderError, RateLimited, split_batches  # noqa: E402
from muarrib.core.providers.mt import DeepL  # noqa: E402
from muarrib.core.providers.openai_compat import OpenAICompat  # noqa: E402
from muarrib.core.providers.prompting import parse_json  # noqa: E402
from muarrib.core.translator import Settings, Translator  # noqa: E402


class FakeServer:
    """A local HTTP server answering with handler(path, body, headers) -> (status, json)."""

    def __init__(self, handler):
        outer = self
        self.requests = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _do(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"null")
                outer.requests.append((self.path, body, dict(self.headers)))
                status, data = handler(self.path, body, self.headers)
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = _do

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class Batches(unittest.TestCase):
    def test_by_count_and_chars(self):
        texts = ["a" * 10] * 7
        self.assertEqual(split_batches(texts, 3, 1000), [[0, 1, 2], [3, 4, 5], [6]])
        self.assertEqual(split_batches(texts, 100, 25), [[0, 1], [2, 3], [4, 5], [6]])
        self.assertEqual(split_batches(["x" * 50, "y"], 10, 20), [[0], [1]])  # a long text goes alone
        self.assertEqual(split_batches([], 5, 100), [])

    def test_translator_uses_both_limits(self):
        sent = []

        class P:
            batch_size, max_chars, parallel, name = 10, 12, 1, "P"

            def translate_batch(self, texts, ctx, before=None, notes=None):
                sent.append(list(texts))
                return [f"ع{t}" for t in texts]

        with tempfile.TemporaryDirectory() as d:
            tr = Translator(Settings(game_name="T", context=False), TranslationCache("T", Path(d)), log=lambda m: None)
            tr._provider = P()
            tr.translate_all(["Hello", "World", "Again", "More"])
            self.assertEqual([len(b) for b in sent], [2, 2])
            tr.cache.close()


class Replies(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_json('<think>hmm</think>\n```json\n{"0": "أ", "1": "ب"}\n```'), {"0": "أ", "1": "ب"})
        self.assertEqual(parse_json('{"0": "C:\\path"}'), {"0": "C:\\path"})
        self.assertEqual(parse_json("no json"), {})


class Keys(unittest.TestCase):
    def test_rotate_on_429_then_wait(self):
        p = Provider(keys=["k1", "k2"])
        p.needs_key, p.name = True, "X"
        used = []

        def fn(key):
            used.append(key)
            if key == "k1":
                raise RateLimited("429")
            return "ok"
        self.assertEqual(p.call(fn, waits=()), "ok")
        self.assertEqual(used, ["k1", "k2"])
        self.assertEqual(p.key, "k2")  # stays on the working key

    def test_all_limited_raises_after_waits(self):
        p = Provider(keys=["k1"])
        p.name = "X"
        with self.assertRaises(RateLimited):
            p.call(lambda k: (_ for _ in ()).throw(RateLimited("429")), waits=(0, 0))

    def test_missing_key(self):
        p = Provider()
        p.needs_key, p.name = True, "X"
        with self.assertRaises(ProviderError):
            p.call(lambda k: "x")

    @unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows only")
    def test_dpapi_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "secrets.bin"
            secrets.set("openai", ["sk-one", " sk-two ", ""], f)
            self.assertEqual(secrets.get("openai", f), ["sk-one", "sk-two"])
            self.assertNotIn(b"sk-one", f.read_bytes())  # encrypted on disk
            secrets.set("openai", [], f)
            self.assertFalse(secrets.has("openai", f))
            self.assertEqual(secrets.unprotect(secrets.protect("عربي".encode())), "عربي".encode())


class Fallback(unittest.TestCase):
    class Broken:
        batch_size, max_chars, parallel, name = 10, 1000, 1, "Broken"

        def translate_batch(self, texts, ctx, before=None, notes=None):
            raise ProviderError("down")

    class Good:
        batch_size, max_chars, parallel, name = 10, 1000, 1, "Good"

        def translate_batch(self, texts, ctx, before=None, notes=None):
            return [f"ترجمة {t}" for t in texts]

    def make(self, d, chain, **kw):
        tr = Translator(Settings(game_name="T", context=False, **kw), TranslationCache("T", Path(d)),
                        log=lambda m: None)
        tr._provider = chain[0]
        tr._chain = chain
        return tr

    def test_next_provider(self):
        with tempfile.TemporaryDirectory() as d:
            tr = self.make(d, [self.Broken(), self.Good()])
            self.assertEqual(tr.translate_all(["Hi"]), {"Hi": "ترجمة Hi"})
            tr.cache.close()

    def test_stop_or_keep_going(self):
        with tempfile.TemporaryDirectory() as d:
            tr = self.make(d, [self.Broken()])
            with self.assertRaises(ProviderError):
                tr.translate_all(["Hi"])
            tr.cache.close()
        with tempfile.TemporaryDirectory() as d:
            tr = self.make(d, [self.Broken()], keep_going=True)
            self.assertEqual(tr.translate_all(["Hi", "Bye"]), {})
            self.assertEqual(tr.cache.with_status(["Hi", "Bye"], "needs_review"), {"Hi", "Bye"})
            tr.cache.close()


class Services(unittest.TestCase):
    def test_openai_compatible(self):
        def handler(path, body, headers):
            if path.endswith("/models"):
                return 200, {"data": [{"id": "m-b"}, {"id": "m-a"}]}
            if headers.get("Authorization") == "Bearer bad":
                return 429, {"error": "rate"}
            req = json.loads(body["messages"][1]["content"].rsplit("\n", 1)[-1])
            return 200, {"choices": [{"message": {"content": json.dumps({k: "عربي " + v for k, v in req.items()},
                                                                        ensure_ascii=False)}}]}
        srv = FakeServer(handler)
        try:
            p = OpenAICompat({"url": srv.url + "/v1", "model": "m-a"}, keys=["bad", "good"])
            self.assertEqual(p.models(), ["m-a", "m-b"])
            out = p.translate_batch(["Start", "Press ⟦0⟧"], Settings(game_name="G"))
            self.assertEqual(out, ["عربي Start", "عربي Press ⟦0⟧"])
            chat = [r for r in srv.requests if r[0].endswith("/chat/completions")]
            self.assertEqual(chat[-1][2]["Authorization"], "Bearer good")  # rotated after the 429
            self.assertEqual(chat[-1][1]["model"], "m-a")
        finally:
            srv.close()

    def test_needs_model(self):
        p = OpenAICompat({"url": "http://127.0.0.1:9/v1"})
        with self.assertRaises(ProviderError):
            p.translate_batch(["x"], Settings())

    def test_deepl_body(self):
        srv = FakeServer(lambda path, body, h: (200, {"translations": [{"text": "أ"}, {"text": "ب"}]}))
        try:
            p = DeepL(keys=["abc:fx"])
            p.FREE = srv.url
            out = p.translate_batch(["A", "B"], Settings(source_lang="en"))
            self.assertEqual(out, ["أ", "ب"])
            path, body, headers = srv.requests[-1]
            self.assertEqual(path, "/v2/translate")
            self.assertEqual(body, {"text": ["A", "B"], "target_lang": "AR", "source_lang": "EN"})
            self.assertEqual(headers["Authorization"], "DeepL-Auth-Key abc:fx")
        finally:
            srv.close()


class Registry(unittest.TestCase):
    def test_every_provider_described(self):
        for pid, cls in registry.ALL.items():
            info = cls.info()
            self.assertEqual(info["id"], pid)
            self.assertIn(info["group"], registry.GROUPS)
            self.assertTrue(info["name"])
        self.assertIn("local", registry.ALL)
        self.assertTrue(registry.ALL["anthropic"].info()["has_models"])

    def test_settings_without_keys(self):
        p = registry.create("lingva", {"providers": {"lingva": {"url": "https://x.example/", "batch_size": 7}}}, keys=[])
        self.assertEqual((p.base, p.batch_size), ("https://x.example", 7))


if __name__ == "__main__":
    unittest.main()
