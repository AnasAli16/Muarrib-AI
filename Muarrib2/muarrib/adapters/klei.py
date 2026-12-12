"""Klei games (Oxygen Not Included, ...): official .po translation mods.

The game ships every English string in StreamingAssets/strings/strings_template.pot. A translation
mod is a folder holding strings.po.

ONI has unfinished built-in Arabic ("Language: ar"): it swaps some letters (ت shows as ث) and
reverses English words and every number inserted at runtime (100 kg -> "GK 001"). So we leave the
language unset (left-to-right, no game-side processing), ask only for its bundled Arabic font with
the "Font:" header, and ship text Muarrib already shaped and put in visual order (mode "full")."""
from __future__ import annotations

import re
from pathlib import Path

from ..core import arabic
from ..core.translator import Translator

MOD_ID = "Muarrib_Arabic"
FONT_MOD_ID = "Muarrib_ArabicFont"
TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"
DEFAULT_FONTS = Path(__file__).resolve().parents[2] / "fonts"
ARABIC_FONT = "NotoNaskhArabic-Regular"  # a TextMeshPro font asset the game ships


def find_template(game_dir: Path) -> Path | None:
    hits = list(Path(game_dir).glob("*_Data/StreamingAssets/strings/strings_template.pot"))
    return hits[0] if hits else None


def documents_dir() -> Path:
    """The real Documents folder (it may be redirected, e.g. to OneDrive)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            import os
            return Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
    except Exception:
        return Path.home() / "Documents"


def mods_root(game_dir: Path) -> Path:
    exe = next(Path(game_dir).glob("*_Data")).name[:-len("_Data")]
    return documents_dir() / "Klei" / exe / "mods" / "Local"


def mod_dir(game_dir: Path, export_dir: Path | None = None) -> Path:
    return (Path(export_dir) if export_dir else mods_root(game_dir)) / MOD_ID


# --------------------------------------------------------------------------- PO read/write
_PO_ESC = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


def _unquote(s: str) -> str:
    return re.sub(r'\\(.)', lambda m: _PO_ESC.get(m.group(1), "\\" + m.group(1)), s)


def _quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r") + '"'


def parse_po(text: str) -> list[dict]:
    """Entries as {ctxt, id, comment}. Handles multi-line "..." continuations."""
    entries, cur, field = [], {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            if cur.get("id") is not None:
                entries.append(cur)
            cur, field = {}, None
            continue
        if line.startswith("#."):
            cur["comment"] = line[2:].strip()
            continue
        if line.startswith("#"):
            continue
        m = re.match(r'(msgctxt|msgid|msgstr)\s+"(.*)"$', line)
        if m:
            field = {"msgctxt": "ctxt", "msgid": "id", "msgstr": "str"}[m.group(1)]
            cur[field] = _unquote(m.group(2))
        elif line.startswith('"') and field:
            cur[field] += _unquote(line[1:-1])
    if cur.get("id") is not None:
        entries.append(cur)
    return [e for e in entries if e["id"]]  # drop the header entry


def write_po(entries: list[dict], translations: dict[str, str], mode: str, path: Path) -> int:
    out = ['msgid ""', 'msgstr ""', '"Application: Oxygen Not Included\\n"', '"POT Version: 2.0\\n"',
           f'"Font: {ARABIC_FONT}\\n"','"Content-Type: text/plain; charset=UTF-8\\n"', ""]
    n = 0
    for e in entries:
        ar = translations.get(e["id"])
        if not ar:
            continue  # untranslated lines fall back to English in-game
        if e.get("comment"):
            out.append(f"#. {e['comment']}")
        if e.get("ctxt") is not None:
            out.append(f"msgctxt {_quote(e['ctxt'])}")
        out.append(f"msgid {_quote(e['id'])}")
        out.append(f"msgstr {_quote(arabic.prepare(ar, mode))}")
        out.append("")
        n += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return n


def write_mod_yaml(folder: Path) -> None:
    (folder / "mod.yaml").write_text(
        'title: "Arabic - العربية (Muarrib)"\n'
        'description: "Arabic translation made with Muarrib. تعريب كامل للعبة."\n'
        f'staticID: "{MOD_ID}"\n', encoding="utf-8")


# --------------------------------------------------------------------------- pipeline
def run(game_dir: Path, translator: Translator, mode: str = "full", log=print, progress=None,
        should_stop=None, cache_only: bool = False, font_dir: Path | None = None,
        export_dir: Path | None = None, text_scale: float = 1.0) -> Path | None:
    """export_dir: write the mod folders there instead of installing them into the game's mods.
    text_scale: the user's Arabic text size (the font mod's letters are scaled by it)."""
    pot = find_template(game_dir)
    if not pot:
        raise RuntimeError("لم أجد strings_template.pot داخل StreamingAssets/strings")
    entries = parse_po(pot.read_text(encoding="utf-8-sig"))
    log(f"وُجد {len(entries)} نص في {pot.name}")
    translations = translator.translate_all([e["id"] for e in entries], progress, should_stop, cache_only)
    if should_stop and should_stop():
        log("أُوقف التعريب. ما تُرجم محفوظ، وسيُكمل من حيث توقف في المرة القادمة.")
    folder = mod_dir(game_dir, export_dir)
    n = write_po(entries, translations, mode, folder / "strings.po")
    write_mod_yaml(folder)
    font_mod = install_font_mod(game_dir, font_dir, log, export_dir, text_scale)
    log(f"تُرجم {n} من {len(entries)} نص")
    log(f"تم! مود التعريب: {folder}")
    if export_dir:
        (Path(export_dir) / "اقرأني.txt").write_text(
            "لتثبيت التعريب: انسخ المجلدين " + MOD_ID + " و " + FONT_MOD_ID + " إلى:\n"
            f"{mods_root(game_dir)}\n\n"
            "ثم في اللعبة: Translations ← اختر العربية، و Mods ← فعّل Arabic Font.\n",
            encoding="utf-8")
        return folder
    log("في اللعبة: القائمة الرئيسية ← Translations (الترجمات) ← اختر «Arabic - العربية» ثم أعد تشغيل اللعبة.")
    if font_mod:
        log("وللخط: القائمة الرئيسية ← Mods ← فعّل «Arabic Font (Muarrib)» ثم أعد تشغيل اللعبة.")
    return folder


def font_mod_dir(game_dir: Path, export_dir: Path | None = None) -> Path:
    return mod_dir(game_dir, export_dir).parent / FONT_MOD_ID


def install_font_mod(game_dir: Path, font_dir: Path | None, log, export_dir: Path | None = None,
                     text_scale: float = 1.0) -> Path | None:
    """Install the code mod (tools/oni_font/MuarribArabicFont.dll) that swaps the game's Arabic font
    for the user's font (Regular weight from font_dir, Muarrib/fonts by default)."""
    from ..core import fontmerge
    from .unreal import pick_by_weight
    dll = TOOLS_DIR / "oni_font" / "MuarribArabicFont.dll"
    src_dir = Path(font_dir) if font_dir else DEFAULT_FONTS
    fonts = fontmerge.arabic_fonts(src_dir)
    if not dll.exists() or not fonts:
        log("الخط: سيُستخدم خط اللعبة العربي (لا يوجد خط في مجلد الخطوط)")
        return None
    font = pick_by_weight("Regular", fonts)
    folder = font_mod_dir(game_dir, export_dir)
    folder.mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copy2(dll, folder / dll.name)
    n = fontmerge.add_presentation_forms(font, folder / "font.ttf")
    fontmerge.scale_glyphs(folder / "font.ttf", folder / "font.ttf", text_scale)
    (folder / "mod.yaml").write_text(
        'title: "Arabic Font (Muarrib)"\n'
        f'description: "Replaces the Arabic font with {font.stem}. Made with Muarrib."\n'
        f'staticID: "{FONT_MOD_ID}"\n', encoding="utf-8")
    (folder / "mod_info.yaml").write_text(
        "minimumSupportedBuild: 0\nversion: 1.0.0\nAPIVersion: 2\n", encoding="utf-8")
    log(f"الخط: {font.name} (أُضيف {n} شكلاً للحروف) ← {folder}")
    return folder


def remove_mod(game_dir: Path) -> bool:
    import shutil
    removed = False
    for folder in (mod_dir(game_dir), font_mod_dir(game_dir)):
        if folder.exists():
            shutil.rmtree(folder)
            removed = True
    return removed
