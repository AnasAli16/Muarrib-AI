"""Give a Unity game's own dynamic fonts Arabic letters.

Unity UI.Text draws with Font assets that embed a TTF (m_FontData). Old Unity versions can only
swap in OS fonts installed for all users, so instead we merge our Arabic font (Changa Bold with
presentation forms) into each embedded TTF and write the assets file back. Latin glyphs and line
metrics stay as they were. Originals are kept as <file>.muarrib.bak for remove().
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from ..core import fontmerge, integrity

BAK = ".muarrib.bak"


def _data_dir(game_dir: Path) -> Path | None:
    dirs = [p for p in game_dir.glob("*_Data") if p.is_dir()]
    return dirs[0] if dirs else None


BUILTIN = "unity default resources"  # Unity's own resources: holds the built-in "Arial"


def _asset_files(data: Path) -> list[Path]:
    files = sorted(p for p in data.iterdir()
                   if p.is_file() and (p.suffix == ".assets" or (p.name.startswith("level") and not p.suffix)))
    builtin = data / "Resources" / BUILTIN
    return files + ([builtin] if builtin.is_file() else []) + _bundles(data)


BIG_FONT = 3_000_000  # CJK fonts: never used for Arabic text, and slow to merge
# Changa at the game font's own size reads bigger than its Latin capitals (labels ran into values)
UI_SCALE = 0.85


def _bundles(data: Path) -> list[Path]:
    """Asset bundles in StreamingAssets. Some games (Cuphead) load the fonts their texts really use
    from here at runtime, not the copies in the .assets files."""
    sa = data / "StreamingAssets"
    out = []
    if sa.is_dir():
        for p in sorted(sa.rglob("*")):
            if p.is_file() and p.suffix not in (".manifest", ".bak", ".sha") and p.stat().st_size < 50_000_000:
                try:
                    with open(p, "rb") as fh:
                        if fh.read(7) == b"UnityFS":
                            out.append(p)
                except OSError:
                    pass
    return out


APP_DIR = Path(__file__).resolve().parents[2]


def arabic_ttf(src: Path | None = None) -> Path:
    """The game's Arabic font (Changa Bold unless one was chosen for this game) with every Arabic
    presentation form mapped (text arrives pre-shaped)."""
    src = Path(src) if src else APP_DIR / "fonts" / "Changa_Bold.ttf"
    out = APP_DIR / "work" / "_fonts" / ("changa_bold_forms.ttf" if src.name == "Changa_Bold.ttf"
                                         else f"{src.stem}_forms.ttf")
    if not out.is_file() or out.stat().st_mtime < src.stat().st_mtime:
        fontmerge.add_presentation_forms(src, out)
    return out


def list_fonts(game_dir: Path) -> list[dict]:
    """The game's UI.Text fonts (Font objects in its .assets files), for the «font and display» page."""
    import UnityPy
    data = _data_dir(game_dir)
    out = []
    for f in _asset_files(data) if data else []:
        try:
            env = UnityPy.load(str(f))
        except Exception:  # noqa: BLE001
            continue
        for o in env.objects:
            if o.type.name != "Font":
                continue
            try:
                d = o.read()
            except Exception:  # noqa: BLE001
                continue
            size = len(getattr(d, "m_FontData", None) or b"")
            out.append({"name": getattr(d, "m_Name", "") or "?", "path": f"{f.name} · {getattr(d, 'm_Name', '')}",
                        "kb": round(size / 1024), "where": "assets"})
    return out


def patch(game_dir: Path, arabic_ttf: Path | None = None, log=print, size: float = 1.0) -> int:
    """size: the user's text size (1.0 = as tuned). Fonts that already have Arabic are left as they
    are: to change the font or the size, restore() first."""
    import UnityPy
    arabic_ttf = arabic_ttf or globals()["arabic_ttf"]()
    data = _data_dir(game_dir)
    if not data:
        return 0
    patched = 0
    for f in _asset_files(data):
        # Work on the current file (other Muarrib edits, like Cuphead's texts, may be in it);
        # fonts that already have Arabic are skipped, so running this again is harmless
        try:
            env = UnityPy.load(str(f))
        except Exception:
            continue
        fonts = [o for o in env.objects if o.type.name == "Font"]
        changed = 0
        for o in fonts:
            d = o.read()
            ttf = bytes(getattr(d, "m_FontData", None) or b"")
            if len(ttf) < 1000:
                # Unity's built-in "Arial" has no font file of its own: Windows' Arial draws it,
                # thin and not our font. Giving it Changa Bold (Latin included) makes every text
                # that uses it Changa.
                if f.name == BUILTIN and getattr(d, "m_Name", "") == "Arial":
                    d.m_FontData = list(arabic_ttf.read_bytes())
                    d.save()
                    changed += 1
                continue
            if len(ttf) > BIG_FONT:
                continue
            with tempfile.TemporaryDirectory() as tmp:
                base, out = Path(tmp) / "base.ttf", Path(tmp) / "out.ttf"
                base.write_bytes(ttf)
                if fontmerge.has_arabic(base):
                    continue
                try:
                    fontmerge.merge_arabic(base, arabic_ttf, out, scale=UI_SCALE * size, name=getattr(d, "m_Name", ""))
                except Exception as e:
                    log(f"تعذر دمج الخط {d.m_Name}: {e}")
                    continue
                d.m_FontData = list(out.read_bytes())
                d.save()
                changed += 1
        if changed:
            integrity.refresh_backup(f)
            # an asset bundle is saved LZ4-compressed (Unity reads it like the original)
            is_bundle = getattr(env.file, "signature", "") == "UnityFS"
            f.write_bytes(env.file.save(packer="lz4") if is_bundle else env.file.save())
            integrity.record(f)
            log(f"أُضيفت الحروف العربية إلى {changed} خط في {f.name}")
            patched += changed
        elif fonts and f.with_name(f.name + BAK).is_file() and not f.with_name(f.name + integrity.SHA).is_file():
            integrity.record(f)  # patched before Muarrib kept fingerprints: remember it as it is
    return patched


def restore(game_dir: Path, log=print) -> int:
    data = _data_dir(game_dir)
    n = 0
    if data:
        for bak in data.rglob("*" + BAK):
            f = bak.with_name(bak.name[:-len(BAK)])
            shutil.move(str(bak), str(f))
            integrity.forget(f)
            n += 1
    if n:
        log(f"أُعيدت ملفات الخطوط الأصلية ({n})")
    return n
