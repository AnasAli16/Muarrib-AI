"""Nintendo DS games: a folder with the player's .nds file (Muarrib never touches it).

Texts: BMG (and MSBT) files in the ROM's file system, loose or inside NARC archives, LZ-compressed or
not; the Arabic goes in place of the English texts, shaped and in visual order. Fonts: NFTR files get
the Arabic letters as small pixel glyphs.

Output beside the ROM: «<name> (Arabic).nds» to play in an emulator (melonDS, DeSmuME), and
«<name> (Arabic).bps», the patch to share (players apply it to their own copy).
"""
from __future__ import annotations

import re
from pathlib import Path

from ..core import bps, nds as ndsrom, ninwalk

KEY = "nds"
NAME = "Nintendo DS (.nds)"
METHOD = "نسخة معرّبة من ملف .nds بجانبه وباتش BPS للمشاركة: نصوص BMG (حتى داخل NARC) والعربية مكان الإنجليزية، وحروف عربية في خطوط NFTR؛ الملف الأصلي لا يُمس"
MODE = "full"
FONT = True
SIZE = True
SUFFIX = " (Arabic)"
TEXT_DIRS = re.compile(r"(^|/)(msg|message|messages|mes|text|txt|data|font|fonts|lang|ui|menu|script|scenario)(/|$)", re.I)
EXTS = {".bmg", ".narc", ".carc", ".lz", ".cmp", ".nftr", ".msbt", ".arc", ".bin", ".dat"}


def rom_file(root: Path) -> Path | None:
    root = Path(root)
    if root.is_file() and root.suffix.lower() == ".nds":
        return root
    roms = sorted(p for p in root.glob("*.nds") if not p.stem.endswith(SUFFIX)) if root.is_dir() else []
    return max(roms, key=lambda p: p.stat().st_size) if roms else None


def outputs(root: Path) -> tuple[Path, Path] | None:
    r = rom_file(root)
    return (r.with_name(r.stem + SUFFIX + ".nds"), r.with_name(r.stem + SUFFIX + ".bps")) if r else None


def scan(rom: ndsrom.Rom) -> list:
    paths = list(rom.files)
    small = len(paths) <= 400
    dicts = ninwalk.Dicts(None)
    out: list = []
    for p in paths:
        low = p.lower()
        if not (small or TEXT_DIRS.search(p) or any(x in low for x in (".bmg", ".nftr", ".msbt", ".narc", ".carc"))):
            continue
        if not small and Path(low).suffix not in EXTS:
            continue
        ninwalk.walk(rom.read(p), (p,), dicts, out)
    return out


def _rom(root: Path) -> ndsrom.Rom:
    r = rom_file(root)
    if not r:
        raise RuntimeError("لم أجد ملف .nds في المجلد")
    return ndsrom.Rom(r.read_bytes())


def detect(root: Path) -> dict | None:
    r = rom_file(root)
    if not r:
        return None
    try:
        head = r.read_bytes()[:0x200] if r.stat().st_size < 1 << 30 else b""
        title = head[:12].rstrip(b"\0").decode("ascii", "replace")
        code = head[12:16].decode("ascii", "replace")
    except OSError:
        return None
    return {"evidence": [f"ROM: {r.name}", f"اللعبة: {title} ({code})"], "game_code": code}


def collect(root: Path) -> list[str]:
    return ninwalk.texts_of(ninwalk.text_items(scan(_rom(root))))


def run(root: Path, ctx) -> int:
    src_path = rom_file(root)
    rom = _rom(root)
    items = scan(rom)
    tis = ninwalk.text_items(items)
    if not tis:
        raise RuntimeError("لم أجد ملفات نصوص BMG أو MSBT في الـ ROM (ألعاب كثيرة لها صيغ نصوص خاصة)")
    texts = ninwalk.texts_of(tis)
    ctx.log(f"ملفات النصوص: {len(tis)}، نصوص للترجمة: {len(texts)}")
    tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
    changes, used, written = ninwalk.apply_texts(tis, tr, getattr(ctx, "fixed_mode", "") or MODE, ctx.log)
    if not ninwalk.add_font_letters(items, getattr(ctx, "font_file", None), used, getattr(ctx, "size", 1.0), changes, ctx.log):
        ctx.log("لم أجد خط NFTR أعدّله: إن لم يكن في خط اللعبة حروف عربية فستظهر مربعات أو فراغات.")
    dicts = ninwalk.Dicts(None)
    new_files = {p: ninwalk.rewrite(rom.read(p), ch, dicts) for p, ch in changes.items()}
    source = bytes(rom.data)
    target = rom.build(new_files)
    out_rom, out_bps = outputs(root)
    out_rom.write_bytes(target)
    out_bps.write_bytes(bps.make(source, target))
    ctx.log(f"كُتبت {out_rom.name} ({written} نصاً بالعربية في {len(new_files)} ملفاً) والباتش {out_bps.name}. "
            f"الأصل {src_path.name} لم يُمس.")
    return written


def remove(root: Path, log=print) -> bool:
    outs = outputs(root)
    if not outs:
        return False
    for f in outs:
        f.unlink(missing_ok=True)
    log("حُذفت النسخة المعرّبة والباتش؛ الـ ROM الأصلي كما هو.")
    return True


def added_paths(root: Path) -> list[Path]:
    """Only the patch: the Arabic ROM is a whole copy of the game and is never shipped."""
    outs = outputs(root)
    return [outs[1]] if outs and outs[1].is_file() else []
