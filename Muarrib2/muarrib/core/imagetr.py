"""Translate text drawn into a game's images, in stages the user checks one by one:

  1. find where the text is     detect() from the pixels (fast, plain backgrounds), or the vision
                                model's boxes snapped to the text (find_boxes, any image)
  2. the user fixes the boxes   (images page)
  3. read and translate         Reader.read_line(): the text of each box and its kind
                                (speech, caption, ui, sign, sfx, none), then the usual translator
  4. the user fixes the text    (images page)
  5. draw the Arabic            render(): each box erased with the colour around it (transparent
                                stays transparent), the Arabic drawn mirrored to the right, centred,
                                or fitted into a box (wrapped onto several lines)

Pixel detection rejects what looks like a drawing (comic panels, frames, big pictures), which a
plain white page full of manga panels otherwise passes for "lines of text".
"""
from __future__ import annotations

import base64
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import arabic

EXTS = (".png", ".jpg", ".jpeg", ".webp")
INK_DIFF = 48          # colour distance from the background that counts as text
PLAIN_SHARE = 0.70     # share of the image that must be background
KINDS = ("speech", "caption", "ui", "sign", "sfx", "none")
TRANSLATE_KINDS = ("speech", "caption", "ui")   # ticked by default; signs and sound effects are not


@dataclass
class Box:
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def w(self) -> int:
        return self.x1 - self.x0

    @property
    def h(self) -> int:
        return self.y1 - self.y0

    def list(self) -> list[int]:
        return [self.x0, self.y0, self.x1, self.y1]


@dataclass
class Layout:
    size: tuple[int, int]
    plain: bool
    transparent: bool = False
    bg: tuple = (255, 255, 255, 255)
    boxes: list[Box] = field(default_factory=list)
    reason: str = ""


def _rgba(data: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(data))
    im.load()
    return im.convert("RGBA")


def size_of(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


def analyze(data: bytes) -> Layout:
    """Background of the image and (for plain ones) the boxes of its text lines."""
    im = _rgba(data)
    a = np.asarray(im).astype(np.int16)
    h, w = a.shape[:2]
    if w < 16 or h < 10:
        return Layout((w, h), False, reason="small")
    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    # transparent: most of the border, or (text cropped tight to the edges) most of the image
    transparent = (border[:, 3] < 16).mean() > 0.8 or (a[:, :, 3] < 16).mean() > 0.4
    if transparent:
        ink = a[:, :, 3] > 60
        bg = (0, 0, 0, 0)
    else:
        bg_rgb = np.median(border[:, :3], axis=0)
        bg = tuple(int(v) for v in bg_rgb) + (255,)
        if np.abs(border[:, :3] - bg_rgb).max(axis=1).mean() > 24:
            return Layout((w, h), False, False, bg, reason="busy border")
        ink = np.abs(a[:, :, :3] - bg_rgb).max(axis=2) > INK_DIFF
    if 1 - ink.mean() < PLAIN_SHARE:
        return Layout((w, h), False, transparent, bg, reason="not plain")
    boxes = _lines(ink, w, h, transparent)
    return Layout((w, h), True, transparent, bg, boxes, "" if boxes else "no text")


def detect(data: bytes) -> list[Box]:
    """Fast detection: the text lines of a plain image (none for other images)."""
    lay = analyze(data)
    return lay.boxes if lay.plain else []


def _runs(flags: np.ndarray, gap: int) -> list[tuple[int, int]]:
    """[start, end) spans of True, joining spans separated by fewer than gap False."""
    idx = np.flatnonzero(flags)
    if not len(idx):
        return []
    out, start, prev = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - prev > gap:
            out.append((start, prev + 1))
            start = i
        prev = i
    out.append((start, prev + 1))
    return out


def looks_like_drawing(seg: np.ndarray, w: int, h: int, transparent: bool = False) -> bool:
    bh, bw = seg.shape
    # several straight lines right across: panel borders (letters never fill 80% of a row)
    if bh > 60 and (seg.mean(axis=1) > 0.8).sum() >= 2:
        return True
    # a big block of an opaque image is a picture (a transparent title is the image itself)
    if not transparent and bh > h * 0.35 and bh * bw > w * h * 0.2:
        return True
    return _framed(seg)


def _framed(seg: np.ndarray) -> bool:
    """A comic panel or a framed picture rather than a line of text: straight lines along its edges.
    (Size alone can't tell: a big title fills its image too. Unframed drawings are left to the
    model, which reads them as kind "none".)"""
    bh, bw = seg.shape
    rows_full = (seg.mean(axis=1) > 0.6)              # straight lines across the box: frame edges
    cols_full = (seg.mean(axis=0) > 0.6)
    if bh > 40 and bw > 40 and (rows_full[:3].any() or rows_full[-3:].any()) \
            and (cols_full[:3].any() or cols_full[-3:].any()):
        return True
    return False


def _lines(ink: np.ndarray, w: int, h: int, transparent: bool = False) -> list[Box]:
    rows = ink.sum(axis=1) > 0
    boxes = []
    for y0, y1 in _runs(rows, max(2, h // 200)):
        band = ink[y0:y1]
        bh = y1 - y0
        if bh < 6 or band.sum() < 20:
            continue                        # specks
        # parts of one row far apart (a label and its value) are separate lines
        for x0, x1 in _runs(band.sum(axis=0) > 0, max(12, bh * 3)):
            seg = band[:, x0:x1]
            ys = np.flatnonzero(seg.sum(axis=1) > 0)
            if seg.sum() < 20:
                continue
            seg = seg[ys[0]:ys[-1] + 1]
            if looks_like_drawing(seg, w, h, transparent):
                continue
            boxes.append(Box(int(x0), int(y0 + ys[0]), int(x1), int(y0 + ys[-1] + 1)))
    return boxes


def _ring(a: np.ndarray, box: Box, pad: int = 4) -> np.ndarray:
    """Pixels just outside the box (its surroundings)."""
    h, w = a.shape[:2]
    x0, y0, x1, y1 = max(0, box.x0 - pad), max(0, box.y0 - pad), min(w, box.x1 + pad), min(h, box.y1 + pad)
    parts = [a[y0, x0:x1], a[y1 - 1, x0:x1], a[y0:y1, x0], a[y0:y1, x1 - 1]]
    return np.concatenate(parts)


def local_bg(a: np.ndarray, box: Box) -> tuple:
    c = np.median(_ring(a, box), axis=0)
    return tuple(int(v) for v in c[:4]) if len(c) >= 4 else tuple(int(v) for v in c[:3]) + (255,)


def snap(data: bytes, box: Box, margin: float = 0.08) -> Box | None:
    """Tighten a rough box (from the model) to the ink inside it; None if it holds no ink."""
    a = np.asarray(_rgba(data)).astype(np.int16)
    h, w = a.shape[:2]
    mx, my = int(box.w * margin) + 2, int(box.h * margin) + 2
    b = Box(max(0, box.x0 - mx), max(0, box.y0 - my), min(w, box.x1 + mx), min(h, box.y1 + my))
    if b.w < 4 or b.h < 4:
        return None
    sub = a[b.y0:b.y1, b.x0:b.x1]
    bg = np.array(local_bg(a, b))
    if bg[3] < 16:
        ink = sub[:, :, 3] > 60
    else:
        ink = np.abs(sub[:, :, :3] - bg[:3]).max(axis=2) > INK_DIFF
    ys, xs = np.flatnonzero(ink.any(axis=1)), np.flatnonzero(ink.any(axis=0))
    if not len(ys) or ink.sum() < 12:
        return None
    return Box(b.x0 + int(xs[0]), b.y0 + int(ys[0]), b.x0 + int(xs[-1]) + 1, b.y0 + int(ys[-1]) + 1)


def crop(data: bytes, box: Box, pad: int = 6) -> bytes:
    """The box on a contrasting background, enlarged when small (easier for the model to read)."""
    im = _rgba(data)
    w, h = im.size
    c = im.crop((max(0, box.x0 - pad), max(0, box.y0 - pad), min(w, box.x1 + pad), min(h, box.y1 + pad)))
    ink = c
    arr = np.asarray(c)
    if arr[:, :, 3].min() < 255:  # transparent: put it on a background it contrasts with
        solid = arr[:, :, 3] > 60
        lum = arr[:, :, :3][solid].mean() if solid.any() else 0
        back = Image.new("RGBA", c.size, (30, 30, 30, 255) if lum > 140 else (245, 245, 245, 255))
        back.alpha_composite(c)
        ink = back
    ink = ink.convert("RGB")
    small = min(ink.width, ink.height)
    if small < 48:
        f = 48 / small
        ink = ink.resize((int(ink.width * f), int(ink.height * f)), Image.LANCZOS)
    out = io.BytesIO()
    ink.save(out, "PNG")
    return out.getvalue()


# ------------------------------------------------------------------ the vision model
READ_PROMPT = (
    "This image is a part of a video game image. Copy the text in it exactly as written, in its original "
    "language and script (vertical Japanese: read top to bottom, right to left), without translating. "
    "Then say what kind of text it is: speech (a character talking or thinking, a speech bubble), caption "
    "(narration, instructions, a message to the player), ui (a button, menu or title), sign (writing on "
    "something in the scene), sfx (a sound effect), or none (no readable text, only a drawing). "
    'Reply with JSON only: {"text": "...", "kind": "speech|caption|ui|sign|sfx|none"}')

FIND_PROMPT = (
    "Find every piece of readable text in this video game image: speech bubbles, narration boxes, "
    "captions, instructions, buttons, titles and signs. Ignore drawings without text. "
    "Reply with JSON only: {\"boxes\": [[x0, y0, x1, y1], ...]}, coordinates as integers from 0 to 1000 "
    "relative to the image width (x) and height (y), one box per text block.")


def _image_url(png: bytes, mime: str = "png") -> str:
    return f"data:image/{mime};base64," + base64.b64encode(png).decode()


def _json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        v = json.loads(m.group(0), strict=False)
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


class Reader:
    """The vision model loaded in LM Studio: finds text boxes and reads them."""

    def __init__(self, base: str, model: str, timeout: int = 180):
        self.base, self.model, self.timeout = base.rstrip("/"), model, timeout

    def _ask(self, prompt: str, png: bytes, max_tokens: int = 400) -> str:
        import requests
        r = requests.post(f"{self.base}/chat/completions", json={
            "model": self.model, "temperature": 0, "max_tokens": max_tokens, "reasoning_effort": "none",
            # the image first: with the instruction first, Gemma 4 in LM Studio often doesn't see the
            # image and answers "Please provide the image…" (Forever Time's manga pages)
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": _image_url(png)}},
                {"type": "text", "text": prompt}]}],
        }, timeout=self.timeout)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""

    def read_line(self, png: bytes) -> tuple[str, str]:
        """(text, kind) of one box's crop."""
        return parse_reading(self._ask(READ_PROMPT, png))

    def find_boxes(self, data: bytes) -> list[Box]:
        """Text boxes the model sees in the whole image, snapped to the ink inside them."""
        im = _rgba(data)
        w, h = im.size
        view = im.convert("RGB")
        if max(w, h) > 1280:  # the model sees a limited resolution anyway
            f = 1280 / max(w, h)
            view = view.resize((int(w * f), int(h * f)), Image.LANCZOS)
        out = io.BytesIO()
        view.save(out, "PNG")
        return boxes_from_model(self._ask(FIND_PROMPT, out.getvalue(), 1500), data)


def parse_reading(raw: str) -> tuple[str, str]:
    d = _json(raw)
    if d:
        text, kind = str(d.get("text") or ""), str(d.get("kind") or "").lower()
    else:  # a model that ignored the format: the whole reply is the text
        text, kind = clean_reading(raw), ""
    text = clean_reading(text)
    if kind not in KINDS:
        kind = "none" if not text else "caption"
    if not text:
        kind = "none"
    return text, kind


def boxes_from_model(raw: str, data: bytes) -> list[Box]:
    w, h = size_of(data)
    boxes = []
    for b in _json(raw).get("boxes") or []:
        if not isinstance(b, (list, tuple)) or len(b) != 4:
            continue
        try:
            x0, y0, x1, y1 = (float(v) for v in b)
        except (TypeError, ValueError):
            continue
        box = Box(int(min(x0, x1) * w / 1000), int(min(y0, y1) * h / 1000),
                  int(max(x0, x1) * w / 1000) + 1, int(max(y0, y1) * h / 1000) + 1)
        s = snap(data, box)
        if s and s.w >= 4 and s.h >= 4 and not any(_overlap(s, o) > 0.7 for o in boxes):
            boxes.append(s)
    return sorted(boxes, key=lambda b: (b.y0, b.x0))


def _overlap(a: Box, b: Box) -> float:
    ix = max(0, min(a.x1, b.x1) - max(a.x0, b.x0))
    iy = max(0, min(a.y1, b.y1) - max(a.y0, b.y0))
    small = min(a.w * a.h, b.w * b.h) or 1
    return ix * iy / small


# the model talking about the request instead of reading (no image seen, apologies): never text
_META_RE = re.compile(r"(provide|upload|share|send|attach)\s+(the|an|your)\s+image|can(no|')?t\s+see|"
                      r"no\s+image|i('m| am)\s+(sorry|unable)|as an ai|i can(no|')t\s+(read|extract|help)|"
                      r"الصورة\s+(التي|المرفقة)|يرجى\s+(تقديم|إرفاق)", re.I)
_CJK = r"[぀-ヿ㐀-鿿＀-￯]"


def clean_reading(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = text.strip("`").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    if text.upper().rstrip(".") in ("NONE", "NO TEXT", "") or len(text) > 400 or _META_RE.search(text):
        return ""
    # vertical Japanese comes back one column per line: joined without spaces
    text = re.sub(rf"(?<={_CJK})\s+(?={_CJK})", "", text)
    return " ".join(text.split())


# ------------------------------------------------------------------ drawing
ALIGNS = ("auto", "right", "center", "left")


def _ink_colour(a: np.ndarray, box: Box, bg: tuple) -> tuple:
    sub = a[box.y0:box.y1, box.x0:box.x1]
    if bg[3] < 16:
        px = sub[sub[:, :, 3] > 160]
    else:
        px = sub[np.abs(sub[:, :, :3] - np.array(bg[:3])).max(axis=2) > INK_DIFF * 2]
    if not len(px):
        return (0, 0, 0, 255) if sum(bg[:3]) > 380 else (255, 255, 255, 255)
    c = np.median(px, axis=0)
    return (int(c[0]), int(c[1]), int(c[2]), 255)


def _centred(box: Box, width: int) -> bool:
    return abs((box.x0 + box.x1) / 2 - width / 2) < width * 0.04


def _hex(colour: str) -> tuple | None:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (colour or "").strip())
    if not m:
        return None
    v = m.group(1)
    return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16), 255)


def _wrap(draw, words: list[str], font, width: int) -> list[str]:
    """Words (reading order) into lines that fit width; each line is shaped and ordered for drawing."""
    lines, cur = [], []
    for word in words:
        trial = " ".join(cur + [word])
        l, t, r, b = draw.textbbox((0, 0), arabic.prepare(trial, "full"), font=font)
        if cur and r - l > width:
            lines.append(" ".join(cur))
            cur = [word]
        else:
            cur.append(word)
    if cur:
        lines.append(" ".join(cur))
    return [arabic.prepare(x, "full") for x in lines]


def _fit(draw, ar: str, font_path: Path, place: Box, size_hint: int = 0):
    """The biggest size (or the given one) whose wrapped Arabic fits in place: (font, lines, gap)."""
    words = ar.replace("\n", " ").split()
    size = size_hint or max(8, place.h)
    while True:
        f = ImageFont.truetype(str(font_path), size)
        lines = _wrap(draw, words, f, place.w)
        gap = int(size * 0.25)
        heights = [draw.textbbox((0, 0), x, font=f) for x in lines]
        total = sum(b[3] - b[1] for b in heights) + gap * (len(lines) - 1)
        widest = max((b[2] - b[0] for b in heights), default=0)
        if size_hint or size <= 8 or (total <= place.h and widest <= place.w):
            return f, lines, gap
        size -= 1


def render(data: bytes, layout: Layout | None, lines: list, font: Path, fmt: str = "") -> bytes:
    """data with each line erased and redrawn in Arabic. lines: (box, Arabic[, style]), style =
    {"size": px, "align": auto|right|center|left, "dx": px, "dy": px, "color": "#rrggbb",
    "hide": True (erase only), "fit": True (fit wrapped inside the box), "place": [x0,y0,x1,y1]
    (fit wrapped inside this box instead)}. Each box is erased with the colour around it.
    Arabic is shaped and ordered here (Pillow without raqm draws glyphs left to right)."""
    src = Image.open(io.BytesIO(data))
    fmt = (fmt or src.format or "PNG").upper()
    im = src.convert("RGBA")
    a = np.asarray(im).astype(np.int16)
    w, h = im.size
    layout = layout or analyze(data)
    draw = ImageDraw.Draw(im)
    lines = [(ln[0], ln[1], dict(ln[2]) if len(ln) > 2 and ln[2] else {}) for ln in lines]
    left_margin = min((b.x0 for b, _, _ in lines), default=0)
    plans = []
    for box, ar, st in lines:
        if layout.transparent:
            fill = (0, 0, 0, 0)
        elif layout.plain:
            fill = layout.bg
        else:
            fill = local_bg(a, box)
        colour = _hex(st.get("color", "")) or _ink_colour(a, box, fill)
        plans.append([box, ar, st, colour, 0, fill])
    for box, _ar, _st, _c, _s, fill in plans:  # erase everything first: a new line may run over an old one
        pad = 2 if not layout.plain else 3
        draw.rectangle((max(0, box.x0 - pad), max(0, box.y0 - pad), min(w, box.x1 + pad) - 1,
                        min(h, box.y1 + pad) - 1), fill=fill)

    def align_of(box, st):
        al = st.get("align") or "auto"
        if al == "auto":
            return "center" if _centred(box, w) else "right"
        return al

    # one-line drawing: the size each line needs, then one size for lines of the same original height
    single = [p for p in plans if not (p[2].get("fit") or p[2].get("place"))]
    for p in single:
        box, ar, st = p[0], p[1], p[2]
        text = arabic.prepare(ar, "full").replace("\n", " ")
        if align_of(box, st) == "center":
            avail = max(box.w, int(w * 0.9) if layout.plain else box.w)
        else:
            avail = (w - box.x0) - left_margin if layout.plain else box.w
        size = max(8, int(box.h * 1.15))
        while size > 8:
            l, t, r, b = draw.textbbox((0, 0), text, font=ImageFont.truetype(str(font), size))
            if r - l <= avail:
                break
            size -= 1
        p[4] = size
    for p in single:
        same = [q[4] for q in single if abs(q[0].h - p[0].h) <= max(2, p[0].h * 0.15)]
        p[4] = min(same)
    for box, ar, st, colour, size, _fill in plans:
        if st.get("hide") or not ar.strip():
            continue
        dx, dy = int(st.get("dx") or 0), int(st.get("dy") or 0)
        if st.get("fit") or st.get("place"):
            pl = Box(*st["place"]) if st.get("place") else box
            f, rows, gap = _fit(draw, ar, font, pl, int(st.get("size") or 0))
            bbs = [draw.textbbox((0, 0), x, font=f) for x in rows]
            total = sum(b[3] - b[1] for b in bbs) + gap * (len(rows) - 1)
            y = pl.y0 + (pl.h - total) / 2 + dy
            al = st.get("align") or "center"
            for row, (l, t, r, b) in zip(rows, bbs):
                tw = r - l
                x = pl.x1 - tw if al in ("right", "auto") and st.get("align") else \
                    pl.x0 if al == "left" else pl.x0 + (pl.w - tw) / 2
                draw.text((x + dx - l, y - t), row, font=f, fill=colour)
                y += (b - t) + gap
            continue
        if st.get("size"):
            size = max(6, int(st["size"]))
        f = ImageFont.truetype(str(font), size)
        text = arabic.prepare(ar, "full").replace("\n", " ")
        l, t, r, b = draw.textbbox((0, 0), text, font=f)
        tw, th = r - l, b - t
        cy = (box.y0 + box.y1) / 2
        al = align_of(box, st)
        if al == "center":
            x = (w - tw) / 2 if _centred(box, w) else box.x0 + (box.w - tw) / 2
        elif al == "left":
            x = box.x0
        elif st.get("align", "auto") == "auto" and layout.plain:
            x = (w - box.x0) - tw                 # mirror the left margin to the right
        else:
            x = box.x1 - tw
        x = max(0, min(w - tw, x + dx))
        draw.text((x - l, cy - th / 2 - t + dy), text, font=f, fill=colour)
    out = io.BytesIO()
    if fmt in ("JPEG", "JPG"):
        im.convert("RGB").save(out, "JPEG", quality=95)
    elif fmt == "WEBP":
        im.save(out, "WEBP", lossless=True)
    else:
        if src.mode == "RGB":
            im = im.convert("RGB")
        im.save(out, "PNG")
    return out.getvalue()
