"""Guess the language of a game's texts, for a project whose source language is «auto».

By script first (Cyrillic, kana, Hangul, Han, Arabic, Thai…), then for Latin text by the most frequent
short words of each language. Returns a code from the project's language list, or "" when unsure.
"""
from __future__ import annotations

import re
from collections import Counter

_SCRIPTS = [
    ("ja", re.compile(r"[぀-ヿ]")),          # kana: Japanese even with kanji
    ("ko", re.compile(r"[가-힯]")),
    ("zh", re.compile(r"[一-鿿]")),
    ("ru", re.compile(r"[Ѐ-ӿ]")),
    ("ar", re.compile(r"[؀-ۿ]")),
    ("th", re.compile(r"[฀-๿]")),
    ("el", re.compile(r"[Ͱ-Ͽ]")),
    ("he", re.compile(r"[֐-׿]")),
]
_LATIN = re.compile(r"[A-Za-zÀ-ɏ]")

_WORDS = {
    "en": "the you and to of is it that in a i for this what are be your on with not have do",
    "fr": "le la les de des et est vous je pas un une que qui du en ce il pour avec sur",
    "de": "der die das und ist nicht ich du sie es ein eine zu den mit auf für wir",
    "es": "el la los las de que y es en un una no por con para se lo te",
    "pt": "o a os as de que e é não um uma do da em para com você se",
    "it": "il lo la gli le di che e è non un una per con mi ti sono",
    "pl": "nie i w się na to jest że z do co jak ale tak",
    "tr": "bir ve bu da de ne için ile çok ben sen mi değil",
    "nl": "de het een en van ik je niet is dat op te zijn",
}
_WORDSETS = {k: set(v.split()) for k, v in _WORDS.items()}
_TOKEN = re.compile(r"[a-zà-ÿąćęłńóśźżçğışöü]{2,}")


def guess(texts, sample: int = 3000) -> str:
    texts = [t for t in texts if t and t.strip()][:sample]
    if not texts:
        return ""
    blob = "\n".join(texts)
    letters = len(_LATIN.findall(blob))
    for code, rx in _SCRIPTS:
        n = len(rx.findall(blob))
        if n and n >= 0.2 * (letters + n):
            return code
    if not letters:
        return ""
    words = Counter(_TOKEN.findall(blob.lower()))
    scores = {k: sum(words[w] for w in ws) for k, ws in _WORDSETS.items()}
    best = max(scores, key=scores.get)
    total = sum(words.values())
    if scores[best] < 3:  # too few common words (labels only, e.g. "START", "AUDIO/VIDEO"): most games are English
        return "en" if total >= 3 else ""
    return best
