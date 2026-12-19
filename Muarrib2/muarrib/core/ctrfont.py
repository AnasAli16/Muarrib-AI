"""Wii (BRFNT, "RFNT", big endian) and 3DS (BCFNT, "CFNT"/"CFNU", little endian) fonts.

Both keep the glyphs in cells on texture sheets, with width (CWDH) and character map (CMAP) blocks in
chains. The Arabic letters are drawn from the user's font into new sheets of the font's own format
(the game's sheets are left byte for byte), with a width block and a character map for them.

Sheet formats: Wii I4, I8, IA4, IA8 (GX tiles); 3DS L8, A8, LA4, LA8, L4, A4 (8x8 Morton tiles).
Whether a 3DS sheet is stored upside down is read from the game's own glyphs (where their ink sits).
"""
from __future__ import annotations

import struct
import tempfile
from pathlib import Path

import numpy as np

# format -> (bits per pixel, channels "I"/"A"/"IA"/"AI" in byte order)
GX = {0: (4, "I"), 1: (8, "I"), 2: (8, "AI"), 3: (16, "AI")}
GX_TILE = {4: (8, 8), 8: (8, 4), 16: (4, 4)}
CTR = {7: (8, "I"), 8: (8, "A"), 9: (8, "IA"), 5: (16, "AI"), 0xA: (4, "I"), 0xB: (4, "A")}


def _morton() -> np.ndarray:
    idx = np.zeros((8, 8), np.int64)
    for y in range(8):
        for x in range(8):
            idx[y, x] = ((x & 1) | ((y & 1) << 1) | ((x & 2) << 1) | ((y & 2) << 2) | ((x & 4) << 2) | ((y & 4) << 3))
    return idx


MORTON = _morton()


def _order(w: int, h: int, wii: bool, bpp: int) -> np.ndarray:
    """For each pixel of the sheet (row-major), its position in the stored pixel sequence."""
    pos = np.zeros((h, w), np.int64)
    if wii:
        tw, th = GX_TILE[bpp]
        tiles_x = w // tw
        for y in range(h):
            for x in range(w):
                t = (y // th) * tiles_x + x // tw
                pos[y, x] = t * tw * th + (y % th) * tw + x % tw
    else:
        tiles_x = w // 8
        ys, xs = np.mgrid[0:h, 0:w]
        pos = ((ys // 8) * tiles_x + xs // 8) * 64 + MORTON[ys % 8, xs % 8]
    return pos


def _channels(fmt_ch: str, v: np.ndarray) -> list[np.ndarray]:
    """A glyph's coverage (0-255) as the format's channels: the letter white, its coverage in alpha."""
    full = np.where(v > 0, 255, 0).astype(np.uint8)
    return [v if c == "A" or fmt_ch == "I" else full for c in fmt_ch]


def encode(img: np.ndarray, wii: bool, bpp: int, chans: str) -> bytes:
    h, w = img.shape
    pos = _order(w, h, wii, bpp).reshape(-1)
    seq = np.zeros((w * h, len(chans)), np.uint8)
    for k, ch in enumerate(_channels(chans, img)):
        seq[pos, k] = ch.reshape(-1)
    if bpp == 4:
        q = seq[:, 0] >> 4
        if wii:   # high nibble first
            return (q[0::2] << 4 | q[1::2]).astype(np.uint8).tobytes()
        return (q[1::2] << 4 | q[0::2]).astype(np.uint8).tobytes()
    if bpp == 8 and len(chans) == 2:  # IA4 / LA4: two nibbles
        hi, lo = seq[:, 0] >> 4, seq[:, 1] >> 4
        return (hi << 4 | lo).astype(np.uint8).tobytes()
    if bpp == 16:
        if wii:
            return seq[:, :2].tobytes()           # A, I
        return seq[:, :2].tobytes()               # LA8 little endian: A then L
    return seq[:, 0].tobytes()


def decode(data: bytes, w: int, h: int, wii: bool, bpp: int, chans: str) -> np.ndarray:
    """The sheet's coverage (alpha when there is one, else intensity), row-major as stored."""
    raw = np.frombuffer(data[: w * h * bpp // 8], np.uint8)
    if bpp == 4:
        a, b = raw >> 4, raw & 0xF
        seq = np.empty(w * h, np.uint8)
        seq[0::2], seq[1::2] = (a, b) if wii else (b, a)
        cov = seq * 17
    elif bpp == 8 and len(chans) == 2:
        hi, lo = raw >> 4, raw & 0xF
        cov = (hi if chans[0] == "A" else lo) * 17
    elif bpp == 16:
        cov = raw[0::2]  # alpha first in both
    else:
        cov = raw
    pos = _order(w, h, wii, bpp).reshape(-1)
    return cov[pos].reshape(h, w)


class Font:
    def __init__(self, data: bytes):
        magic = data[:4]
        if magic not in (b"RFNT", b"CFNT", b"CFNU"):
            raise ValueError("ليس خط RFNT أو CFNT")
        self.wii = magic == b"RFNT"
        e = self.e = ">" if data[4:6] == b"\xfe\xff" else "<"
        hs = struct.unpack(e + "H", data[12:14])[0]
        n = struct.unpack(e + "H", data[14:16])[0]
        self.head = bytearray(data[:hs])
        self.blocks: list[list] = []
        off = hs
        for _ in range(n):
            if off + 8 > len(data):
                break
            m = data[off:off + 4]
            size = struct.unpack(e + "I", data[off + 4:off + 8])[0]
            self.blocks.append([m, bytearray(data[off + 8:off + size]), off])
            off += size
        self.data = data
        finf = self._b(b"FINF")
        tg = self._b(b"TGLP")
        (self.cell_w, self.cell_h, self.baseline, self.max_w, self.sheet_size, self.n_sheets, self.fmt,
         self.cols, self.rows, self.sheet_w, self.sheet_h, self.sheet_ptr) = struct.unpack(e + "BBbBIHHHHHHI", tg[:24])
        table = GX if self.wii else CTR
        if self.fmt not in table:
            raise ValueError(f"صيغة ورقة الحروف {self.fmt} غير مدعومة")
        self.bpp, self.chans = table[self.fmt]
        self.sheets = [data[self.sheet_ptr + i * self.sheet_size:self.sheet_ptr + (i + 1) * self.sheet_size]
                       for i in range(self.n_sheets)]
        self._finf = finf

    def _b(self, magic: bytes) -> bytearray:
        return next(b for m, b, _o in self.blocks if m == magic)

    def mapping(self) -> dict[int, int]:
        e, out = self.e, {}
        for m, b, _o in self.blocks:
            if m != b"CMAP":
                continue
            first, last, typ = struct.unpack(e + "HHH", b[:6])
            body = b[12:]
            if typ == 0:
                base = struct.unpack(e + "H", body[:2])[0]
                for c in range(first, last + 1):
                    out.setdefault(c, base + c - first)
            elif typ == 1:
                for i, c in enumerate(range(first, last + 1)):
                    v = struct.unpack(e + "H", body[2 * i:2 * i + 2])[0]
                    if v != 0xFFFF:
                        out.setdefault(c, v)
            else:
                cnt = struct.unpack(e + "H", body[:2])[0]
                for i in range(cnt):
                    c, v = struct.unpack(e + "HH", body[2 + 4 * i:6 + 4 * i])
                    out.setdefault(c, v)
        return out

    def upside_down(self) -> bool:
        """3DS sheets: are the game's glyphs stored bottom row first? (their ink below the baseline)"""
        if self.wii or not self.sheets:
            return False
        sheet = decode(self.sheets[0], self.sheet_w, self.sheet_h, False, self.bpp, self.chans).astype(np.float32)
        m = self.mapping()
        up = down = 0.0
        for c in range(0x41, 0x5B):  # capital letters: ink above the baseline
            i = m.get(c)
            if i is None or i >= self.cols * self.rows:
                continue
            r, col = divmod(i, self.cols)
            x, y = col * (self.cell_w + 1), r * (self.cell_h + 1)
            cell = sheet[y:y + self.cell_h, x:x + self.cell_w]
            b = max(1, min(self.cell_h - 1, self.baseline))
            up += cell[:b].sum()
            down += cell[b:].sum()
            # in a flipped sheet the cell rows run the other way: compare the mirrored split too
        flipped_up = 0.0
        flipped = sheet[::-1]
        for c in range(0x41, 0x5B):
            i = m.get(c)
            if i is None or i >= self.cols * self.rows:
                continue
            r, col = divmod(i, self.cols)
            x, y = col * (self.cell_w + 1), r * (self.cell_h + 1)
            cell = flipped[y:y + self.cell_h, x:x + self.cell_w]
            flipped_up += cell[:max(1, min(self.cell_h - 1, self.baseline))].sum()
        return flipped_up > up

    def add(self, glyphs: dict[int, dict], log=print) -> None:
        e = self.e
        per = self.cols * self.rows
        first = per * self.n_sheets  # new glyphs start on a new sheet: the game's sheets stay as they are
        items = sorted(glyphs.items())
        flip = self.upside_down()
        for s in range(0, len(items), per):
            img = np.zeros((self.sheet_h, self.sheet_w), np.uint8)
            for k, (_c, g) in enumerate(items[s:s + per]):
                r, col = divmod(k, self.cols)
                x, y = col * (self.cell_w + 1), r * (self.cell_h + 1)
                img[y:y + self.cell_h, x:x + self.cell_w] = g["bitmap"]
            self.sheets.append(encode(img[::-1] if flip else img, self.wii, self.bpp, self.chans)
                               .ljust(self.sheet_size, b"\0"))
            self.n_sheets += 1
        cw = bytearray(struct.pack(e + "HHI", first, first + len(items) - 1, 0))
        for _c, g in items:
            cw += struct.pack(e + "bBB", max(-128, min(127, g["left"])), g["width"], min(255, g["advance"]))
            self.max_w = max(self.max_w, min(255, g["width"]))
        last_cw = max(i for i, b in enumerate(self.blocks) if b[0] == b"CWDH")
        self.blocks.insert(last_cw + 1, [b"CWDH", cw, 0])
        cm = bytearray(struct.pack(e + "HHHHI", 0, 0xFFFF, 2, 0, 0) + struct.pack(e + "H", len(items)))
        for i, (c, _g) in enumerate(items):
            cm += struct.pack(e + "HH", c, first + i)
        self.blocks.append([b"CMAP", cm, 0])

    def build(self) -> bytes:
        e = self.e
        align = 0x20 if self.wii else 0x80
        for b in self.blocks:
            b[1] += b"\0" * (-(len(b[1]) + 8) % 4)
        tg_index = next(i for i, b in enumerate(self.blocks) if b[0] == b"TGLP")
        out = bytearray(self.head)
        offs = []
        tglp_head = bytes(self.blocks[tg_index][1][:24])
        for i, (m, b, _o) in enumerate(self.blocks):
            offs.append(len(out))
            if i == tg_index:
                start = len(out)
                body = bytearray(tglp_head)
                pad = -(start + 8 + len(body)) % align
                body += b"\0" * pad
                sheet_ptr = start + 8 + len(body)
                body += b"".join(self.sheets)
                struct.pack_into(e + "BBbBIHHHHHHI", body, 0, self.cell_w, self.cell_h, self.baseline, self.max_w,
                                 self.sheet_size, self.n_sheets, self.fmt, self.cols, self.rows, self.sheet_w,
                                 self.sheet_h, sheet_ptr)
                b = body
                self.blocks[i][1] = body
            out += m + struct.pack(e + "I", 8 + len(b)) + bytes(b)
        for kind, at in ((b"CWDH", 4), (b"CMAP", 8)):
            same = [o for (m, _b, _x), o in zip(self.blocks, offs) if m == kind]
            for k, o in enumerate(same):
                struct.pack_into(e + "I", out, o + 8 + at, same[k + 1] + 8 if k + 1 < len(same) else 0)
        finf_at = next(o for (m, _b, _x), o in zip(self.blocks, offs) if m == b"FINF")
        first = {m: o + 8 for (m, _b, _x), o in reversed(list(zip(self.blocks, offs)))}
        struct.pack_into(e + "III", out, finf_at + 8 + 8, first[b"TGLP"], first[b"CWDH"], first[b"CMAP"])
        struct.pack_into(e + "I", out, 8, len(out))
        struct.pack_into(e + "H", out, 14, len(self.blocks))
        return bytes(out)


def add_arabic(data: bytes, ttf: Path, extra: set[int] | None = None, scale: float = 1.0, log=print) -> bytes:
    from . import bffnt, fontmerge
    f = Font(data)
    have = f.mapping()
    codes = [c for c in dict.fromkeys(bffnt.standard_codes() + sorted(extra or ())) if c not in have and 0x20 < c <= 0xFFFF]
    if not codes:
        return data
    with tempfile.TemporaryDirectory() as d:
        pf = Path(d) / "pf.ttf"
        fontmerge.add_presentation_forms(Path(ttf), pf)
        size = max(8, round(f.cell_h * 0.62 * (scale or 1.0)))
        glyphs, used = bffnt._render(pf, codes, f.cell_w, f.cell_h, max(1, f.baseline), size, 0)
    f.add(glyphs, log)
    log(f"خط {'BRFNT' if f.wii else 'BCFNT'}: أضيف {len(glyphs)} حرفاً عربياً في أوراق جديدة "
        f"(حجم {used}px، الخلية {f.cell_w}×{f.cell_h})")
    return f.build()


def new_font(wii: bool, fmt: int, cell_w: int = 16, cell_h: int = 20, sheet: int = 64) -> bytes:
    """A one-sheet font with only «A» drawn upright (tests)."""
    e = ">" if wii else "<"
    bpp, chans = (GX if wii else CTR)[fmt]
    cols, rows = sheet // (cell_w + 1), sheet // (cell_h + 1)
    img = np.zeros((sheet, sheet), np.uint8)
    img[2:cell_h - 6, 3:cell_w - 3] = 255  # «A»: ink above the baseline
    sheet_bytes = encode(img, wii, bpp, chans)
    f = Font.__new__(Font)
    f.wii, f.e = wii, e
    f.head = bytearray((b"RFNT" if wii else b"CFNT") + (b"\xfe\xff" if wii else b"\xff\xfe") + b"\x01\x04"
                       + struct.pack(e + "IHH", 0, 0x10, 4))
    finf = bytearray(struct.pack(e + "BbHbBbB", 1, cell_h, 0, 0, cell_w, cell_w, 1) + struct.pack(e + "III", 0, 0, 0)
                     + struct.pack("BBBB", cell_h, cell_w, cell_h - 6, 0))
    tglp = bytearray(24)
    cw = bytearray(struct.pack(e + "HHI", 0, 0, 0) + struct.pack(e + "bBB", 0, cell_w - 2, cell_w))
    cm = bytearray(struct.pack(e + "HHHHI", 0x41, 0x41, 0, 0, 0) + struct.pack(e + "H", 0))
    f.blocks = [[b"FINF", finf, 0], [b"TGLP", tglp, 0], [b"CWDH", cw, 0], [b"CMAP", cm, 0]]
    (f.cell_w, f.cell_h, f.baseline, f.max_w, f.sheet_size, f.n_sheets, f.fmt, f.cols, f.rows, f.sheet_w, f.sheet_h) = \
        (cell_w, cell_h, cell_h - 6, cell_w, len(sheet_bytes), 1, fmt, cols, rows, sheet, sheet)
    f.bpp, f.chans = bpp, chans
    f.sheets = [sheet_bytes]
    return f.build()
