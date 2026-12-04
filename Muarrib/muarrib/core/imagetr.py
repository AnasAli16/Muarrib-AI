"""Translate text drawn into a game's images: find the text lines, have the local model read them,
translate them like any other game text, and redraw them in Arabic.

Only images with a plain background are handled: one flat colour (a white instructions screen) or
transparency (a button or title drawn over the scene, like "NEW GAME" as its own PNG). There the
old text can be erased by filling its box with the background, with no inpainting. Photos and
painted backgrounds are skipped.

Steps:
  analyze(image)  -> Layout: background, text colour, and the box of each text line (found from the
                     pixels, so the boxes are exact and in reading order)
  Reader.read()   -> the text of one line, read by the vision model from a crop of that line
  render()        -> the image with each line erased and its Arabic drawn in its place, mirrored to
                     the right edge (or centred if it was centred)
"""
from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import arabic

EXTS = (".png", ".jpg", ".jpeg", ".webp")
INK_DIFF = 48          # colour distance from the background that counts as text
PLAIN_SHARE = 0.70     # share of the image that must be background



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


def analyze(data: bytes) -> Layout:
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
        if np.abs(border[:, :3] - bg_rgb).max(axis=1).mean() > 24:
            return Layout((w, h), False, reason="busy border")
        ink = np.abs(a[:, :, :3] - bg_rgb).max(axis=2) > INK_DIFF
        bg = tuple(int(v) for v in bg_rgb) + (255,)
    share = 1 - ink.mean()
    if share < PLAIN_SHARE:
        return Layout((w, h), False, transparent, bg, reason="not plain")
    boxes = _lines(ink, h)
    return Layout((w, h), True, transparent, bg, boxes, "" if boxes else "no text")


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


def _lines(ink: np.ndarray, h: int) -> list[Box]:
    rows = ink.sum(axis=1) > 0
    boxes = []
    for y0, y1 in _runs(rows, max(2, h // 200)):
        band = ink[y0:y1]
        bh = y1 - y0
        if bh < 6 or band.sum() < 20:
            continue                        # specks
        # a tall band may be big title text or a drawing: the model tells (it answers NONE)
        # parts of one row far apart (a label and its value) are separate lines
        for x0, x1 in _runs(band.sum(axis=0) > 0, max(12, bh * 3)):
            seg = band[:, x0:x1]
            ys = np.flatnonzero(seg.sum(axis=1) > 0)
            if seg.sum() < 20:
                continue
            boxes.append(Box(int(x0), int(y0 + ys[0]), int(x1), int(y0 + ys[-1] + 1)))
    return boxes


def crop(data: bytes, box: Box, pad: int = 6) -> bytes:
    """The line on a plain light background, enlarged when small (easier for the model to read)."""
    im = _rgba(data)
    w, h = im.size
    c = im.crop((max(0, box.x0 - pad), max(0, box.y0 - pad), min(w, box.x1 + pad), min(h, box.y1 + pad)))
    ink = c.copy()
    if c.getextrema()[3][0] < 255:  # transparent: put it on a background it contrasts with
        lum = np.asarray(c)[:, :, :3][np.asarray(c)[:, :, 3] > 60].mean() if (np.asarray(c)[:, :, 3] > 60).any() else 0
        back = Image.new("RGBA", c.size, (30, 30, 30, 255) if lum > 140 else (245, 245, 245, 255))
        back.alpha_composite(c)
        ink = back
    ink = ink.convert("RGB")
    if ink.height < 48:
        f = 48 / ink.height
        ink = ink.resize((int(ink.width * f), 48), Image.LANCZOS)
    out = io.BytesIO()
    ink.save(out, "PNG")
    return out.getvalue()


# ------------------------------------------------------------------ reading
READ_PROMPT = ("This image shows one line of text from a video game. Copy the text exactly as written, "
               "in its original language and script, without translating or explaining. "
               "If there is no readable text, reply NONE.")


class Reader:
    """Reads the text of a line crop with the vision model loaded in LM Studio."""

    def __init__(self, base: str, model: str, timeout: int = 180):
        self.base, self.model, self.timeout = base.rstrip("/"), model, timeout

    def read(self, png: bytes) -> str:
        import requests
        url = "data:image/png;base64," + base64.b64encode(png).decode()
        r = requests.post(f"{self.base}/chat/completions", json={
            "model": self.model, "temperature": 0, "max_tokens": 300, "reasoning_effort": "none",
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": READ_PROMPT},
                {"type": "image_url", "image_url": {"url": url}}]}],
        }, timeout=self.timeout)
        r.raise_for_status()
        return clean_reading(r.json()["choices"][0]["message"]["content"] or "")


def clean_reading(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = text.strip("`").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    if text.upper().rstrip(".") in ("NONE", "NO TEXT", "") or len(text) > 300:
        return ""
    return " ".join(text.split())


# ------------------------------------------------------------------ drawing
def _ink_colour(im: Image.Image, box: Box, layout: Layout) -> tuple:
    a = np.asarray(im.crop((box.x0, box.y0, box.x1, box.y1))).astype(np.int16)
    if layout.transparent:
        px = a[a[:, :, 3] > 160]
    else:
        px = a[np.abs(a[:, :, :3] - np.array(layout.bg[:3])).max(axis=2) > INK_DIFF * 2]
    if not len(px):
        return (0, 0, 0, 255) if sum(layout.bg[:3]) > 380 else (255, 255, 255, 255)
    c = np.median(px, axis=0)
    return (int(c[0]), int(c[1]), int(c[2]), 255)


def _centred(box: Box, width: int) -> bool:
    return abs((box.x0 + box.x1) / 2 - width / 2) < width * 0.04


def render(data: bytes, layout: Layout, lines: list[tuple[Box, str]], font: Path, fmt: str = "") -> bytes:
    """data with each (box, Arabic) line erased and redrawn. Arabic is shaped and put in visual
    order here (Pillow without raqm draws glyphs left to right as given)."""
    src = Image.open(io.BytesIO(data))
    fmt = fmt or (src.format or "PNG")
    im = src.convert("RGBA")
    w, h = im.size
    draw = ImageDraw.Draw(im)
    left_margin = min((b.x0 for b, _ in lines), default=0)
    plans = []
    for box, ar in lines:
        colour = _ink_colour(im, box, layout)
        plans.append((box, ar, colour))
    for box, _ar, _c in plans:  # erase everything first: a new line may run over an old one
        pad = 3
        draw.rectangle((max(0, box.x0 - pad), max(0, box.y0 - pad), min(w, box.x1 + pad), min(h, box.y1 + pad)),
                       fill=layout.bg)
    for box, ar, colour in plans:
        text = arabic.prepare(ar, "full").replace("\n", " ")
        if _centred(box, w):
            avail = max(box.w, int(w * 0.9) if layout.plain else box.w)
        else:
            right = w - box.x0                   # mirror the left margin to the right
            avail = right - left_margin
        size = max(8, int(box.h * 1.15))
        f = ImageFont.truetype(str(font), size)
        while size > 8:
            f = ImageFont.truetype(str(font), size)
            l, t, r, b = draw.textbbox((0, 0), text, font=f)
            if r - l <= avail:
                break
            size -= 1
        l, t, r, b = draw.textbbox((0, 0), text, font=f)
        tw, th = r - l, b - t
        cy = (box.y0 + box.y1) / 2
        x = (w - tw) / 2 if _centred(box, w) else (w - box.x0) - tw
        x = max(0, min(w - tw, x))
        draw.text((x - l, cy - th / 2 - t), text, font=f, fill=colour)
    out = io.BytesIO()
    fmt = fmt.upper()
    if fmt in ("JPEG", "JPG"):
        im.convert("RGB").save(out, "JPEG", quality=95)
    elif fmt == "WEBP":
        im.save(out, "WEBP", lossless=True)
    else:
        if src.mode == "P" or src.mode == "RGB":
            im = im.convert("RGB") if src.mode == "RGB" else im
        im.save(out, "PNG")
    return out.getvalue()
