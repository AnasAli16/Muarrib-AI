"""Notice when a game file Muarrib edited was put back by someone else.

Muarrib edits some game files in place (Unity fonts, Cuphead's texts) and keeps the original next
to them as <file>.muarrib.bak. Steam's "verify integrity of game files" (or a game update) replaces
the edited file and leaves the backup, so the Arabization is gone without any sign. After every
write Muarrib records the file's fingerprint in <file>.muarrib.sha; comparing it later tells:

  ok        the file is still as Muarrib left it
  restored  the file is the original again (equal to the backup): press Arabize again
  updated   the file is neither: the game was updated. The old backup is stale, so the next
            Arabize takes the new file as the original (refresh_backup).
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

BAK = ".muarrib.bak"
SHA = ".muarrib.sha"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _side(f: Path, ext: str) -> Path:
    return f.with_name(f.name + ext)


def record(f: Path) -> None:
    """Call after Muarrib wrote f."""
    _side(f, SHA).write_text(_sha(f), encoding="ascii")


def file_state(f: Path) -> str:
    bak, side = _side(f, BAK), _side(f, SHA)
    if not f.is_file():
        return "missing"
    cur = _sha(f)
    if side.is_file() and side.read_text(encoding="ascii").strip() == cur:
        return "ok"
    if bak.is_file() and bak.stat().st_size == f.stat().st_size and _sha(bak) == cur:
        return "restored"
    if side.is_file():
        return "updated"
    return "unknown"  # edited before Muarrib kept fingerprints, and not equal to the backup


def refresh_backup(f: Path) -> None:
    """Before editing f: make sure f.muarrib.bak is the game's current original."""
    bak = _side(f, BAK)
    if not bak.exists():
        shutil.copy2(f, bak)
    elif file_state(f) == "updated":  # a game update: the old backup belongs to the old version
        shutil.copy2(f, bak)


def check(root: Path) -> dict:
    """{"restored": [...], "updated": [...]} file names under the game folder."""
    out: dict[str, list[str]] = {"restored": [], "updated": []}
    for bak in Path(root).rglob("*" + BAK):
        f = bak.with_name(bak.name[:-len(BAK)])
        st = file_state(f)
        if st in out:
            out[st].append(f.name)
    return out


def forget(f: Path) -> None:
    """When Muarrib itself puts the original back."""
    side = _side(f, SHA)
    if side.exists():
        side.unlink()
