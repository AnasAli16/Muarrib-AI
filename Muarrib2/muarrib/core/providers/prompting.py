"""What every AI provider sends the model and how its reply is read: the instructions (from
prompts.get("translate") + dialect, player gender, diacritics, glossary), the request (earlier lines,
speaker notes, the JSON to translate), and reading the JSON reply."""
from __future__ import annotations

import json
import re
from typing import Iterable

from .. import langs, prompts

NO_MARKERS_HINT = ("this line has no ⟦n⟧ markers: do not add any; translate every word, "
                   "including words inside 「」 or quotes")
MARKERS_ONLY_HINT = "keep only the ⟦n⟧ markers the line has, each once; do not add new ones"


def invented_markers(src: str, ans: str) -> bool:
    """The answer has a ⟦n⟧ marker the source line doesn't."""
    have = set(re.findall(r"⟦(\d+)⟧", src))
    return any(m not in have for m in re.findall(r"⟦\s*(\d+)\s*⟧", ans or ""))


DIALECTS = {
    "msa": "Modern Standard Arabic (فصحى), natural and fluent, as used in professionally localized games",
    "gulf": "Gulf Arabic dialect, natural and casual",
    "egyptian": "Egyptian Arabic dialect, natural and casual",
    "levantine": "Levantine Arabic dialect, natural and casual",
}

TASHKEEL_RULE = {
    "full": "\n- Write full Arabic diacritics (tashkeel) on every word.",
    "none": "\n- Do not write Arabic diacritics (tashkeel).",
}

# Who "you" is in the game (the player): Arabic verbs, pronouns and adjectives change with it
PLAYER_GENDER = {"": "غير محدد", "male": "ذكر", "female": "أنثى", "neutral": "يختاره اللاعب (صياغة محايدة)"}
PLAYER_RULE_ANY = {  # another target language: the same rules, for languages that mark gender
    "male": "\n- The player is male. When a line speaks to the player (\"you\") or the player speaks, use "
            "masculine grammatical forms where the language marks gender.",
    "female": "\n- The player is female. When a line speaks to the player (\"you\") or the player speaks, use "
              "feminine grammatical forms where the language marks gender.",
    "neutral": "\n- The player's gender is not known (the player chooses it). When a line speaks to the player "
               "(\"you\") or the player speaks, prefer wording that does not show gender; only if that is "
               "impossible, use the masculine.",
}
PLAYER_RULE = {
    "male": "\n- The player is male. When a line speaks to the player (\"you\") or the player speaks, use "
            "masculine Arabic forms.",
    "female": "\n- The player is female. When a line speaks to the player (\"you\") or the player speaks, use "
              "feminine Arabic forms.",
    "neutral": "\n- The player's gender is not known (the player chooses it). When a line speaks to the player "
               "(\"you\") or the player speaks, prefer Arabic wording that does not show gender (a noun, a "
               "verbal noun, or a construction without gendered verbs and adjectives); only if that is "
               "impossible, use the masculine.",
}


def term_in(term: str, text: str, opts: dict | None = None) -> bool:
    """The term appears in the text: as a whole word unless opts["whole_word"] is False, in any
    letter case unless opts["case"] is True."""
    opts = opts or {}
    t = term.strip()
    if not t:
        return False
    flags = 0 if opts.get("case") else re.IGNORECASE
    pat = re.escape(t) if opts.get("whole_word") is False else rf"(?<![\w]){re.escape(t)}(?![\w])"
    return re.search(pat, text, flags) is not None


def glossary_for(glossary: dict[str, str], texts: Iterable[str] | None, opts: dict | None = None) -> dict[str, str]:
    """The glossary entries a batch needs: those whose English appears in its texts (whole words,
    any case, unless a term's options say otherwise). A game's glossary can hold hundreds of names;
    sending all with every batch slows the model down. texts=None: the whole glossary."""
    if texts is None or not glossary:
        return dict(glossary)
    blob = "\n".join(texts)
    opts = opts or {}
    return {k: v for k, v in glossary.items() if term_in(k, blob, opts.get(k))}


def lang_rules(ctx) -> tuple[str, str, str]:
    """(language name, register line, player/tashkeel rules) for the project's target language.
    The dialect and tashkeel are Arabic only; the player's gender applies to any language."""
    code = getattr(ctx, "target_lang", "ar") or "ar"
    gender = getattr(ctx, "player_gender", "")
    if langs.is_arabic(code):
        register = f"Register: {DIALECTS.get(getattr(ctx, 'dialect', 'msa'), DIALECTS['msa'])}.\n"
        rules = PLAYER_RULE.get(gender, "") + TASHKEEL_RULE.get(getattr(ctx, "tashkeel", "keep"), "")
        return "Arabic", register, rules
    name = langs.name(code)
    return name, f"Register: natural, fluent {name}, as used in professionally localized games.\n", \
        PLAYER_RULE_ANY.get(gender, "")


NUMBERS_RULE = {"western": "Write numbers with Western digits (0-9).",
                "arabic": "Write numbers with Arabic-Indic digits (٠-٩), except inside codes and markers."}


def style_rules(ctx) -> str:
    """The project's style guide as rules for the model (numbers, how to write names, free notes)."""
    st = getattr(ctx, "style", None) or {}
    out = []
    if NUMBERS_RULE.get(st.get("numbers")):
        out.append(NUMBERS_RULE[st["numbers"]])
    if (st.get("names") or "").strip():
        out.append("Names: " + st["names"].strip())
    if (st.get("notes") or "").strip():
        out.append(st["notes"].strip())
    return ("\n\nStyle guide of this project (follow it):\n" + "\n".join(f"- {x}" for x in out)) if out else ""


def system_prompt(ctx, texts: Iterable[str] | None = None) -> str:
    glossary = ""
    gl = glossary_for(ctx.glossary, texts, getattr(ctx, "term_opts", None))
    if gl:
        lines = "\n".join(f"- {k} => {v}" for k, v in gl.items())
        glossary = f"\n\nGlossary (always use these renderings):\n{lines}"
    game = f' for the video game "{ctx.game_name}"' if ctx.game_name else ""
    name, register, rules = lang_rules(ctx)
    return (
        f"You are a professional video game localizer translating in-game text{game} into {name}.\n"
        f"{register}"
        f"{prompts.get('translate', ctx.game_name, name).rstrip()}"  # the rules: user-editable (prompts.py)
        f"{rules}"
        f"{style_rules(ctx)}"
        f"{glossary}"
    )


CONTEXT_LINES = 4  # earlier game lines shown to the model with each batch


def user_message(payload: dict[str, str], before: list[str] | None = None,
                 notes: dict[int, str] | None = None) -> str:
    """The request for one batch: earlier lines and per-line notes (speaker) as context, then the
    JSON to translate. Without context it is the bare JSON, as before."""
    body = json.dumps(payload, ensure_ascii=False)
    parts = []
    if before:
        parts.append("Earlier lines, for context only (do not translate):\n"
                     + "\n".join(f"- {b}" for b in before))
    if notes:
        parts.append("Notes:\n" + "\n".join(f"- {i}: {n}" for i, n in sorted(notes.items())))
    if not parts:
        return body
    return "\n\n".join(parts + ["Translate:\n" + body])


def parse_json(raw: str) -> dict:
    """Read the model's JSON reply, tolerating stray backslashes and raw newlines in strings."""
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)  # reasoning models
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return {}
    s = m.group(0)
    for attempt in (s, re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", s)):
        try:
            data = json.loads(attempt, strict=False)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            continue
    return {}


def clean(src: str, dst):
    if not isinstance(dst, str):
        return None
    if "\\" not in src:  # the model sometimes writes a literal "\n" instead of a newline
        dst = dst.replace("\\n", "\n").replace("\\", "")
    return dst
