"""Strata (core/providers/strata.py): the address from Strata's own log, its key, the model it runs, and
the assistant on it — against a small OpenAI-compatible server that stands in for Strata."""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import assistant  # noqa: E402
from muarrib.core.providers import registry, strata  # noqa: E402
from muarrib.core.providers.base import ProviderError  # noqa: E402

KEY = "sk-test-strata"


class FakeStrata(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        return self.headers.get("Authorization") == f"Bearer {KEY}"

    def do_GET(self):
        if not self._authorized():
            return self._send(401, {"error": "API key required"})
        self._send(200, {"data": [{"id": "qwen3.8-flash-next-coder"}]})

    def do_POST(self):
        if not self._authorized():
            return self._send(401, {"error": "API key required"})
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeStrata.seen.append(req)
        if req.get("tools"):  # the assistant: answer without tools
            msg = {"role": "assistant", "content": "<think>…</think>جاهز"}
        else:  # a translation batch: {"0": "..."} back
            user = req["messages"][-1]["content"]
            ids = sorted(set(__import__("re").findall(r'"(\d+)"\s*:', user)), key=int) or ["0"]
            msg = {"role": "assistant", "content": json.dumps({i: "(نص تجريبي)" for i in ids}, ensure_ascii=False)}
        self._send(200, {"choices": [{"message": msg}]})


class Strata(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeStrata)
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}/v1"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_address_from_strata_log(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(strata.discover(Path(d)), strata.DEFAULT_URL)
            (Path(d) / "app-1.server.log").write_text(
                "ready: http://127.0.0.1:18500/v1  (OpenAI: /v1/chat/completions)\n"
                "ready: http://127.0.0.1:18777/v1  (OpenAI: /v1/chat/completions, API key required)\n", encoding="utf-8")
            self.assertEqual(strata.discover(Path(d)), "http://127.0.0.1:18777/v1")

    def test_registered_as_local(self):
        self.assertIs(registry.ALL["strata"], strata.StrataProvider)
        self.assertEqual(strata.StrataProvider.group, "local")

    def test_key_model_and_translation(self):
        cfg = {"providers": {"strata": {"url": self.url}}}
        with self.assertRaises(ProviderError) as e:  # no key: said plainly
            registry.create("strata", cfg, keys=[]).ensure_model()
        self.assertIn("مفتاح", str(e.exception))
        p = registry.create("strata", cfg, keys=[KEY])
        self.assertEqual(p.ensure_model(), "qwen3.8-flash-next-coder")
        self.assertEqual(p.models(), ["qwen3.8-flash-next-coder"])
        from muarrib.core.translator import Settings
        out = p.translate_batch(["Open the door", "Close it"], Settings(game_name="T"))
        self.assertEqual(out, ["(نص تجريبي)", "(نص تجريبي)"])
        self.assertEqual(FakeStrata.seen[-1]["reasoning_effort"], "none")

    def test_assistant_on_strata(self):
        ctx = assistant.Context(game_name="T", game_root=None, engine="disc", info=lambda: {}, glossary=lambda: {},
                                tables={"check": lambda d: {"ok": True, "data": d}})
        a = assistant.Assistant(ctx, self.url, "qwen3.8-flash-next-coder", log=lambda *_: None)
        a.key = KEY
        self.assertEqual(a.send("مرحبا"), "جاهز")
        names = {t["function"]["name"] for t in FakeStrata.seen[-1]["tools"]}
        self.assertTrue({"find_word", "read_strings", "find_pointers", "find_font_images", "propose_tables"} <= names)
        self.assertIn("disc image", FakeStrata.seen[-1]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
