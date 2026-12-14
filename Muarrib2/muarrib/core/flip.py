"""Text reversal engines for games that draw Arabic left to right (the «font and display» page).

muarrib  the Unicode bidirectional algorithm (python-bidi), as before: arabic._process_line.
studio   classic reversal: the line's characters reversed, with left-to-right runs (Latin words,
         numbers) and protected codes kept whole as tokens, brackets around Arabic mirrored,
         a closing tag put back after its opening one, and a self-check: un-reversing the
         result must give the original line back (studio_check).
v4       studio with ArabiFlip v4's rules on: consecutive Latin words stay one run, a code that
         contains Arabic letters is treated as text, and tags stay in their reversed order
         (</link>…<link>), as the user's samples of the original tool show.
v22      the plain old reversal: each Latin word its own run, every bracket mirrored, no checks;
         tag pairs put back in order (<link>…</link>) like studio.

Every engine shapes the letters first (arabic_reshaper, «لا» as one character) and works on one
line (the caller splits lines). Options from display (protection, freezing, order only) apply to all.
"""
from __future__ import annotations

import re
import unicodedata

ENGINES = ("muarrib", "studio", "v4", "v22")
_MARK = 0x2500  # stand-ins for tokens: box-drawing characters (no letters, bidi-neutral)
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")
_LTR = r"[A-Za-z0-9À-ɏ٠-٩۰-۹]"
# a run of left-to-right text: letters and digits, with the joiners a word or number can hold
_WORD = rf"{_LTR}+(?:[.,:'’\-_/%]{_LTR}+)*%?"
# studio/v4: brackets glued to a Latin word belong to it (call(x), [A])
_WORD_BR = rf"[(\[{{]?{_WORD}(?:[(\[{{]{_WORD}[)\]}}])*[)\]}}]?"


def _shape(text: str) -> str:
    from .arabic import _reshaper
    return _reshaper.reshape(text)


def _runs_re(engine: str) -> re.Pattern:
    word = _WORD if engine == "v22" else _WORD_BR
    if engine == "v4":
        return re.compile(rf"{word}(?:[  ]+{word})*")  # consecutive Latin words stay together
    return re.compile(word)


def reverse(line: str, engine: str = "studio", protect: re.Pattern | None = None, shape: bool = True) -> str:
    """One logical line -> the characters a left-to-right engine must draw (visual order)."""
    from .arabic import _fix_tag_pairs, has_arabic
    tokens: list[str] = []

    def keep(m: re.Match) -> str:
        tok = m.group(0)
        if engine == "v4" and has_arabic(tok):
            return tok  # v4: a code with Arabic in it is text
        tokens.append(tok)
        return chr(_MARK + len(tokens) - 1)

    s = protect.sub(keep, line) if protect else line
    s = _runs_re(engine).sub(keep, s)
    if shape:
        s = _shape(s)
    s = s[::-1].translate(_MIRROR)
    order = [ord(c) - _MARK for c in s if 0 <= ord(c) - _MARK < len(tokens)]
    if engine != "v4":
        fixed = _fix_tag_pairs([tokens[k] for k in order])
    else:  # V.2 (v4) keeps the reversed order of tags: </link>…<link> (as the user's samples show)
        fixed = [tokens[k] for k in order]
    it = iter(fixed)
    return "".join(next(it) if 0 <= ord(c) - _MARK < len(tokens) else c for c in s)


def unshape(text: str) -> str:
    """Presentation forms back to plain Arabic letters (ﻻ -> لا)."""
    out = []
    for ch in text:
        cp = ord(ch)
        if 0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFC:
            out.append(unicodedata.normalize("NFKC", ch))
        else:
            out.append(ch)
    return "".join(out)


def restore(line: str, engine: str = "studio", protect: re.Pattern | None = None) -> str:
    """Un-reverse: a line as a game got it (visual order, joined forms) -> the logical text."""
    return unshape(reverse(line, engine, protect, shape=False))


def studio_check(line: str, out: str, engine: str, protect: re.Pattern | None) -> bool:
    """The studio engine's self-check: un-reversing gives the original line back."""
    return restore(out, engine, protect) == unshape(_shape(line))


def order_only(line: str, protect: re.Pattern | None = None) -> str:
    """«No reversing, order only»: the words of a line already reversed letter by letter put in
    the opposite order (each word, and every code, stays as it is)."""
    tokens: list[str] = []

    def keep(m: re.Match) -> str:
        tokens.append(m.group(0))
        return chr(_MARK + len(tokens) - 1)

    s = protect.sub(keep, line) if protect else line
    words = re.split(r"([  ]+)", s)
    out = "".join(reversed(words))
    return "".join(tokens[ord(c) - _MARK] if 0 <= ord(c) - _MARK < len(tokens) else c for c in out)
