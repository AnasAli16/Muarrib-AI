"""Cohere through its v2 Chat API. Docs: https://docs.cohere.com/reference/chat"""
from __future__ import annotations

from .ai import ChatProvider
from .base import ProviderError


class CohereProvider(ChatProvider):
    id = "cohere"
    name = "Cohere"
    needs_key = True
    free_tier = "trial key"
    docs = "https://docs.cohere.com/reference/chat"
    url = "https://api.cohere.com"

    def _chat(self, system: str, user: str) -> str:
        if not self.model:
            raise ProviderError(f"{self.name}: اختر نموذجاً (زر «النماذج»)")

        def send(key):
            r = self.http("POST", f"{self.base}/v2/chat", headers={"Authorization": f"Bearer {key}"}, json={
                "model": self.model, "temperature": self.temperature,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            try:
                parts = r.json()["message"]["content"]
            except (ValueError, KeyError, TypeError) as e:
                raise ProviderError(f"{self.name}: رد غير متوقع") from e
            return "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        return self.call(send)

    def models(self) -> list[str]:
        def get(key):
            r = self.http("GET", f"{self.base}/v1/models", params={"endpoint": "chat", "page_size": 1000},
                          headers={"Authorization": f"Bearer {key}"}, timeout=20)
            return sorted(m["name"] for m in r.json().get("models", []) if m.get("name"))
        return self.call(get)
