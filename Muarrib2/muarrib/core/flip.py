"""Text reversal engines for games that draw Arabic left to right (the «font and display» page).

muarrib  the Unicode bidirectional algorithm (python-bidi), as before: arabic._process_line.
studio   (V.1) classic reversal: the characters reversed; protected codes and every stretch of
         non-Arabic text with a Latin letter or digit kept whole in their order («Press Start»,
         «10 - Game Over»); a code with Arabic in it is text; brackets mirrored; a closing tag
         put back after its opening one; a self-check (studio_check).
v4       (V.2) like studio, but «لا» as two letters, punctuation touching a code goes with it,
         and tags stay in their reversed order (</link>…<link>).
v22      (V.3) the old plain reversal: each Latin word and number alone, a code is kept as it
         is even with Arabic in it ([الباب]), tag pairs put back in order.
The rules were fitted to the user's samples of the original tool (tests/test_flip_samples.py).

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


def _shape(text: str, ligatures: bool = True) -> str:
    from .arabic import _reshaper
    if ligatures:
        return _reshaper.reshape(text)
    global _NO_LIG
    if _NO_LIG is None:
        import arabic_reshaper
        _NO_LIG = arabic_reshaper.ArabicReshaper(configuration={"delete_harakat": False, "support_ligatures": False})
    return _NO_LIG.reshape(text)


_NO_LIG = None
# Arabic letters, marks and punctuation (، ؛ ؟ are Arabic too: they end a left-to-right run)
_ARABIC = r"\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF"
_NON_ARABIC = re.compile(rf"[^{_ARABIC}]+")
_HAS_LTR = re.compile(r"[A-Za-z0-9\u00C0-\u024F]")


def _ltr_runs(s: str, keep) -> str:
    """V.1/V.2: every stretch of non-Arabic text that has a Latin letter or a digit stays in its
    order as one piece (spaces at its ends excepted): «Press Start», «: 3.5», «10 - Game Over»."""
    out, pos = [], 0
    for m in _NON_ARABIC.finditer(s):
        seg = m.group(0)
        core = seg.strip()
        if not core or not _HAS_LTR.search(core):
            continue
        a = m.start() + (len(seg) - len(seg.lstrip()))
        b = a + len(core)
        out += [s[pos:a], keep(core)]
        pos = b
    return "".join(out) + s[pos:]


def reverse(line: str, engine: str = "studio", protect: re.Pattern | None = None, shape: bool = True) -> str:
    """One logical line -> the characters a left-to-right engine must draw (visual order).
    Fitted to the user's samples of the original tool (tests/test_flip_samples.py)."""
    from .arabic import _fix_tag_pairs, has_arabic
    tokens: list[str] = []

    def mark(tok: str) -> str:
        tokens.append(tok)
        return chr(_MARK + len(tokens) - 1)

    def keep(m: re.Match) -> str:
        tok = m.group(0)
        if engine != "v22" and has_arabic(tok):
            return tok  # V.1/V.2: a code with Arabic in it ([الباب]) is text; V.3 keeps it as it is
        return mark(tok)

    if protect:
        if engine == "v4":
            # V.2: punctuation touching a code goes with it («!</i>» stays in its order)
            rx = re.compile(rf"[^\s\w{_ARABIC}]*(?:{protect.pattern})[^\s\w{_ARABIC}]*")
            s = rx.sub(keep, line)
        else:
            s = protect.sub(keep, line)
    else:
        s = line
    if engine == "v22":
        s = re.compile(_WORD).sub(lambda m: mark(m.group(0)), s)  # each Latin word or number alone
    else:
        s = _ltr_runs(s, mark)
    if shape:
        s = _shape(s, ligatures=engine != "v4")  # V.2 writes لا as two letters
    s = s[::-1].translate(_MIRROR)
    order = [ord(c) - _MARK for c in s if 0 <= ord(c) - _MARK < len(tokens)]
    if engine != "v4":
        fixed = _fix_tag_pairs([tokens[k] for k in order])
    else:  # V.2 keeps the reversed order of tags: </link>…<link>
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
