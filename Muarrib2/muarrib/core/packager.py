"""Turn an Arabization made by Muarrib into a standalone installer for other players.

The installer (installer/setup_app.py, built once into tools/installer/MuarribSetup.exe) carries a
zip payload appended to the exe:
  manifest.json   game name, how to find the game folder, and the entries below
  add/<root>/<path>       files the Arabization adds (our own files: translations, fonts, mods)
  patch/<root>/<path>.bsdiff   binary diffs for game files we modify, so the installer never
                               ships the game's own data, only what changed
Roots: "game" (the game folder) or "documents" (the user's Documents, for games that keep
mods there). Patched files carry the original's SHA-256, so the installer refuses a different
game version instead of corrupting it.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2]
TEMPLATE = APP_DIR / "tools" / "installer" / "MuarribSetup.exe"
BACKUP_SUFFIXES = (".muarrib.bak", ".bak")
SKIP_NAMES = {"LogOutput.log", "ErrorLog.log"}
SKIP_DIRS = {"cache"}


@dataclass
class ModFiles:
    added: list[tuple[str, Path]] = field(default_factory=list)       # (root, absolute path)
    patched: list[tuple[str, Path, Path]] = field(default_factory=list)  # (root, current file, original backup)


def _documents() -> Path:
    from ..adapters.klei import documents_dir  # handles Documents redirected to OneDrive
    return documents_dir()


def _root_of(path: Path, game_dir: Path) -> tuple[str, Path]:
    path = path.resolve()
    for name, base in (("game", game_dir.resolve()), ("documents", _documents().resolve())):
        try:
            return name, path.relative_to(base)
        except ValueError:
            pass
    raise ValueError(f"المسار خارج مجلد اللعبة والمستندات: {path}")


def _add_tree(mf: ModFiles, p: Path, game_dir: Path) -> None:
    if p.is_file():
        if p.name not in SKIP_NAMES and not p.name.endswith(BACKUP_SUFFIXES):
            mf.added.append((_root_of(p, game_dir)[0], p))
    elif p.is_dir():
        for f in p.rglob("*"):
            if f.is_file() and not (SKIP_DIRS & set(f.relative_to(p).parts[:-1])):
                _add_tree(mf, f, game_dir)


def collect(detection) -> ModFiles:
    """What the Arabization added or changed, per engine."""
    from ..adapters import celeste, klei, langfolder, renpy, unreal
    d = detection
    g = Path(d.root)
    mf = ModFiles()
    adds: list[Path] = []
    if d.engine.startswith("unity"):
        adds += [g / "BepInEx", g / "winhttp.dll", g / "doorstop_config.ini", g / ".doorstop_version"]
    elif d.engine == "celeste":
        dlg = celeste.find_dialog(g)
        if dlg:
            adds += [dlg / celeste.FILE_NAME, dlg / "Fonts" / f"{celeste.FONT_STEM}.fnt",
                     dlg / "Fonts" / f"{celeste.FONT_STEM}_0.png", dlg / "Icons" / celeste.ICON]
    elif d.engine == "langfolder":
        root = langfolder.find_language_root(g)
        if root:
            adds.append(root / langfolder.LANG)
        adds += [g / "Mods" / langfolder.FONT_MOD_ID, g / "Mods" / "enabled_mods.txt"]
    elif d.engine == "klei":
        adds += [klei.mod_dir(g), klei.font_mod_dir(g)]
    elif d.engine == "renpy":
        adds += renpy.added_paths(g)
    elif d.engine == "unreal":
        adds.append(unreal.mod_path(Path(d.extra["paks_dir"])))
    else:
        from ..adapters import engines
        m = engines.by_key(d.engine)
        if m:
            adds += m.added_paths(g)
    from . import gameimages  # images Muarrib drew and added (Ren'Py: loose over an archive)
    adds += gameimages.added_paths(g)
    for p in adds:
        if p.exists():
            _add_tree(mf, p, g)
    # Game files Muarrib changed in place: each has its original saved beside it
    for suffix in BACKUP_SUFFIXES:
        for bak in g.rglob("*" + suffix):
            cur = bak.with_name(bak.name[: -len(suffix)])
            if cur.is_file() and not any(cur == c for _, c, _ in mf.patched):
                if suffix == ".bak" and not _is_muarrib_bak(bak):
                    continue
                mf.patched.append(("game", cur, bak))
    # A file both "added" and patched is a patch (e.g. enabled_mods.txt edited in place)
    patched = {c for _, c, _ in mf.patched}
    mf.added = [(r, p) for r, p in mf.added if p not in patched]
    return mf


def _is_muarrib_bak(bak: Path) -> bool:
    # plain .bak files are ours only where Muarrib makes them (ModLoader.dll, language config)
    return bak.name in ("ModLoader.dll.bak",) or bak.name.endswith(".cfg.bak")


def _sha(path_or_bytes) -> str:
    h = hashlib.sha256()
    if isinstance(path_or_bytes, (bytes, bytearray)):
        h.update(path_or_bytes)
    else:
        with open(path_or_bytes, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def find_hints(detection) -> dict:
    """How the installer finds the game: Steam folder name + a file that must exist there."""
    g = Path(detection.root)
    exes = sorted(p.name for p in g.glob("*.exe") if "crash" not in p.name.lower() and "unins" not in p.name.lower())
    steam_dir = g.name if g.parent.name.lower() == "common" else ""
    return {"steam_folder": steam_dir or g.name, "marker": exes[0] if exes else ""}


def parse_credits(text: str) -> list[dict]:
    """«role: names» per line (a line without «:» is names only) -> [{role, names}]."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        role, sep, names = line.partition(":")
        if not sep:
            role, sep, names = line.partition("：")
        out.append({"role": role.strip(), "names": names.strip()} if sep else {"role": "", "names": line})
    return out


def build(detection, out_exe: Path, title: str, author: str = "", notes: str = "", log=print,
          progress=None, version: str = "", credits: str = "") -> Path:
    import bsdiff4
    if not TEMPLATE.is_file():
        raise RuntimeError("قالب برنامج التثبيت غير موجود. شغّل tools/build_installer.bat مرة واحدة.")
    mf = collect(detection)
    if not mf.added and not mf.patched:
        raise RuntimeError("لا يوجد تعريب مثبت في هذه اللعبة لتحويله. عرّب اللعبة أولاً.")
    g = Path(detection.root)
    import datetime
    manifest = {"format": 1, "title": title, "author": author, "notes": notes,
                "version": (version or "").strip(), "built": datetime.date.today().isoformat(),
                "credits": parse_credits(credits),
                "game": find_hints(detection), "add": [], "patch": []}
    buf = io.BytesIO()
    total = len(mf.added) + len(mf.patched)
    done = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for root, p in mf.added:
            rel = _root_of(p, g)[1].as_posix()
            z.write(p, f"add/{root}/{rel}")
            manifest["add"].append({"root": root, "path": rel})
            done += 1
            if progress:
                progress(done, total)
        for root, cur, bak in mf.patched:
            rel = _root_of(cur, g)[1].as_posix()
            orig, new = bak.read_bytes(), cur.read_bytes()
            log(f"حساب الفرق: {rel} ({len(new) // 1024} KB)")
            z.writestr(f"patch/{root}/{rel}.bsdiff", bsdiff4.diff(orig, new))
            manifest["patch"].append({"root": root, "path": rel, "from": _sha(orig), "to": _sha(new)})
            done += 1
            if progress:
                progress(done, total)
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    out_exe.parent.mkdir(parents=True, exist_ok=True)
    out_exe.write_bytes(TEMPLATE.read_bytes() + buf.getvalue())
    log(f"تم إنشاء برنامج التثبيت: {out_exe} ({out_exe.stat().st_size // 1024} KB) — "
        f"{len(manifest['add'])} ملف مضاف، {len(manifest['patch'])} ملف معدّل")
    return out_exe
