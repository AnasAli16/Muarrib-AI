"""«ضبط عربي»: tools that tidy the Arabic of translations (on free text, chosen lines or the whole
project), each a pure function of one text. Codes (<b>, {0}, [A], \\n...) are left exactly as they
are: a tool only touches the text between them. Adding tashkeel needs the language model and lives
in the service.
"""
from __future__ import annotations

import re

from .arabic import _PROTECT_RE

HARAKAT = re.compile("[ً-ْٰ]")
TATWEEL = "ـ"
AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
EN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# letters that don't join the next one: no kashida after them
NON_JOINING = set("اأإآدذرزوؤءةىٱ")
AR_LETTER = re.compile(r"[ء-يٱ-ۓ]")

TOOLS = ("tashkeel", "strip_tashkeel", "kashida", "strip_kashida", "digits_ar", "digits_en", "end_dot",
         "punct_ar", "punct_space", "quotes", "hamza", "spaces", "affix", "tag")


def wrap_tag(text: str, open_tag: str, close_tag: str, match: str = "", protect: re.Pattern | None = None) -> str:
    """Put a tag around the whole line, or around every occurrence of `match` (outside codes, never
    twice around the same words). For any markup: <b>…</b>, <color=#f00>…</color>, [b]…[/b], {i}…{/i}."""
    if not open_tag:
        return text
    if not match:
        if text.startswith(open_tag) and text.endswith(close_tag):
            return text
        return f"{open_tag}{text}{close_tag}"
    wrapped = f"{open_tag}{match}{close_tag}"

    def part(t: str) -> str:
        return t.replace(match, wrapped)
    out = _text_parts(text, part, protect)
    return out.replace(open_tag + wrapped + close_tag, wrapped)


def _text_parts(text: str, fn, protect: re.Pattern | None = None) -> str:
    """Apply fn to the text between codes only."""
    rx = protect or _PROTECT_RE
    out, pos = [], 0
    for m in rx.finditer(text):
        out += [fn(text[pos:m.start()]), m.group(0)]
        pos = m.end()
    return "".join(out) + fn(text[pos:])


def strip_tashkeel(t: str) -> str:
    return HARAKAT.sub("", t)


def strip_kashida(t: str) -> str:
    return t.replace(TATWEEL, "")


def kashida(t: str) -> str:
    """One kashida in each word of four letters or more, after the middle letter that joins the next
    (never after ا د ذ ر ز و ة ى ء, never at a word's ends)."""
    def word(m: re.Match) -> str:
        w = m.group(0)
        letters = [i for i, c in enumerate(w) if AR_LETTER.match(c)]
        if len(letters) < 4 or TATWEEL in w:
            return w
        mid = len(letters) // 2
        for k in sorted(range(1, len(letters) - 1), key=lambda k: abs(k - mid)):
            i = letters[k]
            if w[i] not in NON_JOINING and AR_LETTER.match(w[letters[k + 1]] if k + 1 < len(letters) else ""):
                return w[:i + 1] + TATWEEL + w[i + 1:]
        return w
    return re.sub(r"[ء-ْٰٱ-ۓ]+", word, t)


def punct_ar(t: str) -> str:
    """, ? ; -> ، ؟ ؛ next to Arabic (a comma between digits, 1,000, stays)."""
    t = re.sub(r"(?<!\d),(?!\d)", "،", t)
    return t.replace("?", "؟").replace(";", "؛")


def punct_space(t: str) -> str:
    """No space before ، ؛ ؟ ! . : and one after (unless the text ends or a digit follows a dot)."""
    t = re.sub(r"\s+([،؛؟!:.,?;])", r"\1", t)
    return re.sub(r"([،؛؟!:,?;])(?=[^\s\d»\"')\]،؛؟!.:])", r"\1 ", t)


def quotes(t: str) -> str:
    """"…" and “…” -> «…»."""
    t = re.sub(r"“([^”]*)”", r"«\1»", t)
    return re.sub(r'"([^"\n]*)"', r"«\1»", t)


def hamza(t: str) -> str:
    """أ إ آ ٱ -> ا, for game fonts without the hamza forms."""
    return re.sub("[أإآٱ]", "ا", t)


def spaces(t: str) -> str:
    return re.sub(r"[ \t ]{2,}", " ", t)


def end_dot(text: str) -> str:
    """A full stop at the end of a line that ends with an Arabic letter."""
    return re.sub(r"([ء-يٰ])(\s*)$", r"\1.\2", text, flags=re.M)


def apply(tool: str, text: str, opts: dict | None = None, protect: re.Pattern | None = None) -> str:
    """One tool on one translation. opts: prefix/suffix for «affix»."""
    opts = opts or {}
    if not text:
        return text
    simple = {"strip_tashkeel": strip_tashkeel, "strip_kashida": strip_kashida, "kashida": kashida,
              "digits_ar": lambda t: t.translate(AR_DIGITS), "digits_en": lambda t: t.translate(EN_DIGITS),
              "punct_ar": punct_ar, "punct_space": punct_space, "quotes": quotes, "hamza": hamza, "spaces": spaces}
    if tool in simple:
        out = _text_parts(text, simple[tool], protect)
        return out.strip(" ") if tool == "spaces" else out
    if tool == "end_dot":
        return end_dot(text)
    if tool == "affix":
        return f"{opts.get('prefix', '')}{text}{opts.get('suffix', '')}"
    if tool == "tag":
        return wrap_tag(text, opts.get("open", ""), opts.get("close", ""), opts.get("match", ""), protect)
    raise ValueError(f"أداة غير معروفة: {tool}")
