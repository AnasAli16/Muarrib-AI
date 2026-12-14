"""«Test the room with placeholder text»: before any translation, every game text is replaced by
made-up Arabic about 30% longer than the original, inside « », with its codes kept. Written into
the game like a translation, it shows at once where text overflows its box, which fonts have no
Arabic letters, and which texts the game draws from its code (they stay in the original language).
It is placeholder text, not a translation, and it never goes into the project's memory.
"""
from __future__ import annotations

import re
from pathlib import Path

FILLER = "تجربة نص عربي للعرض فقط يظهر هنا بدل الأصل"
_LETTERS = FILLER.replace(" ", "")
_WORD = re.compile(r"[^\W\d_]+")


def pseudo(text: str, grow: float = 1.3) -> str:
    """Made-up Arabic for one text: each word becomes Arabic letters `grow` times its length,
    numbers, punctuation and codes stay where they are."""
    from .translator import protect, restore
    if not text or not _WORD.search(text):
        return text
    body, toks = protect(text)
    pos = 0

    def word(m: re.Match) -> str:
        nonlocal pos
        n = max(2, round(len(m.group(0)) * grow))
        out = "".join(_LETTERS[(pos + i) % len(_LETTERS)] for i in range(n))
        pos += n
        return out
    body = re.sub(r"⟦\d+⟧|[^\W\d_]+", lambda m: m.group(0) if m.group(0).startswith("⟦") else word(m), body)
    out = restore("«" + body + "»", toks)
    return out if out is not None else text


class PseudoTranslator:
    """Stands in for the Translator while «apply to game» writes placeholder text: translate_all
    gives every text its placeholder; the memory it has is a throwaway one."""

    def __init__(self, settings, work: Path):
        from .cache import TranslationCache
        self.s = settings
        work.mkdir(parents=True, exist_ok=True)
        self.cache = TranslationCache(path=work / "pseudo_cache.db")
        self.retranslate = False

    def translate_all(self, texts, progress=None, should_stop=None, cache_only=False, notes=None) -> dict[str, str]:
        from .translator import should_translate
        texts = list(dict.fromkeys(t for t in texts if should_translate(t)))
        out = {t: pseudo(t) for t in texts}
        if progress:
            progress(len(texts), len(texts))
        return out

    def close(self) -> None:
        self.cache.close()
