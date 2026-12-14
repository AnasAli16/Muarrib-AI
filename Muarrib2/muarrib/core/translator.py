"""Translation engine: placeholder protection, caching, refusal filtering, and providers."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Iterable


from . import langs
from .cache import TranslationCache
from .providers import registry
from .providers.base import Provider, split_batches
from .providers.local import LocalLLMProvider  # noqa: F401 - used by review, the names page, tests
from .providers.prompting import (CONTEXT_LINES, DIALECTS, MARKERS_ONLY_HINT, NO_MARKERS_HINT,  # noqa: F401
                                  PLAYER_GENDER, PLAYER_RULE, TASHKEEL_RULE, glossary_for, invented_markers,
                                  system_prompt, user_message)

# ---------------------------------------------------------------------------
# Placeholder protection
# ---------------------------------------------------------------------------
# Things a translator must never touch: format args, markup, escape codes, RPG Maker codes.
_TOKEN_RE = re.compile(
    r"(\{[^{}\s]{0,40}\}\|(?:plural|ordinal|gender|hpp)\((?:[^()]|\([^()]*\))*\)"  # UE {n}|plural(one=..,other=..)
    r"|\{[^{}\n]{0,40}\}"          # {0} {name} {player.name} {# ff0000} {trigger 1}
    r"|%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?[sdifuxXeEgGc%]"  # %s %d %1$s
    r"|<[^<>\n]{1,80}>"            # <color=red> </b> <br/>
    r"|\[[A-Za-z_][^\[\]\n]{0,40}\]"  # [b] [Player] [icon:x]
    r"|\\[A-Za-z]+\[[^\]]*\]"      # RPG Maker \C[2] \N[1]
    r"|\\[nrt{}|.!<>^$]"           # \n \r \t and RPG Maker \. \! \|
    r"|\$\{[^}]+\}"                # ${var}
    r"|\$[A-Za-z_][\w.\[\]]*\|?"   # Wesnoth WML $unit.name| $side_number
    r"|&[a-z]+;)"                  # &amp;
)


def protect(text: str) -> tuple[str, list[str]]:
    tokens: list[str] = []

    def repl(m: re.Match) -> str:
        tokens.append(m.group(0))
        return f"⟦{len(tokens) - 1}⟧"

    return _TOKEN_RE.sub(repl, text), tokens


def restore(text: str, tokens: list[str]) -> str | None:
    """Put the original tokens back. Returns None if any token went missing."""
    for i, tok in enumerate(tokens):
        marker = f"⟦{i}⟧"
        if marker not in text:
            # Some providers insert spaces inside the brackets
            alt = re.search(rf"⟦\s*{i}\s*⟧", text)
            if not alt:
                return None
            text = text.replace(alt.group(0), marker)
        text = text.replace(marker, tok, 1)
    # A marker the model invented (or duplicated) has no code behind it and shows as boxes in-game
    if re.search(r"⟦\s*\d+\s*⟧", text):
        return None
    return text


# ---------------------------------------------------------------------------
# What's worth translating, and what a bad answer looks like
# ---------------------------------------------------------------------------
_SKIP_RE = re.compile(
    r"^(\s*|[\d\s.,:;%+\-*/=()#]+|[A-Za-z0-9_]+\.[A-Za-z0-9]{2,4}|[A-Za-z0-9]*_[A-Za-z0-9_]+|https?://\S+|[\W_]+)$"
)
_REFUSAL_RE = re.compile(
    r"(لا أستطيع (المساعدة|تقديم)|عذر[اًً]*،? لا|as an ai|i can(no|')t (help|assist|translate)|"
    r"i'm sorry|I am unable|هل يمكنني مساعدتك|كيف يمكنني مساعدتك)",
    re.IGNORECASE,
)


_APOLOGY_SRC_RE = re.compile(r"\b(sorry|apolog|can'?t|cannot|can not|unable|help)", re.IGNORECASE)




def should_translate(text: str) -> bool:
    if not text or not text.strip():
        return False
    if _SKIP_RE.match(text):
        return False
    return bool(re.search(r"[^\W\d_]", text))  # any letters, in any script


def looks_bad(src: str, dst: str, lang: str = "ar") -> bool:
    if not dst or not dst.strip():
        return True
    # Game lines like "Sorry, can't help." or "How can I help you?" legitimately translate to
    # refusal-looking Arabic, so only flag it when the source has no such wording
    if _REFUSAL_RE.search(dst) and not _REFUSAL_RE.search(src) and not _APOLOGY_SRC_RE.search(src):
        return True
    # Letters from an unrelated script (Korean in an Arabic line, Hindi in a Russian one) mean the
    # model drifted: not the target's script, not Latin (names, codes), not in the source
    if langs.stray_scripts(src, dst, lang):
        return True
    # A one-word source turning into a sentence is a sign of a chatty reply, not a translation
    if len(src) <= 6 and len(dst) > 40:
        return True
    return False


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
@dataclass
class Settings:
    game_name: str = ""
    provider: str = "local"
    dialect: str = "msa"
    source_lang: str = "en"
    glossary: dict[str, str] = field(default_factory=dict)
    tashkeel: str = "keep"  # "keep" as the model writes it, "none" stripped, "full" fully vowelled
    context: bool = True    # send earlier lines with each batch (slower, more accurate)
    player_gender: str = ""  # male / female / neutral (see PLAYER_GENDER); "" says nothing
    target_lang: str = "ar"
    providers: dict = field(default_factory=dict)  # the app's settings (providers.<id>) for registry.create
    fallback: list = field(default_factory=list)   # providers tried in turn when one fails
    keep_going: bool = False  # a batch no provider could do: mark it «needs review» and go on
    term_opts: dict = field(default_factory=dict)  # {term: {whole_word, case, standalone}} (the Terms page)
    style: dict = field(default_factory=dict)  # the project's style guide: {numbers, names, notes}


TASHKEEL = {"keep": "كما يكتبه النموذج", "none": "بدون تشكيل", "full": "تشكيل كامل"}
HARAKAT_RE = re.compile("[ً-ْٰ]")


class Translator:
    def __init__(self, settings: Settings, cache: TranslationCache | None = None,
                 log: Callable[[str], None] = print):
        self.s = settings
        # Fully vowelled translations are different texts, so they get their own cache
        name = settings.game_name or "default"
        self.cache = cache or TranslationCache(name + ("__tashkeel" if settings.tashkeel == "full" else ""))
        self.log = log
        self._provider: Provider | None = None
        self._chain: list | None = None
        self.retranslate = False  # True: translate again even what the memory has (not reviewed lines)

    @property
    def provider(self) -> Provider:
        if self._provider is None:
            self._provider = registry.create(self.s.provider, self.s.providers)
        return self._provider

    def chain(self) -> list:
        """The main provider, then the fallbacks (made when first needed; one that can't start is skipped)."""
        if self._chain is None:
            self._chain = [self.provider]
            for pid in self.s.fallback or []:
                if pid == self.s.provider or pid not in registry.ALL:
                    continue
                try:
                    self._chain.append(registry.create(pid, self.s.providers))
                except Exception as e:  # noqa: BLE001
                    self.log(f"تعذّر تشغيل {registry.ALL[pid].name}: {e}")
        return self._chain

    def translate_one(self, text: str) -> str:
        return self.translate_all([text]).get(text, text)

    def translate_all(self, texts: Iterable[str],
                      progress: Callable[[int, int], None] | None = None,
                      should_stop: Callable[[], bool] | None = None,
                      cache_only: bool = False, notes: dict[str, str] | None = None) -> dict[str, str]:
        """texts in the game's order: each batch is sent with the lines before it as context.
        notes: optional per-text hint for the model (e.g. who speaks the line)."""
        out = self._translate_all(texts, progress, should_stop, cache_only, notes)
        if self.s.tashkeel == "none":
            out = {k: HARAKAT_RE.sub("", v) for k, v in out.items()}
        return out

    def _translate_all(self, texts: Iterable[str],
                      progress: Callable[[int, int], None] | None = None,
                      should_stop: Callable[[], bool] | None = None,
                      cache_only: bool = False, notes: dict[str, str] | None = None) -> dict[str, str]:
        """Translate unique texts. Returns {source: arabic} for everything that succeeded.
        cache_only=True uses saved translations and the glossary only (rebuild without the model)."""
        unique = list(dict.fromkeys(t for t in texts if should_translate(t)))
        if len(unique) >= 50 and not self.cache.has_order():
            # a whole game's text (not a live server's single line): keep its order. A project's order
            # comes from extracting the game's texts (it has every line, this run may have fewer)
            self.cache.set_order(unique)
        result = {} if self.retranslate else self.cache.get_many(unique)
        if self.retranslate:  # lines a person reviewed stay as they are
            locked = self.cache.with_status(unique, "reviewed")
            result = {t: a for t, a in self.cache.get_many(list(locked)).items()}
        # Glossary entries that match a whole line win over the cache and the provider (unless the
        # term isn't «standalone»; a case-sensitive term must match its letter case too)
        opts = self.s.term_opts or {}
        exact = {k.strip(): v for k, v in self.s.glossary.items() if (opts.get(k) or {}).get("case")}
        loose = {k.strip().lower(): v for k, v in self.s.glossary.items() if not (opts.get(k) or {}).get("case")}
        off = {k.strip().lower() for k, o in opts.items() if o.get("standalone") is False}
        for t in unique:
            s = t.strip()
            g = exact.get(s) or loose.get(s.lower())
            if g and s.lower() not in off:
                result[t] = g
        todo = [] if cache_only else [t for t in unique if t not in result]
        self.log(f"نصوص فريدة: {len(unique)} | من الذاكرة: {len(result)} | للترجمة: {len(todo)}")
        prov = self.provider if todo else None
        protected_all = {t: protect(t) for t in todo}
        batches = ([[todo[i] for i in idx] for idx in split_batches([protected_all[t][0] for t in todo],
                                                                    getattr(prov, "batch_size", 40),
                                                                    getattr(prov, "max_chars", 10 ** 9))] if todo else [])
        # the lines just before each batch (in game order), shown to the model as context
        befores, k = {}, 0
        for n, b in enumerate(batches):
            if self.s.context:
                befores[n] = [protected_all[t][0] for t in todo[max(0, k - CONTEXT_LINES):k]]
            k += len(b)
        # speaker notes are a few words a line (who speaks, their gender): sent even without context
        notes = notes or {}
        gave_up: list[str] = []

        def ask(batch_texts, n, batch_notes):
            err = None
            for i, p in enumerate(self.chain()):  # noqa: B007
                try:
                    return p.translate_batch(batch_texts, self.s, before=befores.get(n) or None,
                                             notes=batch_notes or None)
                except Exception as e:  # noqa: BLE001 - the next provider, or stop
                    err = e
                    nxt = getattr(self.chain()[i + 1], "name", "") if i + 1 < len(self.chain()) else ""
                    self.log(f"{getattr(p, 'name', '')}: {e}" + (f" ← أجرب {nxt}" if nxt else ""))
            if self.s.keep_going:
                return None
            raise err

        def work(job: tuple[int, list[str]]) -> tuple[list[str], dict[str, str], int]:
            n, batch = job
            if should_stop and should_stop():
                return batch, {}, 0
            protected = [protected_all[t] for t in batch]
            batch_notes = {i: notes[t] for i, t in enumerate(batch) if notes.get(t)}
            answers = ask([p[0] for p in protected], n, batch_notes)
            if answers is None:
                gave_up.extend(batch)
                return batch, {}, len(batch)
            fresh: dict[str, str] = {}
            failed = 0
            for src, (_, toks), ans in zip(batch, protected, answers):
                restored = restore(ans, toks) if ans is not None else None
                if restored is None or looks_bad(src, restored, self.s.target_lang):
                    failed += 1
                    continue
                fresh[src] = restored
            self.cache.set_lines(fresh, source="translator")  # per batch: a stopped run resumes here
            return batch, fresh, failed

        done = failed_total = 0
        workers = max(1, getattr(prov, "parallel", 1)) if prov else 1
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for batch, fresh, failed in pool.map(work, enumerate(batches)):
                result.update(fresh)
                done += len(batch)
                failed_total += failed
                if progress:
                    progress(done, len(todo))
        if should_stop and should_stop():
            self.log("تم الإيقاف.")
        if gave_up:
            self.cache.set_status(gave_up, "needs_review", source="translator")
            self.log(f"لم يترجم أي محرك {len(gave_up)} سطراً: عُلّمت «يحتاج مراجعة».")
        if failed_total:
            self.log(f"تحذير: {failed_total} نص لم يُترجم بشكل سليم (سيبقى بالإنجليزية، ويُعاد في التشغيل القادم)")
        return result
