"""Bitmap fonts drawn as images (PS1 TIM, PS2 TIM2, or raw 4/8-bit pixels anywhere in a file): the
Arabic letter shapes are drawn into the cells of the codes the character table gave them.

A font is a grid over an image:
    {"file", "stream"?, "pix": pixel data offset, "width", "height", "bpp": 4|8,
     "cell_w", "cell_h", "first": code of the first cell, "cols": cells a row (0 = width // cell_w),
     "pal": {"offset", "count", "kind": "ps1"|"rgba32", "swizzle": bool} (optional)}
A code (1 or 2 bytes, big-endian) is cell (code - first). The cell is cleared to the font's background
index and the shape is drawn in its ink, with the palette's in-between shades for the soft edges.
Each letter keeps its shape and its joining side is drawn on to the cell's edge with the joining
stroke (a kashida), so a word written cell after cell stays joined. Games with a width table per letter need that table too: not done here.
"""
from __future__ import annotations

import base64
import io
import struct
import unicodedata
from pathlib import Path

import numpy as np


# ------------------------------------------------------------------------ finding images
def find_images(data: bytes, base: int = 0, limit: int = 200) -> list[dict]:
    """TIM (PS1) and TIM2 (PS2) images with 4 or 8-bit pixels: a ready grid without the cell size."""
    out = []
    mv = memoryview(data)
    i = data.find(b"TIM2")
    while i != -1 and len(out) < limit:
        out += _tim2(mv, i, base)
        i = data.find(b"TIM2", i + 4)
    i = data.find(b"\x10\x00\x00\x00")
    while i != -1 and len(out) < limit:
        t = _tim(mv, i, base)
        if t:
            out.append(t)
        i = data.find(b"\x10\x00\x00\x00", i + 4)
    return sorted(out, key=lambda x: x["offset"])[:limit]


def _tim(mv, i: int, base: int) -> dict | None:
    if i + 20 > len(mv):
        return None
    flags = struct.unpack_from("<I", mv, i + 4)[0]
    if flags & ~0xB or flags & 3 > 1 or not flags & 8:
        return None  # 4/8-bit with a palette only (fonts)
    bpp = 4 if flags & 3 == 0 else 8
    p = i + 8
    blen, _x, _y, cw, chh = struct.unpack_from("<I4H", mv, p)
    if blen != 12 + cw * chh * 2 or not cw or not chh or cw * chh > 65536:
        return None
    pal = {"offset": base + p + 12, "count": cw * chh, "kind": "ps1", "swizzle": False}
    q = p + blen
    if q + 12 > len(mv):
        return None
    blen2, _x, _y, w, h = struct.unpack_from("<I4H", mv, q)
    if blen2 != 12 + w * h * 2 or not w or not h or q + blen2 > len(mv):
        return None
    width = w * (4 if bpp == 4 else 2)
    return {"kind": "TIM", "offset": base + i, "pix": base + q + 12, "width": width, "height": h, "bpp": bpp, "pal": pal}


def _tim2(mv, i: int, base: int) -> list[dict]:
    if i + 16 > len(mv):
        return []
    count = struct.unpack_from("<H", mv, i + 6)[0]
    align = 128 if mv[i + 5] == 1 else 16
    p = i + align
    out = []
    for _ in range(min(count, 64)):
        if p + 48 > len(mv):
            break
        total, clut_size, img_size, hsize, colors, _pf, _mip, clut_type, img_type, w, h = struct.unpack_from("<3I2H4B2H", mv, p)
        if not total or img_type not in (4, 5) or not w or not h:
            p += max(total, 48)
            continue
        bpp = 4 if img_type == 4 else 8
        pix = p + hsize
        pal = None
        if clut_size and clut_type & 0x3 in (2, 3):
            pal = {"offset": base + pix + img_size, "count": colors, "kind": "rgba32" if clut_type & 0x3 == 3 else "rgb24",
                   "swizzle": bpp == 8 and not clut_type & 0x80}
        elif clut_size and clut_type & 0x3 == 1:
            pal = {"offset": base + pix + img_size, "count": colors, "kind": "rgba16", "swizzle": bpp == 8 and not clut_type & 0x80}
        out.append({"kind": "TIM2", "offset": base + i, "pix": base + pix, "width": w, "height": h, "bpp": bpp, "pal": pal})
        p += total
    return out


def font_score(buf: bytes, img: dict, lo: int = 0) -> float:
    """How much an image looks like a font sheet (0..1): one background colour, and ink drawn as thin
    strokes (short runs) of medium density with empty lines between the rows of letters. Photos,
    textures and walls score low even with empty space around them."""
    try:
        arr = pixels(buf, img, lo)
    except (ValueError, TypeError):
        return 0.0
    if arr.size == 0:
        return 0.0
    bg = int(np.argmax(np.bincount(arr.reshape(-1), minlength=256)))
    ink = arr != bg
    n = int(ink.sum())
    if n < 40:
        return 0.0
    rows, cols = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0))
    box = ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    density = n / box.size
    starts = int((box[:, 1:] & ~box[:, :-1]).sum() + box[:, 0].sum())
    run = n / max(1, starts)  # mean width of a stroke along a row
    empty_rows = float((~box.any(1)).mean())
    score = 0.2 * (img.get("bpp") == 4)
    score += 0.25 * (0.08 <= density <= 0.55)
    score += 0.35 * max(0.0, min(1.0, (7 - run) / 4))  # strokes of 1-3 px: a font; long runs: a picture
    score += 0.2 * (0.04 <= empty_rows <= 0.7 or box.shape[0] <= 24)
    return round(score, 2)


# ------------------------------------------------------------------------ pixels and palette
def span(g: dict) -> tuple[int, int]:
    """The file's bytes a font needs (pixels and palette)."""
    lo = int(g["pix"])
    hi = lo + int(g["width"]) * int(g["height"]) * int(g["bpp"]) // 8
    pal = g.get("pal")
    if pal:
        n = {"ps1": 2, "rgba16": 2, "rgb24": 3, "rgba32": 4}[pal["kind"]] * int(pal["count"])
        lo, hi = min(lo, int(pal["offset"])), max(hi, int(pal["offset"]) + n)
    return lo, hi


def pixels(buf: bytes, g: dict, lo: int = 0) -> np.ndarray:
    w, h, bpp = int(g["width"]), int(g["height"]), int(g["bpp"])
    at = int(g["pix"]) - lo
    raw = np.frombuffer(buf, np.uint8, w * h * bpp // 8, at)
    if bpp == 8:
        return raw.reshape(h, w).copy()
    out = np.empty(w * h, np.uint8)
    out[0::2] = raw & 0x0F  # the low nibble is the first pixel (PS1 and PS2)
    out[1::2] = raw >> 4
    return out.reshape(h, w)


def put_pixels(buf: bytearray, g: dict, arr: np.ndarray, lo: int = 0) -> None:
    w, h, bpp = int(g["width"]), int(g["height"]), int(g["bpp"])
    at = int(g["pix"]) - lo
    flat = arr.reshape(-1).astype(np.uint8)
    if bpp == 8:
        buf[at:at + w * h] = flat.tobytes()
    else:
        buf[at:at + w * h // 2] = ((flat[0::2] & 0x0F) | (flat[1::2] << 4)).astype(np.uint8).tobytes()


def palette(buf: bytes, g: dict, lo: int = 0) -> np.ndarray | None:
    """(n, 3) colours, in pixel index order."""
    pal = g.get("pal")
    if not pal:
        return None
    n, at, kind = int(pal["count"]), int(pal["offset"]) - lo, pal["kind"]
    if kind in ("ps1", "rgba16"):
        v = np.frombuffer(buf, "<u2", n, at).astype(np.int32)
        rgb = np.stack([(v & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3], 1)
    else:
        step = 4 if kind == "rgba32" else 3
        rgb = np.frombuffer(buf, np.uint8, n * step, at).reshape(n, step)[:, :3].astype(np.int32)
    if pal.get("swizzle") and n >= 32:  # PS2 CSM1: in each 32 colours, 8-15 and 16-23 swap
        idx = np.arange(n)
        sw = idx.copy()
        part = idx % 32
        sw[(part >= 8) & (part < 16)] += 8
        sw[(part >= 16) & (part < 24)] -= 8
        rgb = rgb[sw]
    return rgb


def _cols(g: dict) -> int:
    return int(g.get("cols") or 0) or max(1, int(g["width"]) // int(g["cell_w"]))


def cell_of(g: dict, code: bytes) -> tuple[int, int] | None:
    """Top-left pixel of a code's cell, or None outside the image."""
    k = int.from_bytes(code, "big") - int(g.get("first", 0))
    cols = _cols(g)
    x, y = (k % cols) * int(g["cell_w"]), (k // cols) * int(g["cell_h"])
    if k < 0 or y + int(g["cell_h"]) > int(g["height"]) or x + int(g["cell_w"]) > int(g["width"]):
        return None
    return x, y


def _colours(arr: np.ndarray, pal: np.ndarray | None) -> tuple[int, int, list[int]]:
    """Background (the commonest index), ink (the commonest other one), and the indices in use sorted
    from background to ink (soft edges)."""
    counts = np.bincount(arr.reshape(-1), minlength=256)
    order = [int(i) for i in np.argsort(-counts) if counts[i]]
    bg = order[0]
    if len(order) > 1:
        ink = order[1]
    elif pal is not None:  # the colour farthest from the background
        d = ((pal.astype(np.int64) - pal[bg]) ** 2).sum(1)
        ink = int(np.argmax(d))
    else:
        ink = 15 if bg != 15 else 1
    used = order[:16]
    if pal is None:
        return bg, ink, [bg, ink]

    def lum(i):
        c = pal[i] if i < len(pal) else (0, 0, 0)
        return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    lb, li = lum(bg), lum(ink)
    lo_, hi_ = min(lb, li), max(lb, li)
    mids = sorted((i for i in used if lo_ < lum(i) < hi_ and i not in (bg, ink)), key=lambda i: abs(lum(i) - lb))
    return bg, ink, [bg, *mids, ink]  # a font with no letters yet: background and the brightest/darkest index


# ------------------------------------------------------------------------ drawing
def _form(ch: str) -> str:
    name = unicodedata.name(ch, "")
    for f in ("INITIAL", "MEDIAL", "FINAL"):
        if f" {f} FORM" in name:
            return f.lower()
    return "isolated"


_FORMS: dict[str, bytes] = {}


def _with_forms(font: Path) -> bytes:
    """The font with every Arabic presentation form mapped (Changa and most modern fonts draw them only
    through their shaping features)."""
    import os
    import tempfile
    from .fontmerge import add_presentation_forms
    key = f"{font}:{font.stat().st_mtime}"
    if key not in _FORMS:
        fd, tmp = tempfile.mkstemp(suffix=".ttf")
        os.close(fd)
        try:
            add_presentation_forms(font, Path(tmp))
            _FORMS[key] = Path(tmp).read_bytes()
        finally:
            os.unlink(tmp)
    return _FORMS[key]


def draw(buf: bytes, g: dict, assigned: dict[str, bytes], font: Path, lo: int = 0, log=print) -> bytes:
    """`buf` (the file's bytes from `lo`) with each assigned shape drawn in its code's cell."""
    from PIL import Image, ImageDraw, ImageFont
    out = bytearray(buf)
    arr = pixels(buf, g, lo)
    pal = palette(buf, g, lo)
    bg, ink, shades = _colours(arr, pal)
    cw, chh = int(g["cell_w"]), int(g["cell_h"])
    data = _with_forms(Path(font))
    probe = ImageFont.truetype(io.BytesIO(data), 100)
    top, bottom = probe.getbbox("ﻛﻠﺞﻲ")[1], probe.getbbox("ﻛﻠﺞﻲ")[3]
    size = max(4, int(100 * chh * 0.92 / max(1, bottom - top)))
    f = ImageFont.truetype(io.BytesIO(data), size)
    y0 = -f.getbbox("ﻛﻠﺞﻲ")[1] + max(0, (chh - (f.getbbox("ﻛﻠﺞﻲ")[3] - f.getbbox("ﻛﻠﺞﻲ")[1])) // 2)
    levels = len(shades)
    # the joining stroke: the rows the tatweel (ـ) inks, and how strongly
    tat = Image.new("L", (cw * 3, chh), 0)
    tb = f.getbbox("\u0640")
    ImageDraw.Draw(tat).text((-tb[0], y0), "\u0640" * 6, font=f, fill=255)
    stroke = np.asarray(tat, dtype=np.float32).max(1)[:, None] / 255.0  # (rows, 1)
    drawn = skipped = 0
    for ch, code in assigned.items():
        pos = cell_of(g, code)
        if not pos:
            skipped += 1
            continue
        x, y = pos
        if ch.isspace():
            arr[y:y + chh, x:x + cw] = bg
            continue
        box = f.getbbox(ch)
        gw = max(1, box[2] - box[0])
        img = Image.new("L", (gw, chh), 0)
        ImageDraw.Draw(img).text((-box[0], y0), ch, font=f, fill=255)
        if gw > cw:  # wider than its cell (a ligature): narrower, never taller
            img = img.resize((cw, chh), Image.LANCZOS)
        form = _form(ch)
        # the letter keeps its shape; the joining side is filled with the stroke to the cell's edge
        left = (cw - img.width) // 2 if form in ("medial", "isolated") else cw - img.width if form == "initial" else 0
        cell = Image.new("L", (cw, chh), 0)
        cell.paste(img, (left, 0))
        a = np.asarray(cell, dtype=np.float32) / 255.0
        ink_cols = np.flatnonzero(a.max(0) > 0.3)
        if len(ink_cols):
            first, last = int(ink_cols[0]), int(ink_cols[-1])
            if form in ("initial", "medial"):  # joins on its left
                a[:, :first + 1] = np.maximum(a[:, :first + 1], stroke)
            if form in ("final", "medial"):  # joins on its right
                a[:, last:] = np.maximum(a[:, last:], stroke)
        idx = np.clip(np.rint(a * (levels - 1)), 0, levels - 1).astype(int)
        arr[y:y + chh, x:x + cw] = np.array(shades, np.uint8)[idx]
        drawn += 1
    put_pixels(out, g, arr, lo)
    if skipped:
        log(f"{skipped} شكلاً رموزها خارج صورة الخط: وسّع الصورة أو غيّر «رموز للعربية»")
    return bytes(out)


def preview_png(buf: bytes, g: dict, lo: int = 0, mark: list[bytes] | None = None, zoom: int = 2) -> str:
    """The font as a PNG (data URL) with its grid, and the cells of `mark` (the Arabic codes) outlined."""
    from PIL import Image, ImageDraw
    arr = pixels(buf, g, lo)
    pal = palette(buf, g, lo)
    if pal is not None and len(pal) > int(arr.max()):
        rgb = pal[arr].astype(np.uint8)
    else:
        v = (arr.astype(np.int32) * 255 // max(1, int(arr.max()))).astype(np.uint8)
        rgb = np.stack([v, v, v], -1)
    img = Image.fromarray(rgb, "RGB").resize((arr.shape[1] * zoom, arr.shape[0] * zoom), Image.NEAREST)
    d = ImageDraw.Draw(img)
    if g.get("cell_w") and g.get("cell_h"):
        cw, chh = int(g["cell_w"]) * zoom, int(g["cell_h"]) * zoom
        for x in range(0, img.width, cw):
            d.line([(x, 0), (x, img.height)], fill=(60, 90, 160))
        for y in range(0, img.height, chh):
            d.line([(0, y), (img.width, y)], fill=(60, 90, 160))
        for code in mark or []:
            pos = cell_of(g, code)
            if pos:
                d.rectangle([pos[0] * zoom, pos[1] * zoom, pos[0] * zoom + cw - 1, pos[1] * zoom + chh - 1], outline=(240, 160, 40))
    out = io.BytesIO()
    img.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def clean(g: dict) -> dict:
    n = {k: int(g[k]) for k in ("pix", "width", "height", "cell_w", "cell_h")}
    n.update(file=str(g["file"]), bpp=8 if int(g.get("bpp", 4)) == 8 else 4, first=int(g.get("first", 0)), cols=int(g.get("cols") or 0))
    if min(n["width"], n["height"], n["cell_w"], n["cell_h"]) <= 0 or n["width"] * n["height"] > 4096 * 4096:
        raise ValueError("أبعاد الخط غير صحيحة")
    if g.get("stream"):
        n["stream"] = {"kind": "gzip" if g["stream"].get("kind") == "gzip" else "zlib", "offset": int(g["stream"]["offset"])}
    pal = g.get("pal")
    if pal:
        kind = pal.get("kind") if pal.get("kind") in ("ps1", "rgba16", "rgb24", "rgba32") else "ps1"
        n["pal"] = {"offset": int(pal["offset"]), "count": max(1, min(256, int(pal["count"]))), "kind": kind, "swizzle": bool(pal.get("swizzle"))}
    return n


# ------------------------------------------------------------------------ tests
def new_tim(width: int, height: int, glyph_rows: list[tuple[int, int]] = (), bpp: int = 4) -> bytes:
    """A TIM with a grey ramp palette, background 0 and some ink (index 15) at (x, y) pixels."""
    colors = 16 if bpp == 4 else 256
    pal = b"".join(struct.pack("<H", (v >> 3) | ((v >> 3) << 5) | ((v >> 3) << 10))
                   for v in np.linspace(0, 255, colors).astype(int))
    arr = np.zeros((height, width), np.uint8)
    for x, y in glyph_rows:
        arr[y, x] = colors - 1
    if bpp == 4:
        flat = arr.reshape(-1)
        pix = ((flat[0::2] & 15) | (flat[1::2] << 4)).astype(np.uint8).tobytes()
        w16 = width // 4
    else:
        pix = arr.tobytes()
        w16 = width // 2
    clut = struct.pack("<I4H", 12 + len(pal), 0, 480, colors, 1) + pal
    img = struct.pack("<I4H", 12 + len(pix), 320, 0, w16, height) + pix
    return struct.pack("<II", 0x10, 8 | (0 if bpp == 4 else 1)) + clut + img
