"""Fitting Arabic into a game's own bitmap font (the tables tool, core/tbl.py + core/bitfont.py):

- reduce_forms: a font with fewer free codes than the Arabic shapes the translations need gets fewer
  shapes: first the isolated form drawn as the final one, then the initial as the medial one (the
  joining stroke on a side with nothing to join is the least visible change), only as far as needed.
- align_right: a game that draws from the left and lines up a message's lines on the longest one
  (Silent Hill centres the message block and starts every line at its left) shows Arabic right-aligned
  when each shorter line starts with spaces up to the longest one's width. The rest under a space's
  width is made with a hair space: a free code drawn empty, 1 pixel wide.
"""
from __future__ import annotations

import re
import unicodedata

HAIR = "\u200a"  # drawn as an empty glyph 1 px wide (bitfont.draw)

_STEPS = (("ISOLATED", "FINAL"), ("INITIAL", "MEDIAL"))


def _form_of(ch: str) -> tuple[str, str] | None:
    """('ARABIC LETTER BEH', 'INITIAL') for a presentation form."""
    m = re.match(r"(ARABIC (?:LETTER|LIGATURE) .+?) (ISOLATED|FINAL|INITIAL|MEDIAL) FORM$", unicodedata.name(ch, ""))
    return (m.group(1), m.group(2)) if m else None


def _other(ch: str, form: str) -> str | None:
    f = _form_of(ch)
    if not f:
        return None
    try:
        return unicodedata.lookup(f"{f[0]} {form} FORM")
    except KeyError:
        return None


def shapes(texts) -> set[str]:
    return {c for t in texts for c in t if _form_of(c) or "\u0600" <= c <= "\u06ff"}


def reduce_forms(texts: list[str], slots: int) -> tuple[dict[str, str], int]:
    """A {shape: shape drawn instead} map so the texts need at most `slots` Arabic shapes (as few
    changes as possible), and how many they need after it."""
    need = shapes(texts)
    mapping: dict[str, str] = {}
    for src, dst in _STEPS:
        if len(need) <= slots:
            break
        for ch in sorted(need):
            if len(need) <= slots:
                break
            f = _form_of(ch)
            other = _other(ch, dst) if f and f[1] == src else None
            if other and other in need:  # only a merge that saves a code (a swap saves nothing)
                mapping[ch] = other
                need.discard(ch)
    return mapping, len(need)


def apply(text: str, mapping: dict[str, str]) -> str:
    return "".join(mapping.get(c, c) for c in text) if mapping else text


def align_right(text: str, width_of, newline: str = r"~N", zero: str = r"~[A-Z]\d?|~J\d\([\d.]+\)|[\t\n]",
                space: str = "_", space_w: int = 6, hair: str = HAIR) -> str:
    """Every line padded at its start to the longest line's width (in pixels, width_of(char)). The
    line's leading codes (timings, tabs) stay first."""
    parts = re.split(f"({newline})", text)
    lines = parts[0::2]
    zero_re = re.compile(f"^(?:{zero})+")
    code_re = re.compile(zero)

    def width(line: str) -> int:
        return sum(width_of(c) for c in code_re.sub("", line))
    ws = [width(ln) for ln in lines]
    longest = max(ws, default=0)
    out = []
    for k, ln in enumerate(lines):
        pad = longest - ws[k]
        lead = zero_re.match(ln)
        head = lead.group(0) if lead else ""
        fill = space * (pad // space_w) + hair * (pad % space_w) if pad > 0 else ""
        out.append(head + fill + ln[len(head):])
        if k < len(lines) - 1:
            out.append(parts[2 * k + 1])
    return "".join(out)


def prepare_lines(text: str, mode: str, codes: str, newline: str = "") -> str:
    """arabic.prepare for a game whose control codes sit in the text (Silent Hill: ~J0(2.5) ~N ~E ~C6):
    each line's leading and trailing codes and spaces stay where they are, only the words between are
    shaped and ordered, and codes inside a line are kept whole. Without this a line's end code (~N, the
    next line; ~E, the end of the message) would move to the line's start and break the message."""
    from . import arabic
    if mode == "none" or not codes:
        return arabic.prepare(text, mode)
    code_re = re.compile(codes)
    edge = f"(?:{codes}|[ \t_])*"
    lead_re, tail_re = re.compile(f"^{edge}"), re.compile(f"{edge}$")
    seps = f"({newline}\n?|\n)" if newline else "(\n)"
    pieces = re.split(seps, text)
    out = []
    for k, piece in enumerate(pieces):
        if k % 2:  # a line break: as it is
            out.append(piece)
            continue
        lead = lead_re.match(piece).group(0)
        rest = piece[len(lead):]
        tail = tail_re.search(rest).group(0) if rest else ""
        body = rest[:len(rest) - len(tail)] if tail else rest
        if not body:
            out.append(piece)
            continue
        inner = []

        def keep(m):
            inner.append(m.group(0))
            return "{\u2063%d}" % (len(inner) - 1)  # a token arabic.prepare keeps whole
        shaped = arabic.prepare(code_re.sub(keep, body), mode)
        shaped = re.sub("\\{\u2063(\\d+)\\}", lambda m: inner[int(m.group(1))], shaped)
        out.append(lead + shaped + tail)
    return "".join(out)

