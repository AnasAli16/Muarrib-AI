"""Make an AngelCode BMFont (.fnt XML + one RGBA .png page) from a TTF, for games that draw text
from bitmap fonts (Celeste and other XNA/FNA/MonoGame titles).

Arabic must already be shaped into presentation forms (arabic.prepare / fontmerge adds the
forms to the TTF), so every glyph is a plain character here."""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import quoteattr

from PIL import Image, ImageDraw, ImageFont


class BMFont:
    def __init__(self, face: str, size: int, line_height: int, base: int, advances: dict[str, int]):
        self.face, self.size, self.line_height, self.base = face, size, line_height, base
        self.advances = advances

    def width(self, text: str) -> int:
        return sum(self.advances.get(c, 0) for c in text)


def _fit_em(ttf: Path, chars: str, line_height: int) -> tuple[ImageFont.FreeTypeFont, int, int]:
    """Largest pixel size whose ink (for these characters) fits in line_height.
    Returns (font, top of the ink above the line top, base)."""
    probe = ImageFont.truetype(str(ttf), 100)
    tops, bottoms = [], []
    for c in chars:
        if c.isspace():
            continue
        b = probe.getbbox(c, anchor="ls")  # relative to the baseline
        if b[2] > b[0]:
            tops.append(b[1])
            bottoms.append(b[3])
    top, bottom = min(tops), max(bottoms)
    em = int(100 * (line_height - 2) / (bottom - top))
    font = ImageFont.truetype(str(ttf), em)
    tops = [font.getbbox(c, anchor="ls")[1] for c in chars if not c.isspace()]
    base = -min(tops) + 1
    return font, em, base


def build(ttf: Path, chars: str, out_dir: Path, face: str, file_stem: str,
          size: int = 64, line_height: int = 64, page: int = 2048) -> BMFont:
    from . import display
    chars = "".join(sorted(set(chars) | {" "}))
    font, em, base = _fit_em(ttf, chars, line_height)
    cmap = _cmap(ttf)
    sheet = Image.new("RGBA", (page, page), (255, 255, 255, 0))
    entries, advances = [], {}
    x = y = 1
    row = 0
    for c in chars:
        cp = ord(c)
        if cp not in cmap and not c.isspace():
            continue
        tx, ty, ta = display.tweak(c)  # the glyph editor's moves and the project's raise, in em
        ty += float(display.current().get("raise") or 0) / 100
        adv = round(font.getlength(c) + ta * em)
        advances[c] = adv
        l, t, r, b = font.getbbox(c, anchor="ls")
        w, h = max(r - l, 1), max(b - t, 1)
        if x + w + 1 > page:
            x, y = 1, y + row + 1
            row = 0
        if y + h + 1 > page:
            raise RuntimeError("الخط لا يتسع في صفحة واحدة")
        if not c.isspace():
            glyph = Image.new("L", (w, h), 0)
            ImageDraw.Draw(glyph).text((-l, -t), c, font=font, fill=255, anchor="ls")
            sheet.paste(Image.merge("RGBA", (*(Image.new("L", (w, h), 255),) * 3, glyph)), (x, y))
        entries.append(f'    <char id="{cp}" x="{x}" y="{y}" width="{w}" height="{h}" '
                       f'xoffset="{l + round(tx * em)}" yoffset="{base + t - round(ty * em)}" xadvance="{adv}" page="0" chnl="15" />')
        x += w + 1
        row = max(row, h)
    png = f"{file_stem}_0.png"
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet.save(out_dir / png)
    xml = [
        '<?xml version="1.0"?>',
        "<font>",
        f'  <info face={quoteattr(face)} size="{size}" bold="0" italic="0" charset="" unicode="1" '
        f'stretchH="100" smooth="1" aa="4" padding="0,0,0,0" spacing="1,1" outline="0"/>',
        f'  <common lineHeight="{line_height}" base="{base}" scaleW="{page}" scaleH="{page}" pages="1" '
        f'packed="0" alphaChnl="0" redChnl="4" greenChnl="4" blueChnl="4"/>',
        "  <pages>",
        f'    <page id="0" file="{png}" />',
        "  </pages>",
        f'  <chars count="{len(entries)}">',
        *entries,
        "  </chars>",
        "</font>",
        "",
    ]
    (out_dir / f"{file_stem}.fnt").write_text("\n".join(xml), encoding="utf-8")
    return BMFont(face, size, line_height, base, advances)


def _cmap(ttf: Path) -> set[int]:
    from fontTools.ttLib import TTFont
    return set(TTFont(str(ttf), lazy=True).getBestCmap())
