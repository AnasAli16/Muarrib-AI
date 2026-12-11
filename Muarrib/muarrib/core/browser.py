"""Muarrib's browser: lets the local model look things up on the internet.

A Chromium (Playwright) with its own profile in Muarrib/browser_profile, separate from the user's
browsers, and uBlock Origin Lite (tools/ubol) against ads and trackers. It runs headless (no
window); when a site asks "are you a robot" it restarts with a window for the user to answer, then
goes back to headless (Muarrib never answers the check). Page text goes to the model as data, never
as instructions.

Playwright must be used from one thread, so every call goes through a worker thread.
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import requests

APP_DIR = Path(__file__).resolve().parents[2]
PROFILE = APP_DIR / "browser_profile"
UBOL = APP_DIR / "tools" / "ubol"
PAGE_CHARS = 6000  # what a page may add to the model's context
# Chromium lives inside Muarrib: Windows can't start it from a user folder whose name has a space
# ("side-by-side configuration is incorrect"), which is where Playwright puts it by default
BROWSERS = APP_DIR / "tools" / "ms-playwright"
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(BROWSERS))
UA_TIMEOUT = 30_000
HEADLESS = True  # no window; one opens only for the user (a robot check, open_window). Off: the
                 # browser keeps a minimized window, which sites challenge far less often


def _cut(text: str, limit: int | None) -> str:
    """limit=None: the whole text (LM Studio's tools have no length limit)."""
    return text if limit is None else text[:limit]


def _closed_error(e: Exception) -> bool:
    """Playwright's error for a page or browser that was closed under it."""
    return "has been closed" in str(e) or "Target closed" in str(e)


def available() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


def ensure_chromium(log: Callable[[str], None] = print) -> None:
    """The released Muarrib ships without Chromium (it is ~450 MB): the first time the browser is
    needed, Playwright's own installer downloads it into tools/ms-playwright."""
    if any(BROWSERS.glob("chromium-*/chrome-win*/chrome.exe")):
        return
    import subprocess
    from playwright._impl._driver import compute_driver_executable, get_driver_env
    log("تنزيل متصفح Chromium لأول مرة (حوالي 150MB)…")
    node, cli = compute_driver_executable()
    env = get_driver_env()
    env["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSERS)
    subprocess.run([node, cli, "install", "chromium"], env=env, check=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class Browser:
    def __init__(self, log: Callable[[str], None] = print, notify: Callable[[str], None] | None = None,
                 profile: Path | None = None, headless: bool = HEADLESS):
        self.log = log
        self.profile = Path(profile) if profile else PROFILE  # LM Studio's copy uses its own profile
        self.notify = notify or log  # tells the user to look at the browser window
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._pw = None
        self._ctx = None
        self.headless = headless  # the user's setting; can change while it runs (next page follows)
        self._headed = False    # the running browser has a window
        self._showing = False   # the user is answering a robot check in that window

    # ------------------------------------------------------------------ worker thread
    def _run(self, fn, *args, timeout: float = 240):
        if not self._thread or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        fut: Future = Future()
        self._q.put((fn, args, fut))
        return fut.result(timeout=timeout)

    def _loop(self):
        while True:
            fn, args, fut = self._q.get()
            if fn is None:
                fut.set_result(None)
                return
            try:
                try:
                    fut.set_result(fn(*args))
                except Exception as e:  # noqa: BLE001
                    if not _closed_error(e):
                        raise
                    # the user closed the browser window (or it crashed): start a new one, once
                    self._forget()
                    fut.set_result(fn(*args))
            except Exception as e:  # noqa: BLE001
                fut.set_exception(e)

    def _context(self, headless: bool | None = None):
        """The browser: headless (no window at all) unless a window is needed for the user (a
        robot check, open_window). Sites may ask a headless browser "are you a robot" more often;
        Muarrib never disguises it and never answers the check: it shows a window for the user."""
        if self._ctx is not None:
            return self._ctx
        if self._pw is None:
            ensure_chromium(self.log)
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
        headless = self.headless if headless is None else headless
        args = ["--lang=ar"] + ([] if headless else ["--start-minimized"])
        if UBOL.is_dir():
            args += [f"--disable-extensions-except={UBOL}", f"--load-extension={UBOL}"]
        # channel "chromium" is the full browser: its new headless mode runs extensions (uBlock),
        # which the separate headless shell can't
        extra = {"no_viewport": True} if not headless else {}
        ctx = self._pw.chromium.launch_persistent_context(
            str(self.profile), channel="chromium", headless=headless, args=args, locale="ar", **extra)
        # closed by the user (✕ on the window) or by a crash: forget it, the next call starts anew
        ctx.on("close", lambda *_: self._forget(ctx))
        self._ctx = ctx
        self._headed = not headless
        return self._ctx

    def _forget(self, ctx=None) -> None:
        """The browser is gone: drop it (only if it is still the current one)."""
        if ctx is None or self._ctx is ctx:
            self._ctx = None
            self._headed = False

    def _relaunch(self, headless: bool):
        """Close the browser and start it again with or without a window (same profile: cookies,
        consent and passed checks stay)."""
        if self._ctx is not None:
            try:
                self._ctx.close()
            except Exception:  # noqa: BLE001
                pass
            self._ctx = None
        return self._context(headless)

    def _page(self):
        if self._ctx is not None and not self._showing and self.headless == self._headed:
            # the window the user needed is done with (back to headless), or the setting changed
            self._relaunch(self.headless)
        ctx = self._context()
        pages = [p for p in ctx.pages if not p.url.startswith("chrome-extension://")]
        page = pages[0] if pages else ctx.new_page()
        page.set_default_timeout(UA_TIMEOUT)
        return page

    def _window(self, page, state: str) -> None:
        """Show ("normal") or minimize ("minimized") the browser window."""
        try:
            s = page.context.new_cdp_session(page)
            wid = s.send("Browser.getWindowForTarget")["windowId"]
            s.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": state}})
            if state == "normal":
                page.bring_to_front()
        except Exception:  # noqa: BLE001
            pass

    def _human_check(self, page, is_blocked: Callable, site: str, wait: float = 180):
        """A site asks "are you a robot": show a window for the user to answer, wait for it, then
        go back to headless. Returns the page to go on with (a new one after a relaunch).
        Muarrib never answers these checks itself."""
        if not is_blocked(page):
            return page
        url = page.url
        self._showing = True
        try:
            if not self._headed:  # headless has no window to show: start one on the same page
                page = self._relaunch(False).new_page()
                page.set_default_timeout(UA_TIMEOUT)
                page.goto(url, wait_until="domcontentloaded")
            if is_blocked(page):
                self.notify(f"{site} يطلب التحقق أنك لست روبوتاً: أجب عنه في نافذة متصفح مُعرّب التي ظهرت الآن.")
                self._window(page, "normal")
                end = time.time() + wait
                while is_blocked(page) and time.time() < end:
                    page.wait_for_timeout(1000)
            if is_blocked(page):
                raise RuntimeError(f"لم يكتمل تحقق {site}. جرّب لاحقاً.")
            url = page.url
        finally:
            self._showing = False
        if self.headless:
            page = self._page()  # back to headless, where the check was passed
            page.goto(url, wait_until="domcontentloaded")
        else:
            self._window(page, "minimized")
        return page

    def close(self) -> None:
        def _close():
            if self._ctx is not None:
                self._ctx.close()
                self._ctx = None
            if self._pw is not None:
                self._pw.stop()
                self._pw = None
        if self._thread and self._thread.is_alive():
            try:
                self._run(_close, timeout=30)
                self._q.put((None, (), Future()))
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ tools
    def search(self, query: str, n: int = 6) -> list[dict]:
        """DuckDuckGo results: [{title, url, snippet}]."""
        def _do():
            page = self._page()
            # the main page (the html/lite pages answer a hidden browser with a bot challenge)
            page.goto("https://duckduckgo.com/?ia=web&kl=wt-wt&q=" + quote_plus(query), wait_until="domcontentloaded")
            try:
                page.wait_for_selector("article[data-testid=result], [data-testid=anomaly-modal]", timeout=15_000)
            except Exception:  # noqa: BLE001
                pass
            page = self._human_check(page, lambda p: p.query_selector("[data-testid=anomaly-modal]") is not None,
                              "DuckDuckGo")
            try:
                page.wait_for_selector("article[data-testid=result]", timeout=15_000)
            except Exception:  # noqa: BLE001
                return []
            out = []
            for r in page.query_selector_all("article[data-testid=result]"):
                a = r.query_selector("a[data-testid=result-title-a]")
                if not a:
                    continue
                url = a.get_attribute("href") or ""
                qs = parse_qs(urlparse(url).query)  # a wrapped link: /l/?uddg=<real url>
                url = unquote(qs["uddg"][0]) if "uddg" in qs else url
                if not url.startswith("http") or "duckduckgo.com/y.js" in url:  # ads
                    continue
                sn = r.query_selector("[data-result=snippet]")
                out.append({"title": a.inner_text().strip(), "url": url,
                            "snippet": sn.inner_text().strip() if sn else ""})
                if len(out) >= n:
                    break
            return out
        return self._run(_do)

    def read(self, url: str, limit: int | None = PAGE_CHARS) -> str:
        """The readable text of a page (main content first), cut to PAGE_CHARS."""
        if urlparse(url).scheme not in ("http", "https"):
            return "عنوان غير صالح"
        if ".fandom.com/wiki/" in url:  # wikis show a hidden browser a bot check: use their API
            text = wiki_page(url, limit)
            if text:
                return text

        def _do():
            page = self._page()
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1200)
            text = page.evaluate("""() => {
                const el = document.querySelector('main article, article, main, [role=main], #mw-content-text, .mw-parser-output') || document.body;
                return el.innerText;
            }""")
            text = re.sub(r"\n{3,}", "\n\n", text or "").strip()
            return _cut(text, limit)
        return self._run(_do)

    def google_ai(self, query: str, wait_human: float = 180, limit: int | None = PAGE_CHARS) -> str:
        """Google's AI Mode answer. If Google shows its robot check, the window opens for the user
        to answer it (wait_human seconds); Muarrib never answers it itself."""
        url = "https://www.google.com/search?udm=50&hl=ar&q=" + quote_plus(query)

        def blocked(page) -> bool:
            return "/sorry/" in page.url or page.query_selector("iframe[src*='recaptcha']") is not None

        def _do():
            page = self._page()
            page.goto(url, wait_until="domcontentloaded")
            page = self._human_check(page, blocked, "جوجل", wait_human)
            if "udm=50" not in page.url:  # after the check Google may land elsewhere
                page.goto(url, wait_until="domcontentloaded")
            # the answer streams in: wait until the text stops growing
            last, still = "", 0
            for _ in range(40):
                page.wait_for_timeout(1000)
                cur = page.evaluate("() => (document.querySelector('[role=main]') || document.body).innerText")
                still = still + 1 if cur == last and len(cur) > 200 else 0
                last = cur
                if still >= 3:
                    break
            text = re.sub(r"\n{3,}", "\n\n", last).strip()
            return _cut(text, limit) or "لم يصل رد من جوجل."
        return self._run(_do, timeout=wait_human + 120)

    def open_window(self) -> None:
        """Show the browser to the user (e.g. to accept Google's consent page once). The window
        stays until Muarrib's next search, which goes back to headless (what was accepted stays)."""
        def _do():
            if not self._headed:
                self._relaunch(False)
            ctx = self._ctx
            pages = [p for p in ctx.pages if not p.url.startswith("chrome-extension://")]
            page = pages[0] if pages else ctx.new_page()
            page.goto("https://www.google.com/search?udm=50", wait_until="domcontentloaded")
            self._window(page, "normal")
        self._run(_do)


# ---------------------------------------------------------------------- game wikis
def wiki_page(url: str, limit: int | None = PAGE_CHARS) -> str:
    """The text of a Fandom wiki page through the MediaWiki API (parse -> HTML -> plain text)."""
    u = urlparse(url)
    title = unquote(u.path.split("/wiki/", 1)[1]).replace("+", " ") if "/wiki/" in u.path else ""
    if not title:
        return ""
    try:
        r = requests.get(f"https://{u.netloc}/api.php", params={
            "action": "parse", "page": title, "prop": "text", "format": "json", "redirects": 1,
            "disableeditsection": 1}, timeout=15, headers={"User-Agent": "Muarrib/1.0"})
        html = r.json()["parse"]["text"]["*"]
    except (requests.RequestException, ValueError, KeyError):
        return ""
    html = re.sub(r"(?is)<(script|style|table[^>]*class=\"[^\"]*navbox).*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</tr>", "\n", html)
    text = re.sub(r"<[^>]+>", "", html)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return _cut(f"{title}\n\n{text}", limit)


def wiki_search(game: str, query: str, n: int = 4) -> list[dict]:
    """Search the game's Fandom wiki (MediaWiki API, plain JSON: no browser needed)."""
    slugs = []
    base = re.sub(r"[^a-z0-9 ]", "", game.lower())
    for s in (base.replace(" ", ""), base.replace(" ", "-"), base.split(" ")[0] if base else ""):
        if s and s not in slugs:
            slugs.append(s)
    for slug in slugs:
        api = f"https://{slug}.fandom.com/api.php"
        try:
            r = requests.get(api, params={"action": "query", "list": "search", "srsearch": query,
                                          "srlimit": n, "format": "json"}, timeout=10,
                             headers={"User-Agent": "Muarrib/1.0"})
            if not r.ok or "application/json" not in r.headers.get("content-type", ""):
                continue
            hits = r.json().get("query", {}).get("search", [])
        except (requests.RequestException, ValueError):
            continue
        return [{"title": h["title"], "url": f"https://{slug}.fandom.com/wiki/{quote_plus(h['title'].replace(' ', '_'))}",
                 "snippet": re.sub(r"<[^>]+>", "", h.get("snippet", ""))} for h in hits]
    return []
