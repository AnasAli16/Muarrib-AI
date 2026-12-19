"""Every translation provider by id, and making one from the settings and saved keys."""
from __future__ import annotations

from .. import secrets
from .anthropic_p import AnthropicProvider
from .base import Provider
from .cohere_p import CohereProvider
from .local import LocalLLMProvider
from .mt import ALL as MT
from .openai_compat import PRESETS
from .strata import StrataProvider

ALL: dict[str, type[Provider]] = {p.id: p for p in [LocalLLMProvider, StrataProvider, *MT, AnthropicProvider, CohereProvider, *PRESETS]}
GROUPS = ("local", "ai", "mt")


def get(pid: str) -> type[Provider]:
    if pid not in ALL:
        raise KeyError(f"unknown provider {pid}")
    return ALL[pid]


def config(cfg: dict, pid: str) -> dict:
    """A provider's saved settings (settings.json ← providers.<id>, never its keys)."""
    return dict((cfg.get("providers") or {}).get(pid) or {})


def create(pid: str, cfg: dict | None = None, keys: list[str] | None = None) -> Provider:
    """The provider with its settings; keys from secrets.bin unless given."""
    cls = get(pid)
    if keys is None:
        keys = secrets.get(pid) if cls.needs_key else []  # True or "optional"
    return cls(config(cfg or {}, pid), keys)


def configured(cfg: dict) -> list[str]:
    """Providers ready to use: needing no key, or with one saved."""
    return [pid for pid, cls in ALL.items() if cls.needs_key is not True or secrets.has(pid)]
