"""What every translation provider shares: its settings (with defaults the user can change per
provider), its keys (several: the next one is used when a service says «too many requests»), HTTP
errors turned into readable messages, and splitting texts into batches by count and by characters."""
from __future__ import annotations

import threading
import time
from typing import Callable

import requests


class ProviderError(RuntimeError):
    """The service refused or failed (the message is shown to the user)."""


class RateLimited(ProviderError):
    """HTTP 429 or a quota message: try the next key, then wait."""


class Provider:
    id = "base"
    group = "mt"            # mt (machine translation) | ai (language models) | local (on this computer)
    name = ""
    needs_key = False       # True: required; "optional": works without, better with
    free_tier = ""          # a short note for the list: "free", "free tier", "paid"
    unofficial = False      # a website's private endpoint, not a public API: may stop working
    docs = ""               # official documentation (URLs and defaults come from here)
    fields: tuple = ()      # settings shown besides the key: "url", "model", "region", "email", "temperature"
    url = ""                # default address for "url"
    model = ""              # default model
    defaults = {"batch_size": 40, "max_chars": 5000, "parallel": 1, "timeout": 60, "delay": 0.0}

    def __init__(self, cfg: dict | None = None, keys: list[str] | None = None):
        cfg = dict(cfg or {})
        self.cfg = cfg
        d = {**self.defaults, **{k: cfg[k] for k in self.defaults if cfg.get(k) not in (None, "")}}
        self.batch_size = max(1, int(d["batch_size"]))
        self.max_chars = max(100, int(d["max_chars"]))
        self.parallel = max(1, int(d["parallel"]))
        self.timeout = max(5, float(d["timeout"]))
        self.delay = max(0.0, float(d["delay"]))
        self.base = (cfg.get("url") or self.url).rstrip("/")
        self.model = cfg.get("model") or self.model
        self.keys = [k for k in (keys or []) if k]
        self._ki = 0
        self._klock = threading.Lock()

    # ---------------------------------------------------------------- keys
    @property
    def key(self) -> str:
        return self.keys[self._ki % len(self.keys)] if self.keys else ""

    def _rotate(self, used: str) -> bool:
        """Move to the next key (once per key that hit the limit, even from parallel batches)."""
        with self._klock:
            if len(self.keys) < 2:
                return False
            if self.key == used:
                self._ki += 1
            return True

    def call(self, fn: Callable[[str], object], waits=(5, 15, 45)):
        """fn(key) with the keys in turn on rate limits, then waits growing longer."""
        if self.needs_key is True and not self.keys:
            raise ProviderError(f"{self.name}: أدخل مفتاح API في صفحة محركات الترجمة")
        tried, w = 0, 0
        while True:
            used = self.key
            try:
                out = fn(used)
                if self.delay:
                    time.sleep(self.delay)
                return out
            except RateLimited:
                tried += 1
                if tried < len(self.keys) and self._rotate(used):
                    continue
                if w >= len(waits):
                    raise
                time.sleep(waits[w])
                w += 1
                tried = 0

    # ---------------------------------------------------------------- HTTP
    def http(self, method: str, url: str, **kw) -> requests.Response:
        kw.setdefault("timeout", self.timeout)
        try:
            r = requests.request(method, url, **kw)
        except requests.Timeout as e:
            raise ProviderError(f"{self.name}: انتهت مهلة الاتصال") from e
        except requests.RequestException as e:
            raise ProviderError(f"{self.name}: تعذّر الاتصال ({type(e).__name__})") from e
        if r.status_code == 429 or (r.status_code == 456):  # 456: DeepL's quota exceeded
            raise RateLimited(f"{self.name}: طلبات كثيرة أو انتهت الحصة (HTTP {r.status_code})")
        if r.status_code in (401, 403):
            raise ProviderError(f"{self.name}: المفتاح مرفوض (HTTP {r.status_code})")
        if r.status_code >= 400:
            detail = r.text.strip().replace("\n", " ")[:200]
            raise ProviderError(f"{self.name}: HTTP {r.status_code} {detail}")
        return r

    # ---------------------------------------------------------------- the provider's job
    def translate_batch(self, texts: list[str], ctx, before=None, notes=None) -> list[str | None]:
        raise NotImplementedError

    def models(self) -> list[str]:
        return []

    def test(self, ctx) -> str:
        out = self.translate_batch(["Hello! Welcome to the game."], ctx)
        if not out or not out[0]:
            raise ProviderError(f"{self.name}: لم يُرجع ترجمة")
        return out[0]

    @classmethod
    def info(cls) -> dict:
        return {"id": cls.id, "group": cls.group, "name": cls.name, "needs_key": cls.needs_key,
                "free_tier": cls.free_tier, "unofficial": cls.unofficial, "docs": cls.docs,
                "fields": list(cls.fields), "url": cls.url, "model": cls.model, "defaults": dict(cls.defaults),
                "has_models": cls.models is not Provider.models}


def split_batches(texts: list[str], size: int, max_chars: int) -> list[list[int]]:
    """Indexes of texts in batches of at most `size` texts and `max_chars` characters (a longer text
    goes alone)."""
    out, cur, chars = [], [], 0
    for i, t in enumerate(texts):
        n = len(t)
        if cur and (len(cur) >= size or chars + n > max_chars):
            out.append(cur)
            cur, chars = [], 0
        cur.append(i)
        chars += n
    if cur:
        out.append(cur)
    return out


def lang(code: str, default: str = "en") -> str:
    """The project's language code for a service ("auto" when not known)."""
    return code if code and code != "auto" else default
