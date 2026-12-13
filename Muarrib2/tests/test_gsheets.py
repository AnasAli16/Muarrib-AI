"""The shared project's merge (no network): new here, new in the sheet, the newer change wins,
reviewed lines change only by the owner, unknown and duplicate rows."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core.gsheets import merge, sheet_id  # noqa: E402


def L(ar, st="translated", upd="2026-12-10T10:00:00", note=""):
    return {"ar": ar, "status": st, "note": note, "updated": upd}


def R(n, src, ar, st="translated", upd="2026-12-10T10:00:00", by="sara", note=""):
    return [str(n), src, ar, st, note, upd, by]


class Merge(unittest.TestCase):
    def test_new_and_same(self):
        local = {"A": L("أ"), "B": L("ب")}
        out = merge(local, [R(1, "A", "أ")], owner="anas", me="anas")
        self.assertEqual(out["stats"]["same"], 1)
        self.assertEqual([r[1] for r in out["append"]], ["B"])  # new here: added to the sheet
        self.assertEqual(out["append"][0][0], "2")
        self.assertEqual(out["append"][0][6], "anas")

    def test_newer_wins(self):
        local = {"A": L("أ قديم", upd="2026-12-10T10:00:00"), "B": L("ب جديد", upd="2026-12-12T10:00:00")}
        remote = [R(1, "A", "أ جديد", upd="2026-12-11T10:00:00"), R(2, "B", "ب قديم", upd="2026-12-11T10:00:00")]
        out = merge(local, remote, owner="anas", me="anas")
        self.assertEqual(out["pull"]["A"]["ar"], "أ جديد")
        self.assertEqual(out["update"][3][2], "ب جديد")  # row 3: header + row 2
        self.assertEqual((out["stats"]["pulled"], out["stats"]["pushed"]), (1, 1))

    def test_empty_side_loses(self):
        local = {"A": L("", "untranslated", upd="2026-12-12T00:00:00"), "B": L("ب", upd="2026-12-01T00:00:00")}
        remote = [R(1, "A", "أ", upd="2026-12-01T00:00:00"), R(2, "B", "", "untranslated", upd="2026-12-12T00:00:00")]
        out = merge(local, remote, owner="anas", me="anas")
        self.assertIn("A", out["pull"])
        self.assertIn(3, out["update"])

    def test_reviewed_protected(self):
        # reviewed here, changed in the sheet by someone who isn't the owner: kept, a conflict
        local = {"A": L("أ مدقق", "reviewed", upd="2026-12-10T00:00:00")}
        out = merge(local, [R(1, "A", "أ آخر", upd="2026-12-11T00:00:00", by="sara")], owner="anas", me="anas")
        self.assertEqual((out["pull"], out["conflicts"]), ({}, ["A"]))
        # the owner changed it in the sheet: taken
        out = merge(local, [R(1, "A", "أ آخر", upd="2026-12-11T00:00:00", by="anas")], owner="anas", me="sara")
        self.assertIn("A", out["pull"])
        # reviewed in the sheet: a newer change here from someone else doesn't overwrite it
        local = {"A": L("تعديلي", upd="2026-12-12T00:00:00")}
        out = merge(local, [R(1, "A", "مدقق", "reviewed", upd="2026-12-11T00:00:00", by="anas")], owner="anas", me="sara")
        self.assertEqual((out["update"], out["conflicts"]), ({}, ["A"]))
        # ... but the owner's does
        out = merge(local, [R(1, "A", "مدقق", "reviewed", upd="2026-12-11T00:00:00", by="anas")], owner="anas", me="anas")
        self.assertIn(2, out["update"])

    def test_unknown_and_duplicates(self):
        out = merge({"A": L("أ")}, [R(1, "Z", "ز"), R(2, "A", "أ"), R(3, "A", "مكرر"), ["4"]], owner="", me="x")
        self.assertEqual((out["stats"]["unknown"], out["stats"]["same"], out["pull"]), (1, 1, {}))

    def test_explain(self):
        from muarrib.core.gsheets import explain
        e = Exception('<HttpError 403 ... "Google Sheets API has not been used in project 123 before or it is disabled. '
                      'Enable it by visiting https://console.developers.google.com/apis/api/sheets.googleapis.com/overview?project=123 then retry." SERVICE_DISABLED>')
        msg = explain(e)
        self.assertIn("Enable", msg)
        self.assertIn("project=123", msg)
        self.assertEqual(explain(Exception("other")), "other")

    def test_sheet_id(self):
        sid = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
        self.assertEqual(sheet_id(f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid=0"), sid)
        self.assertEqual(sheet_id(sid), sid)
        with self.assertRaises(ValueError):
            sheet_id("https://example.com/x")


class FakeSheets:
    """A stand-in for spreadsheets(): a 1000-row grid that refuses writes past its last row, as Google does."""

    def __init__(self, rows=1000):
        self.grid, self.cells = rows, {}

    def _x(self, value):
        return type("Req", (), {"execute": lambda _s: value})()

    def get(self, **kw):
        return self._x({"sheets": [{"properties": {"sheetId": 7, "title": "Translations",
                                                   "gridProperties": {"rowCount": self.grid}}}]})

    def batchUpdate(self, spreadsheetId, body):
        for r in body["requests"]:
            if "appendDimension" in r:
                self.grid += r["appendDimension"]["length"]
        return self._x({})

    def values(self):
        outer = self

        class V:
            update = outer.update

            def get(self, **kw):  # column B, as append_rows reads it
                return outer._x({"values": [[r[1]] for _, r in sorted(outer.cells.items())]})
        return V()

    def update(self, spreadsheetId, range, valueInputOption, body):  # noqa: A002 - the API's names
        import re
        a, b = map(int, re.findall(r"[A-Z](\d+)", range))
        if b > self.grid:
            raise RuntimeError(f"Range ({range}) exceeds grid limits. Max rows: {self.grid}")
        for k, row in enumerate(body["values"]):
            self.cells[a + k] = row
        return self._x({})


class Writing(unittest.TestCase):
    def test_writes_past_the_first_rows(self):
        """19 thousand lines: a new sheet has 1000 rows, so it grows before writing (only 2000 arrived)."""
        from unittest import mock

        from muarrib.core import gsheets
        fake = FakeSheets()
        rows = [[str(i), f"line {i}", "", "untranslated", "", "", "me"] for i in range(1, 19001)]
        with mock.patch.object(gsheets, "_service", return_value=fake):
            gsheets.write_rows("sid", [gsheets.HEADER] + rows, start=1)
            self.assertEqual(len(fake.cells), 19001)
            self.assertEqual(fake.cells[19001][1], "line 19000")
            gsheets.append_rows("sid", [["19001", "extra", "", "", "", "", "me"]])
            self.assertEqual(fake.cells[19002][1], "extra")


class FakeScript:
    """A local stand-in for the sheet's Apps Script web app (core/gsheets_script.gs)."""

    def __init__(self, token, html=False):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.rows, self.claims, outer = [], [], self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if html:
                    body, ctype = b"<html>Sign in</html>", "text/html"
                else:
                    ctype = "application/json"
                    if req.get("token") != token:
                        out = {"ok": False, "error": "token"}
                    elif req["action"] == "info":
                        out = {"ok": True, "name": "T", "url": "https://docs.google.com/spreadsheets/d/x/edit", "rows": len(outer.rows)}
                    elif req["action"] == "read":
                        out = {"ok": True, "rows": outer.rows, "claims": outer.claims, "version": 2}
                    elif req["action"] == "claims":
                        out = {"ok": True, "claims": outer.claims}
                    elif req["action"] == "claim_put":
                        c = req["claim"]
                        clash = next((o for o in outer.claims if o["id"] != c["id"]
                                      and o["from"] <= c["to"] and c["from"] <= o["to"]), None)
                        if clash:
                            out = {"ok": False, "error": "overlap", "claim": clash}
                        else:
                            outer.claims = sorted([o for o in outer.claims if o["id"] != c["id"]] + [c], key=lambda o: o["from"])
                            out = {"ok": True, "claims": outer.claims}
                    elif req["action"] == "claim_del":
                        outer.claims = [o for o in outer.claims if o["id"] != req["id"]]
                        out = {"ok": True, "claims": outer.claims}
                    elif req["action"] == "append":
                        outer.rows += req["rows"]
                        out = {"ok": True}
                    elif req["action"] == "update":
                        for n, r in req["rows"]:
                            outer.rows[n - 2] = r
                        out = {"ok": True}
                    body = json.dumps(out, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/macros/s/{'A' * 30}/exec"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class ScriptLink(unittest.TestCase):
    def setUp(self):
        import re
        from unittest import mock

        from muarrib.core import gsheets
        self.g = gsheets
        # the fake server lives on 127.0.0.1, not script.google.com
        p = mock.patch.object(gsheets, "_SCRIPT_URL", re.compile(r"^http://127\.0\.0\.1:\d+/macros/s/[A-Za-z0-9_-]{20,}/exec$"))
        p.start()
        self.addCleanup(p.stop)

    def test_code_and_link(self):
        code = self.g.script_code("abc123")
        self.assertIn('const TOKEN = "abc123";', code)
        self.assertIn("function doPost(e)", code)
        with self.assertRaises(ValueError):
            self.g.split_link("https://example.com/x#t")

    def test_round_trip_and_sync(self):
        tok = self.g.new_token()
        srv = FakeScript(tok)
        try:
            api = self.g.Script(f"{srv.url}#{tok}")
            self.assertEqual(api.info()["rows"], 0)
            api.append([["1", "Start", "", "untranslated", "", "2026-12-01T00:00:00", "anas"],
                        ["2", "Quit", "خروج", "translated", "", "2026-12-01T00:00:00", "anas"]])
            # a team member translated «Start» since: merge pulls it and pushes the newer «Quit»
            srv.rows[0] = ["1", "Start", "ابدأ", "translated", "", "2026-12-05T00:00:00", "sara"]
            local = {"Start": {"ar": "", "status": "untranslated", "note": "", "updated": "2026-12-01T00:00:00"},
                     "Quit": {"ar": "اخرج", "status": "translated", "note": "", "updated": "2026-12-06T00:00:00"}}
            out = self.g.merge(local, api.read(), owner="anas", me="anas")
            self.assertEqual(out["pull"]["Start"]["ar"], "ابدأ")
            api.update(out["update"])
            self.assertEqual(srv.rows[1][2], "اخرج")
        finally:
            srv.close()

    def test_wrong_token_and_html(self):
        srv = FakeScript("right")
        try:
            with self.assertRaisesRegex(RuntimeError, "الرمز"):
                self.g.Script(f"{srv.url}#wrong").info()
        finally:
            srv.close()
        srv = FakeScript("t", html=True)
        try:
            with self.assertRaisesRegex(RuntimeError, "Anyone"):
                self.g.Script(f"{srv.url}#t").info()
        finally:
            srv.close()


class Claims(unittest.TestCase):
    def test_overlap_and_lookup(self):
        from muarrib.core.gsheets import claim_at, overlap
        cs = [{"id": "a", "name": "sara", "from": 1, "to": 500}, {"id": "b", "name": "anas", "from": 501, "to": 900}]
        self.assertEqual(overlap(cs, {"id": "n", "name": "omar", "from": 450, "to": 600})["name"], "sara")
        self.assertEqual(overlap(cs, {"id": "n", "name": "anas", "from": 880, "to": 1000})["id"], "b")  # one's own too
        self.assertIsNone(overlap(cs, {"id": "n", "name": "anas", "from": 901, "to": 1000}))
        self.assertIsNone(overlap(cs, {"id": "a", "name": "sara", "from": 1, "to": 500}))  # editing itself
        self.assertEqual(claim_at(cs, 500)["name"], "sara")
        self.assertIsNone(claim_at(cs, 901))

    def test_merge_respects_locks(self):
        local = {"A": L("محلي", upd="2026-12-12T00:00:00")}
        remote = [R(1, "A", "من الجدول", upd="2026-12-11T00:00:00", by="omar")]
        # A is locked for sara (and the owner anas): omar's newer edit here isn't pushed
        out = merge(local, remote, owner="anas", me="omar", allowed={"A": {"sara", "anas"}})
        self.assertEqual((out["update"], out["conflicts"]), ({}, ["A"]))
        # and a change in the sheet by someone not allowed isn't pulled
        out = merge({"A": L("قديم", upd="2026-12-01T00:00:00")}, remote, owner="anas", me="sara",
                    allowed={"A": {"sara", "anas"}})
        self.assertEqual(out["pull"], {})
        # sara's own change goes through
        out = merge(local, remote, owner="anas", me="sara", allowed={"A": {"sara", "anas"}})
        self.assertIn(2, out["update"])

    def test_script_claims(self):
        import re
        from unittest import mock

        from muarrib.core import gsheets
        with mock.patch.object(gsheets, "_SCRIPT_URL", re.compile(r"^http://127\.0\.0\.1:\d+/macros/s/[A-Za-z0-9_-]{20,}/exec$")):
            srv = FakeScript("t")
            try:
                api = gsheets.Script(f"{srv.url}#t")
                api.claim_put({"id": "1", "name": "sara", "from": 1, "to": 500, "color": "#10b981", "locked": True})
                with self.assertRaises(gsheets.ClaimOverlap) as cm:
                    api.claim_put({"id": "2", "name": "omar", "from": 400, "to": 700})
                self.assertEqual(cm.exception.claim["name"], "sara")
                rows, claims, version = api.read_all()
                self.assertEqual((version, [c["name"] for c in claims]), (2, ["sara"]))
                self.assertEqual([c["id"] for c in api.claims()], ["1"])
                self.assertEqual(api.claim_del("1"), [])
            finally:
                srv.close()


class Connect(unittest.TestCase):
    """The wait for Google can be cancelled, and a refusal sent back gives its reason."""

    def run_connect(self, act):
        import json
        import threading
        import time
        import urllib.request
        from unittest import mock

        from muarrib.core import gsheets
        client = {"installed": {"client_id": "x.apps.googleusercontent.com", "client_secret": "s",
                                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                                "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost"]}}
        opened = []
        cancel = threading.Event()
        out = {}

        def go():
            try:
                gsheets.connect(cancel, wait=20)
            except Exception as e:  # noqa: BLE001
                out["err"] = str(e)
        with mock.patch.object(gsheets.secrets, "get", return_value=[json.dumps(client)]), \
                mock.patch("webbrowser.open", side_effect=lambda u, new=0: opened.append(u)):
            th = threading.Thread(target=go)
            t0 = time.time()
            th.start()
            while not opened and time.time() - t0 < 5:
                time.sleep(0.05)
            act(opened[0], cancel, urllib.request)
            th.join(10)
        self.assertFalse(th.is_alive())
        self.assertLess(time.time() - t0, 8)
        return out.get("err", "")

    def test_cancel(self):
        err = self.run_connect(lambda url, cancel, ur: cancel.set())
        self.assertIn("أُلغي", err)

    def test_refused(self):
        from urllib.parse import parse_qs, urlparse

        def deny(url, cancel, ur):
            back = parse_qs(urlparse(url).query)["redirect_uri"][0]
            try:
                ur.urlopen(back + "?error=access_denied", timeout=5).read()
            except Exception:  # noqa: BLE001
                pass
        self.assertIn("access_denied", self.run_connect(deny))


if __name__ == "__main__":
    unittest.main()
