"""Unreal Engine: extract .locres -> translate -> pack a mod pak that overrides the English text.

Unpacking/packing uses external tools placed in Muarrib/tools/:
  - repak.exe     (https://github.com/trumank/repak) - unpack/pack .pak, supports AES keys
  - UnrealPak.exe (from the Unreal Engine install)    - alternative packer
IoStore games (.utoc/.ucas) still accept a classic .pak holding loose .locres files.
"""
from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path
from typing import Callable

from ..core import arabic
from ..core.translator import Translator
from . import locres

TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"


def find_tool(name: str, extra_dirs: list[Path] | None = None) -> Path | None:
    for d in [TOOLS_DIR, *(extra_dirs or [])]:
        p = Path(d) / name
        if p.exists():
            return p
    found = shutil.which(name)
    return Path(found) if found else None


def _run(cmd: list[str], log: Callable[[str], None]) -> None:
    log("> " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if p.stdout.strip():
        log(p.stdout.strip()[-2000:])
    if p.returncode != 0:
        raise RuntimeError(f"فشل الأمر ({p.returncode}): {p.stderr.strip()[-1500:]}")


PAK_MAGIC = struct.pack("<I", 0x5A6F12E1)


def detect_pak_version(paks_dir: Path) -> str | None:
    """Read the version from the footer of the game's largest .pak (e.g. 'V11')."""
    paks = [p for p in paks_dir.rglob("*.pak") if "~mods" not in p.parts]
    if not paks:
        return None
    pak = max(paks, key=lambda p: p.stat().st_size)
    with open(pak, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 512))
        tail = f.read()
    i = tail.rfind(PAK_MAGIC)
    if i < 0:
        return None
    (ver,) = struct.unpack_from("<I", tail, i + 4)
    return {8: "V8B"}.get(ver, f"V{ver}") if 0 < ver <= 11 else None


def _repak_list(repak: Path, pak: Path, aes_key: str | None) -> list[str]:
    cmd = [str(repak)] + (["--aes-key", aes_key] if aes_key else []) + ["list", str(pak)]
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[-500:] or "repak list failed (wrong AES key?)")
    return p.stdout.splitlines()


def find_game_exe(game_dir: Path) -> Path | None:
    """The real game binary: the largest .exe under */Binaries/Win64 (the launcher at the root is tiny)."""
    exes = [p for p in game_dir.rglob("Binaries/Win64/*.exe")]
    return max(exes, key=lambda p: p.stat().st_size) if exes else None


def pak_needs_key(repak: Path, pak: Path) -> bool:
    try:
        _repak_list(repak, pak, None)
        return False
    except RuntimeError:
        return True


def find_aes_key(game_dir: Path, paks_dir: Path, log) -> str | None:
    """Pull candidate AES keys out of the game exe with AESDumpster and keep the one that opens the paks.
    Returns '' when the game isn't encrypted, None when no key worked."""
    import re
    repak = find_tool("repak.exe")
    if not repak:
        raise RuntimeError("repak.exe غير موجود في مجلد tools")
    paks = sorted((p for p in paks_dir.rglob("*.pak") if "~mods" not in p.parts), key=lambda p: p.stat().st_size)
    if not paks:
        raise RuntimeError("لا توجد ملفات .pak")
    test_pak = max(paks, key=lambda p: p.stat().st_size)
    if not pak_needs_key(repak, test_pak):
        log("اللعبة غير مشفرة، لا حاجة لمفتاح AES")
        return ""
    dumper = find_tool("AESDumpster-Win64.exe", [TOOLS_DIR / "dl_aesdumpster"])
    if not dumper:
        raise RuntimeError("AESDumpster-Win64.exe غير موجود في مجلد tools")
    exe = find_game_exe(game_dir)
    if not exe:
        raise RuntimeError("لم أجد ملف تشغيل اللعبة داخل Binaries/Win64")
    log(f"البحث عن مفتاح AES داخل {exe.name} (قد يستغرق دقيقة)…")
    p = subprocess.run([str(dumper), str(exe)], capture_output=True, text=True, errors="replace",
                       input="\n", timeout=900)
    keys = list(dict.fromkeys(re.findall(r"0x[0-9A-Fa-f]{64}", p.stdout)))
    log(f"وُجد {len(keys)} مفتاح محتمل، جارٍ تجربتها…")
    for k in keys:
        try:
            _repak_list(repak, test_pak, k)
            log(f"المفتاح الصحيح: {k}")
            return k
        except RuntimeError:
            continue
    return None


def extract_paks(paks_dir: Path, out_dir: Path, aes_key: str | None, log, lang: str = "en") -> None:
    """Unpack only the <lang> .locres files of every .pak into out_dir."""
    repak = find_tool("repak.exe")
    unrealpak = find_tool("UnrealPak.exe")
    if not repak and not unrealpak:
        raise RuntimeError("لم أجد repak.exe أو UnrealPak.exe في مجلد tools. ضع أحدهما هناك، "
                           "أو فك ملفات اللعبة بنفسك (FModel) واختر المجلد المستخرج.")
    out_dir.mkdir(parents=True, exist_ok=True)
    for pak in sorted(paks_dir.rglob("*.pak")):
        if "~mods" in pak.parts or pak.stem.lower().startswith("z_ar"):
            continue
        log(f"فك: {pak.name}")
        try:
            if repak:
                wanted = [e for e in _repak_list(repak, pak, aes_key)
                          if e.lower().endswith(".locres") and f"/{lang.lower()}/" in e.lower()]
                if not wanted:
                    log(f"  لا توجد ملفات locres ({lang}) في {pak.name}")
                    continue
                cmd = [str(repak)] + (["--aes-key", aes_key] if aes_key else [])
                cmd += ["unpack", "-q", "-f", "-o", str(out_dir / pak.stem)]
                for e in wanted:
                    cmd += ["-i", e]
                cmd.append(str(pak))
            else:
                cmd = [str(unrealpak), str(pak), "-Extract", str(out_dir / pak.stem)]
                if aes_key:
                    cmd.append(f"-cryptokeys={aes_key}")
            _run(cmd, log)
        except RuntimeError as e:
            log(f"تخطّي {pak.name}: {e}")


SKIP_FONT_HINTS = ("chinese", "japanese", "korean", "zerowidth", "metahumans", "/editor/", "droidsansmono")
ARABIC_FONT_CANDIDATES = ("NotoNaskhArabicUI-Regular.ttf", "NotoNaskhArabic-Regular.ttf", "NotoSansArabic-Regular.ttf")
FONTS_DIR = Path(__file__).resolve().parents[2] / "fonts"


WEIGHTS = ("extralight", "light", "semibold", "extrabold", "black", "medium", "bold", "regular")


def _weight(name: str) -> str:
    n = name.lower().replace("-", "").replace("_", "").replace(" ", "")
    return next((w for w in WEIGHTS if w in n), "regular")  # compound names are checked first


def pick_by_weight(game_font: str, candidates: list[Path]) -> Path:
    """Choose the Arabic font whose weight matches the game font (Bold->Bold), else Regular."""
    want = _weight(game_font)
    by_w = {}
    for p in candidates:
        by_w.setdefault(_weight(p.stem), p)
    return by_w.get(want) or by_w.get("regular") or candidates[0]


def fix_fonts(paks_dir: Path, aes_key: str | None, work_dir: Path, stage_dir: Path, log,
              font_dir: Path | None = None, text_scale: float = 1.0) -> list[tuple[Path, str]]:
    """Find the game's UI fonts (.ufont = raw TTF/OTF) that lack Arabic, merge Arabic glyphs
    into them, and stage the results so they ship in the mod pak."""
    from ..core import fontmerge

    repak = find_tool("repak.exe")
    if not repak:
        log("تخطي إصلاح الخطوط: repak.exe غير موجود")
        return []
    user_fonts = Path(font_dir) if font_dir else FONTS_DIR
    font_dir = work_dir / "fonts_orig"
    staged = []
    for pak in sorted(paks_dir.rglob("*.pak")):
        if "~mods" in pak.parts:
            continue
        try:
            entries = _repak_list(repak, pak, aes_key)
        except RuntimeError as e:
            log(f"تخطي خطوط {pak.name}: {e}")
            continue
        ufonts = [e for e in entries if e.lower().endswith(".ufont") and not e.startswith("Engine/")
                  and not any(h in e.lower() for h in SKIP_FONT_HINTS)]
        arabic_src = next((e for name in ARABIC_FONT_CANDIDATES for e in entries if e.endswith("/" + name)), None)
        if not ufonts:
            continue
        want = ufonts + ([arabic_src] if arabic_src else [])
        cmd = [str(repak)] + (["--aes-key", aes_key] if aes_key else []) + ["unpack", "-q", "-f", "-o", str(font_dir)]
        for e in want:
            cmd += ["-i", e]
        _run(cmd + [str(pak)], log)

        # The Arabic glyph source: a font the user put in Muarrib/fonts (matched by weight), else the
        # game's own Noto font, else Windows' Segoe UI (has Arabic)
        local = fontmerge.arabic_fonts(user_fonts)
        if local:
            fallback = None
        elif arabic_src:
            fallback = font_dir / arabic_src
        else:
            fallback = Path(r"C:\Windows\Fonts\segoeui.ttf")

        for e in ufonts:
            src = font_dir / e
            if fontmerge.has_arabic(src):
                continue
            ar_path = pick_by_weight(Path(e).stem, local) if local else fallback
            log(f"مصدر الحروف العربية لـ {Path(e).name}: {ar_path.name}")
            dst = stage_dir / e
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                # Arabic 15% bigger than its own em by default (reads small next to Latin UI
                # fonts), times the user's text size
                fontmerge.merge_arabic(src, ar_path, dst, scale=1.15 * text_scale)
                staged.append((dst, e))
                log(f"خط: أضيفت العربية إلى {Path(e).name}")
            except Exception as ex:
                log(f"تعذر دمج الخط {Path(e).name}: {ex}")
    return staged


def find_locres(root: Path, lang: str = "en", include_engine: bool = False) -> list[Path]:
    """Game .locres files for a language. Engine/ files are mostly editor text, skipped by default."""
    files = [p for p in root.rglob("*.locres") if p.parent.name.lower() == lang.lower()]
    if not include_engine:
        files = [p for p in files if "Engine" not in mount_relative(p).split("/")[:1]]
    return sorted(files)


def mount_relative(locres_path: Path) -> str:
    """Return the in-pak path, e.g. 'MyGame/Content/Localization/Game/en/Game.locres'."""
    parts = locres_path.parts
    if "Content" in parts:
        i = parts.index("Content")
        start = i - 1
        # Plugins live at <Root>/Plugins/.../<Plugin>/Content, so the path starts at <Root>
        if "Plugins" in parts[:i]:
            start = parts.index("Plugins") - 1
        return "/".join(parts[max(start, 0):])
    if "Localization" in parts:
        i = parts.index("Localization")
        return "/".join(parts[i:])
    return locres_path.name


def collect_texts(files: list[Path]) -> list[str]:
    texts = []
    for f in files:
        for _, e in locres.read(f).entries():
            texts.append(e.text)
    return texts


def build_translated(files: list[Path], translations: dict[str, str], mode: str,
                     stage_dir: Path, log) -> list[tuple[Path, str]]:
    """Write translated copies into stage_dir. Returns [(staged_file, in_pak_path)]."""
    staged = []
    # the same file in several paks (base game, DLC, patches): merged into one, or the mod pak would
    # replace all of them with only the last one's texts
    groups: dict[str, list[Path]] = {}
    for f in files:
        groups.setdefault(mount_relative(f), []).append(f)
    for rel, fs in groups.items():
        loc = locres.read(fs[0]) if len(fs) == 1 else locres.merge([locres.read(x) for x in sorted(fs)])
        if len(fs) > 1:
            log(f"{rel}: دُمجت {len(fs)} نسخ من حزم مختلفة")
        changed = 0
        for _, e in loc.entries():
            ar = translations.get(e.text)
            if ar:
                e.text = arabic.prepare(ar, mode)
                changed += 1
        if not changed:
            continue  # don't override files we didn't translate
        dst = stage_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        locres.write(loc, dst)
        staged.append((dst, rel))
        log(f"{rel}: تُرجم {changed} نص")
    return staged


def pack_mod(stage_dir: Path, staged: list[tuple[Path, str]], out_pak: Path, log,
             pak_version: str | None = None) -> Path:
    out_pak.parent.mkdir(parents=True, exist_ok=True)
    repak = find_tool("repak.exe")
    unrealpak = find_tool("UnrealPak.exe")
    if repak:
        cmd = [str(repak), "pack", str(stage_dir), str(out_pak), "--mount-point", "../../../"]
        if pak_version:
            cmd += ["--version", pak_version]
        _run(cmd, log)
    elif unrealpak:
        resp = stage_dir.parent / "filelist.txt"
        resp.write_text("\n".join(f'"{p}" "../../../{rel}"' for p, rel in staged), encoding="utf-8")
        _run([str(unrealpak), str(out_pak), f"-Create={resp}"], log)
    else:
        raise RuntimeError("لا توجد أداة حزم (repak.exe أو UnrealPak.exe) في مجلد tools. "
                           f"الملفات المترجمة جاهزة في: {stage_dir}")
    return out_pak


def mod_path(paks_dir: Path) -> Path:
    return Path(paks_dir) / "~mods" / "z_ar_P.pak"


def remove_mod(paks_dir: Path) -> bool:
    p = mod_path(paks_dir)
    if p.exists():
        p.unlink()
        return True
    return False


def run(game_dir: Path, paks_dir: Path, work_dir: Path, translator: Translator,
        mode: str = "none", aes_key: str | None = None, extracted_dir: Path | None = None,
        source_lang: str = "en", pak_version: str | None = None,
        log=print, progress=None, should_stop=None, fix_font: bool = True,
        font_dir: Path | None = None, cache_only: bool = False, reextract: bool = False,
        export_dir: Path | None = None, text_scale: float = 1.0) -> Path | None:
    """export_dir: write the mod there instead of installing it into the game's Paks/~mods.
    text_scale: the user's Arabic text size (1.0 = as tuned)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    if extracted_dir is None:
        extracted_dir = work_dir / "extracted"
        if reextract or not find_locres(extracted_dir, source_lang):
            extract_paks(paks_dir, extracted_dir, aes_key, log, source_lang)
        else:
            log("استخدام الملفات المستخرجة سابقاً (فعّل «إعادة الاستخراج» بعد تحديث اللعبة)")
    # Short UI/menu files first, so the most visible text is finished earliest
    files = sorted(find_locres(extracted_dir, source_lang), key=lambda f: f.stat().st_size)
    if not files:
        raise RuntimeError(f"لم أجد ملفات .locres للغة '{source_lang}'. إن كانت اللعبة مشفرة "
                           "أدخل مفتاح AES، أو فكها بـ FModel واختر المجلد.")
    log(f"وُجد {len(files)} ملف locres")
    translations = translator.translate_all(collect_texts(files), progress, should_stop, cache_only)
    if should_stop and should_stop():
        log("أُوقف التعريب. ما تُرجم محفوظ، وسيُكمل من حيث توقف في المرة القادمة.")
    stage = work_dir / "stage"
    if stage.exists():
        shutil.rmtree(stage)
    staged = build_translated(files, translations, mode, stage, log)
    if fix_font:
        staged += fix_fonts(paks_dir, aes_key, work_dir, stage, log, font_dir, text_scale)
    out_pak = Path(export_dir) / "z_ar_P.pak" if export_dir else mod_path(paks_dir)
    if not pak_version:
        pak_version = detect_pak_version(paks_dir)
        log(f"إصدار pak المستخدم: {pak_version}")
    try:
        pack_mod(stage, staged, out_pak, log, pak_version)
    except RuntimeError as e:
        log(str(e))
        return None
    log(f"تم! ملف التعريب: {out_pak}")
    if export_dir:
        (Path(export_dir) / "اقرأني.txt").write_text(
            "لتثبيت التعريب: انسخ z_ar_P.pak إلى المجلد التالي (أنشئ ~mods إن لم يكن موجوداً):\n"
            f"{mod_path(paks_dir).parent}\n\n"
            "لإزالته: احذف الملف من هناك.\n", encoding="utf-8")
    return out_pak
