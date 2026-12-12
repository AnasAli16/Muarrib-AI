"""Tell text a player reads from values code uses (asset paths, lookup keys, identifiers).

Engines whose text is found by scanning (every string field of a game object, every string
literal of a script) see far more code values than text: translating one of those breaks the
game (a sound key, a scene name, a dictionary key the code compares). classify() sorts each
string into:
  "text"  translate it
  "code"  never translate it (sure)
  "maybe" not sure: keep the original unless the user ticks it
Engines with structured text (dialogue commands, localization tables) don't need it.
"""
from __future__ import annotations

import re

_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_SPACE = re.compile(r"\s")
_URL = re.compile(r"^[a-z][a-z0-9+.-]*://\S+$", re.I)
_EXT = re.compile(r"\.(?:png|jpe?g|gif|bmp|webp|ogg|wav|mp3|m4a|mp4|webm|json|xml|txt|csv|ks|js|css|html?|ttf|otf|woff2?|"
                  r"asset|prefab|unity|mat|shader|anim|controller|dll|exe|bin|dat|rpy|rpyc|scn|tres|tscn|gd|lua|png_)$", re.I)
_GUID = re.compile(r"^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,}|#[0-9a-f]{3,8})$", re.I)
_SNAKE = re.compile(r"^[A-Za-z0-9]+(?:[_.:/\\-][A-Za-z0-9]+)+$")      # ui_saveslot_move, Menu.Title, a/b
_CAMEL = re.compile(r"^[a-z]+(?:[A-Z][a-z0-9]*)+$|^(?:[A-Z][a-z0-9]+){2,}$")  # isEnabled, PlayerController
_UPPER_ID = re.compile(r"^[A-Z0-9]+(?:_[A-Z0-9]+)+$")                    # MAIN_MENU_TITLE
_CODEY = re.compile(r"[{};=<>]|\(\)|=>|&&|\|\||==|function\b|return\b|var\b|const\b|let\b")
_HAS_LOWER_WORD = re.compile(r"[a-z]{2,}")


def classify(s: str) -> tuple[str, str]:
    """(verdict, reason). verdict: "text", "code" or "maybe"."""
    if not s or not s.strip():
        return "code", "empty"
    t = s.strip()
    if not _LETTER.search(t):
        return "code", "no-letters"            # "-", "100%", "12:30"
    if _URL.match(t):
        return "code", "url"
    if _GUID.match(t):
        return "code", "id"
    spaced = bool(_SPACE.search(t))
    if not spaced:
        if _EXT.search(t) or "/" in t or "\\" in t:
            return "code", "path"
        if _UPPER_ID.match(t):
            return "code", "constant"
        if _SNAKE.match(t) and not re.fullmatch(r"[A-Za-z]+-[A-Za-z]+", t):  # "well-known" is a word
            return "code", "identifier"
        if _CAMEL.match(t):
            return "code", "identifier"
        if re.search(r"\d", t) and re.search(r"[A-Za-z]", t) and not re.fullmatch(r"[A-Za-z]+\d{1,2}", t):
            return "code", "identifier"           # lvl3_boss, x2y4 (but "Level2" may be shown)
        if t.islower() and t.isascii():
            return "maybe", "lowercase-word"      # "none", "left": a value or a menu word
    else:
        if _CODEY.search(t) and not re.search(r"[.!?…]$", t):
            return "code", "code"
        if _EXT.search(t) and len(t.split()) <= 3:
            return "code", "path"
    if t.isupper() and not spaced and len(t) <= 3:
        return "maybe", "short-caps"              # "OK", "HP" are shown; "AB" may be a key
    if not _HAS_LOWER_WORD.search(t) and not t.isupper() and not re.search(r"[^\x00-\x7f]", t):
        return "maybe", "no-words"
    return "text", "text"


def is_text(s: str, keep_maybe: bool = False) -> bool:
    v, _ = classify(s)
    return v == "text" or (keep_maybe and v == "maybe")
