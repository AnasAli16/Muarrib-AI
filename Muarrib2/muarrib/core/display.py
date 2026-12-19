"""How a project's text and fonts are written into the game: the «font and display» page.

Every setting starts from the engine's default (DEFAULTS + the engine's own text mode); a project
keeps only what its user changed (project settings "display"). `effective()` merges them.

The text options (code protection, line splitting, no-break spaces) are applied by
arabic.prepare(), the font options (merge action per game font, raise, line height) by
fontmerge, while a job writes the game: the service sets them with set_current().
"""
from __future__ import annotations

import re
from pathlib import Path

TEXT_MODES = ("none", "full", "rtl", "full_rtl", "shape", "full_base")
ENGINES = ("muarrib", "studio", "v4", "v22")
NBSP_CHARS = {"\u00a0": "U+00A0 NBSP", "\u202f": "U+202F (ضيقة)", "\u2007": "U+2007 (بعرض رقم)", "\u2060": "U+2060 (وصل بلا عرض)"}
# Ready-made settings (the page's «إعداد جاهز»): picking one sets these options
PRESETS: dict[str, dict] = {
    "studio": {"engine": "studio", "protect_auto": True, "freeze": False, "order_only": False, "wrap_sep": "\\n"},
    "gta": {"engine": "studio", "protect_auto": True, "wrap_sep": "~n~",
            "protect_patterns": [r"~[a-zA-Z]~", r"\$\[[A-Z_]+\]\$"], "freeze": False},
    "unity": {"engine": "studio", "protect_auto": True, "wrap_sep": "\\n", "protect_patterns": [r"<[^<>\n]+>"]},
    "html": {"engine": "studio", "protect_auto": True, "wrap_sep": "<br>", "protect_patterns": [r"<[^<>\n]+>", r"&[a-z]+;"]},
    "v4": {"engine": "v4", "protect_auto": True, "freeze": False, "order_only": False},
    "v22": {"engine": "v22", "protect_auto": True, "freeze": False, "order_only": False},
}
FONT_ACTIONS = ("add", "replace", "whole", "skip")  # add our letters / take the place of its Arabic / our font as it is / leave it
SIZE_TAGS = ("off", "tmp", "renpy", "custom")

DEFAULTS: dict = {
    "preset": "",             # the ready-made settings last picked (PRESETS); "" = custom
    "text_mode": "",          # "" = the engine's own
    "engine": "muarrib",      # reversal engine (core/flip.py): muarrib / studio / v4 / v22
    "v4_rules": False,        # the studio engine with ArabiFlip v4's rules (= engine v4)
    "order_only": False,      # no reversing, order only: for text already reversed letter by letter
    "protect_literals": [],   # codes kept whole, written as they are (one per line)
    "freeze": False,          # each piece of text between codes reversed alone; codes stay in place
    "freeze_auto": True,      # the codes Muarrib finds by itself freeze the text too
    "freeze_literals": [],
    "freeze_patterns": [],
    "code_fixed": False,      # when counting characters for splitting, a code counts as code_chars
    "code_chars": 0,          # (0: codes that don't show in the game)
    "nbsp_char": "\u00a0",   # the no-break space written (some fonts lack U+00A0)
    "measure_font": "",       # a font installed on this PC (name or file) to measure lines with
    "profiles": {},           # named settings for chosen lines: {name: {option: value}}
    "line_profiles": {},      # {source line: profile name}
    "protect_auto": True,     # <tags> {vars} [codes] \n ... kept as they are (arabic._PROTECT_RE)
    "protect_patterns": [],   # the user's own: regular expressions for codes this game uses
    "wrap_chars": 0,          # split lines longer than this many characters (0 = no)
    "wrap_px": 0,             # or wider than this many pixels in the game's font (0 = by characters)
    "font_px": 0,             # the game's font size in pixels, for measuring
    "wrap_sep": "\\n",        # what starts a new line in this game ("\n" typed = a real line break)
    "nbsp": False,            # no-break spaces: the engine never wraps a line by itself
    "font": "",               # our font for this project ("" = Changa Bold)
    "font_size": 100,         # its letters, in percent of the engine's default
    "raise": 0,               # lift (+) or lower (-) our letters, in percent of the font's em
    "line_height": 100,       # the merged font's line height, in percent of the game font's
    "font_actions": {},       # {game font file name: add/replace/whole/skip}
    "font_fit": [],           # game fonts whose Arabic must fit inside the height of their own letters (text boxes that cut)
    "needed_only": False,     # merge only the letters the translations use (fonts with little room)
    "glyph_tweaks": {},       # the glyph editor: {character: {"x", "y", "adv"}} in % of the em
    # direction, where Muarrib's plugin lays text out (Unity: MuarribTMP's config)
    "flip_lines": True,       # reverse each wrapped line
    "mirror_paragraphs": True,  # paragraphs aligned left read from the right edge
    "mirror_rows": True,      # one-line labels on one side (label: value) move to the mirror place
    "fit_inside": True,       # a title longer than its box gets a smaller font
    "size_tag": "",           # "" = the engine's own; off / tmp / renpy / custom
    "size_open": "",          # custom size markup: {pct} = percent, {scale} = 1.2
    "size_close": "",
}

def clean(values: dict) -> dict:
    """The user's changes, checked: unknown keys dropped, numbers in range, modes from their lists."""
    out = {}
    for k, v in (values or {}).items():
        if k not in DEFAULTS:
            continue
        d = DEFAULTS[k]
        if k == "text_mode":
            v = v if v in TEXT_MODES else ""
        elif k == "size_tag":
            v = v if v in SIZE_TAGS else ""
        elif k == "font_actions":
            v = {str(n): a for n, a in (v or {}).items() if a in FONT_ACTIONS and a != "add"}
        elif k == "font_fit":
            v = sorted({str(n) for n in (v or []) if str(n).strip()})[:200]
        elif k == "glyph_tweaks":
            v = _clean_tweaks(v)
        elif k in ("protect_literals", "freeze_literals"):
            v = [p for p in (v or []) if isinstance(p, str) and p.strip()][:200]
        elif k == "freeze_patterns":
            v = [p for p in (v or []) if isinstance(p, str) and p.strip() and _valid_regex(p)]
        elif k == "engine":
            v = v if v in ENGINES else "muarrib"
        elif k == "nbsp_char":
            v = v if v in NBSP_CHARS else "\u00a0"
        elif k == "profiles":
            v = {str(n)[:40]: {pk: pv for pk, pv in clean(p).items() if pk not in ("profiles", "line_profiles", "preset")}
                 for n, p in (v or {}).items() if str(n).strip() and isinstance(p, dict)}
        elif k == "line_profiles":
            v = {str(s): str(n) for s, n in (v or {}).items() if n}
        elif k == "preset":
            v = v if v in PRESETS else ""
        elif k == "protect_patterns":
            v = [p for p in (v or []) if isinstance(p, str) and p.strip() and _valid_regex(p)]
        elif isinstance(d, bool):
            v = bool(v)
        elif isinstance(d, int):
            try:
                v = int(round(float(v)))
            except (TypeError, ValueError):
                continue
            lo, hi = {"wrap_chars": (0, 500), "wrap_px": (0, 10000), "font_px": (0, 400), "font_size": (10, 500),
                      "raise": (-50, 50), "line_height": (50, 300), "code_chars": (0, 50)}[k]
            v = max(lo, min(hi, v))
        else:
            v = str(v or "")
        out[k] = v
    return out


def _clean_tweaks(v) -> dict:
    out = {}
    for ch, t in (v or {}).items():
        if not isinstance(ch, str) or len(ch) != 1 or not isinstance(t, dict):
            continue
        got = {}
        for k in ("x", "y", "adv"):
            try:
                n = max(-50.0, min(50.0, round(float(t.get(k) or 0), 1)))
            except (TypeError, ValueError):
                n = 0.0
            if n:
                got[k] = n
        if got:
            out[ch] = got
    return out


def tweak(ch: str) -> tuple[float, float, float]:
    """The glyph editor's move of one character: (x, y up, advance), as fractions of the em."""
    t = (_current.get("glyph_tweaks") or {}).get(ch) or {}
    return (float(t.get("x") or 0) / 100, float(t.get("y") or 0) / 100, float(t.get("adv") or 0) / 100)


def _valid_regex(p: str) -> bool:
    try:
        re.compile(p)
        return True
    except re.error:
        return False


def effective(saved: dict | None) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    out.update(clean(saved or {}))
    return out


def separator(opts: dict) -> str:
    """The line separator as written into the game: "\\n" typed means a real line break."""
    sep = opts.get("wrap_sep") or "\\n"
    return "\n" if sep == "\\n" else sep


# ------------------------------------------------------------------ the options of the job running now
_current: dict = {}


def set_current(opts: dict | None) -> None:
    global _current
    _current = dict(opts or {})


def current() -> dict:
    return _current


def font_fit(name: str) -> bool:
    """The user asked this game font's Arabic to fit inside the height of the font's own letters."""
    n = Path(str(name).replace("\\", "/")).name.lower().removesuffix(".muarrib.bak")
    return n in {x.lower() for x in (_current.get("font_fit") or [])}


def font_action(name: str) -> str:
    """add / replace / whole / skip for a game font (by its file or object name, any case; a
    Muarrib backup copy counts as its original)."""
    acts = {k.lower(): v for k, v in (_current.get("font_actions") or {}).items()}
    n = Path(str(name).replace("\\", "/")).name.lower().removesuffix(".muarrib.bak")
    return acts.get(n) or acts.get(Path(n).stem) or "add"


def needed_chars() -> set[int] | None:
    """The characters the translations use (with the letters of their shaped forms), when the
    project merges only those; None = every Arabic letter."""
    got = _current.get("_needed")
    return set(got) if _current.get("needed_only") and got else None


def chars_of(texts) -> set[int]:
    """Code points of these texts, and the base letters of any presentation forms among them."""
    import unicodedata
    out = set()
    for t in texts:
        for ch in t:
            cp = ord(ch)
            out.add(cp)
            if 0xFB50 <= cp <= 0xFEFC:
                out.update(int(x, 16) for x in unicodedata.decomposition(ch).split() if not x.startswith("<"))
    return out


# ------------------------------------------------------------------ measuring and splitting lines
class Measure:
    """Advance widths of a font, to measure a line in pixels at a size (no layout, no kerning:
    close enough for game text boxes)."""

    def __init__(self, font: Path, px: float):
        import io
        from fontTools.ttLib import TTFont
        with TTFont(io.BytesIO(Path(font).read_bytes()), fontNumber=0) as f:  # no file left open
            self.cmap = f.getBestCmap() or {}
            self.hmtx = dict(f["hmtx"].metrics)
            self.k = px / f["head"].unitsPerEm
        self.space = self.hmtx.get(self.cmap.get(32, ""), (0, 0))[0]

    def width(self, text: str) -> float:
        w = 0
        for ch in text:
            g = self.cmap.get(ord(ch))
            w += self.hmtx[g][0] if g in self.hmtx else self.space
        return w * self.k

    def missing(self, text: str) -> set[str]:
        return {ch for ch in text if not covered(ch, self.cmap)}


def covered(ch: str, cmap) -> bool:
    """The font can show this character. An Arabic presentation form (what shaping writes) counts
    when the font has its letters: Muarrib maps the forms to the font's own joined glyphs when it
    writes the font into the game (fontmerge.add_presentation_forms)."""
    cp = ord(ch)
    if ch.isspace() or cp in cmap or cp in (0x200C, 0x200D, 0x200E, 0x200F, 0xFEFF):
        return True
    if 0xFB50 <= cp <= 0xFEFC:
        import unicodedata
        parts = unicodedata.decomposition(ch).split()
        letters = [int(x, 16) for x in parts if not x.startswith("<")]
        return bool(letters) and all(c in cmap for c in letters)
    return False


def wrap(text: str, max_chars: int = 0, max_px: float = 0, measure: "Measure | None" = None,
         sep: str = "\n", count=None) -> str:
    """Split each line of the text at spaces so none is longer than max_chars characters or wider
    than max_px pixels (when a measure is given). Existing line breaks stay; a single word longer
    than the limit stays whole."""
    if not max_chars and not (max_px and measure):
        return text

    def too_long(s: str) -> bool:
        if max_px and measure:
            return measure.width(s) > max_px
        return (count or len)(s) > max_chars

    out = []
    for line in re.split(r"\r\n|\n|" + re.escape(sep), text) if sep else [text]:
        words, cur = line.split(" "), ""
        for w in words:
            trial = f"{cur} {w}" if cur else w
            if cur and too_long(trial):
                out.append(cur)
                cur = w
            else:
                cur = trial
        out.append(cur)
    return sep.join(out)


NBSP = " "


def ruler(n: int = 60) -> str:
    """A ruler to paste into the game's text: the last number shown before the line wraps, times
    ten, is about how many characters fit."""
    out = []
    for i in range(1, n + 1):
        out.append(str(i // 10 % 10) if i % 10 == 0 else "─")
    return "".join(out)


def ruler2(n: int = 60) -> str:
    """The same ruler with a mark every five characters (easier to read on small text)."""
    out = []
    for i in range(1, n + 1):
        out.append(str(i // 10 % 10) if i % 10 == 0 else "+" if i % 5 == 0 else "─")
    return "".join(out)


# Each candidate line separator, numbered: the number that starts a new line in the game is the separator
SEPARATORS = ["\\n", "~n~", "<br>", "<br/>", "[br]", "{newline}", "<cf>", "<lf>", "<cr>", "\\r\\n", "\\p",
              "\\\\n", "\\r", "|", "<line>", "<LINE>", "<newline>", "^n", "@", "[n]", "<NEXT>", "\u2028", "\u2029"]


def separator_probe() -> str:
    return "0" + "".join(f"{s}{i}" for i, s in enumerate(SEPARATORS, 1))
