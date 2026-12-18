"""Nintendo 3DS games from a romfs the user extracted (see layeredfs.py).

The mod: `muarrib_mod/romfs/...`, copied to Citra, Azahar and Lime3DS (`load/mods/<id>/romfs`), or by
the player to the console's luma/titles/<id>/romfs. Texts: MSBT and BMG. Fonts: BCFNT isn't edited
yet, so the game's font must already have the Arabic letters (or the player uses a font mod).
"""
from __future__ import annotations

import re
from pathlib import Path

from . import layeredfs as lfs

KEY = "n3ds"
NAME = "Nintendo 3DS (romfs)"
METHOD = "مود LayeredFS لمحاكيات 3DS: نصوص MSBT و BMG، والعربية مكان الإنجليزية، بلا لمس ملفات اللعبة (خطوط BCFNT لم تُدعم بعد)"
MODE = "full"
FONT = True
SIZE = True
TID_RE = re.compile(r"(?<![0-9A-Fa-f])(0004[0-9A-Fa-f]{12})(?![0-9A-Fa-f])")


def emulator_dirs(tid: str) -> list[Path]:
    base = lfs.appdata()
    return [base / emu / "load" / "mods" / tid for emu in ("Citra", "Azahar", "Lime3DS", "Mandarine") if (base / emu).is_dir()]


P = lfs.Platform(KEY, "romfs", lfs._sub("romfs"), TID_RE, "romfs", emulator_dirs,
                 font_note="خطوط 3DS (BCFNT) لم تُدعم بعد: إن لم يكن في خط اللعبة حروف عربية فستظهر مربعات.")


def _is_3ds(root: Path, base: Path) -> bool:
    c = base.parent
    return bool((c / "exefs" / "code.bin").exists() or (c / "code.bin").exists() or (c / "exheader.bin").exists()
                or TID_RE.search(str(Path(root).resolve())))


def detect(root: Path):
    return lfs.detect(P, root, _is_3ds)


def collect(root: Path) -> list[str]:
    return lfs.collect(P, root)


def run(root: Path, ctx) -> int:
    return lfs.run(P, root, ctx)


def remove(root: Path, log=print) -> bool:
    return lfs.remove(P, root, log)


def added_paths(root: Path) -> list[Path]:
    return lfs.added_paths(P, root)
