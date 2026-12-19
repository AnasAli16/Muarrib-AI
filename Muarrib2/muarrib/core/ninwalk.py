"""Nintendo game files, any console: find the texts and fonts inside archives (nested, compressed),
put the Arabic in, and rebuild the archives around them.

An item is (kind, chain, bytes): kind "msbt" / "bmg" (texts) or "bffnt" / "nftr" / "ctrfont" (fonts); chain the
file's path, then the names inside each archive. Compression: Yaz0, zstd (with the game's
dictionaries), LZ10/LZ11. Archives: SARC, U8, RARC, NARC.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import bfttf, bmg, msbt, nintendo

EN_RE = re.compile(r"(?<![A-Za-z])(USen|EUen|en_US|en-US|en_GB|en-GB|English|Eng|en|US|USA|uk)(?![A-Za-z])")
LANG_RE = re.compile(r"(?<![A-Za-z])(USen|EUen|USfr|EUfr|USes|EUes|EUde|EUit|EUnl|EUru|EUpt|JPja|KRko|CNzh|TWzh|"
                     r"en|fr|de|es|it|nl|ru|ja|jp|ko|kr|zh|pt|English|Eng|French|German|Spanish|Italian|Japanese|"
                     r"Fre|Ger|Spa|Ita|Jpn|US|USA|EU|uk)(?![A-Za-z])")


class Dicts:
    """zstd dictionaries of the game (Tears of the Kingdom and others), by their id."""

    def __init__(self, base: Path | None):
        self.base, self._d = base, None

    def all(self) -> dict:
        if self._d is None:
            self._d = {}
            if self.base is None:
                return self._d
            try:
                import zstandard
                for f in self.base.rglob("*ZsDic*"):
                    data, _how = nintendo.unpack_any(f.read_bytes())
                    files = nintendo.Sarc(data).files if data[:4] == b"SARC" else {f.name: data}
                    for name, b in files.items():
                        if name.endswith(".zsdic"):
                            d = zstandard.ZstdCompressionDict(b)
                            self._d[d.dict_id()] = d
            except Exception:  # noqa: BLE001 - games without dictionaries
                pass
        return self._d


KNOWN = (b"MsgStdBn", b"MESGbmg1", b"FFNT", b"RTFN", b"RFNT", b"CFNT", b"CFNU", b"SARC", b"\x55\xaa\x38\x2d", b"RARC", b"NARC")


def unpack(data: bytes, dicts: Dicts) -> tuple[bytes, tuple]:
    """(plain bytes, how to pack it back)."""
    if data[:4] == b"\x28\xb5\x2f\xfd":
        import zstandard
        did = zstandard.get_frame_parameters(data).dict_id
        if did:
            d = dicts.all().get(did)
            if d is None:
                raise ValueError("ملف zstd يحتاج قاموساً غير موجود")
            return zstandard.ZstdDecompressor(dict_data=d).decompress(data, max_output_size=1 << 30), ("zstd", did)
        return nintendo.zstd_decompress(data), ("zstd", 0)
    if data[:4] == b"Yaz0":
        return nintendo.yaz0_decompress(data), ("yaz0", int.from_bytes(data[8:12], "big"))
    if nintendo._is_lz(data):
        try:
            plain = nintendo.lz_decompress(data)
        except (IndexError, ValueError):
            plain = b""
        if plain.startswith(KNOWN):  # an LZ header is only a guess: trust it when a known file comes out
            return plain, ("lz", data[0])
    return data, ("", 0)


def pack(data: bytes, how: tuple, dicts: Dicts) -> bytes:
    kind, extra = how
    if kind == "zstd":
        import zstandard
        d = dicts.all().get(extra) if extra else None
        return zstandard.ZstdCompressor(level=19, dict_data=d).compress(data) if d else nintendo.zstd_compress(data)
    if kind == "yaz0":
        return nintendo.yaz0_compress(data, extra)
    if kind == "lz":
        return nintendo.lz10_compress(data)  # LZ10 reads everywhere LZ11 does on the DS
    return data


def walk(data: bytes, chain: tuple, dicts: Dicts, out: list) -> None:
    try:
        plain, _how = unpack(data, dicts)
    except Exception:  # noqa: BLE001 - not a format Muarrib knows
        return
    if plain[:8] == b"MsgStdBn":
        out.append(("msbt", chain, plain))
    elif plain[:8] == b"MESGbmg1":
        out.append(("bmg", chain, plain))
    elif plain[:4] == b"FFNT":
        out.append(("bffnt", chain, plain))
    elif plain[:4] == b"RTFN":
        out.append(("nftr", chain, plain))
    elif plain[:4] in (b"RFNT", b"CFNT", b"CFNU"):
        out.append(("ctrfont", chain, plain))
    elif chain[-1].lower().endswith((".bfttf", ".bfotf")) and bfttf.key_of(plain) is not None:
        out.append(("bfttf", chain, plain))
    else:
        try:
            arc = nintendo.open_archive(plain)
        except Exception:  # noqa: BLE001
            arc = None
        if arc is not None:
            for name, b in arc.files.items():
                walk(b, chain + (name,), dicts, out)


def rewrite(data: bytes, changes: dict, dicts: Dicts) -> bytes:
    """data with the files inside it replaced: changes {(name, inner...): bytes}; () = data itself."""
    plain, how = unpack(data, dicts)
    if () in changes:
        return pack(changes[()], how, dicts)
    arc = nintendo.open_archive(plain)
    groups: dict[str, dict] = {}
    for chain, b in changes.items():
        groups.setdefault(chain[0], {})[chain[1:]] = b
    for name, sub in groups.items():
        arc.files[name] = rewrite(arc.files[name], sub, dicts)
    return pack(arc.build(), how, dicts)


# ------------------------------------------------------------------ texts
def parse(kind: str, data: bytes):
    return msbt.Msbt(data) if kind == "msbt" else bmg.Bmg(data)


def is_text(s: str) -> bool:
    plain = re.sub(r"\{[EFB]:[^{}]*\}", "", s)
    return any(c.isalpha() for c in plain)


def _lang_of(chain: tuple) -> str:
    m = LANG_RE.search("/".join(chain))
    return m.group(1) if m else ""


def text_items(items: list) -> list:
    """The text files of the English texts (all of them when the game has no language folders); only
    files Arabic can be written in (BMG in 1-byte or Shift-JIS encodings can't hold it)."""
    ts = [it for it in items if it[0] in ("msbt", "bmg")]
    en = [it for it in ts if EN_RE.search("/".join(it[1]))]
    if en:
        ts = en + [it for it in ts if not _lang_of(it[1])]
    return ts


def texts_of(items: list) -> list[str]:
    return list(dict.fromkeys(t for k, _c, d in items for t in parse(k, d).texts if t and is_text(t)))


def apply_texts(items: list, tr: dict, mode: str, log) -> tuple[dict, set, int]:
    """({file: {inner chain: new bytes}}, characters used, texts written)."""
    from . import arabic
    changes: dict[str, dict] = {}
    used: set[int] = set()
    written = 0
    skipped = 0
    for kind, chain, data in items:
        m = parse(kind, data)
        if kind == "bmg" and not m.writable:
            skipped += 1
            continue
        hit = False
        for i, t in enumerate(m.texts):
            ar = tr.get(t)
            if ar:
                m.texts[i] = arabic.prepare(ar, mode)
                used.update(ord(c) for c in m.texts[i] if ord(c) > 0x7F)
                written += 1
                hit = True
        if hit:
            changes.setdefault(chain[0], {})[chain[1:]] = m.build()
    if skipped:
        log(f"تُرك {skipped} ملف BMG: ترميزها حرف واحد أو Shift-JIS فلا تتسع للعربية")
    return changes, used, written


def add_font_letters(items: list, font: Path | None, used: set, size: float, changes: dict, log) -> int:
    """The Arabic letters into every font Muarrib can edit; returns how many fonts changed."""
    from . import bffnt, ctrfont, nftr
    if not font:
        return 0
    n = 0
    adders = {"bffnt": bffnt.add_arabic, "nftr": nftr.add_arabic, "ctrfont": ctrfont.add_arabic, "bfttf": bfttf.add_arabic}
    for kind, chain, data in items:
        if kind not in adders:
            continue
        lang = _lang_of(chain)
        if lang and not EN_RE.fullmatch(lang):
            continue  # another language's fonts (Font_CNzh…): the Arabic replaces the English texts
        if kind == "bfttf" and not bfttf.draws_text(data):
            continue  # icon and button-symbol fonts draw no words (size says nothing: a title font is 22 KB)
        try:
            if kind == "bfttf":  # by its name: the user's per-font choices (skip, replace, fit…) apply
                new = bfttf.add_arabic(data, font, used, size or 1.0, log, name=chain[-1].rsplit("/", 1)[-1])
            else:
                new = adders[kind](data, font, used, size or 1.0, log)
        except Exception as e:  # noqa: BLE001 - one font Muarrib can't edit must not stop the rest
            log(f"تُرك الخط {'/'.join(chain)}: {e}")
            continue
        if new != data:
            changes.setdefault(chain[0], {})[chain[1:]] = new
            n += 1
    return n
