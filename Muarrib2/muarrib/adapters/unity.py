"""Unity: live, in-game translation.

BepInEx loads XUnity.AutoTranslator into the game. XUnity catches every text the game shows
and asks a translation endpoint for it. We point its CustomTranslate endpoint at Muarrib's
local HTTP server, so the game gets our translator (Claude/Google), glossary, cache and
Arabic shaping. Translations XUnity receives are also stored in its own text files, so the
game keeps working afterwards without Muarrib running.
"""
from __future__ import annotations

import configparser
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..core import arabic
from ..core.translator import Translator, should_translate

DEFAULT_PORT = 5057


class TranslationServer:
    """GET /translate?from=en&to=ar&text=... -> plain-text Arabic (what XUnity's CustomTranslate expects)."""

    def __init__(self, translator: Translator, mode: str = "full", port: int = DEFAULT_PORT, log=print):
        self.translator, self.mode, self.port, self.log = translator, mode, port, log
        self._httpd: ThreadingHTTPServer | None = None
        self._lock = threading.Lock()  # one provider call at a time keeps rate limits sane

    def start(self) -> None:
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                q = parse_qs(urlparse(self.path).query)
                text = q.get("text", [""])[0]
                try:
                    with server._lock:
                        got = server.translator.translate_all([text])
                    if text not in got and should_translate(text):
                        # The model failed: an error lets XUnity retry later. Answering 200 with the
                        # English text would make XUnity save it as the "translation" for good.
                        raise RuntimeError("لم تُترجم بعد، أعد المحاولة لاحقاً")
                    ar = got.get(text, text)
                    out = arabic.prepare(ar, server.mode) if ar != text else text
                    server.log(f"{text[:60]!r} -> {ar[:60]!r}")
                    body, code = out.encode("utf-8"), 200
                except Exception as e:  # report to XUnity so it can retry later
                    server.log(f"خطأ: {e}")
                    body, code = str(e).encode("utf-8"), 500
                self.send_response(code)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
        self.log(f"خادم الترجمة يعمل على http://127.0.0.1:{self.port}/translate")

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()  # free the port, so the server can start again right away
            self._httpd = None
            self.log("أُوقف خادم الترجمة.")


def install_package(game_dir: Path, package_zip: Path, log=print) -> None:
    """Unzip a BepInEx (+XUnity) package into the game folder. The user supplies the zip
    that matches the game (Mono vs IL2CPP, x64 vs x86)."""
    with zipfile.ZipFile(package_zip) as z:
        for member in z.namelist():
            target = (game_dir / member).resolve()
            if not str(target).startswith(str(game_dir.resolve())):
                raise RuntimeError(f"مسار غير آمن داخل الملف المضغوط: {member}")
        z.extractall(game_dir)
    log(f"تم فك {package_zip.name} داخل مجلد اللعبة")


def configure_xunity(game_dir: Path, port: int = DEFAULT_PORT, font: str = "", source_lang: str = "en",
                     log=print) -> Path:
    # Default: no font swap. Muarrib puts Arabic letters into the game's own fonts instead
    # (unity_fonts.patch), since old Unity versions don't see fonts installed per user.
    if font in ("Arial", "Muarrib Arabic"):
        font = ""
    cfg_path = game_dir / "BepInEx" / "config" / "AutoTranslatorConfig.ini"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str  # keep XUnity's key casing
    if cfg_path.exists():
        cfg.read(cfg_path, encoding="utf-8-sig")
    for sec in ("Service", "General", "Custom", "Behaviour"):
        if not cfg.has_section(sec):
            cfg.add_section(sec)
    cfg["Service"]["Endpoint"] = "CustomTranslate"
    cfg["Service"]["FallbackEndpoint"] = ""
    from ..core import langs
    cfg["General"]["Language"] = langs.current()
    cfg["General"]["FromLanguage"] = source_lang
    cfg["Custom"]["Url"] = f"http://127.0.0.1:{port}/translate"
    # Shaping happens in Muarrib, so XUnity must not reverse text a second time
    cfg["Behaviour"]["ForceSplitTextAfterCharacters"] = "0"
    cfg["Behaviour"]["MaxCharactersPerTranslation"] = "1000"
    cfg["Behaviour"]["OverrideFont"] = font
    # XUnity only understands "Key=Value": with spaces around "=" it ignores our settings and
    # appends its defaults (Google, ja -> en) below them
    with open(cfg_path, "w", encoding="utf-8") as fh:
        cfg.write(fh, space_around_delimiters=False)
    log(f"تم ضبط XUnity: {cfg_path}")
    return cfg_path


TOOLS_TMP = Path(__file__).resolve().parents[2] / "tools" / "unity_tmp"
TMP_CONFIG = Path("BepInEx") / "config" / "muarrib.tmp.arabic.cfg"


def write_display_config(game_dir: Path, opts: dict) -> Path:
    """MuarribTMP's settings from the «font and display» page (read when the game starts)."""
    def b(k: str) -> str:
        return "true" if opts.get(k, True) else "false"
    out = Path(game_dir) / TMP_CONFIG
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("## Written by Muarrib («font and display» page)\n\n[Display]\n\n"
                   f"FlipWrappedLines = {b('flip_lines')}\n"
                   f"MirrorParagraphAlignment = {b('mirror_paragraphs')}\n"
                   f"MirrorRows = {b('mirror_rows')}\n"
                   f"FitInside = {b('fit_inside')}\n", encoding="utf-8")
    return out
TRANSLATION_FILE = "_Muarrib.txt"


def _xunity_escape(s: str) -> str:
    """XUnity's file format: one "source=translation" per line, so = and line breaks are escaped."""
    return s.replace("\\", "\\\\").replace("=", "\\=").replace("\r", "\\r").replace("\n", "\\n")


def write_translations(game_dir: Path, translations: dict[str, str], mode: str = "rtl", log=print) -> int:
    """Write {English: Arabic} as an XUnity text translation file, so the game shows Arabic
    straight away without asking the translation server."""
    from ..core import langs
    out = game_dir / "BepInEx" / "Translation" / langs.current() / "Text" / TRANSLATION_FILE
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for src, ar in translations.items():
        if not src.strip() or ar == src:
            continue
        lines.append(f"{_xunity_escape(src)}={_xunity_escape(arabic.prepare(ar, mode))}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"كُتب ملف الترجمة ({len(lines)} سطراً): {out}")
    return len(lines)


def install_tmp_plugin(game_dir: Path, log=print, atlas_dir: Path | None = None) -> bool:
    """Copy the MuarribTMP plugin (Arabic TMP fallback font + right-to-left layout) into BepInEx.
    atlas_dir: this game's own atlas (its chosen font and text size) instead of Muarrib's Changa one."""
    if not (TOOLS_TMP / "MuarribTMP.dll").is_file():
        log("ملف MuarribTMP.dll غير موجود في tools/unity_tmp")
        return False
    import shutil
    dst = game_dir / "BepInEx" / "plugins" / "MuarribTMP"
    dst.mkdir(parents=True, exist_ok=True)
    for f in TOOLS_TMP.iterdir():
        if f.is_file():
            shutil.copy2(f, dst / f.name)
    if atlas_dir:
        from ..core import tmpfont
        for name in tmpfont.FILES:
            shutil.copy2(Path(atlas_dir) / name, dst / name)
    log("ثُبّتت إضافة الخط العربي لـ TextMeshPro")
    return True
