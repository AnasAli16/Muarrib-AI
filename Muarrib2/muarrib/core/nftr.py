"""NFTR: Nintendo DS fonts (RTFN). Small 1/2/4-bit pixel glyphs: the Arabic letters are drawn from the
user's font at the glyph cell's size, added after the game's own glyphs, with a width block and a
character map for them (presentation forms, as arabic.prepare writes them in mode "full")."""
from __future__ import annotations

import struct
import tempfile
from pathlib import Path

import numpy as np


class Nftr:
    def __init__(self, data: bytes):
        if data[:4] != b"RTFN":
            raise ValueError("ليس خط NFTR")
        self.head = bytearray(data[:struct.unpack("<H", data[12:14])[0]])
        n = struct.unpack("<H", data[14:16])[0]
        self.blocks: list[list] = []  # [magic, body] in order
        off = len(self.head)
        for _ in range(n):
            if off + 8 > len(data):
                break
            magic = data[off:off + 4]
            size = struct.unpack("<I", data[off + 4:off + 8])[0]
            self.blocks.append([magic, bytearray(data[off + 8:off + size])])
            off += size
        finf = self._b(b"FNIF")
        self.alt = struct.unpack("<H", finf[2:4])[0]
        cg = self._b(b"PLGC")
        self.cell_w, self.cell_h, self.glyph_bytes, self.baseline, self.max_w, self.bpp = struct.unpack("<BBHBBB", cg[:7])
        self.n_glyphs = (len(cg) - 8) // self.glyph_bytes

    def _b(self, magic: bytes) -> bytearray:
        return next(b for m, b in self.blocks if m == magic)

    def mapping(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for m, b in self.blocks:
            if m != b"PAMC":
                continue
            first, last, typ = struct.unpack("<HHH", b[:6])
            body = b[12:]
            if typ == 0:
                base = struct.unpack("<H", body[:2])[0]
                for c in range(first, last + 1):
                    out.setdefault(c, base + c - first)
            elif typ == 1:
                for i, c in enumerate(range(first, last + 1)):
                    v = struct.unpack("<H", body[2 * i:2 * i + 2])[0]
                    if v != 0xFFFF:
                        out.setdefault(c, v)
            else:
                cnt = struct.unpack("<H", body[:2])[0]
                for i in range(cnt):
                    c, v = struct.unpack("<HH", body[2 + 4 * i:6 + 4 * i])
                    out.setdefault(c, v)
        return out

    def ink(self) -> int:
        """The pixel value the game's letters are drawn with (the most common one that isn't 0)."""
        cg = self._b(b"PLGC")[8:]
        vals = np.unpackbits(np.frombuffer(bytes(cg), np.uint8)).reshape(-1, self.bpp)
        v = vals.dot(1 << np.arange(self.bpp)[::-1])
        v = v[v > 0]
        return int(np.bincount(v).argmax()) if v.size else (1 << self.bpp) - 1

    def _pack_glyph(self, img: np.ndarray) -> bytes:
        bits = np.zeros((self.cell_h, self.cell_w, self.bpp), np.uint8)
        for k in range(self.bpp):
            bits[..., k] = (img >> (self.bpp - 1 - k)) & 1
        flat = np.packbits(bits.reshape(-1))
        return bytes(flat[:self.glyph_bytes]) + b"\0" * max(0, self.glyph_bytes - len(flat))

    def add(self, glyphs: dict[int, tuple[np.ndarray, int, int, int]]) -> None:
        """glyphs {code: (pixel values cell_h x cell_w, left, width, advance)}."""
        cg = self._b(b"PLGC")
        del cg[8 + self.n_glyphs * self.glyph_bytes:]  # the block's end padding: new glyphs go right after the last
        first = self.n_glyphs
        widths = bytearray()
        pairs = []
        for i, (code, (img, left, width, adv)) in enumerate(sorted(glyphs.items())):
            cg += self._pack_glyph(img)
            widths += struct.pack("<bBB", max(-128, min(127, left)), width, min(255, adv))
            pairs.append((code, first + i))
        self.n_glyphs += len(glyphs)
        # the new glyphs' widths and character map are new blocks, linked after the game's own
        last_cw = max(i for i, (m, _b) in enumerate(self.blocks) if m == b"HDWC")
        cw = bytearray(struct.pack("<HHI", first, first + len(glyphs) - 1, 0)) + widths
        cw += b"\0" * (-(len(cw) + 8) % 4)
        self.blocks.insert(last_cw + 1, [b"HDWC", cw])
        cm = bytearray(struct.pack("<HHHHI", 0, 0xFFFF, 2, 0, 0) + struct.pack("<H", len(pairs)))
        for c, g in pairs:
            cm += struct.pack("<HH", c, g)
        cm += b"\0" * (-(len(cm) + 8) % 4)
        self.blocks.append([b"PAMC", cm])

    def build(self) -> bytes:
        for m, b in self.blocks:
            b += b"\0" * (-(len(b) + 8) % 4)
        offs = []
        pos = len(self.head)
        for m, b in self.blocks:
            offs.append(pos)
            pos += 8 + len(b)
        # links: FINF -> first CGLP/CWDH/CMAP data; each CWDH/CMAP -> the next of its kind
        firsts: dict[bytes, int] = {}
        for (m, b), o in zip(self.blocks, offs):
            firsts.setdefault(m, o + 8)
        for kind, at in ((b"HDWC", 4), (b"PAMC", 8)):
            same = [o for (m, _b), o in zip(self.blocks, offs) if m == kind]
            for i, (m, b) in enumerate(x for x in self.blocks if x[0] == kind):
                struct.pack_into("<I", b, at, same[i + 1] + 8 if i + 1 < len(same) else 0)
        finf = self._b(b"FNIF")
        struct.pack_into("<III", finf, 8, firsts[b"PLGC"], firsts[b"HDWC"], firsts[b"PAMC"])
        cg = self._b(b"PLGC")
        struct.pack_into("<B", cg, 4, max(self.max_w, cg[4]))
        for m, b in self.blocks:
            b += b"\0" * (-(len(b) + 8) % 4)
        out = bytearray(self.head)
        for m, b in self.blocks:
            out += m + struct.pack("<I", 8 + len(b)) + bytes(b)
        struct.pack_into("<I", out, 8, len(out))
        struct.pack_into("<H", out, 14, len(self.blocks))
        return bytes(out)


def add_arabic(data: bytes, ttf: Path, extra: set[int] | None = None, scale: float = 1.0, log=print) -> bytes:
    from . import bffnt, fontmerge
    f = Nftr(data)
    have = f.mapping()
    codes = [c for c in dict.fromkeys(bffnt.standard_codes() + sorted(extra or ())) if c not in have and 0x20 < c <= 0xFFFF]
    if not codes:
        return data
    with tempfile.TemporaryDirectory() as d:
        pf = Path(d) / "pf.ttf"
        fontmerge.add_presentation_forms(Path(ttf), pf)
        size = max(6, round(f.cell_h * 0.8 * (scale or 1.0)))
        drawn, used = bffnt._render(pf, codes, f.cell_w, f.cell_h, f.baseline + 1, size, 0)
    ink = f.ink()
    top = (1 << f.bpp) - 1
    glyphs = {}
    for cp, g in drawn.items():
        a = g["bitmap"].astype(np.float32) / 255
        # pixel fonts: solid ink where the letter is dark enough, nothing else (anti-aliasing would
        # take the game's other palette colours)
        img = np.where(a > 0.45, ink, 0).astype(np.uint8) if f.bpp > 1 else (a > 0.45).astype(np.uint8)
        img = np.minimum(img, top)
        width = int(g["width"])
        glyphs[cp] = (img, int(g["left"]) + 1, width, int(g["advance"]))
        f.max_w = max(f.max_w, width)
    f.add(glyphs)
    log(f"خط NFTR: أضيف {len(glyphs)} حرفاً عربياً (حجم {used}px، الخلية {f.cell_w}×{f.cell_h})")
    return f.build()


def new_font(cell_w: int = 12, cell_h: int = 14, bpp: int = 2) -> bytes:
    """A small NFTR with only «A» (tests)."""
    gb = (cell_w * cell_h * bpp + 7) // 8
    glyph = bytearray(gb)
    glyph[: gb // 2] = b"\x55" * (gb // 2)  # some ink of value 1
    finf = struct.pack("<BBHBBBBIII", 0, cell_h, 0, 0, cell_w, cell_w, 1, 0, 0, 0)
    cglp = struct.pack("<BBHBBBB", cell_w, cell_h, gb, cell_h - 3, cell_w, bpp, 0) + bytes(glyph)
    cw = struct.pack("<HHI", 0, 0, 0) + struct.pack("<bBB", 0, cell_w - 2, cell_w)
    cm = struct.pack("<HHHHI", 0x41, 0x41, 0, 0, 0) + struct.pack("<H", 0)
    f = Nftr.__new__(Nftr)
    f.head = bytearray(b"RTFN\xff\xfe\x00\x01" + struct.pack("<IHH", 0, 0x10, 4))
    f.blocks = [[b"FNIF", bytearray(finf)], [b"PLGC", bytearray(cglp + b"\0" * (-(len(cglp) + 8) % 4))],
                [b"HDWC", bytearray(cw + b"\0" * (-(len(cw) + 8) % 4))], [b"PAMC", bytearray(cm + b"\0" * (-(len(cm) + 8) % 4))]]
    f.cell_w, f.cell_h, f.glyph_bytes, f.baseline, f.max_w, f.bpp = cell_w, cell_h, gb, cell_h - 3, cell_w, bpp
    f.n_glyphs = 1
    return f.build()
