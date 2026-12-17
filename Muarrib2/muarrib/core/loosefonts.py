"""Arabic letters for the font files of a game whose engine Muarrib doesn't patch fonts for (RPG Maker
MV/MZ's www/fonts, a game Muarrib doesn't know): every .ttf/.otf in the game folder gets the project's
Arabic letters merged in, at its text size, following the «font and display» choices for each font
(add / replace / our whole font / leave it). The original is kept as .muarrib.bak, so «remove»
and the installer know it.
"""
from __future__ import annotations

from pathlib import Path

BAK = ".muarrib.bak"
SKIP_DIRS = {"BepInEx", ".git", "MonoBleedingEdge", "__pycache__"}
MAX_SIZE = 8_000_000  # CJK fonts: never used for Arabic, slow to merge


def fonts(root: Path) -> list[Path]:
    root = Path(root)
    out = []
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in (".ttf", ".otf") and p.is_file() and not (SKIP_DIRS & set(p.relative_to(root).parts)):
            if p.stat().st_size <= MAX_SIZE:
                out.append(p)
    return out


def merge(root: Path, arabic_ttf: Path, size: float = 1.0, log=print) -> int:
    """Merge into every font of the game, from its original each time. Returns how many changed."""
    import tempfile
    from . import display, fontmerge
    n = 0
    for f in fonts(root):
        bak = f.with_name(f.name + BAK)
        orig = bak if bak.is_file() else f
        action = display.font_action(f.name)
        if action == "skip":
            continue
        if fontmerge.has_arabic(orig) and action not in ("replace", "whole"):
            continue  # it has Arabic letters of its own: left as is unless the project says otherwise
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / ("in" + f.suffix), Path(d) / "out.ttf"
            src.write_bytes(orig.read_bytes())
            try:
                fontmerge.merge_arabic(src, arabic_ttf, out, scale=1.15 * size, name=f.name)
            except Exception as e:  # noqa: BLE001 - a font fontTools can't read is left alone
                log(f"تعذّر دمج الحروف في {f.name}: {e}")
                continue
            if not bak.exists():
                bak.write_bytes(f.read_bytes())
            f.write_bytes(out.read_bytes())
            n += 1
    if n:
        log(f"أُضيفت الحروف العربية إلى {n} من خطوط اللعبة")
    return n
