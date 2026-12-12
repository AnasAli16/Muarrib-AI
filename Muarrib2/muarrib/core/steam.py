"""Find installed Steam games, so the user picks a game from a list instead of browsing folders."""
from __future__ import annotations

import re
from pathlib import Path


def libraries() -> list[Path]:
    roots: list[Path] = []
    try:
        import winreg
        for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            roots.append(Path(winreg.QueryValueEx(k, name)[0]))
                        except OSError:
                            pass
            except OSError:
                pass
    except ImportError:
        pass
    libs: list[Path] = []
    for r in roots:
        libs.append(r)
        vdf = r / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
    seen, out = set(), []
    for l in libs:
        k = str(l).lower().rstrip("\\/")
        if k not in seen and (l / "steamapps").is_dir():
            seen.add(k)
            out.append(l)
    return out


def art(appid: str) -> Path | None:
    """The game's header image from Steam's library cache, if Steam has downloaded it."""
    for lib in libraries():
        cache = lib / "appcache" / "librarycache"
        if not cache.is_dir():
            continue
        for p in (cache / f"{appid}_header.jpg", cache / appid / "header.jpg",
                  cache / f"{appid}_library_hero.jpg"):
            if p.is_file():
                return p
        sub = cache / appid
        if sub.is_dir():
            for p in sorted(sub.rglob("*header*.jpg")) + sorted(sub.rglob("*.jpg")):
                return p
    return None


def games() -> list[dict]:
    """[{name, appid, path}] from the Steam app manifests, tools and redistributables left out."""
    out = []
    for lib in libraries():
        apps = lib / "steamapps"
        for acf in apps.glob("appmanifest_*.acf"):
            t = acf.read_text(encoding="utf-8", errors="ignore")
            name = re.search(r'"name"\s+"([^"]+)"', t)
            folder = re.search(r'"installdir"\s+"([^"]+)"', t)
            if not (name and folder):
                continue
            n = name.group(1)
            if re.search(r"redistributable|steamworks|proton|runtime|soundtrack|dedicated server|sdk", n, re.I):
                continue
            path = apps / "common" / folder.group(1)
            if path.is_dir():
                out.append({"name": n, "appid": acf.stem.split("_")[-1], "path": str(path)})
    return sorted(out, key=lambda g: g["name"].lower())
