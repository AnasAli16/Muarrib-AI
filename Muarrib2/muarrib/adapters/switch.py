"""Nintendo Switch games from a romfs the user extracted (see layeredfs.py), or a folder with the
game's .nsp/.xci: Muarrib decrypts nothing itself, the emulator that already plays the game dumps its
files (yuzu and its successors: right click → Dump RomFS → Full) and Muarrib reads that dump
(`<emulator>/dump/<id>/romfs`). The mod goes on the game's base title ID (an update's ID ends in 800).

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


TID_RE = re.compile(r"(?<![0-9A-Fa-f])(01[0-9A-Fa-f]{14})(?![0-9A-Fa-f])")
DUMPERS = ("yuzu", "suyu", "sudachi", "citron", "eden", "torzu")
PACKAGES = (".nsp", ".xci", ".nsz", ".xcz")


def packages(root: Path) -> list[Path]:
    root = Path(root)
    return sorted(p for p in root.glob("*") if p.suffix.lower() in PACKAGES) if root.is_dir() else []


def base_id(tid: str) -> str:
    """An update (…800) or DLC belongs to its game: the base ID ends in 000."""
    return (tid[:-3] + "000").upper() if tid else ""


def package_id(root: Path) -> str:
    ids = [m.group(1).upper() for p in packages(root) if (m := TID_RE.search(p.name))]
    return base_id(sorted(ids)[0]) if ids else ""


def dump_dirs(tid: str) -> list[Path]:
    """Where the emulators put a Dump RomFS of this game."""
    base = lfs.appdata()
    return [base / emu / "dump" / tid / "romfs" for emu in DUMPERS] if tid else []


def _content(root: Path) -> Path | None:
    found = lfs._sub("romfs")(root)
    if found:
        return found
    tid = package_id(root)
    return next((d for d in dump_dirs(tid) if d.is_dir() and any(d.iterdir())), None)


P = lfs.Platform(KEY, "romfs", _content, TID_RE, "romfs", lambda tid: emulator_dirs(tid),
                 tid_file=lambda root: package_id(root))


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
    out = lfs.detect(P, root, _is_switch)
    if out is None and packages(root):
        tid = package_id(root)
        out = {"evidence": [f"ملف لعبة: {packages(root)[0].name}", "ملفات اللعبة لم تُستخرج بعد (Dump RomFS)"],
               "title_id": tid, "needs_dump": True}
    return out


DUMP_HELP = ("مُعرّب لا يفك تشفير ملفات NSP/XCI: المحاكي الذي يشغّل اللعبة يستخرج ملفاتها. في yuzu (أو Suyu وSudachi وCitron وEden): "
             "زر الفأرة الأيمن على اللعبة ← Dump RomFS ← Full، ثم أعد «استخراج النصوص» هنا. في Ryujinx: زر الفأرة الأيمن ← "
             "Extract Data ← RomFS، واختر مجلد romfs داخل مجلد اللعبة هذا.")


def collect(root: Path) -> list[str]:
    if not P.content(root) and packages(root):
        raise RuntimeError(DUMP_HELP)
    return lfs.collect(P, root)


def run(root: Path, ctx) -> int:
    if not P.content(root) and packages(root):
        raise RuntimeError(DUMP_HELP)
    return lfs.run(P, root, ctx)


def remove(root: Path, log=print) -> bool:
    return lfs.remove(P, root, log)


def added_paths(root: Path) -> list[Path]:
    return lfs.added_paths(P, root)


def list_fonts(root: Path) -> list[dict]:
    return lfs.list_fonts(P, root)
