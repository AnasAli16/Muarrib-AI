"""Registry of engine modules that share one interface, so a new engine is one file plus a line here.

Each module defines:
  KEY, NAME, METHOD       engine id, display name, how Muarrib arabizes it
  MODE                    arabic.prepare mode for its text
  FONT                    True if the Arabic font can be chosen per game
  detect(root) -> dict | None     {"evidence": [...], ...extra} when the folder is this engine
  collect(root) -> list[str]      the game's source texts, in order (names page, reviewer)
  run(root, ctx) -> int           translate and write; returns how many texts were written
  remove(root, log) -> bool       put the game back as it was
  added_paths(root) -> list[Path] files and folders Muarrib added (installer packaging)
Older engines (Unity, Unreal, Ren'Py, ...) are still wired by hand in service.py.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import disc, gettext_po, godot, n3ds, nds, rpgmaker_old, switch, tyrano, wii, wiiu

# the consoles last: their folders are recognised by their own markers (romfs, sys/main.dol, .nds)
ALL = [tyrano, rpgmaker_old, gettext_po, godot, n3ds, switch, wiiu, wii, nds, disc]


def by_key(key: str):
    return next((m for m in ALL if m.KEY == key), None)


def detect(root: Path):
    """(module, extra) of the first engine that recognises the folder, else (None, None)."""
    for m in ALL:
        try:
            extra = m.detect(root)
        except Exception:  # noqa: BLE001 - a broken file must not stop the other engines' checks
            extra = None
        if extra is not None:
            return m, extra
    return None, None


@dataclass
class Ctx:
    translator: object
    mode: str
    log: Callable[[str], None] = print
    progress: Callable | None = None
    should_stop: Callable[[], bool] | None = None
    cache_only: bool = False
    font: Path | None = None       # the font chosen for this game, or the fonts folder
    size: float = 1.0              # Arabic text size (1.0 = as designed)
    work: Path | None = None       # Muarrib's work folder for this game
    fixed_mode: str = ""           # the project's text processing («font and display»), over the engine's own guess

    @property
    def font_file(self) -> Path | None:
        """One font file: the chosen one, or Changa Bold from the fonts folder."""
        f = Path(self.font) if self.font else None
        if f and f.is_dir():
            f = f / "Changa_Bold.ttf" if (f / "Changa_Bold.ttf").is_file() else None
        return f if f and f.is_file() else None
