"""The languages a project translates from and into, and what each needs: its English name (for the
model's instructions), its script (for quality checks: a translation into Russian must be in Cyrillic),
its direction, and whether its letters join (Arabic script: shaping in engines that don't do it).

The codes are the project's language list (web/pages/projects.js LANGS).
"""
from __future__ import annotations

import re

# code: (English name, script)
LANGS: dict[str, tuple[str, str]] = {
    "ar": ("Arabic", "arab"), "en": ("English", "latn"), "ja": ("Japanese", "jpan"),
    "zh": ("Simplified Chinese", "hani"), "ko": ("Korean", "hang"), "ru": ("Russian", "cyrl"),
    "fr": ("French", "latn"), "de": ("German", "latn"), "es": ("Spanish", "latn"), "pt": ("Portuguese", "latn"),
    "it": ("Italian", "latn"), "tr": ("Turkish", "latn"), "pl": ("Polish", "latn"), "uk": ("Ukrainian", "cyrl"),
    "nl": ("Dutch", "latn"), "sv": ("Swedish", "latn"), "no": ("Norwegian", "latn"), "da": ("Danish", "latn"),
    "fi": ("Finnish", "latn"), "cs": ("Czech", "latn"), "sk": ("Slovak", "latn"), "hu": ("Hungarian", "latn"),
    "ro": ("Romanian", "latn"), "bg": ("Bulgarian", "cyrl"), "el": ("Greek", "grek"), "he": ("Hebrew", "hebr"),
    "fa": ("Persian", "arab"), "ur": ("Urdu", "arab"), "hi": ("Hindi", "deva"), "bn": ("Bengali", "beng"),
    "ta": ("Tamil", "taml"), "te": ("Telugu", "telu"), "th": ("Thai", "thai"), "vi": ("Vietnamese", "latn"),
    "id": ("Indonesian", "latn"), "ms": ("Malay", "latn"), "tl": ("Filipino", "latn"), "sw": ("Swahili", "latn"),
    "am": ("Amharic", "ethi"), "az": ("Azerbaijani", "latn"), "kk": ("Kazakh", "cyrl"), "uz": ("Uzbek", "latn"),
    "ka": ("Georgian", "geor"), "hy": ("Armenian", "armn"), "sr": ("Serbian", "cyrl"), "hr": ("Croatian", "latn"),
    "sl": ("Slovenian", "latn"), "lt": ("Lithuanian", "latn"), "lv": ("Latvian", "latn"), "et": ("Estonian", "latn"),
    "ca": ("Catalan", "latn"), "eu": ("Basque", "latn"), "gl": ("Galician", "latn"), "ga": ("Irish", "latn"),
    "cy": ("Welsh", "latn"), "is": ("Icelandic", "latn"), "mk": ("Macedonian", "cyrl"), "sq": ("Albanian", "latn"),
    "be": ("Belarusian", "cyrl"), "mn": ("Mongolian", "cyrl"), "ne": ("Nepali", "deva"), "si": ("Sinhala", "sinh"),
    "km": ("Khmer", "khmr"), "lo": ("Lao", "laoo"), "my": ("Burmese", "mymr"), "ps": ("Pashto", "arab"),
    "ku": ("Kurdish (Sorani)", "arab"), "so": ("Somali", "latn"), "ha": ("Hausa", "latn"), "yo": ("Yoruba", "latn"),
    "ig": ("Igbo", "latn"), "zu": ("Zulu", "latn"), "af": ("Afrikaans", "latn"), "mt": ("Maltese", "latn"),
    "eo": ("Esperanto", "latn"), "la": ("Latin", "latn"),
}

# The letters of each script (marks and digits are not counted)
SCRIPT_RE: dict[str, re.Pattern] = {
    "latn": re.compile(r"[A-Za-zªºÀ-ÖØ-öø-ɏḀ-ỿ]"),
    "cyrl": re.compile(r"[Ѐ-ӿԀ-ԯ]"),
    "grek": re.compile(r"[Ͱ-Ͽἀ-῿]"),
    "arab": re.compile(r"[ء-يٮ-ۓە-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-ﻼ]"),
    "hebr": re.compile(r"[\u05D0-\u05EA\u05F0-\u05F2\uFB1D-\uFB4F]"),
    "jpan": re.compile(r"[぀-ヿㇰ-ㇿ一-鿿㐀-䶿ｦ-ﾟ]"),
    "hani": re.compile(r"[一-鿿㐀-䶿]"),
    "hang": re.compile(r"[가-힯ᄀ-ᇿ㄰-㆏]"),
    "deva": re.compile(r"[ऀ-ॿ]"), "beng": re.compile(r"[ঀ-৿]"), "taml": re.compile(r"[஀-௿]"),
    "telu": re.compile(r"[ఀ-౿]"), "thai": re.compile(r"[฀-๿]"), "ethi": re.compile(r"[ሀ-፿]"),
    "geor": re.compile(r"[Ⴀ-ჿ]"), "armn": re.compile(r"[԰-֏]"), "sinh": re.compile(r"[඀-෿]"),
    "khmr": re.compile(r"[ក-៿]"), "laoo": re.compile(r"[຀-໿]"), "mymr": re.compile(r"[က-႟]"),
}
RTL_SCRIPTS = {"arab", "hebr"}
_ANY_LETTER = re.compile(r"[^\W\d_]")


def base(code: str) -> str:
    """"pt-BR" -> "pt"; "" or unknown stays as it is (lower case)."""
    return (code or "").split("-")[0].split("_")[0].lower()


def name(code: str) -> str:
    """The language's English name for the model's instructions ("Arabic"); the code if unknown."""
    return LANGS.get(base(code), (code or "Arabic", ""))[0]


def script(code: str) -> str:
    return LANGS.get(base(code), ("", "latn"))[1]


def is_arabic(code: str) -> bool:
    """Arabic itself: dialects and tashkeel are offered only for it."""
    return base(code or "ar") == "ar"


def arabic_script(code: str) -> bool:
    """Written in Arabic letters (Arabic, Persian, Urdu, Pashto, Kurdish): letters join, so engines
    that don't shape them need shaping, and Arabic letters are merged into the game's fonts."""
    return script(code or "ar") == "arab"


def rtl(code: str) -> bool:
    """Written right to left (Arabic script and Hebrew)."""
    return script(code or "ar") in RTL_SCRIPTS


def written_in(text: str, code: str) -> bool:
    """The text has letters of the language's script (a Russian translation has Cyrillic)."""
    rx = SCRIPT_RE.get(script(code))
    return bool(rx and rx.search(text or ""))


def foreign_words(text: str, code: str) -> list[str]:
    """Words in the text written in another script than the language's (English left in an Arabic
    translation, Japanese left in a Spanish one)."""
    rx = SCRIPT_RE.get(script(code))
    out = []
    for w in re.findall(r"[^\W\d_]+", text or ""):
        if rx and rx.search(w):
            continue
        if _ANY_LETTER.search(w):
            out.append(w)
    return out


def same_script(a: str, b: str) -> bool:
    return script(a) == script(b)


def scripts_in(text: str) -> set[str]:
    return {k for k, rx in SCRIPT_RE.items() if k != "hani" and rx.search(text or "")}


def stray_scripts(src: str, dst: str, code: str) -> set[str]:
    """Scripts in a translation that have no business there: not the target language's, not Latin
    (names, codes), and not in the source line. Han counts under Japanese for Japanese."""
    allowed = {script(code), "latn"} | scripts_in(src)
    if script(code) == "hani":
        allowed.add("jpan")  # Chinese characters are matched by the Japanese pattern too
    if "jpan" in allowed:
        allowed.add("hani")
    return scripts_in(dst) - allowed


# The open project's target language, for the engines' code that writes language folders, RTL
# settings and fonts (the service sets it when a project opens; one project is open at a time)
_current = "ar"


def set_current(code: str) -> None:
    global _current
    _current = base(code) or "ar"


def current() -> str:
    return _current
