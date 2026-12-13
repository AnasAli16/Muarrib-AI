"""Preview the interface in a browser against the real Service, without the program's window.

    python -X utf8 -m muarrib.devserver [--port 8766] [--real]

Then open http://127.0.0.1:8766/index.html?dev. The page's calls (window.pywebview.api.x(...)) become
POST /api/x, and Service events reach it through GET /events (long polling). File dialogs answer
"" (no dialog). Listens on 127.0.0.1 only: a tool for development, never shipped.
Without --real, projects, settings and keys live in a temporary folder, so nothing of the user's changes.
"""
from __future__ import annotations

import argparse
import json
import queue
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
DIALOGS = {"pick_folder", "pick_file", "pick_save", "pick_save_as"}


def make_handler(service):
    leftover: list = []  # events a closed page didn't get (a reloaded page's old request): sent to the next

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(WEB), **k)

        def log_message(self, *a):  # quiet
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")  # edits show on the next reload
            super().end_headers()

        def _json(self, obj, code=200) -> bool:
            body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
                return True
            except ConnectionError:  # the page was reloaded while waiting for events
                return False

        def do_GET(self):
            if self.path.startswith("/events"):
                batch, leftover[:] = list(leftover), []
                try:
                    if not batch:
                        batch.append(service.events.get(timeout=20))
                    while len(batch) < 200:
                        batch.append(service.events.get_nowait())
                except queue.Empty:
                    pass
                if not self._json(batch):
                    leftover[:0] = batch
                return None
            return super().do_GET()

        def do_POST(self):
            if not self.path.startswith("/api/"):
                return self._json({"error": "not found"}, 404)
            name = self.path[5:]
            args = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"[]")
            if name in DIALOGS:
                return self._json("")
            fn = getattr(service, name, None) if not name.startswith("_") else None
            if not callable(fn):
                return self._json({"error": f"no method {name}"}, 404)
            try:
                return self._json(fn(*args))
            except Exception as e:  # noqa: BLE001 - shown in the page like a failed call
                return self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})
    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--real", action="store_true", help="use the real projects folder and settings")
    a = ap.parse_args()
    from . import service as svc
    from .core import projects
    if not a.real:
        tmp = Path(tempfile.mkdtemp(prefix="muarrib-dev-"))
        svc.SETTINGS_FILE = tmp / "settings.json"
        projects.PROJECTS_DIR = tmp / "projects"
        from .core import secrets
        secrets.FILE = tmp / "secrets.bin"
        print(f"sandbox: {tmp}")
    s = svc.Service()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(s))
    print(f"http://127.0.0.1:{a.port}/index.html?dev")
    srv.serve_forever()


if __name__ == "__main__":
    main()
