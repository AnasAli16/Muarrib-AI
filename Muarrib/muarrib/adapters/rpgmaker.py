"""RPG Maker MV/MZ: translate the JSON database and event text in place (with a backup)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from ..core import arabic
from ..core.translator import Translator

DB_FIELDS = ("name", "nickname", "description", "profile", "message1", "message2", "message3", "message4")
DB_FILES = ("Actors", "Classes", "Skills", "Items", "Weapons", "Armors", "Enemies", "States")
TEXT_CODES = {401, 405}  # Show Text line, Scroll Text line
CHOICE_CODE = 102


def _walk_events(obj, visit):
    """Visit every event command list (maps, common events, troops)."""
    if isinstance(obj, dict):
        if "list" in obj and isinstance(obj["list"], list) and obj["list"] and isinstance(obj["list"][0], dict) \
                and "code" in obj["list"][0]:
            for cmd in obj["list"]:
                visit(cmd)
        for v in obj.values():
            _walk_events(v, visit)
    elif isinstance(obj, list):
        for v in obj:
            _walk_events(v, visit)


def _strings(path: Path, data) -> list[tuple[object, object]]:
    """Return (container, key) slots holding translatable strings."""
    slots: list[tuple[object, object]] = []
    stem = path.stem
    if stem in DB_FILES and isinstance(data, list):
        for row in data:
            if isinstance(row, dict):
                slots += [(row, f) for f in DB_FIELDS if isinstance(row.get(f), str) and row[f]]
    if stem == "System" and isinstance(data, dict):
        terms = data.get("terms", {})
        for group in ("basic", "commands", "params"):
            lst = terms.get(group, [])
            slots += [(lst, i) for i, s in enumerate(lst) if isinstance(s, str) and s]
        msgs = terms.get("messages", {})
        slots += [(msgs, k) for k, s in msgs.items() if isinstance(s, str) and s]
        if isinstance(data.get("gameTitle"), str):
            slots.append((data, "gameTitle"))

    def visit(cmd):
        p = cmd.get("parameters", [])
        if cmd.get("code") in TEXT_CODES and p and isinstance(p[0], str):
            slots.append((p, 0))
        elif cmd.get("code") == CHOICE_CODE and p and isinstance(p[0], list):
            slots.extend((p[0], i) for i, s in enumerate(p[0]) if isinstance(s, str))

    _walk_events(data, visit)
    return slots


def run(data_dir: Path, translator: Translator, mode: str = "full", log=print, progress=None,
        should_stop=None) -> int:
    backup = data_dir.parent / (data_dir.name + "_backup_original")
    if not backup.exists():
        shutil.copytree(data_dir, backup)
        log(f"نسخة احتياطية: {backup}")
    src_dir = backup  # always translate from the untouched originals

    files = sorted(src_dir.glob("*.json"))
    loaded = {f: json.loads(f.read_text(encoding="utf-8-sig")) for f in files}
    all_slots = {f: _strings(f, d) for f, d in loaded.items()}
    texts = [c[k] for slots in all_slots.values() for c, k in slots]
    log(f"{len(files)} ملف JSON، {len(texts)} نص")
    tr = translator.translate_all(texts, progress, should_stop)

    changed = 0
    for f, slots in all_slots.items():
        for c, k in slots:
            ar = tr.get(c[k])
            if ar:
                c[k] = arabic.prepare(ar, mode)
                changed += 1
        (data_dir / f.name).write_text(json.dumps(loaded[f], ensure_ascii=False), encoding="utf-8")
    log(f"تم! تُرجم {changed} نص. للتراجع انسخ محتوى {backup.name} فوق {data_dir.name}")
    return changed
