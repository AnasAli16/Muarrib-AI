"""Unity games localized with I2 Localization: write the Arabic straight into the game's own
language table, so no live translation is needed.

I2 keeps every text in one asset (LanguageSourceAsset, usually named "I2Languages", often in
resources.assets): mSource.mTerms is a list of TermData {Term, TermType, [Description],
Languages[], Flags bytes, [Languages_Touch[]]}, and mSource.mLanguages lists {Name, Code, Flags},
one per column of Languages[]. The fields around them change between I2 versions (Neva has two
fields before mTerms that the type-tree generator leaves out), so this reader finds mTerms
itself and only accepts a layout that reads the whole term list and a valid language list.
Writing replaces the English column's strings in place; every other byte is copied as it was.
"""
from __future__ import annotations

import mmap
import struct
from pathlib import Path

from ..core import arabic, integrity

BAK = integrity.BAK
DEFAULT_NAME = b"I2Languages"
HEADER = 12 + 4 + 12  # PPtr<GameObject>, m_Enabled (+align), PPtr<MonoScript>


class BadLayout(Exception):
    pass


class _R:
    def __init__(self, b: bytes, p: int = 0):
        self.b, self.p = b, p

    def i32(self) -> int:
        if self.p + 4 > len(self.b):
            raise BadLayout("end of data")
        v = struct.unpack_from("<i", self.b, self.p)[0]
        self.p += 4
        return v

    def count(self, limit: int = 1_000_000) -> int:
        n = self.i32()
        if not 0 <= n <= limit:
            raise BadLayout(f"bad count {n}")
        return n

    def align(self):
        self.p = (self.p + 3) & ~3

    def string(self) -> tuple[int, int, str]:
        start = self.p
        n = self.count(50_000_000)
        if self.p + n > len(self.b):
            raise BadLayout("string past end")
        try:
            v = self.b[self.p:self.p + n].decode("utf-8")
        except UnicodeDecodeError as e:
            raise BadLayout("not utf-8") from e
        self.p += n
        self.align()
        return start, self.p, v


class Table:
    """A parsed I2 language source: where each term's strings are, and the language list."""

    def __init__(self, raw: bytes):
        self.raw = raw
        self.name = ""
        self.terms: list[tuple[str, list[tuple[int, int, str]]]] = []
        self.languages: list[tuple[str, str]] = []
        self._parse()

    def _parse(self):
        r = _R(self.raw, HEADER)
        _, _, self.name = r.string()
        r.p += 4  # UserAgreesToHaveItOnTheScene, ...InsideThePluginsFolder, GoogleLiveSyncIsUptoDate (+align)
        errors = []
        for extra in range(0, 5):  # fields some I2 versions put before mTerms
            for variant in ((False, True), (False, False), (True, True), (True, False)):
                try:
                    self._try(r.p + 4 * extra, *variant)
                    return
                except BadLayout as e:
                    errors.append(str(e))
        raise BadLayout("لم أتعرف على بنية جدول I2: " + "; ".join(errors[-3:]))

    def _try(self, start: int, has_desc: bool, has_touch: bool):
        r = _R(self.raw, start)
        n = r.count(500_000)
        if n == 0:
            raise BadLayout("no terms")
        terms, width = [], None
        for _ in range(n):
            _, _, term = r.string()
            ttype = r.i32()
            if not 0 <= ttype <= 64:
                raise BadLayout("bad term type")
            if has_desc:
                r.string()
            cols = [r.string() for _ in range(r.count(1000))]
            if width is None:
                width = len(cols)
            elif len(cols) != width:
                raise BadLayout("columns differ")
            nflags = r.count(1000)
            r.p += nflags
            r.align()
            if has_touch:
                for _ in range(r.count(1000)):
                    r.string()
            terms.append((term, cols))
        r.p += 4 + 4  # CaseInsensitiveTerms (+align), OnMissingTranslation
        r.string()  # mTerm_AppName
        langs = []
        for _ in range(r.count(1000)):
            _, _, name = r.string()
            _, _, code = r.string()
            r.p += 4  # Flags (+align)
            langs.append((name, code))
        if len(langs) != width or not all(n.isprintable() for n, _ in langs):
            raise BadLayout("languages don't match the columns")
        self.terms, self.languages = terms, langs

    def column(self, code: str = "en") -> int:
        """The column of a language by its code (en, en-US...) or name (English)."""
        code = code.lower()
        for i, (name, c) in enumerate(self.languages):
            if c.lower() == code or c.lower().startswith(code + "-") or name.lower() == {"en": "english"}.get(code, code):
                return i
        raise BadLayout(f"اللغة {code} غير موجودة في جدول I2 ({', '.join(n for n, _ in self.languages)})")

    def texts(self, col: int) -> list[str]:
        return [cols[col][2] for _, cols in self.terms if cols[col][2].strip()]

    def rebuilt(self, col: int, translations: dict[str, str]) -> tuple[bytes, int]:
        out, pos, n = bytearray(), 0, 0
        for _, cols in self.terms:
            start, end, text = cols[col]
            ar = translations.get(text)
            if not ar or ar == text:
                continue
            b = ar.encode("utf-8")
            out += self.raw[pos:start] + struct.pack("<i", len(b)) + b + bytes(-len(b) % 4)
            pos, n = end, n + 1
        out += self.raw[pos:]
        return bytes(out), n


# ------------------------------------------------------------------ finding the asset
def _data_dir(root: Path) -> Path | None:
    return next((p for p in Path(root).glob("*_Data") if p.is_dir()), None)


MAX_SCAN = 300 * 1024 * 1024  # I2's table sits in a Resources/shared file, not in huge scene files


def _candidates(data: Path) -> list[Path]:
    first = [data / "resources.assets", data / "globalgamemanagers.assets"]
    rest = sorted(data.glob("sharedassets*.assets"), key=lambda p: (len(p.name), p.name))
    return [p for p in first + rest if p.is_file() and p.stat().st_size <= MAX_SCAN]


_found: dict[tuple[str, float], Path | None] = {}


def _contains(path: Path, needle: bytes) -> bool:
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            return m.find(needle) >= 0
    except (OSError, ValueError):
        return False


def find(root: Path) -> Path | None:
    """The asset file holding the game's I2 language source (its original, for reading)."""
    data = _data_dir(root)
    if not data:
        return None
    key = (str(data), data.stat().st_mtime)
    if key not in _found:
        _found[key] = None
        for f in _candidates(data):
            bak = f.with_name(f.name + BAK)
            if _contains(bak if bak.is_file() else f, DEFAULT_NAME):
                _found[key] = f
                break
    return _found[key]


def _load(f: Path):
    """(env, object, Table) from the untouched original of f."""
    import UnityPy
    bak = f.with_name(f.name + BAK)
    env = UnityPy.load((bak if bak.is_file() else f).read_bytes())  # from memory: no file left open
    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        try:
            if o.peek_name() != DEFAULT_NAME.decode():
                continue
        except Exception:
            continue
        return env, o, Table(o.get_raw_data())
    raise BadLayout(f"لم أجد I2Languages في {f.name}")


def collect(root: Path, source_lang: str = "en") -> list[str]:
    f = find(root)
    if not f:
        return []
    _env, _o, t = _load(f)
    return t.texts(t.column(source_lang))


def write(root: Path, translations: dict[str, str], mode: str, source_lang: str = "en", log=print) -> int:
    """Put the Arabic into the source language's column (the player keeps that language selected)."""
    f = find(root)
    if not f:
        raise BadLayout("لم أجد جدول I2 في ملفات اللعبة")
    integrity.refresh_backup(f)  # also takes a game update's new file as the original
    env, o, t = _load(f)
    col = t.column(source_lang)
    prepared = {s: arabic.prepare(a, mode) for s, a in translations.items() if a and a != s}
    raw, n = t.rebuilt(col, prepared)
    Table(raw)  # the result must still read as a valid table
    o.set_raw_data(raw)
    f.write_bytes(env.file.save())
    integrity.record(f)
    log(f"كُتبت {n} ترجمة داخل جدول I2 ({f.name}، عمود {t.languages[col][0]})")
    return n


def run(root: Path, translator, mode: str = "rtl", log=print, progress=None, should_stop=None,
        cache_only: bool = False, source_lang: str = "en") -> int:
    texts = collect(root, source_lang)
    log(f"نصوص جدول I2: {len(texts)}")
    tr = translator.translate_all(texts, progress, should_stop, cache_only)
    log(f"تُرجم {len(tr)} من {len(set(texts))}")
    return write(root, tr, mode, source_lang, log)
