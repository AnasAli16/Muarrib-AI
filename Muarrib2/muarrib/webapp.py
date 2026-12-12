"""Muarrib's main window: a native window (Edge WebView2 via pywebview) showing web/index.html.
The page calls Api methods through window.pywebview.api; Service events are pushed to the page."""
from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path

import webview

from .service import APP_DIR, Service

WEB = Path(__file__).resolve().parent / "web"


class Api:
    """Everything the page can call. Service methods are forwarded; dialogs live here."""

    def __init__(self, service: Service):
        self._s = service
        self._window = None

    def __getattr__(self, name):  # forward to Service (public methods only)
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._s, name)

    def pick_folder(self) -> str:
        r = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        return r[0] if r else ""

    def pick_file(self, types: str = "") -> str:
        ft = (types,) if types else ()
        r = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=ft)
        return r[0] if r else ""

    def pick_save(self, name: str) -> str:
        r = self._window.create_file_dialog(webview.SAVE_DIALOG, save_filename=name,
                                            file_types=("Program (*.exe)",))
        if not r:
            return ""
        return r if isinstance(r, str) else r[0]

    def pick_save_as(self, name: str, types: str = "") -> str:
        ft = (types,) if types else ()
        r = self._window.create_file_dialog(webview.SAVE_DIALOG, save_filename=name, file_types=ft)
        if not r:
            return ""
        return r if isinstance(r, str) else r[0]


# pywebview only exposes attributes it can see on the object, so give Api explicit methods
for _name in dir(Service):
    if not _name.startswith("_") and callable(getattr(Service, _name)) and not hasattr(Api, _name):
        setattr(Api, _name, (lambda n: lambda self, *a: getattr(self._s, n)(*a))(_name))


def _pump(service: Service, window) -> None:
    """Send service events to the page, a few at a time so long logs don't flood it."""
    while True:
        batch = [service.events.get()]
        time.sleep(0.05)
        while not service.events.empty() and len(batch) < 200:
            batch.append(service.events.get_nowait())
        try:
            window.evaluate_js(f"window.muarribEvents && window.muarribEvents({json.dumps(batch, ensure_ascii=False)})")
        except Exception:
            pass


def _fonts() -> None:
    dst = WEB / "fonts"
    dst.mkdir(exist_ok=True)
    for name in ("Changa_Regular.ttf", "Changa_Bold.ttf", "Changa_SemiBold.ttf"):
        src = APP_DIR / "fonts" / name
        if src.exists() and not (dst / name).exists():
            shutil.copy2(src, dst / name)


def _system_dark() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return True


def main():
    _fonts()
    service = Service()
    api = Api(service)
    theme = service.cfg.get("theme", "system")
    if theme == "system":
        theme = "dark" if _system_dark() else "light"
    window = webview.create_window("مُعرّب", str(WEB / "index.html"), js_api=api,
                                   width=1240, height=820, min_size=(980, 640),
                                   background_color="#0c0e14" if theme == "dark" else "#f3f5f9",
                                   text_select=True)  # pywebview blocks selecting/copying text by default
    api._window = window
    window.events.loaded += lambda: threading.Thread(target=_pump, args=(service, window), daemon=True).start()
    webview.start(gui="edgechromium", debug=False)
    if service.server:
        service.server.stop()
        service.server = None
    service._lm_release()  # a model Muarrib loaded goes away with the app
    service.browser_close()


if __name__ == "__main__":
    main()
