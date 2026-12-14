"""Signed-distance-field atlas for TextMeshPro, made from a TTF.

Our Unity font plugin (MuarribTMP) turns this atlas + glyph table into a TMP_FontAsset at
runtime and adds it as a fallback to the game's own TMP fonts, so Arabic shows up in any
TextMeshPro text without touching the game's assets.

Arabic must be shaped into presentation forms beforehand (fontmerge.add_presentation_forms
maps those code points in the TTF), so each character is one glyph here.

Output: <out_dir>/arabic_sdf.png (alpha = distance field) and arabic_sdf.json:
  {"face": {...TMP FaceInfo...}, "glyphs": [{"id", "x", "y", "w", "h", "xo", "yo", "adv"}, ...]}
Glyph x/y are atlas pixels with y measured from the top, as TMP_Glyph expects.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

POINT_SIZE = 48      # sampling size of the atlas
PADDING = 5          # distance-field spread in atlas pixels (TMP _GradientScale = PADDING + 1)
OVERSAMPLE = 8       # glyphs are drawn this much larger, then reduced to the distance field
# Empty atlas pixels between glyphs. TMP widens each glyph's quad by the padding of the game's
# own material (outline, shadow), which can exceed ours: with glyphs packed tight it then samples
# the neighbours (bars under words, cut-off tops). Seen in Cuphead's outlined fonts.
GAP = 16


def _sdf(mask: np.ndarray, spread_hi: float) -> np.ndarray:
    from scipy.ndimage import distance_transform_edt
    inside = mask > 127
    d_out = distance_transform_edt(~inside)
    d_in = distance_transform_edt(inside)
    signed = d_in - d_out  # >0 inside
    return np.clip(0.5 + signed / (2 * spread_hi), 0, 1)


def _cmap(ttf: Path) -> set[int]:
    import io
    from fontTools.ttLib import TTFont
    with TTFont(io.BytesIO(Path(ttf).read_bytes()), lazy=True) as f:  # no file left open
        return set((f.getBestCmap() or {}).keys())


# Arabic at the game's font size reads smaller than Latin capitals, and its dots and tails go
# below the Latin baseline, where game layouts (Cuphead's difficulty card) put other things.
SCALE = 0.8    # Changa's Arabic spans ~0.98 em (dots below + tall strokes) vs ~0.71 for Latin caps
RAISE = 0.05   # lifted a little so its dots stay near the Latin baseline (game layouts are made for caps)


# What the atlas holds: Arabic letters, digits and punctuation, and the presentation forms Muarrib
# shapes text into (only those the font has)
ARABIC_RANGES = ((0x0600, 0x06FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
FILES = ("arabic_sdf.png", "arabic_sdf.json", "arabic_sdf.txt")


def atlas_chars(ttf: Path) -> str:
    from . import display
    need = display.needed_chars()  # the project's «only the letters the text needs»
    return " " + "".join(chr(c) for c in sorted(_cmap(ttf))
                         if any(a <= c <= b for a, b in ARABIC_RANGES) and (need is None or c in need))


def build_for_game(ttf: Path, out_dir: Path, size: float = 1.0, log=print) -> Path:
    """The atlas of one game: its chosen font (with presentation forms mapped) at the user's text
    size (1.0 = Muarrib's default). Built again only when the font or the size changed."""
    import hashlib
    out_dir = Path(out_dir)
    key = hashlib.sha1(Path(ttf).read_bytes()).hexdigest()[:16] + f"@{size:.3f}"
    stamp = out_dir / "atlas.key"
    if stamp.is_file() and stamp.read_text(encoding="utf-8") == key and all((out_dir / f).is_file() for f in FILES):
        return out_dir
    log(f"بناء أطلس TextMeshPro من {Path(ttf).stem} بحجم {round(size * 100)}% (مرة واحدة لهذا الخط والحجم)…")
    from . import display  # the project's raise (% of the em) moves our letters from Muarrib's default
    lift = RAISE + float(display.current().get("raise") or 0) / 100
    build(ttf, atlas_chars(ttf), out_dir, scale=round(SCALE * size, 4), raise_em=round(lift, 4))
    stamp.write_text(key, encoding="utf-8")
    return out_dir


def build(ttf: Path, chars: str, out_dir: Path, face: str = "Muarrib Arabic", atlas: int = 2048,
          scale: float = SCALE, raise_em: float = RAISE) -> dict:
    from . import display
    hi = ImageFont.truetype(str(ttf), POINT_SIZE * OVERSAMPLE)
    lo = ImageFont.truetype(str(ttf), POINT_SIZE)
    cmap = _cmap(ttf)
    chars = sorted({c for c in chars if ord(c) in cmap or c == " "} | {" "})
    sheet = np.zeros((atlas, atlas), dtype=np.float32)
    glyphs = []
    x = y = GAP
    row = 0
    pad_hi = PADDING * OVERSAMPLE
    for c in chars:
        tx, ty, ta = display.tweak(c)  # the glyph editor's moves, in em
        adv = lo.getlength(c) + ta * POINT_SIZE
        l, t, r, b = hi.getbbox(c, anchor="ls")
        if c.isspace() or r <= l or b <= t:
            glyphs.append(dict(id=ord(c), x=0, y=0, w=0, h=0, xo=0, yo=0, adv=adv))
            continue
        w_hi, h_hi = r - l + 2 * pad_hi, b - t + 2 * pad_hi
        img = Image.new("L", (w_hi, h_hi), 0)
        ImageDraw.Draw(img).text((pad_hi - l, pad_hi - t), c, font=hi, fill=255, anchor="ls")
        field = _sdf(np.asarray(img), pad_hi)
        w, h = -(-w_hi // OVERSAMPLE), -(-h_hi // OVERSAMPLE)
        # sample each atlas pixel at the centre of its OVERSAMPLE x OVERSAMPLE block
        ys = np.minimum(np.arange(h) * OVERSAMPLE + OVERSAMPLE // 2, h_hi - 1)
        xs = np.minimum(np.arange(w) * OVERSAMPLE + OVERSAMPLE // 2, w_hi - 1)
        small = field[np.ix_(ys, xs)]
        if x + w + GAP > atlas:
            x, y, row = GAP, y + row + GAP, 0
        if y + h > atlas:
            raise RuntimeError("الأطلس ممتلئ: حروف كثيرة لهذا الحجم")
        sheet[y:y + h, x:x + w] = small
        # The glyph rect in the table excludes the padding (TMP adds it back when sampling)
        glyphs.append(dict(id=ord(c), x=x + PADDING, y=y + PADDING, w=w - 2 * PADDING, h=h - 2 * PADDING,
                           xo=l / OVERSAMPLE + tx * POINT_SIZE, yo=-t / OVERSAMPLE + (raise_em + ty) * POINT_SIZE, adv=adv))
        x += w + GAP
        row = max(row, h)
    used = y + row + GAP
    height = atlas
    while height // 2 >= used:
        height //= 2
    # TMP spaces each line by the ascender/descender of the fonts on it. Changa's own metrics
    # (about 1.23 + 0.61 em, room for stacked marks) made every Arabic line nearly twice as tall as
    # the game's, so paragraphs spread apart and pushed into the text above (Cuphead's shop).
    # Use ordinary game-font metrics instead.
    asc, desc = 0.95 * POINT_SIZE, 0.25 * POINT_SIZE
    face_info = dict(Name=face, PointSize=POINT_SIZE, Scale=scale, CharacterCount=len(glyphs),
                     LineHeight=asc + desc, Baseline=0.0, Ascender=asc, Descender=-desc,
                     CenterLine=0.0, SuperscriptOffset=asc, SubscriptOffset=-desc * 0.5, SubSize=0.5,
                     Underline=-desc * 0.5, UnderlineThickness=POINT_SIZE / 16, TabWidth=lo.getlength(" ") * 4,
                     Padding=PADDING, AtlasWidth=atlas, AtlasHeight=height)
    out_dir.mkdir(parents=True, exist_ok=True)
    rgba = np.zeros((height, atlas, 4), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = (sheet[:height] * 255).round().astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(out_dir / "arabic_sdf.png")
    meta = {"face": face_info, "glyphs": glyphs}
    (out_dir / "arabic_sdf.json").write_text(json.dumps(meta), encoding="utf-8")
    # Plain-text copy for the plugin (old Unity versions have no JSON reader we can count on)
    lines = [f"F {k} {v}" for k, v in face_info.items()]
    lines += ["G " + " ".join(f"{g[k]:.4f}" if isinstance(g[k], float) else str(g[k])
                              for k in ("id", "x", "y", "w", "h", "xo", "yo", "adv")) for g in glyphs]
    (out_dir / "arabic_sdf.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return meta
