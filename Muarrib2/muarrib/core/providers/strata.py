"""Strata: models on this computer served by the Strata app (OpenAI and Anthropic compatible, usually
http://127.0.0.1:18500/v1, with the key Strata shows). Muarrib finds the address in Strata's own
server log when it runs, and never reads Strata's key: the user pastes it once (kept encrypted)."""
from __future__ import annotations

import os
import re
from pathlib import Path

import requests

from .base import ProviderError
from .openai_compat import OpenAICompat

DEFAULT_URL = "http://127.0.0.1:18500/v1"
READY_RE = re.compile(r"ready:\s*(https?://[\w.\-]+:\d+/v1)")


def logs_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Strata" / "runtime"


def discover(folder: Path | None = None) -> str:
    """The address Strata last said it serves on (its newest server log), or the usual one."""
    folder = folder or logs_dir()
    try:
        logs = sorted(folder.glob("*.server.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        logs = []
    for p in logs:
        try:
            found = READY_RE.findall(p.read_text(encoding="utf-8", errors="replace")[-200_000:])
        except OSError:
            continue
        if found:
            return found[-1]
    return DEFAULT_URL


class StrataProvider(OpenAICompat):
    id = "strata"
    name = "Strata"
    group = "local"
    needs_key = "optional"   # Strata's app server asks for its key; its bare engine doesn't
    free_tier = "free"
    docs = "http://127.0.0.1:18500/"
    url = DEFAULT_URL
    fields = ("url", "model", "temperature")
    max_tokens = 4096
    extra = {"reasoning_effort": "none"}  # thinking models spend minutes thinking otherwise
    batch_size = 12
    parallel = 1
    defaults = {"batch_size": 12, "max_chars": 4000, "parallel": 1, "timeout": 900, "delay": 0.0}

    def __init__(self, cfg=None, keys=None):
        cfg = dict(cfg or {})
        if not cfg.get("url"):
            cfg["url"] = discover()
        super().__init__(cfg, keys)

    def ensure_model(self) -> str:
        """The model Strata runs now, when none was chosen."""
        if self.model:
            return self.model
        try:
            r = requests.get(f"{self.base}/models", headers=self.headers(self.key), timeout=8)
        except requests.RequestException as e:
            raise ProviderError(f"Strata لا يستجيب على {self.base}: افتح Strata وشغّل نموذجاً") from e
        if r.status_code in (401, 403):
            raise ProviderError("Strata يطلب مفتاحه: انسخه من Strata والصقه في «محركات الترجمة» ← Strata")
        ids = [m.get("id") for m in (r.json().get("data") or []) if isinstance(m, dict) and m.get("id")]
        if not ids:
            raise ProviderError("لا نموذج يعمل في Strata الآن")
        self.model = ids[0]
        return self.model

    def _chat(self, system: str, user: str) -> str:
        self.ensure_model()
        return super()._chat(system, user)
