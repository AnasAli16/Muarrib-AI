"""Arabic text preparation for game engines.

Many engines (Unity's legacy UI, older Unreal builds, RPG Maker) don't join Arabic letters
or lay text out right-to-left. For those, we reshape the letters into their presentation
forms and reorder each line into visual order.
"""
from __future__ import annotations

import re
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display

MODES = {
    "none": "بدون معالجة (المحرك يدعم العربية)",
    "reshape": "ربط الحروف فقط",
    "full": "ربط الحروف + قلب الاتجاه (للمحركات التي لا تدعم العربية)",
    "full_base": "ربط الحروف + قلب الاتجاه، والحرف المنفصل بشكله الأساسي (خطوط بلا الأشكال المنفصلة، مثل SuperTux)",
    # For TextMeshPro with isRightToLeftText on (set by our font mod): TMP lays characters out
    # right-to-left itself and wraps lines in the right order, so Arabic stays in logical order
    # and only left-to-right runs (English, numbers) and brackets are pre-reversed.
    "rtl": "ربط الحروف لنص TextMeshPro من اليمين لليسار (مع مود الخط)",
}

_reshaper = arabic_reshaper.ArabicReshaper(configuration={
    "delete_harakat": False,
    "support_ligatures": True,
})

ARABIC_RE = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
# Markup that must not be reshaped or reordered: <tags>, {placeholders}, [codes]
# RPG Maker message codes come first: \C[2] \N[1] \V[3] whole (not "\C" + "[2]"), and \{ \} \| \! \> \< \^ \.
_PROTECT_RE = re.compile(r"(\\[A-Za-z]+\[[^\[\]]*\]|\\[{}|!<>^$]|<[A-Za-z/#][^<>]*>|\{[^{}]*\}|\[[^\[\]]*\]|\\[nrt.#!?,])")


def has_arabic(text: str) -> bool:
    return bool(ARABIC_RE.search(text))


# Right-to-left text (the Arabic-script languages)
RTL_RE = ARABIC_RE


def has_rtl(text: str) -> bool:
    return bool(RTL_RE.search(text))


# Stand-ins for markup during the bidi pass: box-drawing characters are bidi-neutral, so a tag
# takes the direction of the text around it (private-use characters count as strong left-to-right
# and would drag Arabic words around)
_MARK_BASE = 0x2500
_TAG_RE = re.compile(r"<(/?)([A-Za-z]*)")
# Brace commands with a closing form: {~}..{/~}  {big}..{/big}  {# ff0000}..{#}  {>> 2}..{>>}
_BRACE_CLOSE_RE = re.compile(r"^\{/([^{}\s]+)\}$|^\{(#|>>)\}$")
_BRACE_OPEN_RE = re.compile(r"^\{(#|>>)\s[^{}]*\}$|^\{([~!]|[A-Za-z]+)\}$")


def _classify(tok: str) -> tuple[bool, str] | None:
    """(is_closing, name) for markup that comes in pairs, else None."""
    m = _TAG_RE.match(tok)
    if m:
        return m.group(1) == "/", m.group(2).lower()
    m = _BRACE_CLOSE_RE.match(tok)
    if m:
        return True, "{" + (m.group(1) or m.group(2)).lower()
    m = _BRACE_OPEN_RE.match(tok)
    if m:
        return False, "{" + (m.group(1) or m.group(2)).lower()
    # RPG Maker text colour: \C[n] starts a colour, \C[0] goes back to normal
    m = re.fullmatch(r"\\[Cc]\[(\d+)\]", tok)
    if m:
        return m.group(1) == "0", "\\c"
    return None


def _fix_tag_pairs(tokens_in_visual_order: list[str]) -> list[str]:
    """Reversing a line puts a closing tag before its opening tag (</b>...<b>), which breaks
    rich text. Swap each such pair back so the visual string opens before it closes."""
    out = list(tokens_in_visual_order)
    stack: list[tuple[int, str]] = []
    for i, tok in enumerate(out):
        c = _classify(tok)
        if not c:
            continue
        closing, name = c
        if closing:
            stack.append((i, name))
        elif stack and stack[-1][1] in (name, ""):  # "</>" closes any tag
            j, _ = stack.pop()
            out[i], out[j] = out[j], out[i]
    return out


def _process_line(line: str, mode: str, force: bool = False) -> str:
    if not force and not has_rtl(line):
        return line
    tokens: list[str] = []

    def shield(m: re.Match) -> str:
        tokens.append(m.group(0))
        return chr(_MARK_BASE + len(tokens) - 1)

    shielded = _protect_re().sub(shield, line)
    out = _reshaper.reshape(shielded)
    if mode in ("full", "rtl", "full_rtl"):
        if mode == "rtl":
            # Visual order with an Arabic base, then reversed: what TMP's RTL layout expects
            out = get_display(out, base_dir="R")[::-1]
        elif mode == "full_rtl":
            # Visual order, always as an Arabic paragraph (a line opening with an English name
            # would otherwise be laid out as an English one)
            out = get_display(out, base_dir="R")
        else:
            out = get_display(out)
        order = [ord(c) - _MARK_BASE for c in out if 0 <= ord(c) - _MARK_BASE < len(tokens)]
        fixed = _fix_tag_pairs([tokens[k] for k in order])
        it = iter(fixed)
        return "".join(next(it) if 0 <= ord(c) - _MARK_BASE < len(tokens) else c for c in out)
    for i, tok in enumerate(tokens):
        out = out.replace(chr(_MARK_BASE + i), tok)
    return out


def _isolated_to_base() -> dict[int, str]:
    """Isolated presentation forms (U+FE8D ا ...) -> their base letters (look the same)."""
    import unicodedata
    out = {}
    for cp in list(range(0xFB50, 0xFDFF)) + list(range(0xFE70, 0xFEFF)):
        d = unicodedata.decomposition(chr(cp))
        parts = d.split()[1:]
        # one letter only: a ligature (لا لإ ...) split into its letters lands in the wrong order
        # inside visual-order text, and fonts that lack isolated letters still have the ligatures
        if d.startswith("<isolated>") and len(parts) == 1:
            out[cp] = chr(int(parts[0], 16))
    return out


_ISOLATED = _isolated_to_base()


def _protect_re() -> re.Pattern:
    """The codes kept as they are: Muarrib's own list (unless the project turned it off) and the
    project's own patterns (the «font and display» page)."""
    from . import display
    o = display.current()
    extra = [p for p in (o.get("protect_patterns") or [])]
    auto = o.get("protect_auto", True)
    if not extra:
        return _PROTECT_RE if auto else re.compile(r"(?!x)x")
    key = (auto, tuple(extra))
    if _PROTECT_CACHE.get("key") != key:
        parts = [f"(?:{p})" for p in extra] + ([_PROTECT_RE.pattern[1:-1]] if auto else [])
        _PROTECT_CACHE.update(key=key, rx=re.compile("(" + "|".join(parts) + ")"))
    return _PROTECT_CACHE["rx"]


_PROTECT_CACHE: dict = {}


def _layout(text: str, o: dict) -> str:
    """The project's line splitting and no-break spaces (display options), on the logical text."""
    from . import display
    sep = display.separator(o)
    if o.get("wrap_chars") or o.get("wrap_px"):
        m = _measure(o) if o.get("wrap_px") else None
        text = display.wrap(text, int(o.get("wrap_chars") or 0), float(o.get("wrap_px") or 0), m, sep)
    if o.get("nbsp"):
        out, pos = [], 0
        for m in _protect_re().finditer(text):  # spaces inside protected codes stay
            out += [text[pos:m.start()].replace(" ", display.NBSP), m.group(0)]
            pos = m.end()
        text = "".join(out) + text[pos:].replace(" ", display.NBSP)
    return text


def _measure(o: dict):
    from . import display
    font = o.get("_measure_font")
    if not font or not o.get("font_px"):
        return None
    key = (str(font), o["font_px"])
    if _MEASURE.get("key") != key:
        try:
            _MEASURE.update(key=key, m=display.Measure(Path(font), float(o["font_px"])))
        except Exception:  # noqa: BLE001 - not a font fontTools reads: split by characters
            _MEASURE.update(key=key, m=None)
    return _MEASURE["m"]


_MEASURE: dict = {}


def prepare(text: str, mode: str = "none") -> str:
    """Prepare translated Arabic text for display in an engine, per mode (and the project's
    display options: protected codes, line splitting, no-break spaces)."""
    if not text:
        return text
    from . import display
    o = display.current()
    if o:
        text = _layout(text, o)
    if mode == "none":
        return text
    if mode == "full_base":
        # joined and in visual order, but a letter standing alone is written as its base letter:
        # some game fonts (SuperTux) have every joined form except the isolated ones
        return prepare(text, "full").translate(_ISOLATED)
    # Process each line on its own so line order stays top-to-bottom
    seps = ("\r\n", "\n", "\\n")
    custom = display.separator(o) if o else ""
    if custom and custom not in seps:
        seps += (custom,)
    parts = re.split("(" + "|".join(re.escape(s) for s in seps) + ")", text)
    # In rtl mode the game flips the whole text once any of it is Arabic, so English-only
    # lines of that text must be pre-reversed too
    force = mode == "rtl" and has_rtl(text)
    return "".join(p if p in seps else _process_line(p, mode, force) for p in parts)
