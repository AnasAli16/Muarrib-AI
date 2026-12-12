"""LM Studio: a model on this computer. Muarrib loads it for a job and unloads it afterwards
(lmstudio.profile, service._lm_prepare), and passes the job's model, temperature and parallel
requests through MUARRIB_* environment variables."""
from __future__ import annotations

import os
import re

import requests

from .openai_compat import OpenAICompat


class LocalLLMProvider(OpenAICompat):
    """A model running on this PC through LM Studio (or any OpenAI-compatible local server,
    e.g. Ollama at http://localhost:11434/v1). Free and offline."""
    id = "local"
    name = "LM Studio"
    group = "local"
    needs_key = False
    free_tier = "free"
    docs = "https://lmstudio.ai/docs/app/api/endpoints/openai"
    url = "http://localhost:1234/v1"
    fields = ()                 # model and address: the LM Studio card and each job's model dialog
    max_tokens = 4096           # stop runaway generations instead of waiting minutes
    extra = {"reasoning_effort": "none"}  # thinking models (Gemma 4, Qwen3) waste minutes "thinking"
    batch_size = 12             # small local models follow the JSON format more reliably in short batches
    parallel = 4                # LM Studio serves 4 requests at once by default; the GPU batches them together
    defaults = {"batch_size": 12, "max_chars": 4000, "parallel": 4, "timeout": 600, "delay": 0.0}

    def __init__(self, cfg=None, keys=None):
        cfg = dict(cfg or {})
        cfg.setdefault("url", os.environ.get("MUARRIB_LOCAL_URL", "http://localhost:1234/v1"))
        cfg.setdefault("model", os.environ.get("MUARRIB_LOCAL_MODEL", ""))
        if os.environ.get("MUARRIB_PARALLEL"):
            cfg.setdefault("parallel", os.environ["MUARRIB_PARALLEL"])
        if os.environ.get("MUARRIB_TEMPERATURE"):
            cfg.setdefault("temperature", os.environ["MUARRIB_TEMPERATURE"])
        super().__init__(cfg, keys)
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
        # LM Studio errors stay plain requests errors: a batch it couldn't answer is retried line by line
        r = requests.post(f"{self.base}/chat/completions", json={
            "model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            **self.extra}, timeout=self.timeout)
        r.raise_for_status()
        return re.sub(r"<think>.*?</think>", "", r.json()["choices"][0]["message"]["content"] or "", flags=re.S).strip()
