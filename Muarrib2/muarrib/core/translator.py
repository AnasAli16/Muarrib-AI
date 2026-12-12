"""Translation engine: placeholder protection, caching, refusal filtering, and providers."""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Iterable

import requests

from . import prompts
from .cache import TranslationCache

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


NO_MARKERS_HINT = ("this line has no ⟦n⟧ markers: do not add any; translate every word, "
                   "including words inside 「」 or quotes")
MARKERS_ONLY_HINT = "keep only the ⟦n⟧ markers the line has, each once; do not add new ones"


def invented_markers(src: str, ans: str) -> bool:
    """The answer has a ⟦n⟧ marker the source line doesn't."""
    have = set(re.findall(r"⟦(\d+)⟧", src))
    return any(m not in have for m in re.findall(r"⟦\s*(\d+)\s*⟧", ans or ""))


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


_FOREIGN_RE = re.compile(r"[Ѐ-ӿऀ-෿぀-ヿ㐀-鿿가-힯]")


def should_translate(text: str) -> bool:
    if not text or not text.strip():
        return False
    if _SKIP_RE.match(text):
        return False
    return bool(re.search(r"[A-Za-zÀ-ɏЀ-ӿ぀-ヿ一-鿿가-힯]", text))


def looks_bad(src: str, dst: str) -> bool:
    if not dst or not dst.strip():
        return True
    # Game lines like "Sorry, can't help." or "How can I help you?" legitimately translate to
    # refusal-looking Arabic, so only flag it when the source has no such wording
    if _REFUSAL_RE.search(dst) and not _REFUSAL_RE.search(src) and not _APOLOGY_SRC_RE.search(src):
        return True
    # Letters from an unrelated script (Korean, Hindi, Cyrillic...) mean the model drifted
    if _FOREIGN_RE.search(dst) and not _FOREIGN_RE.search(src):
        return True
    # A one-word source turning into a sentence is a sign of a chatty reply, not a translation
    if len(src) <= 6 and len(dst) > 40:
        return True
    return False


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------
class Provider:
    name = "base"
    batch_size = 40

    def translate_batch(self, texts: list[str], ctx: "Settings", before=None, notes=None) -> list[str | None]:
        raise NotImplementedError


class GoogleFreeProvider(Provider):
    """Google Translate's public web endpoint. Free, no key, lower quality, may rate-limit."""
    name = "google"
    batch_size = 40
    URL = "https://translate.googleapis.com/translate_a/single"
    SEP = "⟦###⟧"
    NL = "⟦¶⟧"
    MAX_CHARS = 5000

    def _request(self, q: str, ctx) -> str:
        for attempt in range(4):
            try:
                r = requests.post(self.URL, params={"client": "gtx", "sl": ctx.source_lang, "tl": "ar", "dt": "t"},
                                  data={"q": q}, timeout=60)
                if r.status_code == 429:
                    time.sleep(10 * (attempt + 1))  # rate limited: back off
                    continue
                r.raise_for_status()
                return "".join(seg[0] for seg in r.json()[0] if seg and seg[0])
            except requests.RequestException:
                time.sleep(3 * (attempt + 1))
        raise RuntimeError("Google لا يستجيب (ربما تم حظر الطلبات مؤقتاً). انتظر قليلاً ثم أعد المحاولة.")

    def _one(self, t: str, ctx) -> str | None:
        try:
            return self._request(t, ctx)
        except RuntimeError:
            return None

    def translate_batch(self, texts, ctx, before=None, notes=None):
        """Send many lines per request, separated by a marker; fall back to one-by-one if the
        separators don't survive."""
        out: list[str | None] = [None] * len(texts)
        chunks, cur, size = [], [], 0
        for i, t in enumerate(texts):
            if cur and size + len(t) > self.MAX_CHARS:
                chunks.append(cur)
                cur, size = [], 0
            cur.append(i)
            size += len(t) + 12
        if cur:
            chunks.append(cur)
        for idx in chunks:
            q = f"\n{self.SEP}\n".join(texts[i].replace("\n", f" {self.NL} ") for i in idx)
            parts = [p.strip() for p in self._request(q, ctx).split(self.SEP)]
            if len(parts) != len(idx):
                for i in idx:
                    out[i] = self._one(texts[i], ctx)
                continue
            for i, p in zip(idx, parts):
                out[i] = re.sub(r"\s*⟦\s*¶\s*⟧\s*", "\n", p)
            time.sleep(0.3)
        return out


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


def glossary_for(glossary: dict[str, str], texts: Iterable[str] | None) -> dict[str, str]:
    """The glossary entries a batch needs: those whose English appears in its texts (whole words,
    any case). A game's glossary can hold hundreds of names; sending all with every batch slows
    the model down. texts=None: the whole glossary."""
    if texts is None or not glossary:
        return dict(glossary)
    blob = "\n".join(texts).lower()
    return {k: v for k, v in glossary.items()
            if k.strip() and re.search(rf"(?<![\w]){re.escape(k.strip().lower())}(?![\w])", blob)}


def system_prompt(ctx: "Settings", texts: Iterable[str] | None = None) -> str:
    glossary = ""
    gl = glossary_for(ctx.glossary, texts)
    if gl:
        lines = "\n".join(f"- {k} => {v}" for k, v in gl.items())
        glossary = f"\n\nGlossary (always use these renderings):\n{lines}"
    game = f' for the video game "{ctx.game_name}"' if ctx.game_name else ""
    return (
        f"You are a professional video game localizer translating in-game text{game} into Arabic.\n"
        f"Register: {DIALECTS.get(ctx.dialect, DIALECTS['msa'])}.\n"
        f"{prompts.get('translate', ctx.game_name).rstrip()}"  # the rules: user-editable (prompts.py)
        f"{PLAYER_RULE.get(getattr(ctx, 'player_gender', ''), '')}"
        f"{TASHKEEL_RULE.get(getattr(ctx, 'tashkeel', 'keep'), '')}"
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


class ClaudeProvider(Provider):
    """High quality, context-aware translation through the Claude API."""
    name = "claude"
    batch_size = 40
    MODEL = "claude-opus-5-5"

    def __init__(self):
        import anthropic  # imported lazily so the app runs without it
        self._anthropic = anthropic
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY or an `ant auth login` profile

    def translate_batch(self, texts, ctx, before=None, notes=None):
        payload = {str(i): t for i, t in enumerate(texts)}
        try:
            resp = self.client.beta.messages.create(
                model=self.MODEL,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "low"},
                system=system_prompt(ctx, texts),
                messages=[{"role": "user", "content": user_message(payload, before, notes)}],
            )
        except self._anthropic.APIStatusError as e:
            raise RuntimeError(f"Claude API error {e.status_code}: {e.message}") from e
        except self._anthropic.APIConnectionError as e:
            raise RuntimeError("Could not reach the Claude API (check your connection)") from e

        if resp.stop_reason == "refusal":
            return [None] * len(texts)
        raw = "".join(b.text for b in resp.content if b.type == "text").strip()
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            data = json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            data = {}
        return [data.get(str(i)) for i in range(len(texts))]


class LocalLLMProvider(Provider):
    """A model running on this PC through LM Studio (or any OpenAI-compatible local server,
    e.g. Ollama at http://localhost:11434/v1). Free and offline."""
    name = "local"
    batch_size = 12  # small local models follow the JSON format more reliably in short batches
    parallel = 4     # LM Studio serves 4 requests at once by default; the GPU batches them together

    def __init__(self):
        self.base = os.environ.get("MUARRIB_LOCAL_URL", "http://localhost:1234/v1").rstrip("/")
        self.model = os.environ.get("MUARRIB_LOCAL_MODEL", "")
        # set by Muarrib per job (translate / review), see lmstudio.ROLES
        self.temperature = float(os.environ.get("MUARRIB_TEMPERATURE") or 0.2)
        self.parallel = max(1, int(os.environ.get("MUARRIB_PARALLEL") or LocalLLMProvider.parallel))
        if not self.model:
            try:
                models = requests.get(f"{self.base}/models", timeout=5).json().get("data", [])
            except requests.RequestException as e:
                raise RuntimeError(f"خادم LM Studio لا يستجيب على {self.base}. افتح LM Studio ← "
                                   "Developer ← Start Server وحمّل نموذجاً") from e
            chat = [m["id"] for m in models if "embed" not in m["id"].lower()]
            if not chat:
                raise RuntimeError("لا يوجد نموذج محمّل في LM Studio")
            self.model = chat[0]

    def _chat(self, system: str, user: str) -> str:
        r = requests.post(f"{self.base}/chat/completions", json={
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": 4096,  # stop runaway generations instead of waiting minutes
            "reasoning_effort": "none",  # thinking models (Gemma 4, Qwen3) waste minutes "thinking" about each batch
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }, timeout=600)
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"] or ""
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()  # reasoning models

    @staticmethod
    def _parse(raw: str) -> dict:
        """Read the model's JSON reply, tolerating stray backslashes and raw newlines in strings."""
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

    @staticmethod
    def _clean(src: str, dst):
        if not isinstance(dst, str):
            return None
        if "\\" not in src:  # the model sometimes writes a literal "\n" instead of a newline
            dst = dst.replace("\\n", "\n").replace("\\", "")
        return dst

    MAX_CHUNK = 900  # long book pages are split by paragraph so they fit the model's context

    def _one(self, system: str, t: str, tries: int = 2, before=None, note=None) -> str | None:
        if len(t) > self.MAX_CHUNK and "\n" in t:
            parts = re.split(r"(\n+)", t)
            out = []
            for part in parts:
                if not part.strip() or not re.search(r"[A-Za-z]", part):
                    out.append(part)
                    continue
                ar = self._one(system, part, tries)
                if ar is None:
                    return None
                out.append(ar)
            return "".join(out)
        markers = re.findall(r"⟦\d+⟧", t)
        msg = user_message({"0": t}, before, {0: note} if note else None)
        for _ in range(tries):
            try:
                ans = self._clean(t, self._parse(self._chat(system, msg)).get("0"))
            except Exception:
                ans = None
            # Retry if any protected code went missing (rich-text tags, placeholders), or the
            # model made one up (it takes words in 「」 or quotes for code: Forever Time's controls)
            if ans is not None and all(mk in ans for mk in markers) and not invented_markers(t, ans):
                return ans
            if ans is not None and invented_markers(t, ans):
                hint = NO_MARKERS_HINT if not markers else MARKERS_ONLY_HINT
                msg = user_message({"0": t}, before, {0: f"{note}; {hint}" if note else hint})
        return None

    def translate_batch(self, texts, ctx, before=None, notes=None):
        system = system_prompt(ctx, texts)
        payload = {str(i): t for i, t in enumerate(texts)}
        try:
            data = self._parse(self._chat(system, user_message(payload, before, notes)))
        except (requests.RequestException, KeyError):
            data = {}
        out = [self._clean(t, data.get(str(i))) for i, t in enumerate(texts)]
        # Retry anything the batch missed, or that lost a code, one line at a time,
        # with the lines before it in the batch as context
        for i, t in enumerate(texts):
            if out[i] is None or not all(mk in out[i] for mk in re.findall(r"⟦\d+⟧", t)) \
                    or invented_markers(t, out[i]):
                ctx_lines = ((before or []) + list(texts[:i]))[-CONTEXT_LINES:]
                note = (notes or {}).get(i)
                if out[i] is not None and invented_markers(t, out[i]):  # warn from the first retry on
                    hint = MARKERS_ONLY_HINT if re.search(r"⟦\d+⟧", t) else NO_MARKERS_HINT
                    note = f"{note}; {hint}" if note else hint
                out[i] = self._one(system, t, before=ctx_lines, note=note)
        return out


PROVIDERS: dict[str, Callable[[], Provider]] = {
    "local": LocalLLMProvider,
    "google": GoogleFreeProvider,
    "claude": ClaudeProvider,
}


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
        self.retranslate = False  # True: translate again even what the memory has (not reviewed lines)

    @property
    def provider(self) -> Provider:
        if self._provider is None:
            self._provider = PROVIDERS[self.s.provider]()
        return self._provider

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
        # Glossary entries that match a whole line win over the cache and the provider
        gloss = {k.strip().lower(): v for k, v in self.s.glossary.items()}
        for t in unique:
            g = gloss.get(t.strip().lower())
            if g:
                result[t] = g
        todo = [] if cache_only else [t for t in unique if t not in result]
        self.log(f"نصوص فريدة: {len(unique)} | من الذاكرة: {len(result)} | للترجمة: {len(todo)}")
        bs = self.provider.batch_size if todo else 1
        starts = range(0, len(todo), bs)
        batches = [todo[i:i + bs] for i in starts]
        # the lines just before each batch (in game order), shown to the model as context
        befores = ({i // bs: [protect(t)[0] for t in todo[max(0, i - CONTEXT_LINES):i]] for i in starts}
                   if self.s.context else {})
        # speaker notes are a few words a line (who speaks, their gender): sent even without context
        notes = notes or {}

        def work(job: tuple[int, list[str]]) -> tuple[list[str], dict[str, str], int]:
            n, batch = job
            if should_stop and should_stop():
                return batch, {}, 0
            protected = [protect(t) for t in batch]
            batch_notes = {i: notes[t] for i, t in enumerate(batch) if notes.get(t)}
            answers = self.provider.translate_batch([p[0] for p in protected], self.s,
                                                    before=befores.get(n) or None, notes=batch_notes or None)
            fresh: dict[str, str] = {}
            failed = 0
            for src, (_, toks), ans in zip(batch, protected, answers):
                restored = restore(ans, toks) if ans is not None else None
                if restored is None or looks_bad(src, restored):
                    failed += 1
                    continue
                fresh[src] = restored
            self.cache.set_lines(fresh, source="translator")  # per batch: a stopped run resumes here
            return batch, fresh, failed

        done = failed_total = 0
        workers = max(1, getattr(self.provider, "parallel", 1))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for batch, fresh, failed in pool.map(work, enumerate(batches)):
                result.update(fresh)
                done += len(batch)
                failed_total += failed
                if progress:
                    progress(done, len(todo))
        if should_stop and should_stop():
            self.log("تم الإيقاف.")
        if failed_total:
            self.log(f"تحذير: {failed_total} نص لم يُترجم بشكل سليم (سيبقى بالإنجليزية، ويُعاد في التشغيل القادم)")
        return result
