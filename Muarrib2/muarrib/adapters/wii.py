"""Wii and GameCube games as Dolphin extracts them (Right click → Properties → Filesystem → Extract
Entire Disc): `sys/main.dol` and `files/` (or under DATA/ for Wii). Dolphin runs that folder by its
sys/main.dol.

Texts: BMG (and MSBT) files, loose or inside U8/RARC/SZS archives; the Arabic goes in place of the
English texts, shaped and in visual order. BRFNT fonts get the Arabic letters. The files are edited
in place, the originals kept as .muarrib.bak (each run starts from them).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from ..core import integrity, ninwalk

KEY = "wii"
NAME = "Wii / GameCube (قرص مستخرج)"
METHOD = "نصوص BMG داخل ملفات القرص المستخرج (حتى داخل أرشيفات U8 و RARC)، والعربية مكان الإنجليزية، وحروف عربية في خطوط BRFNT؛ الأصل .muarrib.bak"
MODE = "full"
FONT = True
SIZE = True
BAK = ".muarrib.bak"
RECORD = "muarrib_wii.json"
ARCHIVES = {".arc", ".szs", ".carc", ".u8", ".rarc", ".bin"}


def disc_dir(root: Path) -> Path | None:
    """The folder holding sys/ and files/."""
    root = Path(root)
    for d in (root, root / "DATA", root / "P-DATA"):
        if (d / "sys" / "main.dol").is_file() and (d / "files").is_dir():
            return d
    return None


def game_id(root: Path) -> str:
    d = disc_dir(root)
    try:
        return (d / "sys" / "boot.bin").read_bytes()[:6].decode("ascii") if d else ""
    except (OSError, UnicodeDecodeError):
        return ""


def _files(d: Path) -> list[Path]:
    out = []
    for f in (d / "files").rglob("*"):
        if not f.is_file() or f.name.endswith((BAK, integrity.SHA)):
            continue
        low = f.name.lower()
        if ".bmg" in low or ".msbt" in low or ".brfnt" in low or (Path(low).suffix in ARCHIVES and f.stat().st_size < 128 << 20):
            out.append(f)
    return sorted(out)


def _original(f: Path) -> bytes:
    bak = f.with_name(f.name + BAK)
    return bak.read_bytes() if bak.is_file() else f.read_bytes()


def scan(root: Path) -> list:
    d = disc_dir(root)
    if not d:
        return []
    dicts = ninwalk.Dicts(None)
    out: list = []
    for f in _files(d):
        ninwalk.walk(_original(f), (f.relative_to(d).as_posix(),), dicts, out)
    return out


def detect(root: Path) -> dict | None:
    d = disc_dir(root)
    if not d:
        return None
    gid = game_id(root)
    return {"evidence": [f"sys/main.dol: {d}"] + ([f"معرّف القرص: {gid}"] if gid else []), "game_id": gid}


def collect(root: Path) -> list[str]:
    return ninwalk.texts_of(ninwalk.text_items(scan(root)))


def run(root: Path, ctx) -> int:
    d = disc_dir(root)
    if not d:
        raise RuntimeError("لم أجد sys/main.dol و files/: استخرج القرص كاملاً من Dolphin واختر مجلده")
    items = scan(root)
    tis = ninwalk.text_items(items)
    if not tis:
        raise RuntimeError("لم أجد ملفات نصوص BMG أو MSBT في القرص")
    texts = ninwalk.texts_of(tis)
    ctx.log(f"ملفات النصوص: {len(tis)}، نصوص للترجمة: {len(texts)}")
    tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
    changes, used, written = ninwalk.apply_texts(tis, tr, getattr(ctx, "fixed_mode", "") or MODE, ctx.log)
    if not ninwalk.add_font_letters(items, getattr(ctx, "font_file", None), used, getattr(ctx, "size", 1.0), changes, ctx.log):
        ctx.log("لم أجد خط BRFNT أعدّله: إن كانت اللعبة تستعمل خط الجهاز أو خطاً بصيغة أخرى فقد تظهر مربعات.")
    dicts = ninwalk.Dicts(None)
    done = []
    for rel, ch in changes.items():
        f = d / rel
        integrity.refresh_backup(f)
        f.write_bytes(ninwalk.rewrite(_original(f), ch, dicts))
        integrity.record(f)
        done.append(rel)
    (d / RECORD).write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    ctx.log(f"كُتبت العربية في {len(done)} ملفاً ({written} نصاً). شغّل اللعبة في Dolphin من sys/main.dol.")
    return written


def remove(root: Path, log=print) -> bool:
    d = disc_dir(root)
    if not d:
        return False
    n = 0
    for bak in (d / "files").rglob("*" + BAK):
        f = bak.with_name(bak.name[:-len(BAK)])
        shutil.copy2(bak, f)
        bak.unlink()
        integrity.forget(f)
        n += 1
    (d / RECORD).unlink(missing_ok=True)
    log(f"أُعيدت ملفات القرص الأصلية ({n})")
    return True


def added_paths(root: Path) -> list[Path]:
    d = disc_dir(root)
    if not d or not (d / RECORD).is_file():
        return []
    return [d / rel for rel in json.loads((d / RECORD).read_text(encoding="utf-8"))]
