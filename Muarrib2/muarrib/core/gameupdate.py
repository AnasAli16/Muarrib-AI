"""After the game updates: what its texts lost and gained since the last extraction, and for each new
text that is a small change of an old one, the old translation as a suggestion.

A new line close enough to a removed one (similarity ≥ CUTOFF) takes the removed line's translation,
marked «needs review» with a note saying what the source was; lines that didn't change keep their
translation untouched (they are the same text, the memory already has them).
"""
from __future__ import annotations

import difflib
import re

CUTOFF = 0.75
MAX_PAIRS = 6_000_000  # added × removed above this: only near-identical texts (spaces, case, punctuation)


def _norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", " ", s).strip().lower()


def match(added: list[str], removed: dict[str, str]) -> dict[str, tuple[str, str]]:
    """{new text: (old text, its translation)} for new texts that are a small change of a removed one."""
    if not added or not removed:
        return {}
    olds = list(removed)
    out: dict[str, tuple[str, str]] = {}
    by_norm = {}
    for o in olds:
        by_norm.setdefault(_norm(o), o)
    rest = []
    for a in added:
        o = by_norm.get(_norm(a))
        if o is not None:
            out[a] = (o, removed[o])
        else:
            rest.append(a)
    if len(rest) * len(olds) <= MAX_PAIRS:
        for a in rest:
            best = difflib.get_close_matches(a, olds, n=1, cutoff=CUTOFF)
            if best:
                out[a] = (best[0], removed[best[0]])
    return out


def note(old: str) -> str:
    short = old if len(old) <= 300 else old[:300] + "…"
    return f"تغيّر الأصل في تحديث اللعبة. كان: «{short}». الترجمة السابقة وُضعت اقتراحاً: راجعها."
