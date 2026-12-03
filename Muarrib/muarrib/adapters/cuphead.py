"""Cuphead (Unity 2017, TextMeshPro): translate every line ahead of time.

All of the game's text lives in one ScriptableObject, "LocalizationAsset" in resources.assets
(class Localization: a list of TranslationElement, each with Translation[] per language).
We read the English texts from it, translate them in one batch and write them as an XUnity
translation file, so XUnity swaps text instantly in-game with no translation server running.
Arabic glyphs and right-to-left layout come from the MuarribTMP plugin (see unity.install_tmp_plugin).
"""
from __future__ import annotations

import struct
from pathlib import Path

from ..core.translator import Translator
from . import unity, unity_fonts


class _R:
    def __init__(self, b: bytes):
        self.b, self.p = b, 0

    def i32(self):
        v = struct.unpack_from("<i", self.b, self.p)[0]
        self.p += 4
        return v

    def skip(self, n):
        self.p += n

    def align(self):
        self.p = (self.p + 3) & ~3

    def boolean(self):
        self.p += 1
        self.align()

    def string(self):
        n = self.i32()
        v = self.b[self.p:self.p + n].decode("utf-8")
        self.p += n
        self.align()
        return v

    def pptr(self):
        self.p += 12


def _translation(r: _R) -> str:
    r.boolean()                  # hasImage
    text = r.string()
    r.skip(20)                   # CategoryLanguageFont: fontSize, fontType, fontAssetSize, tmpFontType, charSpacing
    r.pptr()                     # image
    r.string()
    r.string()                   # spriteAtlasName, spriteAtlasImageName
    return text


# Words the game builds in code rather than reading from LocalizationAsset
EXTRA_TEXTS = ["MAIN"]


def is_cuphead(game_dir: Path) -> bool:
    return (game_dir / "Cuphead_Data" / "resources.assets").is_file()


RESOURCES = Path("Cuphead_Data") / "resources.assets"
BAK = ".muarrib.bak"


def _load(game_dir: Path, original: bool = False):
    """(env, LocalizationAsset object). original=True reads the untouched backup if there is one."""
    import UnityPy
    f = game_dir / RESOURCES
    bak = f.with_name(f.name + BAK)
    env = UnityPy.load(str(bak if original and bak.exists() else f))
    for o in env.objects:
        if o.type.name == "MonoBehaviour" and o.peek_name() == "LocalizationAsset":
            return env, o
    raise RuntimeError("لم يُعثر على LocalizationAsset في resources.assets")


def _english_slots(raw: bytes) -> list[tuple[int, int, str]]:
    """(start, end, text) byte spans of the English text of every entry variant."""
    r = _R(raw)
    r.pptr(); r.boolean(); r.pptr(); r.string()  # MonoBehaviour header: GameObject, enabled, script, name
    slots = []
    for _ in range(r.i32()):
        r.skip(8)                # m_ID, m_Depth
        r.string()               # key
        r.skip(4)                # category
        r.string()               # description
        for _variant in range(3):
            n = r.i32()
            for i in range(n):
                r.boolean()      # hasImage
                start = r.p
                text = r.string()
                end = r.p
                r.skip(20); r.pptr(); r.string(); r.string()
                if i == 0 and text.strip():
                    slots.append((start, end, text))
        r.skip(2)                # enabled, multiplayerLock
        r.align()
    return slots


def collect(game_dir: Path) -> list[str]:
    """English texts of every localization entry (plain, Cuphead and Mugman variants)."""
    _env, o = _load(game_dir, original=True)
    return list(dict.fromkeys(t for _, _, t in _english_slots(o.get_raw_data())))


def write_localization(game_dir: Path, translations: dict[str, str], mode: str, log=print) -> int:
    """Put the Arabic into the English slots of LocalizationAsset. The game then runs its own text
    effects (hand-drawn letter variants, spacing tags) on Arabic, which no lookup could match."""
    from ..core import arabic
    from ..core import integrity
    f = game_dir / RESOURCES
    integrity.refresh_backup(f)  # also takes a game update's new file as the original
    env, o = _load(game_dir, original=True)
    raw = o.get_raw_data()
    out, pos, n = bytearray(), 0, 0
    for start, end, text in _english_slots(raw):
        ar = translations.get(text)
        if not ar or ar == text:
            continue
        b = arabic.prepare(ar, mode).encode("utf-8")
        out += raw[pos:start] + struct.pack("<i", len(b)) + b + bytes(-len(b) % 4)
        pos, n = end, n + 1
    out += raw[pos:]
    o.set_raw_data(bytes(out))
    f.write_bytes(env.file.save())
    integrity.record(f)
    log(f"كُتبت {n} ترجمة داخل ملف نصوص اللعبة")
    return n


def run(game_dir: Path, translator: Translator, mode: str = "rtl", log=print, progress=None,
        should_stop=None, cache_only: bool = False, font: Path | None = None,
        atlas_dir: Path | None = None, size: float = 1.0) -> int:
    """font: the game's chosen font; atlas_dir: its TextMeshPro atlas; size: the user's text size."""
    texts = collect(game_dir) + EXTRA_TEXTS
    log(f"عدد نصوص Cuphead: {len(texts)}")
    translations = translator.translate_all(texts, progress, should_stop, cache_only)
    log(f"تُرجم {len(translations)} from {len(texts)}".replace("from", "من"))
    # Some entries are stored with a literal "\n" and ";" for the apostrophe; the game shows them
    # with a real line break and "'", and that shown text is what XUnity looks up
    nl = "\\n"
    for src, ar in list(translations.items()):
        if nl in src or ";" in src:
            shown = src.replace(nl, "\n").replace(";", "'")
            translations.setdefault(shown, ar.replace(nl, "\n"))
    write_localization(game_dir, translations, mode, log)
    n = unity.write_translations(game_dir, translations, mode, log)
    unity.install_tmp_plugin(game_dir, log, atlas_dir)
    unity_fonts.patch(game_dir, unity_fonts.arabic_ttf(font) if font else None, log=log, size=size)
    return n
