"""Every service that speaks the OpenAI Chat Completions API (POST {base}/chat/completions, GET
{base}/models): one class, a preset address per service. Models are read from the service's list
(the «models» button), so no model name is assumed here."""
from __future__ import annotations

import re

from .ai import ChatProvider
from .base import ProviderError


class OpenAICompat(ChatProvider):
    id = "openai_custom"
    name = "OpenAI-compatible"
    needs_key = "optional"
    fields = ("url", "model", "temperature")
    extra: dict = {}          # fields added to every request
    max_tokens = 8192

    def headers(self, key: str) -> dict:
        h = {"Content-Type": "application/json"}
        if key:
            h["Authorization"] = f"Bearer {key}"
        return h

    def _chat(self, system: str, user: str) -> str:
        if not self.base:
            raise ProviderError(f"{self.name}: أدخل عنوان الخدمة")
        if not self.model:
            raise ProviderError(f"{self.name}: اختر نموذجاً (زر «النماذج» يعرض نماذج الخدمة)")

        def send(key):
            body = {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    **self.extra}
            r = self.http("POST", f"{self.base}/chat/completions", json=body, headers=self.headers(key))
            try:
                msg = r.json()["choices"][0]["message"]
            except (ValueError, KeyError, IndexError, TypeError) as e:
                raise ProviderError(f"{self.name}: رد غير متوقع") from e
            return re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()
        return self.call(send)

    def models(self) -> list[str]:
        def get(key):
            r = self.http("GET", f"{self.base}/models", headers=self.headers(key), timeout=20)
            data = r.json()
            items = data.get("data", data) if isinstance(data, dict) else data
            return sorted({m.get("id") for m in items if isinstance(m, dict) and m.get("id")})
        return self.call(get)


def _preset(pid, name, url, needs_key=True, free_tier="", docs="", group="ai", **attrs):
    return type(f"P_{pid}", (OpenAICompat,), {"id": pid, "name": name, "url": url, "needs_key": needs_key,
                                               "free_tier": free_tier, "docs": docs, "group": group, **attrs})


# Addresses from each service's official API documentation (the docs link is shown with the provider)
PRESETS = [
    _preset("openai", "OpenAI", "https://api.openai.com/v1", free_tier="paid",
            docs="https://platform.openai.com/docs/api-reference/chat"),
    _preset("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", free_tier="free models",
            docs="https://openrouter.ai/docs/api-reference/overview"),
    _preset("groq", "Groq", "https://api.groq.com/openai/v1", free_tier="free tier",
            docs="https://console.groq.com/docs/openai"),
    _preset("mistral", "Mistral", "https://api.mistral.ai/v1", free_tier="free tier",
            docs="https://docs.mistral.ai/api/"),
    _preset("deepseek", "DeepSeek", "https://api.deepseek.com/v1", free_tier="paid",
            docs="https://api-docs.deepseek.com/"),
    _preset("xai", "xAI Grok", "https://api.x.ai/v1", free_tier="paid", docs="https://docs.x.ai/docs/api-reference"),
    _preset("moonshot", "Kimi (Moonshot)", "https://api.moonshot.ai/v1", free_tier="paid",
            docs="https://platform.moonshot.ai/docs/api/chat"),
    _preset("venice", "Venice", "https://api.venice.ai/api/v1", free_tier="paid",
            docs="https://docs.venice.ai/api-reference/endpoint/chat/completions"),
    _preset("cerebras", "Cerebras", "https://api.cerebras.ai/v1", free_tier="free tier",
            docs="https://inference-docs.cerebras.ai/resources/openai"),
    _preset("deepinfra", "DeepInfra", "https://api.deepinfra.com/v1/openai", free_tier="paid",
            docs="https://deepinfra.com/docs/openai_api"),
    _preset("together", "Together AI", "https://api.together.xyz/v1", free_tier="paid",
            docs="https://docs.together.ai/docs/openai-api-compatibility"),
    _preset("featherless", "Featherless", "https://api.featherless.ai/v1", free_tier="paid",
            docs="https://featherless.ai/docs/api-overview-and-common-options"),
    _preset("poe", "Poe", "https://api.poe.com/v1", free_tier="points",
            docs="https://creator.poe.com/docs/external-applications/openai-compatible-api"),
    _preset("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
            free_tier="free tier", docs="https://ai.google.dev/gemini-api/docs/openai"),
    _preset("ollama", "Ollama", "http://localhost:11434/v1", needs_key=False, free_tier="free", group="local",
            docs="https://github.com/ollama/ollama/blob/main/docs/openai.md",
            defaults={"batch_size": 12, "max_chars": 4000, "parallel": 1, "timeout": 600, "delay": 0.0}),
    _preset("cursor", "Cursor (bridge)", "", needs_key="optional", free_tier="",  # the bridge's address: the user's
            docs="https://cursor.com/docs"),
    _preset("openai_custom", "OpenAI-compatible (custom)", "", needs_key="optional", free_tier=""),
]
