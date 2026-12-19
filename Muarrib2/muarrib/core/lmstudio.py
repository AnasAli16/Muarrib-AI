"""Control LM Studio from Muarrib: check the server, list/load/download models through the `lms` CLI.

LM Studio ships `lms.exe` in ~/.lmstudio/bin. The translation itself goes through the server's
OpenAI-compatible API (see translator.LocalLLMProvider)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import requests

# Best translation quality per GB of graphics memory, smallest first. Gemma 4 handles Arabic well.
RECOMMENDED = [
    # (model key, catalog name for `lms get`, VRAM needed in GB, description)
    ("google/gemma-4-12b-qat", "google/gemma-4-12b-qat", 9, "Gemma 4 12B: سريع وجودة ممتازة (موصى به)"),
    ("gemma-4-26b-a4b-it-qat", "google/gemma-4-26b-a4b-it-qat", 16, "Gemma 4 26B: أدق قليلاً لكنه ثقيل"),
]
CONTEXT = 8192
PARALLEL = 4
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_lms() -> Path | None:
    for p in (Path.home() / ".lmstudio" / "bin" / "lms.exe", Path.home() / ".lmstudio" / "bin" / "lms"):
        if p.exists():
            return p
    w = shutil.which("lms")
    return Path(w) if w else None


def _lms(*args: str, timeout: int = 120) -> str:
    lms = find_lms()
    if not lms:
        raise RuntimeError("لم أجد LM Studio. ثبّته من lmstudio.ai ثم افتحه مرة واحدة.")
    p = subprocess.run([str(lms), *args], capture_output=True, timeout=timeout, creationflags=_NO_WINDOW)
    out = p.stdout.decode("utf-8-sig", errors="replace")
    if p.returncode != 0:
        raise RuntimeError((p.stderr.decode("utf-8", errors="replace") or out).strip()[-600:])
    return out


def server_ok(base: str = "http://localhost:1234/v1") -> bool:
    try:
        return requests.get(f"{base.rstrip('/')}/models", timeout=3).ok
    except requests.RequestException:
        return False


def start_server() -> None:
    _lms("server", "start", timeout=60)


def stop_server() -> None:
    _lms("server", "stop", timeout=60)


def unload(key: str) -> None:
    _lms("unload", key, timeout=60)


def downloaded() -> list[dict]:
    """Chat models on disk: [{key, name, size_gb}]."""
    data = json.loads(_lms("ls", "--json") or "[]")
    return [{"key": m["modelKey"], "name": m.get("displayName") or m["modelKey"],
             "size_gb": round(m.get("sizeBytes", 0) / 1e9, 1)}
            for m in data if m.get("type") == "llm"]


def loaded() -> list[str]:
    data = json.loads(_lms("ps", "--json") or "[]")
    return [m.get("identifier") or m.get("modelKey") for m in data if m.get("type", "llm") == "llm"]


def unload_all() -> None:
    _lms("unload", "--all", timeout=60)


def load(key: str, context: int = CONTEXT, parallel: int = PARALLEL, reload: bool = False) -> None:
    """Load one model on the GPU with this context length and number of parallel requests.
    reload: unload it first (LM Studio can't change the context of a loaded model)."""
    for k in loaded():
        if k != key or reload:
            _lms("unload", k, timeout=60)
    if key in loaded():
        return
    _lms("load", key, "--gpu", "max", "-c", str(int(context)), "--parallel", str(int(parallel)), "-y", timeout=600)


# Each job gets settings that suit it (the user can change them on the settings page):
#   translate - many short lines: speed matters, a short context is enough, 4 lines at once
#   review    - accuracy matters more than speed: steadier answers, room for whole batches
#   assistant - a conversation with tool results and screenshots: long context, one at a time
ROLES = {
    "translate": {"label": "التعريب", "context": 8192, "parallel": 4, "temperature": 0.2,
                  "hint": "السرعة أهم: سياق قصير وعدة أسطر معاً"},
    "review": {"label": "التدقيق", "context": 16384, "parallel": 2, "temperature": 0.1,
               "hint": "الدقة أهم: إجابات أثبت وسياق أطول"},
    "assistant": {"label": "المساعد", "context": 32768, "parallel": 1, "temperature": 0.3,
                  "hint": "سياق طويل للمحادثة واللقطات، والسرعة أقل أهمية"},
}
CONTEXT_CHOICES = [4096, 8192, 16384, 32768, 65536, 131072, 204800, 262144, 393216, 524288]  # 4K … 512K


def profile(cfg: dict, role: str) -> dict:
    """The settings for one job: the role's defaults, then what the user saved (model "" = the main model)."""
    base = dict(ROLES.get(role, ROLES["translate"]))
    saved = (cfg.get("lm_profiles") or {}).get(role) or {}
    for k in ("model", "context", "parallel", "temperature"):
        if saved.get(k) not in (None, ""):
            base[k] = saved[k]
    base["model"] = base.get("model") or cfg.get("local_model", "")
    base["context"] = int(base["context"])
    base["parallel"] = max(1, int(base["parallel"]))
    base["temperature"] = float(base["temperature"])
    return base


def download(catalog_name: str) -> subprocess.Popen:
    """Start downloading a model; returns the process so the caller can stream its progress."""
    lms = find_lms()
    if not lms:
        raise RuntimeError("لم أجد LM Studio")
    return subprocess.Popen([str(lms), "get", catalog_name, "-y"], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=_NO_WINDOW)


def gpu_memory_gb() -> float | None:
    try:
        p = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=_NO_WINDOW)
        return round(int(p.stdout.split()[0]) / 1024, 1)
    except Exception:
        return None


def recommend(vram_gb: float | None) -> tuple[str, str, str]:
    """The biggest recommended model that fits comfortably (keeps ~25% headroom), else the smallest."""
    fits = [r for r in RECOMMENDED if vram_gb and r[2] <= vram_gb * 0.75]
    key, catalog, _, desc = fits[-1] if fits else RECOMMENDED[0]
    return key, catalog, desc
