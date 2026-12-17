"""Before Muarrib writes into a game for the first time: a copy of the player's saves, and a warning
when the game has an anti-cheat (changing its files can get an online account banned).
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

HOME = Path(os.environ.get("USERPROFILE") or Path.home())
APPDATA = Path(os.environ.get("APPDATA") or HOME / "AppData" / "Roaming")
LOCAL = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local")
LOCALLOW = HOME / "AppData" / "LocalLow"
MAX_BYTES = 500_000_000  # a saves folder bigger than this is not a saves folder

ANTICHEATS = {
    "EasyAntiCheat": ("EasyAntiCheat", "EasyAntiCheat_EOS_Setup.exe", "start_protected_game.exe"),
    "BattlEye": ("BattlEye", "BEService.exe", "BEService_x64.exe"),
    "Vanguard": ("vgc.exe",),
    "nProtect GameGuard": ("GameGuard",),
    "XIGNCODE3": ("XIGNCODE",),
    "PunkBuster": ("pbsvc.exe", "pb"),
    "Denuvo Anti-Cheat": ("denuvo-anti-cheat",),
}


def anticheats(root: Path) -> list[str]:
    """Anti-cheat systems shipped with the game (by their files and folders)."""
    root = Path(root)
    found = []
    try:
        names = {p.name.lower() for p in root.iterdir()} | {p.name.lower() for p in root.glob("*/*")}
    except OSError:
        return []
    for label, marks in ANTICHEATS.items():
        if any(m.lower() in names for m in marks):
            found.append(label)
    return found


def save_dirs(root: Path, engine: str = "") -> list[Path]:
    """Where this game keeps the player's saves (folders that exist)."""
    root = Path(root)
    name = root.name
    cand: list[Path] = []
    for data in root.glob("*_Data"):  # Unity: LocalLow/<company>/<product>
        info = data / "app.info"
        if info.is_file():
            lines = info.read_text(encoding="utf-8", errors="replace").splitlines()
            if len(lines) >= 2:
                cand.append(LOCALLOW / lines[0].strip() / lines[1].strip())
    if engine == "renpy":
        cand.append(root / "game" / "saves")
        renpy = APPDATA / "RenPy"
        if renpy.is_dir():
            cand += [d for d in renpy.iterdir() if d.is_dir() and name.lower().replace(" ", "") in d.name.lower().replace(" ", "")]
    if engine.startswith("rpgmaker"):
        cand += [root / "save", root / "www" / "save", root / "Save"]
    if engine == "godot":
        cand += [APPDATA / "Godot" / "app_userdata" / name, APPDATA / name]
    for proj in [p for p in root.iterdir() if p.is_dir() and (p / "Content").is_dir()] if root.is_dir() else []:
        cand += [proj / "Saved" / "SaveGames", LOCAL / proj.name / "Saved" / "SaveGames"]  # Unreal
    cand += [HOME / "Documents" / "My Games" / name, HOME / "Saved Games" / name, APPDATA / name, LOCAL / name]
    out, seen = [], set()
    for d in cand:
        k = str(d).lower()
        if k not in seen and d.is_dir():
            seen.add(k)
            out.append(d)
    return out


def _size(d: Path) -> int:
    total = 0
    for p in d.rglob("*"):
        if p.is_file():
            total += p.stat().st_size
            if total > MAX_BYTES:
                break
    return total


def backup_saves(dirs: list[Path], dest: Path, log=print) -> Path | None:
    """Copy the saves folders into dest/<date time>/. None when there was nothing to copy."""
    dirs = [d for d in dirs if d.is_dir() and _size(d) <= MAX_BYTES and any(d.iterdir())]
    if not dirs:
        return None
    out = Path(dest) / time.strftime("%Y-%m-%d_%H-%M-%S")
    for i, d in enumerate(dirs):
        shutil.copytree(d, out / f"{i + 1}_{d.name}", dirs_exist_ok=True)
    (out / "from.txt").write_text("\n".join(str(d) for d in dirs), encoding="utf-8")
    log(f"نُسخت ملفات الحفظ قبل التعريب ({len(dirs)} مجلد) إلى {out}")
    return out
