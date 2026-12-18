"""Nintendo Switch games from a romfs the user extracted (see layeredfs.py).

The mod: `muarrib_mod/romfs/...`, copied to Ryujinx (`mods/contents/<id>/Muarrib Arabic`) and yuzu and
its successors (`load/<id>/Muarrib Arabic`), or by the player to atmosphere/contents/<id>/romfs.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import layeredfs as lfs

KEY = "switch"
NAME = "Nintendo Switch (romfs)"
METHOD = "مود LayeredFS: نصوص MSBT (حتى داخل أرشيفات SARC) وخطوط BFFNT، والعربية مكان الإنجليزية، بلا لمس ملفات اللعبة"
MODE = "full"
FONT = True
SIZE = True
MOD_DIR, MOD_NAME = lfs.MOD_DIR, lfs.MOD_NAME


def emulator_dirs(tid: str) -> list[Path]:
    base = lfs.appdata()
    out = []
    if (base / "Ryujinx").is_dir():
        out.append(base / "Ryujinx" / "mods" / "contents" / tid.lower() / MOD_NAME)
    for emu in ("yuzu", "suyu", "sudachi", "citron", "eden", "torzu"):
        if (base / emu).is_dir():
            out.append(base / emu / "load" / tid / MOD_NAME)
    return out


P = lfs.Platform(KEY, "romfs", lfs._sub("romfs"), re.compile(r"(?<![0-9A-Fa-f])(01[0-9A-Fa-f]{14})(?![0-9A-Fa-f])"),
                 "romfs", lambda tid: emulator_dirs(tid))


def _is_switch(root: Path, base: Path) -> bool:
    """Not a 3DS romfs: no exefs/code.bin, no 3DS title ID."""
    c = base.parent
    return not ((c / "exefs" / "code.bin").exists() or (c / "code.bin").exists()
                or re.search(r"0004[0-9A-Fa-f]{12}", str(Path(root).resolve())))


def romfs_dir(root: Path):
    return P.content(root)


def title_id(root: Path) -> str:
    return lfs.title_id(P, root)


def detect(root: Path):
    return lfs.detect(P, root, _is_switch)


def collect(root: Path) -> list[str]:
    return lfs.collect(P, root)


def run(root: Path, ctx) -> int:
    return lfs.run(P, root, ctx)


def remove(root: Path, log=print) -> bool:
    return lfs.remove(P, root, log)


def added_paths(root: Path) -> list[Path]:
    return lfs.added_paths(P, root)
