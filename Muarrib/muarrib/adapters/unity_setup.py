"""Find out what kind of Unity game this is and fetch the matching BepInEx + XUnity.AutoTranslator.

- Mono vs IL2CPP: IL2CPP games ship GameAssembly.dll next to the exe.
- 32 vs 64 bit: read from the PE header of UnityPlayer.dll (or the game exe).
- Mono games get BepInEx 5 (latest stable on GitHub); IL2CPP games need BepInEx 6, whose current
  builds are published on builds.bepinex.dev (GitHub only has an old pre-release).
- XUnity.AutoTranslator comes from its GitHub releases, in the BepInEx or BepInEx-IL2CPP flavour.

Downloads are cached in the work folder, so installing into a second game needs no download.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import requests

_HEADERS = {"User-Agent": "Muarrib"}
_ALLOWED_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
                  "builds.bepinex.dev"}
_BE_PAGE = "https://builds.bepinex.dev/projects/bepinex_be"


@dataclass
class GameKind:
    il2cpp: bool
    x64: bool

    @property
    def label(self) -> str:
        return f"{'IL2CPP' if self.il2cpp else 'Mono'} {'64' if self.x64 else '32'}-bit"


def _pe_is_64(path: Path) -> bool | None:
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
        off = struct.unpack_from("<I", head, 0x3C)[0]
        if head[off:off + 4] != b"PE\0\0":
            return None
        machine = struct.unpack_from("<H", head, off + 4)[0]
        return {0x8664: True, 0xAA64: True, 0x14C: False}.get(machine)
    except Exception:
        return None


def detect(game_dir: Path) -> GameKind:
    il2cpp = (game_dir / "GameAssembly.dll").exists()
    x64 = None
    candidates = [game_dir / "UnityPlayer.dll"]
    candidates += [p.with_suffix(".exe") for p in game_dir.glob("*_Data") if p.is_dir()]
    candidates += list(game_dir.glob("*.exe"))
    for c in candidates:
        if c.is_file() and "unitycrashhandler" not in c.name.lower():
            x64 = _pe_is_64(c)
            if x64 is not None:
                break
    return GameKind(il2cpp, True if x64 is None else x64)


def _latest_github_asset(repo: str, pattern: str) -> tuple[str, str]:
    rel = requests.get(f"https://api.github.com/repos/{repo}/releases/latest", headers=_HEADERS, timeout=30)
    rel.raise_for_status()
    for a in rel.json().get("assets", []):
        if re.fullmatch(pattern, a["name"]):
            return a["name"], a["browser_download_url"]
    raise RuntimeError(f"لم يُعثر على ملف مناسب في آخر إصدار من {repo}")


def _latest_bepinex6_il2cpp(x64: bool) -> tuple[str, str]:
    page = requests.get(_BE_PAGE, headers=_HEADERS, timeout=30)
    page.raise_for_status()
    arch = "x64" if x64 else "x86"
    links = re.findall(rf'href="([^"]*/BepInEx-Unity\.IL2CPP-win-{arch}-6[^"]*\.zip)"', page.text)
    if not links:
        raise RuntimeError("لم يُعثر على نسخة BepInEx 6 IL2CPP في builds.bepinex.dev")
    url = urljoin(_BE_PAGE, links[0])  # the page lists the newest build first
    return unquote(url.rsplit("/", 1)[1]), url


def packages_for(kind: GameKind) -> list[tuple[str, str]]:
    """(file name, download url) of BepInEx and XUnity for this game kind."""
    arch = "x64" if kind.x64 else "x86"
    if kind.il2cpp:
        bep = _latest_bepinex6_il2cpp(kind.x64)
        xu = _latest_github_asset("bbepis/XUnity.AutoTranslator", r"XUnity\.AutoTranslator-BepInEx-IL2CPP-[\d.]+\.zip")
    else:
        bep = _latest_github_asset("BepInEx/BepInEx", rf"BepInEx_(?:win_)?{arch}_5[\d.]+\.zip")
        xu = _latest_github_asset("bbepis/XUnity.AutoTranslator", r"XUnity\.AutoTranslator-BepInEx-[\d.]+\.zip")
    return [bep, xu]


def download(name: str, url: str, cache_dir: Path, log=print, progress=None) -> Path:
    if urlparse(url).hostname not in _ALLOWED_HOSTS:
        raise RuntimeError(f"مصدر تنزيل غير متوقع: {url}")
    name = Path(name).name
    out = cache_dir / name
    if out.is_file() and out.stat().st_size > 0:
        log(f"موجود مسبقاً: {name}")
        return out
    cache_dir.mkdir(parents=True, exist_ok=True)
    log(f"تنزيل {name} ...")
    tmp = out.with_suffix(".part")
    with requests.get(url, headers=_HEADERS, stream=True, timeout=60) as r:
        r.raise_for_status()
        if urlparse(r.url).hostname not in _ALLOWED_HOSTS:
            raise RuntimeError(f"تحويل إلى مصدر غير متوقع: {r.url}")
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done, total)
    tmp.replace(out)
    log(f"تم تنزيل {name} ({done // 1024} KB)")
    return out


def auto_install(game_dir: Path, cache_dir: Path, install, log=print, progress=None) -> GameKind:
    """Detect the game kind, download BepInEx + XUnity if needed, and unzip both into the game.
    `install(game_dir, zip_path, log)` does the unzipping."""
    kind = detect(game_dir)
    log(f"نوع اللعبة: Unity {kind.label}")
    for name, url in packages_for(kind):
        z = download(name, url, cache_dir, log, progress)
        install(game_dir, z, log)
    return kind
