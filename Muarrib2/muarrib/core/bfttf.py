"""BFTTF / BFOTF: TrueType and OpenType fonts as Switch games keep them (Tears of the Kingdom, and the
console's shared fonts): an 8-byte header and the font XORed word by word (big endian) with a key.
The key is the first word XOR the format's magic, so any key works; the size word follows.

The Arabic letters (with their presentation forms, as arabic.prepare writes them in mode "full")
are merged into the font with fontmerge, and it is scrambled again with its own key.
"""
from __future__ import annotations

import struct
import tempfile
from pathlib import Path

import numpy as np

MAGIC = 0x7F9A0218


def key_of(data: bytes) -> int | None:
    if len(data) < 12:
        return None
    k = struct.unpack(">I", data[:4])[0] ^ MAGIC
    return k if struct.unpack(">I", data[4:8])[0] ^ k == len(data) - 8 else None


def _xor(body: bytes, key: int) -> bytes:
    pad = -len(body) % 4
    a = np.frombuffer(body + b"\0" * pad, ">u4") ^ np.uint32(key)
    return a.astype(">u4").tobytes()[:len(body)]


def decode(data: bytes) -> tuple[bytes, int]:
    k = key_of(data)
    if k is None:
        raise ValueError("ليس خط BFTTF/BFOTF")
    return _xor(data[8:], k), k


def encode(font: bytes, key: int) -> bytes:
    return struct.pack(">II", MAGIC ^ key, len(font) ^ key) + _xor(font, key)


def _flatten(font_bytes: bytes) -> bytes:
    """Composite glyphs (Changa's final yeh is the dotless yeh plus its dots as components) as plain
    outlines: the game's renderer dropped the components in some text styles (Tears of the Kingdom's
    titles showed «ى»)."""
    import io
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont
    f = TTFont(io.BytesIO(font_bytes))
    if "glyf" not in f:
        return font_bytes
    glyf, gs = f["glyf"], f.getGlyphSet()
    n = 0
    for name in f.getGlyphOrder():
        g = glyf[name]
        if g.isComposite():
            rec = DecomposingRecordingPen(gs)
            gs[name].draw(rec)
            pen = TTGlyphPen(gs)
            rec.replay(pen)
            glyf[name] = pen.glyph()
            n += 1
    if not n:
        return font_bytes
    buf = io.BytesIO()
    f.save(buf)
    return buf.getvalue()


def draws_text(data: bytes) -> bool:
    """A font that draws letters (a title font may hold only the capitals), not one of icons or button
    symbols."""
    import io
    from fontTools.ttLib import TTFont
    try:
        cmap = TTFont(io.BytesIO(decode(data)[0])).getBestCmap() or {}
    except Exception:  # noqa: BLE001
        return False
    letters = sum(1 for c in list(range(0x41, 0x5B)) + list(range(0x61, 0x7B)) if c in cmap)
    return letters >= 20


def add_arabic(data: bytes, ttf: Path, extra: set[int] | None = None, scale: float = 1.0, log=print,
               name: str = "") -> bytes:
    from fontTools.ttLib import TTFont
    from . import display, fontmerge
    font, key = decode(data)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        base = d / ("base.otf" if font[:4] == b"OTTO" else "base.ttf")
        base.write_bytes(font)
        import io
        have = TTFont(io.BytesIO(font)).getBestCmap() or {}  # from memory: a temp file left open can't be deleted
        if 0xFE8D in have and 0x0627 in have:
            return data  # already has Arabic (merged before)
        if display.font_action(name or "") == "skip":
            return data
        pf = d / "pf.ttf"
        fontmerge.add_presentation_forms(Path(ttf), pf)
        out = d / "out.ttf"
        factor, lift = 1.0, 0
        if display.font_fit(name):  # the user's choice for a font whose text box cuts the Arabic's dots
            factor, lift = fontmerge.vertical_fit(TTFont(io.BytesIO(font)), TTFont(io.BytesIO(pf.read_bytes())), scale or 1.0)
        fontmerge.merge_arabic(base, pf, out, scale=(scale or 1.0) * factor, name=name or base.name, lift=lift)
        new = _flatten(out.read_bytes())
    log(f"خط {name or 'BFTTF'}: دُمجت الحروف العربية")
    return encode(new, key)


def new_font(ttf: Path, key: int = 0x49621806) -> bytes:
    """A scrambled copy of a font (tests)."""
    return encode(Path(ttf).read_bytes(), key)
