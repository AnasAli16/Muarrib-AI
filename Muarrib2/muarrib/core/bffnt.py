"""BFFNT: Switch fonts (FFNT version 4, little endian, the glyph sheet a BNTX texture in BC4).

Arabic letters are drawn from the user's font into free cells of the sheet (it grows when full), and
mapped to the presentation-form code points arabic.prepare writes (mode "full"). Based on the user's
own bffnt_arabic.py; the shaping comes from Muarrib's arabic.py, not from here.
"""
from __future__ import annotations

import struct
import tempfile
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ----------------------------------------------------------------------------
# Tegra X1 block-linear swizzle + BC4 codec
# ----------------------------------------------------------------------------
_ADDR_CACHE = {}


def _block_addr(wb, hb, bpp, block_height):
    key = (wb, hb, bpp, block_height)
    if key in _ADDR_CACHE:
        return _ADDR_CACHE[key]
    gobs_w = -(-(wb * bpp) // 64)
    ys, xs = np.mgrid[0:hb, 0:wb]
    xb = xs * bpp
    gob = ((ys // (8 * block_height)) * 512 * block_height * gobs_w
           + (xb // 64) * 512 * block_height
           + ((ys % (8 * block_height)) // 8) * 512)
    addr = (gob + ((xb % 64) // 32) * 256 + ((ys % 8) // 2) * 64
            + ((xb % 32) // 16) * 32 + (ys % 2) * 16 + (xb % 16))
    _ADDR_CACHE[key] = addr
    return addr


def deswizzle(buf, wb, hb, bpp, block_height):
    arr = np.frombuffer(buf, np.uint8)
    addr = _block_addr(wb, hb, bpp, block_height)
    out = np.zeros((hb, wb, bpp), np.uint8)
    for i in range(bpp):
        out[:, :, i] = arr[addr + i]
    return out


def swizzle(blocks, block_height):
    hb, wb, bpp = blocks.shape
    addr = _block_addr(wb, hb, bpp, block_height)
    total = -(-(wb * bpp) // 64) * 512 * block_height * (-(-hb // (8 * block_height)))
    out = np.zeros(total, np.uint8)
    for i in range(bpp):
        out[addr + i] = blocks[:, :, i]
    return out.tobytes()


def bc4_decode(blocks):
    hb, wb, _ = blocks.shape
    a0 = blocks[..., 0].astype(np.float64)
    a1 = blocks[..., 1].astype(np.float64)
    bits = np.zeros((hb, wb), np.uint64)
    for i in range(6):
        bits |= blocks[..., 2 + i].astype(np.uint64) << np.uint64(8 * i)
    idx = np.stack([((bits >> np.uint64(3 * i)) & np.uint64(7)).astype(np.int64)
                    for i in range(16)], -1)
    g = a0 > a1
    pal = np.zeros((hb, wb, 8), np.float64)
    pal[..., 0] = a0
    pal[..., 1] = a1
    for k in range(1, 7):
        p8 = ((7 - k) * a0 + k * a1) / 7.0
        p6 = ((5 - k) * a0 + k * a1) / 5.0 if k <= 4 else (0.0 if k == 5 else 255.0)
        pal[..., 1 + k] = np.where(g, p8, p6)
    px = np.take_along_axis(pal, idx, 2)
    img = px.reshape(hb, wb, 4, 4).transpose(0, 2, 1, 3).reshape(hb * 4, wb * 4)
    return np.clip(np.rint(img), 0, 255).astype(np.uint8)


def bc4_encode(img):
    H, W = img.shape
    hb, wb = H // 4, W // 4
    px = img.reshape(hb, 4, wb, 4).transpose(0, 2, 1, 3).reshape(hb, wb, 16).astype(np.float64)
    a0 = px.max(-1)
    a1 = px.min(-1)
    pal = np.zeros((hb, wb, 8), np.float64)
    pal[..., 0] = a0
    pal[..., 1] = a1
    for k in range(1, 7):
        pal[..., 1 + k] = ((7 - k) * a0 + k * a1) / 7.0
    idx = np.abs(px[..., :, None] - pal[..., None, :]).argmin(-1).astype(np.uint64)
    bits = np.zeros((hb, wb), np.uint64)
    for i in range(16):
        bits |= idx[..., i] << np.uint64(3 * i)
    out = np.zeros((hb, wb, 8), np.uint8)
    out[..., 0] = a0.astype(np.uint8)
    out[..., 1] = a1.astype(np.uint8)
    for i in range(6):
        out[..., 2 + i] = ((bits >> np.uint64(8 * i)) & np.uint64(0xFF)).astype(np.uint8)
    return out


# ----------------------------------------------------------------------------
# BFFNT container
# ----------------------------------------------------------------------------
class BffntError(Exception):
    pass


def _align(n, a):
    return (n + a - 1) // a * a


class BffntFont:
    """Parser / writer for Switch (version 4.x, little endian) BFFNT with one BNTX sheet."""

    def __init__(self, data):
        d = bytes(data)
        if d[:4] != b'FFNT':
            raise BffntError('Not a BFFNT file (missing FFNT magic).')
        bom = struct.unpack('<H', d[4:6])[0]
        if bom != 0xFEFF:
            raise BffntError('Only little-endian (Switch) BFFNT files are supported.')
        self.header_size, self.version, _fsize, nblocks = struct.unpack('<HIIH', d[6:18])
        blocks = {}
        off = self.header_size
        order = []
        for _ in range(nblocks):
            magic, size = struct.unpack('<4sI', d[off:off + 8])
            blocks.setdefault(magic, []).append((off, size))
            order.append(magic)
            off += size
        for need in (b'FINF', b'TGLP', b'CWDH', b'CMAP'):
            if need not in blocks:
                raise BffntError('Missing %s block.' % need.decode())

        # FINF
        o, s = blocks[b'FINF'][0]
        self.finf = bytearray(d[o:o + s])
        (self.font_type, self.height, self.width, self.ascent, self.line_feed,
         self.alt_index, self.def_left, self.def_glyph_w, self.def_char_w,
         self.encoding) = struct.unpack('<BBBBHHBBBB', self.finf[8:20])

        # TGLP
        o, s = blocks[b'TGLP'][0]
        (self.cell_w, self.cell_h, self.sheet_count, self.max_char_w, _sheet_size,
         self.baseline, self.sheet_format, self.cols, self.rows, self.sheet_w,
         self.sheet_h, data_off) = struct.unpack('<BBBBIHHHHHHI', d[o + 8:o + 32])
        if self.sheet_count != 1:
            raise BffntError('This tool supports fonts with exactly one texture sheet '
                             '(found %d).' % self.sheet_count)
        tglp_start = o
        self.bntx = bytearray(d[data_off:o + s])
        self._parse_bntx()

        # CWDH
        o, s = blocks[b'CWDH'][0]
        start, end, nxt = struct.unpack('<HHI', d[o + 8:o + 16])
        if start != 0 or nxt != 0:
            raise BffntError('Multiple CWDH blocks are not supported.')
        n = end - start + 1
        self.widths = [struct.unpack('<bBB', d[o + 16 + 3 * i:o + 19 + 3 * i]) for i in range(n)]

        # CMAP
        self.cmaps = []
        for (o, s) in blocks[b'CMAP']:
            b, e, t, _p, nx = struct.unpack('<IIHHI', d[o + 8:o + 24])
            body = d[o + 24:o + s]
            ent = {}
            if t == 0:
                base = struct.unpack('<H', body[:2])[0]
                for c in range(b, e + 1):
                    ent[c] = base + c - b
            elif t == 1:
                for i, c in enumerate(range(b, e + 1)):
                    v = struct.unpack('<H', body[2 * i:2 * i + 2])[0]
                    if v != 0xFFFF:
                        ent[c] = v
            elif t == 2:
                cnt = struct.unpack('<H', body[:2])[0]
                for i in range(cnt):
                    c, v = struct.unpack('<IH', body[4 + 8 * i:10 + 8 * i])
                    ent[c] = v
            else:
                raise BffntError('Unknown CMAP type %d' % t)
            self.cmaps.append({'begin': b, 'end': e, 'type': t, 'body': bytes(body),
                               'entries': ent})
        # make sure a scan-type block exists to receive new characters
        if not any(c['type'] == 2 for c in self.cmaps):
            self.cmaps.append({'begin': 0, 'end': 0xFFFF, 'type': 2, 'body': b'', 'entries': {}})
        self._tglp_prefix = bytearray(d[tglp_start:tglp_start + 36])
        self.order = order

    # ---- BNTX handling ----
    def _parse_bntx(self):
        b = self.bntx
        if b[:4] != b'BNTX':
            raise BffntError('Texture container is not BNTX.')
        self.bntx_rlt = struct.unpack('<I', b[0x18:0x1C])[0]
        brti = bytes(b).find(b'BRTI')
        if brti < 0:
            raise BffntError('BRTI not found in BNTX.')
        self.brti = brti
        (self.tex_fmt, _acc, self.tex_w, self.tex_h, _depth, _arr,
         self.tex_bh_log2) = struct.unpack('<IIIIIII', b[brti + 28:brti + 56])
        self.tex_data_size = struct.unpack('<I', b[brti + 80:brti + 84])[0]
        if self.tex_fmt != 0x1D01:
            raise BffntError('Texture format 0x%X is not BC4_UNORM; only BC4 is supported.'
                             % self.tex_fmt)
        self.tex_data_off = 0x1000
        if bytes(b[0xFF0:0xFF4]) != b'BRTD':
            raise BffntError('Unexpected BNTX layout (no BRTD at 0xFF0).')
        if bytes(b[self.bntx_rlt:self.bntx_rlt + 4]) != b'_RLT':
            raise BffntError('Unexpected BNTX layout (no _RLT).')
        self.bh = 1 << self.tex_bh_log2
        self.raw_blocks = deswizzle(bytes(b[self.tex_data_off:self.tex_data_off + self.tex_data_size]),
                                    self.tex_w // 4, self.tex_h // 4, 8, self.bh)

    def sheet_upright(self):
        """Texture sheet as an upright (top-down) uint8 array. The file stores it bottom-up."""
        return bc4_decode(self.raw_blocks)[::-1].copy()

    # ---- helpers ----
    @property
    def glyph_count(self):
        return len(self.widths)

    @property
    def capacity(self):
        return self.cols * (self.sheet_h // (self.cell_h + 1))

    def cell_xy(self, index):
        r, c = divmod(index, self.cols)
        return c * (self.cell_w + 1), r * (self.cell_h + 1)

    def mapping(self):
        m = {}
        for blk in self.cmaps:
            for c, v in blk['entries'].items():
                m.setdefault(c, v)
        return m

    # ---- modification ----
    def add_glyphs(self, glyphs, grow=True, max_height=8192, log=print):
        """glyphs: list of dict(bitmap=uint8 array (cell_h x cell_w), left, width, advance,
        codes=[...]).  Returns number of glyphs added."""
        need_total = self.glyph_count + len(glyphs)
        new_h = self.sheet_h
        row_stride = self.cell_h + 1
        while self.cols * (new_h // row_stride) < need_total:
            if not grow:
                raise BffntError('Not enough free cells: need %d, capacity %d. '
                                 'Use fewer characters or allow growing the sheet.'
                                 % (need_total, self.capacity))
            new_h *= 2
            if new_h > max_height:
                raise BffntError('Sheet would exceed %d px height.' % max_height)
        # upright canvas (existing glyphs keep their pixels)
        old_up = self.sheet_upright()
        up = np.zeros((new_h, self.sheet_w), np.uint8)
        up[:old_up.shape[0]] = old_up
        for g in glyphs:
            idx = len(self.widths)
            x, y = self.cell_xy(idx)
            up[y:y + self.cell_h, x:x + self.cell_w] = g['bitmap']
            self.widths.append((int(g['left']), int(g['width']), int(g['advance'])))
            for code in g['codes']:
                self._set_code(code, idx)
            self.max_char_w = max(self.max_char_w, min(255, int(g['advance'])))
        # re-encode only changed blocks, keep original bytes elsewhere
        stored = up[::-1]
        hb_new, wb = new_h // 4, self.sheet_w // 4
        hb_old = self.sheet_h // 4
        new_blocks = np.zeros((hb_new, wb, 8), np.uint8)
        new_blocks[hb_new - hb_old:] = self.raw_blocks
        old_pix_stored = np.zeros_like(stored)
        old_pix_stored[new_h - self.sheet_h:] = bc4_decode(self.raw_blocks)
        diff = (stored != old_pix_stored).reshape(hb_new, 4, wb, 4).any(axis=(1, 3))
        if diff.any():
            enc = bc4_encode(np.ascontiguousarray(stored))
            new_blocks[diff] = enc[diff]
        self.raw_blocks = new_blocks
        self.sheet_h = new_h
        self.tex_h = new_h
        self.rows = new_h // row_stride
        log('Sheet: %dx%d, glyph cells used: %d / %d' % (self.sheet_w, new_h, len(self.widths),
                                                          self.capacity))
        return len(glyphs)

    def _set_code(self, code, idx):
        for blk in self.cmaps:
            if blk['type'] == 2:
                blk['entries'][code] = idx
                return

    # ---- writing ----
    def _build_bntx(self):
        b = bytearray(self.bntx)
        data = swizzle(self.raw_blocks, self.bh)
        rlt = bytearray(b[self.bntx_rlt:])
        head = bytearray(b[:0x1000])
        brti = self.brti
        struct.pack_into('<I', head, brti + 40, self.tex_h)
        struct.pack_into('<I', head, brti + 80, len(data))
        struct.pack_into('<I', head, 0xFF0 + 8, len(data) + 16)       # BRTD size
        rlt_off = 0x1000 + len(data)
        total = rlt_off + len(rlt)
        struct.pack_into('<I', head, 0x18, rlt_off)
        struct.pack_into('<I', head, 0x1C, total)
        struct.pack_into('<I', rlt, 4, rlt_off)
        struct.pack_into('<I', rlt, 0x34, len(data) + 16)            # data section size
        return bytes(head) + data + bytes(rlt)

    def build(self):
        bntx = self._build_bntx()
        out_blocks = []
        # FINF (patched after layout is known)
        finf = bytearray(self.finf)
        # TGLP
        tglp_data_off = 0x1000
        tglp_size = (tglp_data_off - 52) + len(bntx)
        tglp = bytearray(tglp_data_off - 52)
        tglp[:36] = self._tglp_prefix
        struct.pack_into('<4sI', tglp, 0, b'TGLP', tglp_size)
        struct.pack_into('<BBBBIHHHHHHI', tglp, 8, self.cell_w, self.cell_h, 1, self.max_char_w,
                         len(bntx), self.baseline, self.sheet_format, self.cols, self.rows,
                         self.sheet_w, self.sheet_h, tglp_data_off)
        tglp = bytes(tglp) + bntx
        # CWDH
        n = len(self.widths)
        cw = bytearray(struct.pack('<4sIHHI', b'CWDH', 0, 0, n - 1, 0))
        for (l, w, a) in self.widths:
            cw += struct.pack('<bBB', l, w, a)
        cw += b'\0' * (_align(len(cw), 4) - len(cw))
        struct.pack_into('<I', cw, 4, len(cw))
        # CMAP blocks
        cm_blocks = []
        for blk in self.cmaps:
            if blk['type'] == 0 or blk['type'] == 1:
                if blk['type'] == 1:
                    body = b''.join(struct.pack('<H', blk['entries'].get(c, 0xFFFF))
                                    for c in range(blk['begin'], blk['end'] + 1))
                else:
                    body = blk['body']
            else:
                items = sorted(blk['entries'].items())
                body = struct.pack('<HH', len(items), 0)
                body += b''.join(struct.pack('<IHH', c, v, 0) for c, v in items)
            raw = bytearray(struct.pack('<4sIIIHHI', b'CMAP', 0, blk['begin'], blk['end'],
                                        blk['type'], 0, 0)) + body
            raw += b'\0' * (_align(len(raw), 4) - len(raw))
            struct.pack_into('<I', raw, 4, len(raw))
            cm_blocks.append(raw)
        # layout
        pos = self.header_size
        finf_off = pos
        pos += len(finf)
        tglp_off = pos
        pos += len(tglp)
        cwdh_off = pos
        pos += len(cw)
        cm_offs = []
        for r in cm_blocks:
            cm_offs.append(pos)
            pos += len(r)
        total = pos
        for i, r in enumerate(cm_blocks):
            nxt = cm_offs[i + 1] + 8 if i + 1 < len(cm_blocks) else 0
            struct.pack_into('<I', r, 20, nxt)
        struct.pack_into('<III', finf, 20, tglp_off + 8, cwdh_off + 8, cm_offs[0] + 8)
        nblocks = 3 + len(cm_blocks)
        header = struct.pack('<4sHHIIHH', b'FFNT', 0xFEFF, self.header_size, self.version, total,
                             nblocks, 0)
        header += b'\0' * (self.header_size - len(header))
        return header + bytes(finf) + tglp + bytes(cw) + b''.join(bytes(r) for r in cm_blocks)

# ---------------------------------------------------------------------------- Muarrib
def standard_codes() -> list[int]:
    """Presentation forms (FE70-FEFC: the letters in every position, lam-alef, the marks), Arabic
    digits and punctuation."""
    pres = [c for c in range(0xFE70, 0xFEFD) if unicodedata.decomposition(chr(c)).startswith("<")]
    return pres + list(range(0x0660, 0x066A)) + [0x060C, 0x061B, 0x061F, 0x0640, 0x00AB, 0x00BB]


def _outline_width(font: "BffntFont") -> int:
    """Fonts with an outline keep it as mid-grey around the white letter: match it."""
    sheet = font.sheet_upright()
    ink = sheet[sheet > 24]
    if ink.size < 200:
        return 0
    mid = np.count_nonzero((ink > 90) & (ink < 170)) / ink.size
    return max(1, round(font.cell_h / 21)) if mid > 0.3 else 0


def _render(ttf: Path, codes: list[int], cell_w: int, cell_h: int, baseline: int, size: int, outline: int):
    """{code: glyph} drawn from ttf, shrinking the size until every glyph fits its cell."""
    import io
    from fontTools.ttLib import TTFont
    raw = Path(ttf).read_bytes()  # from memory: the file is not left open (a temp file on Windows)
    cmap = TTFont(io.BytesIO(raw)).getBestCmap() or {}
    todo = [c for c in codes if c in cmap]
    fonts: dict[int, ImageFont.FreeTypeFont] = {}

    def draw(cp: int, px_size: int):
        font = fonts.get(px_size) or fonts.setdefault(px_size, ImageFont.truetype(io.BytesIO(raw), px_size,
                                                                                 layout_engine=ImageFont.Layout.BASIC))
        im = Image.new("L", (cell_w * 4 + 40, cell_h), 0)
        dr = ImageDraw.Draw(im)
        px = cell_w
        kw = dict(stroke_width=outline, stroke_fill=128) if outline else {}
        dr.text((px, baseline), chr(cp), font=font, fill=255, anchor="ls", **kw)
        arr = np.array(im)
        adv = int(max(0, min(255, round(font.getlength(chr(cp))))))
        xs = np.where(arr.max(0) > 0)[0]
        cell = np.zeros((cell_h, cell_w), np.uint8)
        if not len(xs):
            return dict(bitmap=cell, left=0, width=0, advance=adv, codes=[cp]), True
        x0, x1 = int(xs.min()), int(xs.max())
        w = x1 - x0 + 1
        fits = w <= cell_w - 1 and not arr[0].max() and not arr[-1].max()
        ww = min(w, cell_w - 1)
        cell[:, 1:1 + ww] = arr[:, x0:x0 + ww]
        return dict(bitmap=cell, left=x0 - px - 1, width=ww, advance=adv, codes=[cp]), fits

    # the size most letters fit at; the few tall ones (lam-alef, marks) are drawn a little smaller
    cur = size
    while True:
        done = {cp: draw(cp, cur) for cp in todo}
        bad = [cp for cp, (_g, ok) in done.items() if not ok]
        if len(bad) <= len(todo) // 8 or cur <= 8:
            break
        cur -= 1
    out = {cp: g for cp, (g, _ok) in done.items()}
    for cp in bad:
        s2 = cur - 1
        while s2 > 6:
            g, ok = draw(cp, s2)
            if ok:
                out[cp] = g
                break
            s2 -= 1
    return out, cur


def add_arabic(data: bytes, ttf: Path, extra: set[int] | None = None, scale: float = 1.0, log=print) -> bytes:
    """The font with the Arabic letters added (those it already has are left alone)."""
    from . import fontmerge
    font = BffntFont(data)
    have = font.mapping()
    codes = [c for c in dict.fromkeys(standard_codes() + sorted(extra or ())) if c not in have and c > 0x20]
    if not codes:
        return data
    with tempfile.TemporaryDirectory() as d:
        pf = Path(d) / "pf.ttf"
        fontmerge.add_presentation_forms(Path(ttf), pf)  # the letters by their presentation-form codes
        size = max(8, round(font.cell_h * 0.62 * (scale or 1.0)))
        glyphs, used = _render(pf, codes, font.cell_w, font.cell_h, font.baseline, size, _outline_width(font))
    if not glyphs:
        raise BffntError("الخط المختار لا يحوي الحروف العربية")
    font.add_glyphs(list(glyphs.values()), log=lambda *_: None)
    # plain letters (a code arabic.prepare never writes, but the game may) show their isolated form
    for seq_cp in range(0x0621, 0x064B):
        iso = next((c for c in range(0xFE80, 0xFEFD) if unicodedata.decomposition(chr(c)) == f"<isolated> {seq_cp:04X}"), None)
        if iso in glyphs and seq_cp not in have:
            font._set_code(seq_cp, font.mapping()[iso])
    log(f"خط BFFNT: أضيف {len(glyphs)} حرفاً عربياً (حجم {used}px، الخلية {font.cell_w}×{font.cell_h})")
    return font.build()


def new_font(cell_w: int = 20, cell_h: int = 30, sheet: int = 128) -> bytes:
    """A small one-sheet BC4 BFFNT with only «A» in it (tests)."""
    f = BffntFont.__new__(BffntFont)
    f.header_size, f.version = 0x14, 0x04010000
    f.finf = bytearray(struct.pack("<4sI", b"FINF", 0x20) + struct.pack("<BBBBHHBBBB", 1, cell_h, cell_w, cell_h - 6,
                                                                       cell_h, 0, 0, cell_w // 2, cell_w // 2, 1) + b"\0" * 12)
    f._tglp_prefix = bytearray(36)
    f.cell_w, f.cell_h, f.max_char_w, f.baseline, f.sheet_format = cell_w, cell_h, cell_w, cell_h - 6, 0
    f.sheet_w = f.sheet_h = f.tex_h = sheet
    f.cols, f.rows = sheet // (cell_w + 1), sheet // (cell_h + 1)
    f.widths = [(1, cell_w // 2, cell_w // 2 + 2)]
    f.cmaps = [{"begin": 0, "end": 0xFFFF, "type": 2, "body": b"", "entries": {0x41: 0}}]
    f.bh = 1
    f.raw_blocks = np.zeros((sheet // 4, sheet // 4, 8), np.uint8)
    head = bytearray(0x1000)
    head[:4] = b"BNTX"
    f.brti = 0x20
    head[0x20:0x24] = b"BRTI"
    struct.pack_into("<IIIIIII", head, 0x20 + 28, 0x1D01, 0, sheet, sheet, 1, 1, 0)
    head[0xFF0:0xFF4] = b"BRTD"
    f.bntx_rlt = 0x1000
    f.bntx = head + b"_RLT" + bytes(0x3C)
    return f.build()
