"""Unity games with per-language JSON folders (Risk of Rain 2 and others):

    <Game>_Data/StreamingAssets/Language/en/*.json      {"strings": {"TOKEN": "text", ...}}
    <Game>_Data/StreamingAssets/Language/en/language.json  {"language": {"selfname": "English"}}

The game lists every folder there as a language, so we add an "ar" folder beside the official
ones. The files are hand-written JSON (trailing commas etc.), so values are replaced in place in
the original text instead of re-serialising it."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from ..core import arabic
from ..core.translator import Translator

LANG = "ar"  # Arabic; the folder written is the project's target language (lang())


def lang() -> str:
    from ..core import langs
    return langs.current()
SELFNAME = "العربية"
_PAIR_RE = re.compile(r'("(?P<key>[^"\\]+)"\s*:\s*)"(?P<val>(?:[^"\\]|\\.)*)"')
# Keys whose values are asset paths or settings, not text
_SKIP_KEYS = re.compile(r"(_FONT|FONT_|_PATH|_URL|_ICON|_SPRITE)$|^DEFAULT_")


def find_language_root(game_dir: Path) -> Path | None:
    for lang_dir in Path(game_dir).glob("*_Data/StreamingAssets/Language"):
        if (lang_dir / "en").is_dir() and any((lang_dir / "en").glob("*.json")):
            return lang_dir
    return None


def _unescape(s: str) -> str:
    try:
        return json.loads(f'"{s}"')
    except json.JSONDecodeError:
        return s


def _escape(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)[1:-1]


def _is_text(key: str, value: str) -> bool:
    if _SKIP_KEYS.search(key):
        return False
    if "/" in value and " " not in value:  # resource path like TmpFonts/Bombardier/x
        return False
    return True


def collect(src: Path) -> list[str]:
    texts = []
    for f in sorted(src.glob("*.json")):
        if f.name == "language.json":
            continue
        for m in _PAIR_RE.finditer(f.read_text(encoding="utf-8-sig")):
            v = _unescape(m.group("val"))
            if _is_text(m.group("key"), v):
                texts.append(v)
    return texts


def write_language(src: Path, dst: Path, translations: dict[str, str], mode: str) -> int:
    dst.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(src.glob("*.json")):
        if f.name == "language.json":
            continue
        text = f.read_text(encoding="utf-8-sig")

        def repl(m: re.Match) -> str:
            nonlocal n
            v = _unescape(m.group("val"))
            ar = translations.get(v) if _is_text(m.group("key"), v) else None
            if not ar:
                return m.group(0)
            n += 1
            return f'{m.group(1)}"{_escape(arabic.prepare(ar, mode))}"'

        (dst / f.name).write_text(_PAIR_RE.sub(repl, text), encoding="utf-8")
    (dst / "language.json").write_text(json.dumps(
        {"language": {"selfname": arabic.prepare(SELFNAME, mode)}}, ensure_ascii=False, indent=1), encoding="utf-8")
    for icon in src.glob("icon.*"):
        shutil.copy2(icon, dst / icon.name)
    return n


def run(game_dir: Path, translator: Translator, mode: str = "rtl", log=print, progress=None,
        should_stop=None, cache_only: bool = False, export_dir: Path | None = None,
        font_dir: Path | None = None, text_scale: float = 1.0) -> Path | None:
    root = find_language_root(game_dir)
    if not root:
        raise RuntimeError("لم أجد StreamingAssets/Language/en")
    src = root / "en"
    texts = collect(src)
    log(f"وُجد {len(texts)} نص في {src}")
    translations = translator.translate_all(texts, progress, should_stop, cache_only)
    if should_stop and should_stop():
        log("أُوقف التعريب. ما تُرجم محفوظ، وسيُكمل من حيث توقف في المرة القادمة.")
    dst = (Path(export_dir) / lang()) if export_dir else root / lang()
    n = write_language(src, dst, translations, mode)
    install_font_mod(game_dir, font_dir, log, export_dir, text_scale)
    log(f"تُرجم {n} نص")
    log(f"تم! مجلد اللغة: {dst}")
    if export_dir:
        (Path(export_dir) / "اقرأني.txt").write_text(
            f"لتثبيت التعريب: انسخ المجلد {lang()} إلى:\n{root}\n\n"
            f"ثم في ملف config.cfg للعبة غيّر السطر language platform; إلى language {lang()};\n"
            f"(أو افتح الكونسول في اللعبة بـ Ctrl+Alt+` واكتب: language {lang()})\n",
            encoding="utf-8")
    else:
        set_game_language(game_dir, lang(), log)
        log("شغّل اللعبة الآن، ستظهر بالعربية مباشرة (أغلقها قبل التعريب إن كانت مفتوحة).")
    return dst


_LANG_LINE = re.compile(r"^language\s+\S+;\s*$", re.M)


def _steam_app_id(game_dir: Path) -> str | None:
    """The app id from steamapps/appmanifest_<id>.acf whose installdir is this game."""
    steamapps = Path(game_dir).parent.parent
    for acf in steamapps.glob("appmanifest_*.acf"):
        try:
            m = re.search(r'"installdir"\s+"([^"]+)"', acf.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
        if m and m.group(1).lower() == Path(game_dir).name.lower():
            return acf.stem.split("_", 1)[1]
    return None


def _config_files(game_dir: Path) -> list[Path]:
    """Every config.cfg that stores the game's `language` setting: the game's own one and the
    per-user copy Steam keeps in userdata/<user>/<appid>/remote."""
    files = list(Path(game_dir).glob("*_Data/Config/config.cfg"))
    app = _steam_app_id(game_dir)
    if app:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
            files += list(steam.glob(f"userdata/*/{app}/remote/**/config.cfg"))
        except OSError:
            pass
    return [f for f in files if f.is_file()]


def set_game_language(game_dir: Path, lang: str, log=print) -> int:
    """The game follows Steam's language ("language platform") and Steam has no Arabic,
    so write the language straight into the game's config files."""
    n = 0
    for f in _config_files(game_dir):
        text = f.read_text(encoding="utf-8")
        new = _LANG_LINE.sub(f"language {lang};", text) if _LANG_LINE.search(text) \
            else text.rstrip("\n") + f"\nlanguage {lang};\n"
        if new != text:
            bak = f.with_suffix(".cfg.bak")
            if not bak.exists():
                shutil.copy2(f, bak)
            f.write_text(new, encoding="utf-8")
            n += 1
    if n:
        log(f"لغة اللعبة ← {lang} (عُدّل {n} ملف إعدادات)")
    return n


FONT_MOD_ID = "Muarrib_ArabicFont"
FONT_WEIGHT = "Bold"  # thin strokes get lost at game text sizes
TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"
DEFAULT_FONTS = Path(__file__).resolve().parents[2] / "fonts"


def font_mod_supported(game_dir: Path) -> bool:
    """Risk of Rain 2 ships its own mod loader (Managed/ModLoader.dll + a Mods folder)."""
    return any(Path(game_dir).glob("*_Data/Managed/ModLoader.dll"))


# RoR2's ModLoader bug: Mod.FromJsonFile returns null instead of an empty array for an empty
# "dependencies" list, and the loader then crashes on null.Length, so no mod can ever load.
# Replacing the `ble.s` that skips building the array with two `pop`s makes it return [].
# Two more bugs stop any PostLaunch(RoR2Mod) entry from running:
#  - TryLoadAssembly first requires the parameter to be RoR2Mod, then requires it to be Mod.
#    `bne.un.s` (skip-to-throw when count != 1) becomes `beq.s` (0x2E) to the Invoke when count == 1.
#  - PostLaunch passes a 2-element args array to a 1-parameter method: new object[2] -> [1].
_PATCHES = [  # (name, pattern with one group to replace, replacement)
    ("deps", rb"\x02\x03\x04\x28...\x06\x39....\x04\x7b...\x04\x6f...\x0a\x0a"
             rb"\x06\x6f...\x0a\x16(\x31\x65)\x06\x6f...\x0a\x8d", b"\x26\x26"),
    ("param", rb"\x11\x06\x8e\x69\x17(\x33\x1a)\x11\x06\x16\x9a\x6f...\x0a\xd0...\x02", b"\x2e\x47"),
    ("args", rb"\x16\x02\x7b...\x04\xa2\x0a(\x18)\x8d...\x01\x0b\x02\x7b", b"\x17"),
]


def _mod_loader(game_dir: Path) -> Path | None:
    return next(iter(Path(game_dir).glob("*_Data/Managed/ModLoader.dll")), None)


def patch_mod_loader(game_dir: Path, log=print) -> bool:
    dll = _mod_loader(game_dir)
    if not dll:
        return False
    bak = dll.with_name(dll.name + ".bak")
    if not bak.exists():
        shutil.copy2(dll, bak)
    data = bak.read_bytes()  # always patch from the original
    for name, pat, new in _PATCHES:
        m = list(re.finditer(pat, data, re.S))
        if len(m) != 1:
            log(f"الخط: لم أتعرف على نسخة ModLoader.dll ({name})، لن يعمل مود الخط")
            return False
        o = m[0].start(1)
        data = data[:o] + new + data[o + len(new):]
    if dll.read_bytes() != data:
        dll.write_bytes(data)
        log("الخط: أُصلحت أخطاء في محمّل المودات باللعبة (نسخة احتياطية: ModLoader.dll.bak)")
    return True


def unpatch_mod_loader(game_dir: Path) -> None:
    dll = _mod_loader(game_dir)
    if dll and dll.with_name(dll.name + ".bak").exists():
        shutil.move(dll.with_name(dll.name + ".bak"), dll)


def install_font_mod(game_dir: Path, font_dir: Path | None, log, export_dir: Path | None = None,
                     text_scale: float = 1.0) -> Path | None:
    """Install tools/ror2_font/MuarribArabicFont.dll as a game mod that adds an Arabic fallback font."""
    from ..core import fontmerge
    from .unreal import pick_by_weight
    dll = TOOLS_DIR / "ror2_font" / "MuarribArabicFont.dll"
    if not dll.exists() or not font_mod_supported(game_dir):
        log("الخط: هذه اللعبة لا تدعم مود الخط بعد، ستظهر الحروف العربية فقط إن كان خط اللعبة يحتويها")
        return None
    src_dir = Path(font_dir) if font_dir else DEFAULT_FONTS
    fonts = fontmerge.arabic_fonts(src_dir)
    font = pick_by_weight(FONT_WEIGHT, fonts) if fonts else Path(r"C:\Windows\Fonts\arial.ttf")
    mods = (Path(export_dir) / "Mods") if export_dir else Path(game_dir) / "Mods"
    folder = mods / FONT_MOD_ID
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(dll, folder / dll.name)
    n = fontmerge.add_presentation_forms(font, folder / "font.ttf")
    fontmerge.scale_glyphs(folder / "font.ttf", folder / "font.ttf", text_scale)
    (folder / "metadata.json").write_text(json.dumps({
        # The loader checks enabled_mods.txt against this name, so it must equal the id
        "name": FONT_MOD_ID, "version": "1.0.0", "author": "Muarrib",
        "postLaunchAssemblyPath": "/" + dll.name, "dependencies": []}, indent=2), encoding="utf-8")
    # The game loads only mods listed in enabled_mods.txt
    enabled = mods / "enabled_mods.txt"
    ids = [l.strip() for l in enabled.read_text(encoding="utf-8").splitlines() if l.strip()] if enabled.exists() else []
    if FONT_MOD_ID not in ids:
        enabled.write_text("\n".join(ids + [FONT_MOD_ID]) + "\n", encoding="utf-8")
    if not export_dir:
        patch_mod_loader(game_dir, log)
    log(f"الخط: {font.name} (أُضيف {n} شكلاً للحروف) ← {folder}")
    return folder


def remove(game_dir: Path) -> bool:
    removed = False
    root = find_language_root(game_dir)
    if root and (root / lang()).exists():
        shutil.rmtree(root / lang())
        removed = True
    set_game_language(game_dir, "platform", lambda m: None)
    folder = Path(game_dir) / "Mods" / FONT_MOD_ID
    if folder.exists():
        shutil.rmtree(folder)
        enabled = Path(game_dir) / "Mods" / "enabled_mods.txt"
        if enabled.exists():
            ids = [l.strip() for l in enabled.read_text(encoding="utf-8").splitlines()
                   if l.strip() and l.strip() != FONT_MOD_ID]
            enabled.write_text("\n".join(ids) + ("\n" if ids else ""), encoding="utf-8")
        removed = True
    unpatch_mod_loader(game_dir)
    return removed
