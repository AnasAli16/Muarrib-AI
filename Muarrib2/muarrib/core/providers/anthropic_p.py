"""Claude through the Anthropic API (the `anthropic` library, imported only when used).
Docs: https://docs.anthropic.com/en/api/messages"""
from __future__ import annotations

from .ai import ChatProvider
from .base import ProviderError, RateLimited


class AnthropicProvider(ChatProvider):
    id = "anthropic"
    name = "Anthropic Claude"
    needs_key = True
    free_tier = "paid"
    docs = "https://docs.anthropic.com/en/api/messages"
    model = "claude-opus-5-5"
    defaults = {"batch_size": 40, "max_chars": 12000, "parallel": 2, "timeout": 300, "delay": 0.0}

    def _client(self, key):
        try:
            import anthropic
        except ImportError as e:
            raise ProviderError("مكتبة anthropic غير مثبتة") from e
        return anthropic, anthropic.Anthropic(api_key=key, timeout=self.timeout, max_retries=0)

    def _chat(self, system: str, user: str) -> str:
        def send(key):
            anthropic, client = self._client(key)
            try:
                resp = client.messages.create(model=self.model, max_tokens=16000, temperature=self.temperature,
                                              system=system, messages=[{"role": "user", "content": user}])
            except anthropic.RateLimitError as e:
                raise RateLimited(f"{self.name}: طلبات كثيرة (429)") from e
            except anthropic.AuthenticationError as e:
                raise ProviderError(f"{self.name}: المفتاح مرفوض") from e
            except anthropic.APIStatusError as e:
                raise ProviderError(f"{self.name}: HTTP {e.status_code} {e.message}"[:240]) from e
            except anthropic.APIConnectionError as e:
                raise ProviderError(f"{self.name}: تعذّر الاتصال") from e
            if resp.stop_reason == "refusal":
                return ""
            return "".join(b.text for b in resp.content if b.type == "text").strip()
        return self.call(send)

    def models(self) -> list[str]:
        def get(key):
            anthropic, client = self._client(key)
            try:
                return [m.id for m in client.models.list(limit=100)]
            except anthropic.APIError as e:
                raise ProviderError(f"{self.name}: {e}"[:240]) from e
        return self.call(get)
