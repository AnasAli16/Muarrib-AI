"""A shared project on Google Sheets: several people translate one game, each in their own Muarrib.

The sheet has one row per line: ID | Source | Translation | Status | Note | Updated | By.
sync() pulls the rows, merges them with the project's lines (merge(): the newer change wins, and a
reviewed line changes only by the project's owner), writes what came from the sheet into the
project and sends the project's newer changes to the sheet.

Connecting: the user makes an «OAuth client ID» of type Desktop app in Google Cloud and picks its
JSON file here; Google's page opens in the browser to allow access to their spreadsheets. The client
file and the token are kept encrypted (secrets.py), never in settings.json.
"""
from __future__ import annotations

import datetime
import json
import re

from . import secrets

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
HEADER = ["ID", "Source", "Translation", "Status", "Note", "Updated", "By"]
SHEET = "Translations"
CLIENT_KEY, TOKEN_KEY = "gsheets_client", "gsheets_token"


def now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------- merging
def merge(local: dict, remote: list[list[str]], owner: str, me: str, allowed: dict | None = None) -> dict:
    """local: {source: {"ar", "status", "note", "updated"}} (the project's lines, in order).
    remote: the sheet's rows after the header (lists of up to 7 strings).
    owner: who may change reviewed lines (the project's owner); me: this user.
    Returns {"pull": {src: {...}}, "update": {row_number: row}, "append": [row], "conflicts": [src],
    "stats": {...}}; row numbers count from 1 with the header as row 1.
    allowed: {source: names} for lines in a locked reservation: only those names change them."""
    allowed = allowed or {}
    pull, update, append, conflicts = {}, {}, [], []
    seen = set()
    stats = {"pulled": 0, "pushed": 0, "added": 0, "conflicts": 0, "unknown": 0, "same": 0}
    is_owner = bool(owner) and me == owner

    def row_of(src, v, n):
        return [str(n), src, v.get("ar") or "", v.get("status") or "", v.get("note") or "",
                v.get("updated") or now(), me]

    next_id = len(remote) + 1
    for i, r in enumerate(remote):
        r = (list(r) + [""] * 7)[:7]
        src = r[1]
        if not src or src in seen:
            continue
        seen.add(src)
        if src not in local:
            stats["unknown"] += 1  # a line this project doesn't have (another version of the game)
            continue
        lv = local[src]
        rv = {"ar": r[2], "status": r[3], "note": r[4], "updated": r[5], "by": r[6]}
        if (lv.get("ar") or "", lv.get("status") or "", lv.get("note") or "") == (rv["ar"], rv["status"], rv["note"]):
            stats["same"] += 1
            continue
        local_newer = (lv.get("updated") or "") > (rv["updated"] or "")
        if not (lv.get("ar") or "").strip() and rv["ar"].strip():
            local_newer = False  # nothing here yet: the sheet's translation
        if not rv["ar"].strip() and (lv.get("ar") or "").strip():
            local_newer = True
        who = allowed.get(src)
        if local_newer:
            if who is not None and me not in who:  # locked by someone else's reservation
                conflicts.append(src)
                continue
            # a reviewed row in the sheet changes only by the owner
            if rv["status"] == "reviewed" and not is_owner:
                conflicts.append(src)
                continue
            update[i + 2] = row_of(src, lv, r[0] or i + 1)
            stats["pushed"] += 1
        else:
            if who is not None and rv["by"] not in who:
                conflicts.append(src)
                continue
            # a reviewed line here changes only when the owner changed it in the sheet
            if lv.get("status") == "reviewed" and rv["by"] != owner:
                conflicts.append(src)
                continue
            pull[src] = rv
            stats["pulled"] += 1
    for src, lv in local.items():
        if src in seen:
            continue
        append.append(row_of(src, lv, next_id))
        next_id += 1
        stats["added"] += 1
    stats["conflicts"] = len(conflicts)
    return {"pull": pull, "update": update, "append": append, "conflicts": conflicts, "stats": stats}


# ------------------------------------------------------------------------------------------- Google
def explain(e: Exception) -> str:
    """Google's long API errors as one line the user can act on."""
    text = str(e)
    m = re.search(r"https://console\.developers\.google\.com/apis/api/sheets\.googleapis\.com/overview\?project=\d+", text)
    if "SERVICE_DISABLED" in text or "has not been used in project" in text:
        return ("Google Sheets API غير مفعّل في مشروعك على Google Cloud: افتح " + (m.group(0) if m else
                "صفحة Google Sheets API") + " واضغط Enable، ثم انتظر دقيقة وأعد المحاولة")
    if "PERMISSION_DENIED" in text or "The caller does not have permission" in text:
        return "حسابك لا يملك صلاحية تعديل هذا الجدول: اطلب من صاحبه مشاركته معك كمحرر (Editor)"
    if "Requested entity was not found" in text or "NOT_FOUND" in text:
        return "لم يُعثر على الجدول: تأكد من الرابط"
    if "invalid_grant" in text:
        return "انتهى ربط حساب Google: افصل الحساب واربطه من جديد"
    return text


def sheet_id(url_or_id: str) -> str:
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})", url_or_id or "")
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{20,}", (url_or_id or "").strip()):
        return url_or_id.strip()
    raise ValueError("رابط جدول Google غير صحيح")


def url(sid: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{sid}/edit"


def set_client(path: str) -> None:
    """Keep the OAuth client file (Desktop app) the user downloaded from Google Cloud."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not ("installed" in data or "web" in data):
        raise ValueError("هذا ليس ملف OAuth client من Google Cloud (نوع Desktop app)")
    secrets.set(CLIENT_KEY, [json.dumps(data)])


def has_client() -> bool:
    return secrets.has(CLIENT_KEY)


def connected() -> bool:
    return secrets.has(TOKEN_KEY)


def disconnect() -> None:
    secrets.set(TOKEN_KEY, [])


def connect(cancel=None, wait: int = 300) -> None:
    """Google's consent page in the browser; the token is saved encrypted. Waits for Google to send
    the browser back (up to `wait` seconds), checking `cancel` (a threading.Event) every second: a
    page Google refused (403 for a user who isn't a test user) never comes back."""
    import time
    import webbrowser
    import wsgiref.simple_server
    from urllib.parse import parse_qs, urlparse

    from google_auth_oauthlib.flow import InstalledAppFlow, _RedirectWSGIApp, _WSGIRequestHandler
    raw = secrets.get(CLIENT_KEY)
    if not raw:
        raise RuntimeError("اختر ملف OAuth client أولاً")
    flow = InstalledAppFlow.from_client_config(json.loads(raw[0]), SCOPES)
    app = _RedirectWSGIApp("تم ربط مُعرّب بحسابك. يمكنك إغلاق هذه الصفحة.")
    server = wsgiref.simple_server.make_server("localhost", 0, app, handler_class=_WSGIRequestHandler)
    try:
        flow.redirect_uri = f"http://localhost:{server.server_port}/"
        auth_url, _ = flow.authorization_url(prompt="consent")
        webbrowser.open(auth_url, new=1)
        server.timeout = 1
        end = time.time() + wait
        while app.last_request_uri is None:
            if cancel is not None and cancel.is_set():
                raise RuntimeError("أُلغي الربط")
            if time.time() > end:
                raise RuntimeError("لم يصل رد Google. إن ظهر خطأ 403 access_denied فأضف بريدك في Test users ثم أعد الربط")
            server.handle_request()
        err = parse_qs(urlparse(app.last_request_uri).query).get("error")
        if err:
            raise RuntimeError(f"رفض Google الربط ({err[0]})")
        # oauthlib only accepts https addresses; the loopback is http
        flow.fetch_token(authorization_response=app.last_request_uri.replace("http", "https", 1))
    finally:
        server.server_close()
    secrets.set(TOKEN_KEY, [flow.credentials.to_json()])


def _service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    raw = secrets.get(TOKEN_KEY)
    if not raw:
        raise RuntimeError("اربط حساب Google أولاً")
    creds = Credentials.from_authorized_user_info(json.loads(raw[0]), SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            secrets.set(TOKEN_KEY, [creds.to_json()])
        else:
            raise RuntimeError("انتهى ربط حساب Google: اربطه من جديد")
    return build("sheets", "v4", credentials=creds, cache_discovery=False).spreadsheets()


def create_sheet(title: str, rows: list[list[str]]) -> str:
    """A new spreadsheet with the header frozen and the rows; returns its id."""
    sh = _service()
    meta = sh.create(body={"properties": {"title": title},
                           "sheets": [{"properties": {"title": SHEET, "rightToLeft": False, "gridProperties": {
                               "frozenRowCount": 1, "columnCount": len(HEADER),
                               "rowCount": len(rows) + 501}}}]},  # a new sheet has 1000 rows; writing past them fails
                     fields="spreadsheetId,sheets.properties.sheetId").execute()
    sid = meta["spreadsheetId"]
    gid = meta["sheets"][0]["properties"]["sheetId"]
    write_rows(sid, [HEADER] + rows, start=1)
    sh.batchUpdate(spreadsheetId=sid, body={"requests": [
        {"repeatCell": {"range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1},
                        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                        "fields": "userEnteredFormat.textFormat.bold"}},
        {"updateDimensionProperties": {"range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": 1, "endIndex": 3},
                                       "properties": {"pixelSize": 380}, "fields": "pixelSize"}},
    ]}).execute()
    return sid


def read_rows(sid: str) -> list[list[str]]:
    vals = _service().values().get(spreadsheetId=sid, range=f"{SHEET}!A1:G").execute().get("values", [])
    if vals and vals[0][:2] == HEADER[:2]:
        vals = vals[1:]
    return vals


def _grid(sid: str) -> tuple[int, int]:
    """(the sheet's id inside the spreadsheet, its number of rows)."""
    meta = _service().get(spreadsheetId=sid, fields="sheets.properties(sheetId,title,gridProperties.rowCount)").execute()
    for sh in meta.get("sheets", []):
        pr = sh["properties"]
        if pr.get("title") == SHEET:
            return pr["sheetId"], pr.get("gridProperties", {}).get("rowCount", 0)
    raise RuntimeError(f"لا توجد ورقة باسم {SHEET} في الجدول")


def ensure_rows(sid: str, last_row: int) -> None:
    """Grow the sheet so row `last_row` exists (writing past the grid is refused)."""
    gid, have = _grid(sid)
    if have < last_row:
        _service().batchUpdate(spreadsheetId=sid, body={"requests": [{"appendDimension": {
            "sheetId": gid, "dimension": "ROWS", "length": last_row - have + 500}}]}).execute()


CHUNK = 1000


def write_rows(sid: str, rows: list[list[str]], start: int) -> None:
    """rows into the sheet from row `start` (1 = the header row), in chunks with explicit ranges."""
    if not rows:
        return
    ensure_rows(sid, start + len(rows) - 1)
    for i in range(0, len(rows), CHUNK):
        part = rows[i:i + CHUNK]
        a = start + i
        _service().values().update(spreadsheetId=sid, range=f"{SHEET}!A{a}:G{a + len(part) - 1}",
                                   valueInputOption="RAW", body={"values": part}).execute()


def update_rows(sid: str, rows: dict[int, list[str]]) -> None:
    data = [{"range": f"{SHEET}!A{n}:G{n}", "values": [r]} for n, r in sorted(rows.items())]
    for i in range(0, len(data), 500):
        _service().values().batchUpdate(spreadsheetId=sid, body={"valueInputOption": "RAW",
                                                                  "data": data[i:i + 500]}).execute()


def append_rows(sid: str, rows: list[list[str]]) -> None:
    """New rows after the last one (written at explicit rows, after growing the sheet)."""
    if not rows:
        return
    have = len(_service().values().get(spreadsheetId=sid, range=f"{SHEET}!B1:B").execute().get("values", []))
    write_rows(sid, rows, have + 1)


# ------------------------------------------------------------------------------------------- Apps Script link
# The easy way: the project's owner pastes SCRIPT (with its token) into the sheet's Apps Script and
# deploys it as a web app; the team pastes one link (the web app's address + "#" + the token). No Google
# Cloud project, no sign-in in Muarrib.
SCRIPT_FILE = __import__("pathlib").Path(__file__).with_name("gsheets_script.gs")
_SCRIPT_URL = re.compile(r"^https://script\.google\.com/(?:a/[^/]+/)?macros/s/[A-Za-z0-9_-]{20,}/exec$")


def new_token() -> str:
    import base64
    import os
    return base64.urlsafe_b64encode(os.urandom(18)).decode().rstrip("=")


def script_code(token: str) -> str:
    return SCRIPT_FILE.read_text(encoding="utf-8").replace("__TOKEN__", token)


def make_link(url: str, token: str) -> str:
    url = (url or "").strip()
    if not _SCRIPT_URL.match(url):
        raise ValueError("الصق رابط Web app من Apps Script (ينتهي بـ /exec)")
    return f"{url}#{token}"


def split_link(link: str) -> tuple[str, str]:
    url, _, token = (link or "").strip().partition("#")
    if not _SCRIPT_URL.match(url) or not token:
        raise ValueError("رابط الفريق غير صحيح: انسخه كاملاً كما يظهر عند صاحب المشروع")
    return url, token


class ClaimOverlap(RuntimeError):
    """A reservation that overlaps someone else's (its claim says whose)."""

    def __init__(self, claim: dict):
        self.claim = claim
        super().__init__(f"لا يمكن الحجز: الأسطر من {claim.get('from')} إلى {claim.get('to')} محجوزة لـ {claim.get('name', '')}. "
                         "اختر أسطراً غير محجوزة.")


class Script:
    """The sheet through its Apps Script web app."""

    def __init__(self, link: str, timeout: int = 360):
        self.url, self.token = split_link(link)
        self.timeout = timeout

    def _call(self, action: str, **kw):
        import requests
        try:
            # Apps Script answers a POST with a redirect to the result, which requests follows as a GET
            r = requests.post(self.url, data=json.dumps({"token": self.token, "action": action, **kw}),
                              headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=self.timeout)
        except requests.RequestException as e:
            raise RuntimeError(f"تعذّر الاتصال بالجدول ({type(e).__name__})") from e
        try:
            data = r.json()
        except ValueError:
            # an HTML page: Google's sign-in (access isn't «Anyone») or an error page
            raise RuntimeError("الرابط لا يعمل: في Apps Script اختر Deploy ← Manage deployments وتأكد أن "
                               "Who has access = Anyone، ثم انسخ رابط Web app من جديد") from None
        if not data.get("ok"):
            if data.get("error") == "overlap":
                raise ClaimOverlap(data.get("claim") or {})
            if data.get("error") == "token":
                raise RuntimeError("الرمز في الرابط لا يطابق الكود في الجدول: انسخ الكود والرابط من مُعرّب من جديد")
            raise RuntimeError(f"الجدول رفض الطلب: {data.get('error')}")
        return data

    def info(self) -> dict:
        return self._call("info")

    def read(self) -> list[list[str]]:
        return self.read_all()[0]

    def read_all(self) -> tuple[list, list | None, int]:
        """(rows, reservations or None for a version-1 script, the script's version)."""
        d = self._call("read")
        return d.get("rows", []), d.get("claims"), int(d.get("version") or 1)

    def claims(self) -> list[dict]:
        return self._call("claims").get("claims", [])

    def claim_put(self, claim: dict) -> list[dict]:
        try:
            return self._call("claim_put", claim=claim).get("claims", [])
        except RuntimeError as e:
            if "overlap" in str(e):
                raise ClaimOverlap(getattr(e, "claim", None) or {}) from None
            raise

    def claim_del(self, cid: str) -> list[dict]:
        return self._call("claim_del", id=cid).get("claims", [])

    def update(self, rows: dict[int, list[str]], progress=None) -> None:
        items = sorted(rows.items())
        for i in range(0, len(items), 2000):
            self._retry("update", rows=[[n, r] for n, r in items[i:i + 2000]])
            if progress:
                progress(min(i + 2000, len(items)), len(items))

    CHUNK = 2000

    def _retry(self, action, **kw):
        """A call tried up to 3 times (Google sometimes drops one of many calls)."""
        import time
        for i in range(3):
            try:
                return self._call(action, **kw)
            except RuntimeError as e:
                if i == 2 or "الرمز" in str(e) or "Anyone" in str(e):
                    raise
                time.sleep(3 * (i + 1))

    def append(self, rows: list[list[str]], progress=None) -> None:
        for i in range(0, len(rows), self.CHUNK):
            self._retry("append", rows=rows[i:i + self.CHUNK])
            if progress:
                progress(min(i + self.CHUNK, len(rows)), len(rows))


class OAuthSheet:
    """The sheet through the user's own Google Cloud client (the advanced way)."""
    CLAIMS = "Claims"
    CLAIM_HEADER = ["ID", "Name", "From", "To", "Color", "Locked", "Updated"]

    def __init__(self, sid: str):
        self.sid = sid

    def read(self):
        return read_rows(self.sid)

    def read_all(self):
        return read_rows(self.sid), self.claims(), 2

    def claims(self) -> list[dict]:
        try:
            vals = _service().values().get(spreadsheetId=self.sid, range=f"{self.CLAIMS}!A2:G").execute().get("values", [])
        except Exception as e:  # noqa: BLE001 - no Claims tab yet
            if "Unable to parse range" in str(e):
                return []
            raise
        return [claim_from_row(r) for r in vals if r and r[0]]

    def _write_claims(self, claims: list[dict]) -> list[dict]:
        sh = _service()
        try:
            sh.batchUpdate(spreadsheetId=self.sid, body={"requests": [{"addSheet": {"properties": {"title": self.CLAIMS}}}]}).execute()
        except Exception:  # noqa: BLE001 - already there
            pass
        sh.values().clear(spreadsheetId=self.sid, range=f"{self.CLAIMS}!A1:G").execute()
        sh.values().update(spreadsheetId=self.sid, range=f"{self.CLAIMS}!A1", valueInputOption="RAW",
                           body={"values": [self.CLAIM_HEADER] + [claim_to_row(c) for c in claims]}).execute()
        return claims

    def claim_put(self, claim: dict) -> list[dict]:
        cur = self.claims()
        clash = overlap(cur, claim)
        if clash:
            raise ClaimOverlap(clash)
        cur = [c for c in cur if c["id"] != claim["id"]] + [claim]
        return self._write_claims(sorted(cur, key=lambda c: c["from"]))

    def claim_del(self, cid: str) -> list[dict]:
        return self._write_claims([c for c in self.claims() if c["id"] != cid])

    def update(self, rows, progress=None):
        update_rows(self.sid, rows)

    def append(self, rows, progress=None):
        append_rows(self.sid, rows)


# ------------------------------------------------------------------------------------------- reservations
# Who works on which lines: ranges of line numbers (the editor's # column, the game's order).
PALETTE = ["#6366f1", "#10b981", "#f59e0b", "#ef4444", "#06b6d4", "#ec4899", "#84cc16", "#a855f7"]


def color_for(name: str) -> str:
    return PALETTE[sum(map(ord, name or "")) % len(PALETTE)]


def claim_from_row(r: list) -> dict:
    r = (list(r) + [""] * 7)[:7]
    try:
        a, b = int(r[2] or 0), int(r[3] or 0)
    except ValueError:
        a = b = 0
    return {"id": r[0], "name": r[1], "from": a, "to": b, "color": r[4], "locked": r[5] == "yes", "updated": r[6]}


def claim_to_row(c: dict) -> list[str]:
    return [c["id"], c["name"], str(c["from"]), str(c["to"]), c.get("color") or "", "yes" if c.get("locked") else "",
            c.get("updated") or ""]


def overlap(claims: list[dict], new: dict) -> dict | None:
    """Another reservation (anyone's, one's own too) that shares lines with `new`: a line is reserved once."""
    for c in claims:
        if c["id"] != new.get("id") and c["from"] <= new["to"] and new["from"] <= c["to"]:
            return c
    return None


def claim_at(claims: list[dict], n: int) -> dict | None:
    for c in claims:
        if c["from"] <= n <= c["to"]:
            return c
    return None


def new_claim_id() -> str:
    import os
    return os.urandom(6).hex()
