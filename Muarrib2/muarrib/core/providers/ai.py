"""Language-model providers: a batch is sent as JSON with the instructions (prompting.py), and any
line the reply misses, or that lost or invented a ⟦n⟧ code, is asked again alone with the lines
before it as context. Each provider only says how to send one chat (`_chat`)."""
from __future__ import annotations

import re

from .base import Provider, ProviderError
from .prompting import (CONTEXT_LINES, MARKERS_ONLY_HINT, NO_MARKERS_HINT, clean, invented_markers, parse_json,
                        system_prompt, user_message)


class ChatProvider(Provider):
    group = "ai"
    fields = ("model", "temperature")
    defaults = {"batch_size": 25, "max_chars": 6000, "parallel": 2, "timeout": 180, "delay": 0.0}
    MAX_CHUNK = 900  # long book pages are split by paragraph so they fit the model's context

    def __init__(self, cfg=None, keys=None):
        super().__init__(cfg, keys)
        try:
            self.temperature = float((cfg or {}).get("temperature") if (cfg or {}).get("temperature") not in (None, "")
                                     else 0.2)
        except (TypeError, ValueError):
            self.temperature = 0.2

    def _chat(self, system: str, user: str) -> str:
        raise NotImplementedError

    _parse = staticmethod(parse_json)
    _clean = staticmethod(clean)

    def _one(self, system: str, t: str, tries: int = 2, before=None, note=None) -> str | None:
        if len(t) > self.MAX_CHUNK and "\n" in t:
            out = []
            for part in re.split(r"(\n+)", t):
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
            except ProviderError:
                raise
            except Exception:  # noqa: BLE001 - a bad reply: try again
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
        except ProviderError:
            raise  # the service refused (key, quota): the translator tries the next provider
        except Exception:  # noqa: BLE001 - a reply it couldn't read: lines are asked one by one
            data = {}
        out = [self._clean(t, data.get(str(i))) for i, t in enumerate(texts)]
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
