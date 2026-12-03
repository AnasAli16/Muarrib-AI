"""Celeste (and other games using its Dialog/*.txt + BMFont layout).

    Content/Dialog/English.txt        KEY=  then indented lines (each line is a dialog page)
    Content/Dialog/Fonts/*.fnt        bitmap fonts, matched by their <info face="...">
    Content/Dialog/Icons/*.png        language icons (258x64)

The game loads every Dialog/*.txt as a language, so we add Arabic.txt with its own bitmap font
generated from an Arabic TTF. The game draws text left-to-right and wraps it itself, which would
put wrapped Arabic lines in reverse order, so we wrap each page in logical order with the font's
own measurements ({n} = line break without a page break) and then reorder each line on its own."""
from __future__ import annotations

import re
from pathlib import Path

from ..core import arabic, bmfont, fontmerge
from ..core.translator import Translator, should_translate

LANG_ID = "arabic"
LABEL = "العربية"
FILE_NAME = "Arabic.txt"
FONT_FACE = "Muarrib Arabic"
FONT_STEM = "muarrib_arabic"
ICON = "arabic.png"
FONT_WEIGHT = "Bold"
LINE_HEIGHT = 64  # like the game's own font, so a dialog box keeps its 3 lines
DEFAULT_FONTS = Path(__file__).resolve().parents[2] / "fonts"

_KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_]+)=(.*)$")
_META = {"LANGUAGE", "ICON", "ORDER", "FONT", "BEGIN", "SPLIT_REGEX", "COMMAS", "PERIODS"}
# Commands that belong to where a line starts (portrait, triggers, textbox anchor), not to a word
_LEAD_RE = re.compile(r"^(\s*(?:\[[^\]\n]*\]|\{(?:trigger|anchor|portrait|savedata|silent|n)\b[^{}]*\})\s*)+")
_CMD_RE = re.compile(r"\{[^{}]*\}|\[[^\]\n]*\]")
_NL = "{n}"


def find_dialog(game_dir: Path) -> Path | None:
    for d in (Path(game_dir) / "Content" / "Dialog", Path(game_dir) / "Dialog"):
        if (d / "English.txt").is_file():
            return d
    return None


def text_width(game_dir: Path) -> int:
    """Celeste's Textbox: lineHeight-1 per line, 240px for lines, 272px box, 1688px wide, minus
    the portrait (240) and its gap (32). Wrapping to the portrait width suits both kinds."""
    lh = LINE_HEIGHT - 1
    lines = int(240 / lh)
    pad = (272 - lh * lines) / 2
    return int(1688 - pad * 2 - 240 - 32)


def _parse(src: Path) -> list[tuple[str, str | None, str]]:
    """Each line as (kind, key, text): kind is 'raw' (comments, blank, meta), 'key' (KEY=rest)
    or 'text' (a dialog line)."""
    out = []
    for line in src.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        m = _KEY_RE.match(line)
        if not s or s.startswith("#"):
            out.append(("raw", None, line))
        elif m:
            out.append(("key", m.group(2), line))
        else:
            out.append(("text", None, line))
    return out


def collect(src: Path) -> list[str]:
    texts = []
    for kind, key, line in _parse(src):
        if kind == "key" and key not in _META:
            rest = _KEY_RE.match(line).group(3).strip()
            if rest and should_translate(_CMD_RE.sub("", rest)):
                texts.append(rest)
        elif kind == "text":
            s = line.strip()
            if should_translate(_CMD_RE.sub("", s)):
                texts.append(s)
    return texts


def _split_lead(s: str) -> tuple[str, str]:
    m = _LEAD_RE.match(s)
    return (m.group(0), s[m.end():]) if m else ("", s)


def _visible(s: str) -> str:
    return arabic._reshaper.reshape(_CMD_RE.sub("", s))


def _wrap(s: str, font: bmfont.BMFont, width: int) -> list[str]:
    """Greedy word wrap in logical order; commands take no space."""
    words = s.split(" ")
    lines, cur = [], ""
    for w in words:
        cand = f"{cur} {w}" if cur else w
        if cur and font.width(_visible(cand)) > width:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def render_line(ar: str, font: bmfont.BMFont | None, width: int) -> str:
    """Logical Arabic page line -> wrapped, visual-order line with {n} between wrapped lines."""
    lead, body = _split_lead(ar)
    out = []
    for part in body.split(_NL):
        pieces = _wrap(part.strip(), font, width) if font else [part.strip()]
        out.extend(arabic._process_line(p, "full_rtl") for p in pieces)
    return lead + _NL.join(out)


def _header(lines: list[str], order: int) -> list[str]:
    out = []
    for line in lines:
        m = _KEY_RE.match(line)
        key = m.group(2) if m else None
        ind = m.group(1) if m else ""
        if key == "LANGUAGE":
            line = f"{ind}LANGUAGE={LANG_ID},{arabic._process_line(LABEL, 'full_rtl')}"
        elif key == "ICON":
            line = f"{ind}ICON=Icons/{ICON}"
        elif key == "ORDER":
            line = f"{ind}ORDER={order}"
        elif key == "FONT":
            line = f"{ind}FONT={FONT_FACE},{LINE_HEIGHT}"
        elif key in ("SPLIT_REGEX", "COMMAS", "PERIODS"):
            continue
        out.append(line)
    return out


_INSERT_RE = re.compile(r"\{\+([A-Za-z0-9_]+)\}")


def _wrapper_pairs(parsed) -> dict[str, str]:
    """Inserts that wrap text, like {+THOUGHT}...{+ENDTHOUGHT} = '{# grey}{~}(' ... '){/~}{#}'.
    Reordering a line right-to-left puts the closing insert first, so in the Arabic file the two
    values swap: whatever comes first on screen opens the effect. Returns {opener: closer}."""
    values = {}
    for kind, key, line in parsed:
        if kind == "key":
            values[key.upper()] = _KEY_RE.match(line).group(3).strip()

    def role(v: str) -> str | None:
        if re.search(r"[A-Za-z]", _CMD_RE.sub("", v)):
            return None
        toks = re.findall(r"\{[^{}]*\}|[()\[\]]", v)
        opens = sum(1 for t in toks if t in "([" or (arabic._classify(t) or (True,))[0] is False)
        closes = sum(1 for t in toks if t in ")]" or (arabic._classify(t) or (False,))[0] is True)
        if opens and not closes:
            return "open"
        if closes and not opens:
            return "close"
        return None

    pairs = {}
    for kind, key, line in parsed:
        ins = [k.upper() for k in _INSERT_RE.findall(line)]
        for i, a in enumerate(ins):
            if a in values and role(values[a]) == "open":
                for b in ins[i + 1:]:
                    if b in values and role(values[b]) == "close":
                        pairs[a] = b
                        break
    return pairs


def _fix_spaces(src: str, ar: str) -> str:
    """Keep the spaces the English had around inserted names ({+OSHIRO} you -> {+OSHIRO} أنت)."""
    for m in set(_INSERT_RE.findall(src)):
        tok = "{+" + m + "}"
        if re.search(re.escape(tok) + r" ", src):
            ar = re.sub(re.escape(tok) + r"(?=[^\s\.,!?،؟:;{])", tok + " ", ar)
        if re.search(r" " + re.escape(tok), src):
            ar = re.sub(r"(?<=[^\s{}])" + re.escape(tok), " " + tok, ar)
    return ar


def write_language(src: Path, dst: Path, translations: dict[str, str], font: bmfont.BMFont | None,
                   width: int) -> int:
    n = 0
    out: list[str] = []
    parsed = _parse(src)
    pairs = _wrapper_pairs(parsed)
    values = {key.upper(): _KEY_RE.match(line).group(3).strip() for kind, key, line in parsed if kind == "key"}
    swap = {}
    for a, b in pairs.items():
        swap[a], swap[b] = values[b], values[a]
    begun = False
    head: list[str] = []
    for kind, key, line in parsed:
        if not begun:
            head.append(line)
            if key == "BEGIN":
                begun = True
                out.extend(_header(head, 5))
            continue
        if kind == "key" and key.upper() in swap:
            m = _KEY_RE.match(line)
            line = f"{m.group(1)}{key}={swap[key.upper()]}"
        elif kind == "key" and key not in _META:
            m = _KEY_RE.match(line)
            rest = m.group(3).strip()
            ar = translations.get(rest) if rest else None
            if ar:
                n += 1
                line = f"{m.group(1)}{key}={render_line(_fix_spaces(rest, ar), font, width)}"
        elif kind == "text":
            s = line.strip()
            ar = translations.get(s)
            if ar:
                n += 1
                indent = line[:len(line) - len(line.lstrip())]
                line = indent + render_line(_fix_spaces(s, ar), font, width)
        out.append(line)
    if not begun:
        raise RuntimeError("لم أجد BEGIN=true في ملف اللغة")
    dst.write_text("\n".join(out) + "\n", encoding="utf-8")
    return n


def _make_icon(dialog: Path, dst: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont
    size = (258, 64)
    ref = next(iter((dialog / "Icons").glob("*.png")), None)
    if ref:
        size = Image.open(ref).size
    im = Image.new("RGBA", size, (0, 122, 61, 255))
    font_path = next(iter(sorted(DEFAULT_FONTS.glob("*Bold.ttf"))), None)
    d = ImageDraw.Draw(im)
    if font_path:
        f = ImageFont.truetype(str(font_path), int(size[1] * 0.62))
        d.text((size[0] / 2, size[1] / 2), arabic.prepare("العربية", "full"), font=f, fill="white", anchor="mm")
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst)


def run(game_dir: Path, translator: Translator, mode: str = "full_rtl", log=print, progress=None,
        should_stop=None, cache_only: bool = False, export_dir: Path | None = None,
        font_dir: Path | None = None, text_scale: float = 1.0) -> Path | None:
    dialog = find_dialog(game_dir)
    if not dialog:
        raise RuntimeError("لم أجد Content/Dialog/English.txt")
    src = dialog / "English.txt"
    texts = collect(src)
    log(f"وُجد {len(texts)} نص في {src}")
    translations = translator.translate_all(texts, progress, should_stop, cache_only)
    if should_stop and should_stop():
        log("أُوقف التعريب. ما تُرجم محفوظ، وسيُكمل من حيث توقف في المرة القادمة.")
    out_dir = Path(export_dir) / "Dialog" if export_dir else dialog

    # Font: every character the Arabic text needs, shaped, plus ASCII
    from .unreal import pick_by_weight
    src_dir = Path(font_dir) if font_dir else DEFAULT_FONTS
    fonts = fontmerge.arabic_fonts(src_dir)
    if not fonts:
        raise RuntimeError("لا يوجد خط عربي في مجلد الخطوط")
    ttf_src = pick_by_weight(FONT_WEIGHT, fonts)
    ttf = out_dir / "Fonts" / f"{FONT_STEM}.ttf.tmp"
    ttf.parent.mkdir(parents=True, exist_ok=True)
    fontmerge.add_presentation_forms(ttf_src, ttf)
    fontmerge.scale_glyphs(ttf, ttf, text_scale)  # bigger letters, same line height (3 lines a box)
    chars = set(chr(i) for i in range(32, 127))
    for v in translations.values():
        chars |= set(_visible(v)) | set(arabic.prepare(v, "full"))
    chars |= set(arabic.prepare(LABEL, "full"))
    font = bmfont.build(ttf, "".join(c for c in chars if c >= " "), out_dir / "Fonts", FONT_FACE, FONT_STEM,
                        size=LINE_HEIGHT, line_height=LINE_HEIGHT)
    ttf.unlink(missing_ok=True)
    log(f"الخط: {ttf_src.name} ← {out_dir / 'Fonts' / (FONT_STEM + '.fnt')} ({len(font.advances)} حرف)")

    width = text_width(game_dir)
    n = write_language(src, out_dir / FILE_NAME, translations, font, width)
    _make_icon(dialog, out_dir / "Icons" / ICON)
    log(f"تُرجم {n} سطر")
    log(f"تم! ملف اللغة: {out_dir / FILE_NAME}")
    if export_dir:
        (Path(export_dir) / "اقرأني.txt").write_text(
            f"لتثبيت التعريب: انسخ محتوى المجلد Dialog إلى:\n{dialog}\n\n"
            "ثم في اللعبة: Options ← Language ← العربية\n", encoding="utf-8")
    else:
        log("في اللعبة: Options ← Language ← اختر العربية.")
    return out_dir / FILE_NAME


def remove(game_dir: Path) -> bool:
    dialog = find_dialog(game_dir)
    if not dialog:
        return False
    removed = False
    for p in (dialog / FILE_NAME, dialog / (FILE_NAME + ".export"), dialog / "Fonts" / f"{FONT_STEM}.fnt",
              dialog / "Fonts" / f"{FONT_STEM}_0.png", dialog / "Icons" / ICON):
        if p.exists():
            p.unlink()
            removed = True
    return removed
