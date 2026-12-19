"""Consoles whose emulators read a mod folder over the game's files (LayeredFS): Switch, 3DS, Wii U.

The game's files are a folder the user extracted from their own copy (Muarrib decrypts nothing).
Texts: MSBT and BMG files, loose or inside archives (core/ninwalk.py). The Arabic goes in place of
the English texts (the player keeps English), shaped and in visual order (these games' text renderers
know no Arabic). Fonts Muarrib can edit get the Arabic letters from the chosen font.

Output: a mod folder beside the game's files (`muarrib_mod`), copied into the mod folders of the
emulators found on this computer when the title ID is known; nothing of the game is touched.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import struct

from ..core import ninwalk, restbl

MOD_DIR = "muarrib_mod"
MOD_NAME = "Muarrib Arabic"
RECORD = "muarrib_mod.json"
ARCHIVES = {".sarc", ".szs", ".zs", ".pack", ".arc", ".blarc", ".bfarc", ".lyarc", ".narc", ".carc", ".lz", ".cmp"}
# where games keep their texts and fonts; the broad folders (ui, layout, system...) are read only when
# these have no texts: a big game's UI folder is thousands of layouts and pictures (Tears of the Kingdom)
TEXT_DIRS = re.compile(r"^(message|messages|msg|mes|mals|text|texts|lang|language|languages|localization|"
                       r"localize|locale|font|fonts|str|strings)$", re.I)
BROAD_DIRS = re.compile(r"^(ui|layout|system|common|data|menu|script|event)$", re.I)
TEXT_EXTS = (".msbt", ".bmg", ".bffnt", ".nftr", ".bcfnt", ".brfnt", ".bfttf", ".bfotf")


@dataclass
class Platform:
    key: str
    name: str
    content: Callable[[Path], Path | None]        # the folder of the game's files (romfs, content...)
    tid_re: re.Pattern
    mod_content: str                              # where those files go inside the mod
    emulators: Callable[[str], list[Path]]        # the mod folders of the emulators on this computer
    font_note: str = ""
    extra_files: Callable[[Path, str, str], dict[str, str]] = field(default=lambda mod, tid, name: {})
    tid_file: Callable[[Path], str] | None = None  # the title ID from the game's own files, before folder names


def _sub(*names: str):
    def find(root: Path) -> Path | None:
        root = Path(root)
        if root.name.lower() in names and root.is_dir():
            return root
        for n in names:
            for cand in (root / n, root / n.upper(), root / n.capitalize()):
                if cand.is_dir():
                    return cand
        return None
    return find


def title_id(p: Platform, root: Path) -> str:
    if p.tid_file and (t := p.tid_file(root)):
        return t
    for part in reversed(Path(root).resolve().parts):
        m = p.tid_re.search(part)
        if m:
            return m.group(1).upper()
    return ""


def mod_dir(p: Platform, root: Path) -> Path:
    c = p.content(root) or Path(root)
    return (c.parent if c == Path(root) else Path(root)) / MOD_DIR


def _wanted(f: Path) -> bool:
    low = f.name.lower()
    if "zsdic" in low:
        return False
    return any(x in low for x in TEXT_EXTS) or Path(low).suffix in ARCHIVES


def _under(d: Path) -> list[Path]:
    out = []
    for dp, _dn, fn in os.walk(d):
        out += [Path(dp) / n for n in fn if _wanted(Path(n))]
    return out


def _candidates(base: Path, broad: bool = False) -> list[Path]:
    """Files that may hold texts or fonts: everything under the text and font folders (and, with
    broad, the UI/system folders), and loose text files near the top. A small game: everywhere."""
    names = []
    for dp, dn, fn in os.walk(base):
        names += fn
        if len(names) > 400:
            break
    if len(names) <= 400:
        return sorted(f for f in _under(base) if f.stat().st_size < 256 << 20)
    out: list[Path] = []
    for dp, dn, fn in os.walk(base):
        depth = len(Path(dp).relative_to(base).parts)
        keep = []
        for d in dn:
            if TEXT_DIRS.match(d) or (broad and BROAD_DIRS.match(d)):
                out += _under(Path(dp) / d)
            elif depth < 2:
                keep.append(d)
        dn[:] = keep
        out += [Path(dp) / n for n in fn if any(x in n.lower() for x in TEXT_EXTS)]
    return sorted({f for f in out if f.stat().st_size < 256 << 20})


def scan(p: Platform, root: Path, log=None) -> list:
    base = p.content(root)
    if not base:
        return []
    dicts = ninwalk.Dicts(base)
    out: list = []
    for broad in (False, True):
        files = _candidates(base, broad)
        if broad:
            seen = {it[1][0] for it in out}
            files = [f for f in files if f.relative_to(base).as_posix() not in seen]
        for i, f in enumerate(files):
            if log and i and i % 200 == 0:
                log(f"قراءة ملفات اللعبة: {i}/{len(files)}…")
            ninwalk.walk(f.read_bytes(), (f.relative_to(base).as_posix(),), dicts, out)
        if any(k in ("msbt", "bmg") for k, _c, _d in out):
            break  # the texts were in the text folders: the broad ones aren't read
    return out


def detect(p: Platform, root: Path, marker: Callable[[Path, Path], bool]) -> dict | None:
    base = p.content(root)
    if not base or not marker(Path(root), base):
        return None
    for f in base.rglob("*"):
        low = f.name.lower()
        if any(x in low for x in (".msbt", ".bmg", ".bffnt")) or Path(low).suffix in ARCHIVES:
            ev = [f"{p.name}: {base}", f"ملف نينتندو: {f.relative_to(base).as_posix()}"]
            tid = title_id(p, root)
            if tid:
                ev.append(f"معرّف اللعبة: {tid}")
            return {"evidence": ev, "title_id": tid}
    return None


def collect(p: Platform, root: Path) -> list[str]:
    return ninwalk.texts_of(ninwalk.text_items(scan(p, root)))


def run(p: Platform, root: Path, ctx) -> int:
    base = p.content(root)
    if not base:
        raise RuntimeError("لم أجد ملفات اللعبة المستخرجة: استخرجها من نسختك واختر مجلدها")
    items = scan(p, root, ctx.log)
    tis = ninwalk.text_items(items)
    if not tis:
        raise RuntimeError("لم أجد ملفات نصوص (MSBT أو BMG) في ملفات اللعبة")
    texts = ninwalk.texts_of(tis)
    ctx.log(f"ملفات النصوص: {len(tis)}، نصوص للترجمة: {len(texts)}")
    tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
    mode = getattr(ctx, "fixed_mode", "") or "full"
    changes, used, written = ninwalk.apply_texts(tis, tr, mode, ctx.log)
    fonts = ninwalk.add_font_letters(items, getattr(ctx, "font_file", None), used, getattr(ctx, "size", 1.0), changes, ctx.log)
    if not fonts and p.font_note:
        ctx.log(p.font_note)
    out = mod_dir(p, root)
    if out.exists():
        shutil.rmtree(out)
    dicts = ninwalk.Dicts(base)
    dst_base = out / p.mod_content
    table_file = restbl.find(base)
    table = None
    if table_file:
        try:
            table = restbl.Table(ninwalk.unpack(table_file.read_bytes(), dicts)[0])
        except (ValueError, struct.error):
            table = None
    grown = 0
    for rel, ch in changes.items():
        dst = dst_base / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        orig = (base / rel).read_bytes()
        new = ninwalk.rewrite(orig, ch, dicts)
        dst.write_bytes(new)
        if table is not None:  # the memory the game sets aside for the file grows with it
            by = len(ninwalk.unpack(new, dicts)[0]) - len(ninwalk.unpack(orig, dicts)[0])
            if by > 0 and table.grow(rel, by):
                grown += 1
    if table is not None and grown:
        rel = table_file.relative_to(base).as_posix()
        _plain, how = ninwalk.unpack(table_file.read_bytes(), dicts)
        dst = dst_base / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(ninwalk.pack(table.build(), how, dicts))
        ctx.log(f"جدول أحجام الموارد ({table_file.name}): كُبّرت مداخل {grown} ملفاً كبرت بالتعريب")
    tid = title_id(p, root)
    for name, text in p.extra_files(out, tid, Path(root).name).items():
        (out / name).write_text(text, encoding="utf-8")
    installed = _install(p, out, tid, ctx.log)
    (out / RECORD).write_text(json.dumps({"title_id": tid, "installed": installed}, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    ctx.log(f"المود جاهز في {out} ({len(changes)} ملفاً، {written} نصاً بالعربية). "
            + ("نُسخ إلى مجلدات المحاكيات: " + "، ".join(_where(p, tid)) if installed else
               "انسخه إلى مجلد مودات اللعبة في المحاكي" + ("" if tid else " (لم أعرف معرّف اللعبة من أسماء المجلدات)")))
    return written


def _install(p: Platform, out: Path, tid: str, log) -> list[str]:
    """Copies the mod into the emulators' folders; returns the files it put there (only those are
    removed later: an emulator's folder for a game may hold the player's other mods)."""
    done = []
    for d in p.emulators(tid) if tid else []:
        try:
            for f in out.rglob("*"):
                if f.is_file() and f.name != RECORD:
                    dst = d / f.relative_to(out)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
                    done.append(str(dst))
        except OSError as e:
            log(f"تعذّر النسخ إلى {d}: {e}")
    return done


def _where(p: Platform, tid: str) -> list[str]:
    return [str(d) for d in p.emulators(tid)]


def remove(p: Platform, root: Path, log=print) -> bool:
    out = mod_dir(p, root)
    if not out.exists():
        return False
    try:
        rec = json.loads((out / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rec = {}
    for f in rec.get("installed", []):
        f = Path(f)
        if f.is_file():
            f.unlink()
        d = f.parent
        while d.is_dir() and not any(d.iterdir()) and d.name.lower() not in ("load", "mods", "contents", "graphicpacks"):
            d.rmdir()
            d = d.parent
    shutil.rmtree(out, ignore_errors=True)
    log("حُذف مود التعريب (ومن مجلدات المحاكيات).")
    return True


def added_paths(p: Platform, root: Path) -> list[Path]:
    out = mod_dir(p, root)
    return [out] if out.exists() else []


def appdata() -> Path:
    return Path(os.environ.get("APPDATA", ""))


def list_fonts(p: Platform, root: Path) -> list[dict]:
    """The fonts inside the game's files and archives, for the per-font choices of «font and display»."""
    out = []
    for kind, chain, data in scan(p, root):
        if kind in ("bffnt", "nftr", "ctrfont", "bfttf"):
            name = chain[-1].rsplit("/", 1)[-1]
            out.append({"name": name, "path": "/".join(chain), "kb": round(len(data) / 1024),
                        "where": chain[0].split("/")[0] if len(chain) > 1 else "romfs"})
    return out
