"""Before a cloud translation: how much text, about how many tokens, what it may cost and how long
it may take. Prices change and differ by model, so Muarrib knows none for AI providers: the user
types the price per million (kept in settings "prices") and the cost is worked out from it.
Machine translation services count characters; their free allowances are shown as notes.
Speeds are measured: each translation run records the provider's characters per second.
"""
from __future__ import annotations

import math
import re

# Free allowances of machine translation services (published by them; shown, not enforced)
FREE_NOTES = {
    "google": "مجاني (نقطة النهاية العامة، قد تُبطئ مع الكثير)",
    "deepl": "المجاني: 500 ألف حرف في الشهر",
    "microsoft": "المجاني: 2 مليون حرف في الشهر",
    "mymemory": "مجاني بحد يومي (أعلى مع بريد إلكتروني)",
    "lingva": "مجاني", "libretranslate": "مجاني على خادمك أو حسب الخادم", "reverso": "مجاني (غير رسمي)",
    "local": "مجاني: على جهازك",
}
_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


def tokens(text: str) -> int:
    """About how many tokens a text costs: ~4 characters each for Latin text, ~1 per CJK character."""
    cjk = len(_CJK.findall(text))
    return math.ceil((len(text) - cjk) / 4 + cjk)


def estimate(texts: list[str], group: str, batch_size: int = 20, prompt_tokens: int = 450,
             price: dict | None = None, speed: float | None = None) -> dict:
    """The numbers for one provider. group: "ai" (tokens in and out, the instructions sent with
    every batch), "local" or "mt" (characters). price: {"in", "out"} per million (tokens for AI,
    characters for MT); speed: characters per second measured before."""
    chars = sum(len(t) for t in texts)
    words = sum(len(t.split()) for t in texts)
    batches = math.ceil(len(texts) / max(1, batch_size)) if texts else 0
    tin = sum(tokens(t) for t in texts) + batches * prompt_tokens
    tout = math.ceil(sum(tokens(t) for t in texts) * 1.8)  # Arabic takes more tokens than English
    out = {"lines": len(texts), "chars": chars, "words": words, "batches": batches,
           "tokens_in": tin if group != "mt" else 0, "tokens_out": tout if group != "mt" else 0,
           "cost": None, "seconds": None}
    price = price or {}
    try:
        if group == "mt" and price.get("in"):
            out["cost"] = round(chars / 1e6 * float(price["in"]), 2)
        elif group == "ai" and (price.get("in") or price.get("out")):
            out["cost"] = round(tin / 1e6 * float(price.get("in") or 0) + tout / 1e6 * float(price.get("out") or 0), 2)
        elif group == "local":
            out["cost"] = 0.0
    except (TypeError, ValueError):
        pass
    if speed and speed > 0:
        out["seconds"] = round(chars / speed)
    return out


def record_speed(speeds: dict, pid: str, chars: int, seconds: float) -> dict:
    """The provider's characters per second, averaged with what was measured before."""
    if chars < 200 or seconds <= 1:
        return speeds
    now = chars / seconds
    old = speeds.get(pid)
    speeds = dict(speeds)
    speeds[pid] = round(now if not old else old * 0.6 + now * 0.4, 2)
    return speeds
