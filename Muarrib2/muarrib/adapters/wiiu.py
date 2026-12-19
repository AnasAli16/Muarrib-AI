"""Nintendo Wii U games as Cemu runs them (a folder with code/, content/ and meta/; see layeredfs.py).

The mod is a Cemu graphic pack: `muarrib_mod/rules.txt` + `content/...`, copied to Cemu's
graphicPacks folder when it's found, where the player turns it on (Options → Graphic packs).
Texts: MSBT and BMG (big-endian). Fonts: Wii U BFFNT (GX2 textures) isn't edited yet.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import layeredfs as lfs

KEY = "wiiu"
NAME = "Nintendo Wii U (Cemu)"
METHOD = "حزمة Cemu (graphic pack) فيها نصوص MSBT و BMG بالعربية مكان الإنجليزية، بلا لمس ملفات اللعبة (خطوط Wii U لم تُدعم بعد)"
MODE = "full"
FONT = True
SIZE = True
TID_RE = re.compile(r"(?<![0-9A-Fa-f])(0005000[0-9A-Fa-f]{9})(?![0-9A-Fa-f])")


def _tid_from_meta(root: Path) -> str:
    meta = Path(root) / "meta" / "meta.xml"
    try:
        m = re.search(r"<title_id[^>]*>([0-9A-Fa-f]{16})<", meta.read_text(encoding="utf-8", errors="replace"))
        return m.group(1).upper() if m else ""
    except OSError:
        return ""


def _rules(mod: Path, tid: str, name: str) -> dict[str, str]:
    return {"rules.txt": (
        "[Definition]\n"
        f"titleIds = {tid or '0000000000000000'}\n"
        f"name = Arabic (Muarrib)\n"
        f"path = \"{name}/Mods/Arabic (Muarrib)\"\n"
        "description = التعريب من مُعرّب\n"
        "version = 7\n")}


def emulator_dirs(tid: str) -> list[Path]:
    base = lfs.appdata()
    return [base / "Cemu" / "graphicPacks" / f"Muarrib_{tid}"] if (base / "Cemu").is_dir() else []


P = lfs.Platform(KEY, "content", lfs._sub("content"), TID_RE, "content", emulator_dirs,
                 font_note="خطوط Wii U لم تُدعم بعد: إن لم يكن في خط اللعبة حروف عربية فستظهر مربعات.",
                 extra_files=_rules, tid_file=_tid_from_meta)


def _is_wiiu(root: Path, base: Path) -> bool:
    return (base.parent / "code").is_dir() and (base.parent / "meta").is_dir()


def title_id(root: Path) -> str:
    return lfs.title_id(P, root)


def detect(root: Path):
    return lfs.detect(P, root, _is_wiiu)


def collect(root: Path) -> list[str]:
    return lfs.collect(P, root)


def run(root: Path, ctx) -> int:
    return lfs.run(P, root, ctx)


def remove(root: Path, log=print) -> bool:
    return lfs.remove(P, root, log)


def added_paths(root: Path) -> list[Path]:
    return lfs.added_paths(P, root)


def list_fonts(root: Path) -> list[dict]:
    return lfs.list_fonts(P, root)
