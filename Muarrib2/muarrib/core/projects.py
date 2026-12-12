"""Projects: one folder per translation project, holding everything Muarrib keeps about it.

projects/<id>/
    project.json       name, game, engine, languages, sharing, per-project settings
    translations.db    the translation memory (TranslationCache) + line order + line statuses
    glossary.json  notes.txt  names.json
    work/              engine work files (extracted texts, fonts, backups list...)
    chats/             the assistant's conversations

Deleting a project deletes this folder only: the game is never touched here.
"""
from __future__ import annotations

import datetime
import json
import re
import shutil
import sqlite3
import uuid
import zipfile
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2]
PROJECTS_DIR = APP_DIR / "projects"
PROJECT_FILE = "project.json"
DB_FILE = "translations.db"
EXT = ".mproj"

STATUSES = ("untranslated", "translated", "reviewed", "copied", "needs_review")

DEFAULT_SETTINGS = {"dialect": "", "tashkeel": "", "player_gender": "", "provider": "",
                    "font": "", "font_size": 100, "apply_method": ""}
DEFAULT_SHARED = {"sheet_id": "", "url": "", "auto_sync": False, "interval": 10, "last_sync": ""}


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _new_id(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()[:24]
    return f"{slug}-{uuid.uuid4().hex[:6]}" if slug else uuid.uuid4().hex[:10]


def pdir(pid: str, root: Path | None = None) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", pid or ""):
        raise ValueError(f"معرّف مشروع غير صالح: {pid!r}")
    return (root or PROJECTS_DIR) / pid


def db_path(pid: str, root: Path | None = None) -> Path:
    return pdir(pid, root) / DB_FILE


def create(name: str, game_path: str, engine: str = "", source_lang: str = "auto", target_lang: str = "ar",
           shared: dict | None = None, settings: dict | None = None, root: Path | None = None,
           pid: str | None = None) -> dict:
    pid = pid or _new_id(name)
    d = pdir(pid, root)
    if d.exists():
        raise FileExistsError(f"المشروع موجود: {pid}")
    for sub in ("work", "chats"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    now = _now()
    p = {"id": pid, "name": name.strip() or pid, "game_path": str(game_path), "engine": engine,
         "source_lang": source_lang, "target_lang": target_lang, "created": now, "updated": now,
         "shared": {**DEFAULT_SHARED, **(shared or {})}, "settings": {**DEFAULT_SETTINGS, **(settings or {})}}
    _write(d, p)
    return p


def _write(d: Path, p: dict) -> None:
    tmp = d / (PROJECT_FILE + ".tmp")
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(d / PROJECT_FILE)


def load(pid: str, root: Path | None = None) -> dict:
    d = pdir(pid, root)
    p = json.loads((d / PROJECT_FILE).read_text(encoding="utf-8"))
    p["id"] = pid  # the folder is the truth (a copied folder keeps working)
    p["shared"] = {**DEFAULT_SHARED, **(p.get("shared") or {})}
    p["settings"] = {**DEFAULT_SETTINGS, **(p.get("settings") or {})}
    return p


def save(p: dict, root: Path | None = None) -> dict:
    p = dict(p)
    p["updated"] = _now()
    _write(pdir(p["id"], root), p)
    return p


def update(pid: str, root: Path | None = None, **changes) -> dict:
    p = load(pid, root)
    for k, v in changes.items():
        if k in ("settings", "shared") and isinstance(v, dict):
            p[k] = {**p[k], **v}
        elif k != "id":
            p[k] = v
    return save(p, root)


def rename(pid: str, name: str, root: Path | None = None) -> dict:
    if not name.strip():
        raise ValueError("الاسم فارغ")
    return update(pid, root, name=name.strip())


def delete(pid: str, root: Path | None = None) -> None:
    d = pdir(pid, root)
    if (d / PROJECT_FILE).is_file():
        shutil.rmtree(d)


def stats(pid: str, root: Path | None = None) -> dict:
    """Line counts by status, without creating a database for a project that has none."""
    out = {s: 0 for s in STATUSES}
    f = db_path(pid, root)
    if f.is_file():
        from .cache import TranslationCache
        tc = TranslationCache(path=f)
        try:
            out.update(tc.counts())
        finally:
            tc.close()
    out["total"] = sum(out[s] for s in STATUSES)
    done = out["translated"] + out["reviewed"] + out["copied"]
    out["progress"] = round(100 * done / out["total"]) if out["total"] else 0
    return out


def list_all(root: Path | None = None, with_stats: bool = True) -> list[dict]:
    out = []
    root = root or PROJECTS_DIR
    if not root.is_dir():
        return out
    for d in root.iterdir():
        if not (d / PROJECT_FILE).is_file():
            continue
        try:
            p = load(d.name, root)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if with_stats:
            try:
                p["stats"] = stats(d.name, root)
            except sqlite3.Error:
                p["stats"] = None
        out.append(p)
    out.sort(key=lambda p: p.get("updated", ""), reverse=True)
    return out


# ------------------------------------------------------------------ .mproj (zip of the folder)
def export_zip(pid: str, out: str | Path, root: Path | None = None) -> Path:
    d = pdir(pid, root)
    out = Path(out)
    if out.suffix.lower() != EXT:
        out = out.with_suffix(EXT)
    from .cache import TranslationCache
    if (d / DB_FILE).is_file():  # fold the WAL in, so the zip has every line
        TranslationCache(path=d / DB_FILE).close()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob("*")):
            if f.is_file() and not f.name.endswith((".tmp", "-wal", "-shm", "-journal")):
                z.write(f, f.relative_to(d).as_posix())
    return out


def _safe_members(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    members = []
    for m in z.infolist():
        name = m.filename.replace("\\", "/")
        parts = [x for x in name.split("/") if x]
        if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in parts:
            raise ValueError(f"ملف المشروع فيه مسار غير آمن: {m.filename}")
        members.append(m)
    return members


def peek_zip(path: str | Path) -> dict:
    """What an .mproj holds, for the import dialog, without extracting it."""
    with zipfile.ZipFile(path) as z:
        _safe_members(z)
        p = json.loads(z.read(PROJECT_FILE).decode("utf-8"))
    return {"name": p.get("name", ""), "source_lang": p.get("source_lang", ""),
            "target_lang": p.get("target_lang", ""), "engine": p.get("engine", ""),
            "game_path": p.get("game_path", "")}


def import_zip(path: str | Path, root: Path | None = None) -> dict:
    with zipfile.ZipFile(path) as z:
        members = _safe_members(z)
        if PROJECT_FILE not in z.namelist():
            raise ValueError("ليس ملف مشروع مُعرّب (لا يوجد project.json)")
        p = json.loads(z.read(PROJECT_FILE).decode("utf-8"))
        pid = str(p.get("id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", pid) or pdir(pid, root).exists():
            pid = _new_id(str(p.get("name") or "project"))
        d = pdir(pid, root)
        d.mkdir(parents=True)
        base = d.resolve()
        for m in members:
            target = (d / m.filename).resolve()
            if base != target and base not in target.parents:
                shutil.rmtree(d)
                raise ValueError(f"ملف المشروع فيه مسار غير آمن: {m.filename}")
            if m.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    for sub in ("work", "chats"):
        (d / sub).mkdir(exist_ok=True)
    return update(pid, root, id=pid)
