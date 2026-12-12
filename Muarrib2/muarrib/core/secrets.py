"""API keys for the translation providers, encrypted with Windows DPAPI (CryptProtectData) for this
Windows user: secrets.bin can't be read on another account or another computer. Keys never go into
settings.json or the log.

    secrets.get("openai")          -> ["sk-...", ...]   (several keys: rotated on rate limits)
    secrets.set("openai", [...])   ([] removes them)
"""
from __future__ import annotations

import ctypes
import json
import sys
import threading
from ctypes import wintypes
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "secrets.bin"
_lock = threading.Lock()
_ENTROPY = b"Muarrib/providers/v1"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _crypt(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise OSError("DPAPI needs Windows")
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    src, ent, out = _blob(data), _blob(_ENTROPY), _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    args = (ctypes.byref(src), "Muarrib" if protect else None, ctypes.byref(ent), None, None, 0x01, ctypes.byref(out))
    if not fn(*args):  # 0x01 = CRYPTPROTECT_UI_FORBIDDEN
        raise OSError(f"DPAPI failed ({ctypes.GetLastError()})")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(data: bytes) -> bytes:
    return _crypt(data, True)


def unprotect(data: bytes) -> bytes:
    return _crypt(data, False)


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(unprotect(path.read_bytes()).decode("utf-8"))
    except (OSError, ValueError):
        return {}  # another user's or a damaged file: start over (keys are asked again)


def get(pid: str, path: Path | None = None) -> list[str]:
    with _lock:
        v = _load(path or FILE).get(pid) or []
    return [k for k in v if isinstance(k, str) and k]


def has(pid: str, path: Path | None = None) -> bool:
    return bool(get(pid, path))


def set(pid: str, keys: list[str], path: Path | None = None) -> None:  # noqa: A001 - module API
    path = path or FILE
    keys = [k.strip() for k in keys if k and k.strip()]
    with _lock:
        data = _load(path)
        if keys:
            data[pid] = keys
        else:
            data.pop(pid, None)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(protect(json.dumps(data).encode("utf-8")))
        tmp.replace(path)


def mask(key: str) -> str:
    """What the interface shows of a saved key."""
    return f"{key[:3]}…{key[-4:]}" if len(key) > 10 else "••••"
