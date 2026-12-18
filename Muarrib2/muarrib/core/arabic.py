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
    # MSBT (Nintendo) tags: {E:group.type:params} opens, {F:group.type} closes the same tag
    m = re.fullmatch(r"\{([EF]):(\d+\.\d+)(?::[0-9a-f]*)?\}", tok)
    if m:
        return m.group(1) == "F", "{msbt:" + m.group(2)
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


def _process_line(line: str, mode: str, force: bool = False, o: dict | None = None) -> str:
    """One line for the engine. The project's options (display): «order only», «freeze codes»
    (each piece between codes on its own, codes where they are), and the reversal engine."""
    o = o if o is not None else {}
    if not force and not has_rtl(line):
        return line
    if o.get("order_only"):
        from . import flip
        return flip.order_only(line, _protect_re(o))
    if o.get("freeze"):
        rx = _freeze_re(o)
        out, pos = [], 0
        for m in rx.finditer(line):
            out += [_engine_line(line[pos:m.start()], mode, force, o), m.group(0)]
            pos = m.end()
        return "".join(out) + _engine_line(line[pos:], mode, force, o)
    return _engine_line(line, mode, force, o)


def _engine_line(line: str, mode: str, force: bool, o: dict) -> str:
    if not line.strip():
        return line
    engine = o.get("engine") or "muarrib"
    if engine == "studio" and o.get("v4_rules"):
        engine = "v4"
    if engine != "muarrib" and mode in ("full", "full_rtl", "full_base") and (force or has_rtl(line)):
        from . import flip
        return flip.reverse(line, engine, _protect_re(o))
    return _bidi_line(line, mode, force, o)


def _bidi_line(line: str, mode: str, force: bool, o: dict) -> str:
    if not force and not has_rtl(line):
        return line
    tokens: list[str] = []

    def shield(m: re.Match) -> str:
        tokens.append(m.group(0))
        return chr(_MARK_BASE + len(tokens) - 1)

    shielded = _protect_re(o).sub(shield, line)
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


def _protect_re(o: dict | None = None) -> re.Pattern:
    """The codes kept as they are: Muarrib's own list (unless the project turned it off) and the
    project's own codes and patterns (the «font and display» page)."""
    if o is None:
        from . import display
        o = display.current()
    return _codes_re(o.get("protect_auto", True), o.get("protect_literals") or [], o.get("protect_patterns") or [])


def _freeze_re(o: dict) -> re.Pattern:
    """The codes that freeze the text around them (each piece between them reversed alone)."""
    return _codes_re(o.get("freeze_auto", True), o.get("freeze_literals") or [], o.get("freeze_patterns") or [])


def _codes_re(auto: bool, literals: list, patterns: list) -> re.Pattern:
    if not literals and not patterns:
        return _PROTECT_RE if auto else re.compile(r"(?!x)x")
    key = (auto, tuple(literals), tuple(patterns))
    if key not in _PROTECT_CACHE:
        # longest first, so "~n~" wins over "~"
        parts = [re.escape(x) for x in sorted(literals, key=len, reverse=True)] + [f"(?:{p})" for p in patterns]
        parts += [_PROTECT_RE.pattern[1:-1]] if auto else []
        if len(_PROTECT_CACHE) > 50:
            _PROTECT_CACHE.clear()
        _PROTECT_CACHE[key] = re.compile("(" + "|".join(parts) + ")")
    return _PROTECT_CACHE[key]


_PROTECT_CACHE: dict = {}


def _layout(text: str, o: dict) -> str:
    """The project's line splitting and no-break spaces (display options), on the logical text.
    A code counts as code_chars characters when splitting, if the project says so."""
    from . import display
    sep = display.separator(o)
    if o.get("wrap_chars") or o.get("wrap_px"):
        m = _measure(o) if o.get("wrap_px") else None
        count = None
        if o.get("code_fixed"):
            rx, n = _protect_re(o), int(o.get("code_chars") or 0)
            count = lambda s: len(rx.sub("x" * n, s))  # noqa: E731
        if o.get("freeze"):  # the limit applies to each piece between codes
            rx = _freeze_re(o)
            out, pos = [], 0
            for mm in rx.finditer(text):
                out += [display.wrap(text[pos:mm.start()], int(o.get("wrap_chars") or 0), float(o.get("wrap_px") or 0), m, sep, count),
                        mm.group(0)]
                pos = mm.end()
            text = "".join(out) + display.wrap(text[pos:], int(o.get("wrap_chars") or 0), float(o.get("wrap_px") or 0), m, sep, count)
        else:
            text = display.wrap(text, int(o.get("wrap_chars") or 0), float(o.get("wrap_px") or 0), m, sep, count)
    if o.get("nbsp"):
        sp = o.get("nbsp_char") or display.NBSP
        out, pos = [], 0
        for mm in _protect_re(o).finditer(text):  # spaces inside protected codes stay
            out += [text[pos:mm.start()].replace(" ", sp), mm.group(0)]
            pos = mm.end()
        text = "".join(out) + text[pos:].replace(" ", sp)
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
    prof = (o.get("_by_text") or {}).get(text) if o else None
    if prof:  # this line has its own named settings («font and display», chosen lines)
        o = {**o, **prof}
        if prof.get("text_mode") and mode != "none":
            mode = prof["text_mode"]
    return _prepare(text, mode, o)


def _prepare(text: str, mode: str, o: dict) -> str:
    from . import display
    if o:
        text = _layout(text, o)
    if mode == "none":
        return text
    if mode == "full_base":
        # joined and in visual order, but a letter standing alone is written as its base letter:
        # some game fonts (SuperTux) have every joined form except the isolated ones
        return _prepare(text, "full", {**o, "wrap_chars": 0, "wrap_px": 0, "nbsp": False}).translate(_ISOLATED)
    # Process each line on its own so line order stays top-to-bottom
    seps = ("\r\n", "\n", "\\n")
    custom = display.separator(o) if o else ""
    if custom and custom not in seps:
        seps += (custom,)
    parts = re.split("(" + "|".join(re.escape(s) for s in seps) + ")", text)
    # In rtl mode the game flips the whole text once any of it is Arabic, so English-only
    # lines of that text must be pre-reversed too
    force = mode == "rtl" and has_rtl(text)
    return "".join(p if p in seps else _process_line(p, mode, force, o) for p in parts)
