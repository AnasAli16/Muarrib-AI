"""The game's log, the black box of a game or emulator: where each engine and emulator writes it,
and what in it matters after an Arabization (missing fonts and letters, exceptions, the last file
loaded before a crash, Muarrib's own plugin lines), compared with a log saved before.

Muarrib never runs the game: the user runs it, then this page reads what it wrote.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

HOME = Path(os.environ.get("USERPROFILE") or Path.home())
APPDATA = Path(os.environ.get("APPDATA") or HOME / "AppData" / "Roaming")
LOCAL = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local")
LOCALLOW = HOME / "AppData" / "LocalLow"
DOCS = HOME / "Documents"

# Emulators: where their log usually is, and how to turn it on (shown on the page)
EMULATORS = [
    {"id": "rpcs3", "name": "RPCS3 (PS3)", "paths": [], "file": "RPCS3.log",
     "how": "يسجّل تلقائياً عند كل تشغيل: الملف RPCS3.log بجانب ملف تشغيل المحاكي (أو داخل مجلد log). أغلق المحاكي ثم اختر الملف."},
    {"id": "pcsx2", "name": "PCSX2 (PS2)", "paths": [DOCS / "PCSX2" / "logs" / "emulog.txt"],
     "how": "Tools ← Enable File Logging ثم أعد تشغيل المحاكي. الملف emulog.txt في Tools ← Open Data Directory ← logs. أغلق المحاكي قبل القراءة."},
    {"id": "ppsspp", "name": "PPSSPP (PSP)", "paths": [DOCS / "PPSSPP" / "PSP" / "SYSTEM" / "Logs" / "ppsspp.log"],
     "how": "Developer Tools ← Log to File. الملف ppsspp.log في PSP/SYSTEM/Logs داخل مجلد memstick أو USER/Logs بجانب المحاكي."},
    {"id": "duckstation", "name": "DuckStation (PS1)", "paths": [DOCS / "DuckStation" / "duckstation.log", LOCAL / "DuckStation" / "duckstation.log"],
     "how": "الإعدادات ← Logging ← Log To File. الملف duckstation.log في مجلد بيانات المستخدم."},
    {"id": "dolphin", "name": "Dolphin (GameCube/Wii)", "paths": [DOCS / "Dolphin Emulator" / "Logs" / "dolphin.log", APPDATA / "Dolphin Emulator" / "Logs" / "dolphin.log"],
     "how": "Config ← Debug ← Show Log Window، أو شغّل المحاكي بالخيار ‎-l. الملف في User/Logs."},
    {"id": "citra", "name": "Citra (3DS)", "paths": [APPDATA / "Citra" / "log" / "citra_log.txt"],
     "how": "يسجّل تلقائياً: citra_log.txt في AppData\\Roaming\\Citra\\log. للتفاصيل: log_filter=* في qt-config.ini."},
    {"id": "ryujinx", "name": "Ryujinx (Switch)", "dir": APPDATA / "Ryujinx" / "Logs", "paths": [],
     "how": "File ← Open Logs Folder. تفعيل الكتابة لملف من الإعدادات (Logging_Enable_LogFile)."},
    {"id": "retroarch", "name": "RetroArch", "paths": [APPDATA / "RetroArch" / "logs" / "retroarch.log"],
     "how": "Settings ← Logging ← Logging Verbosity و Log to File. الملف retroarch.log في مجلد logs."},
]

LOG_NAMES = ("*.log", "log.txt", "traceback.txt", "errors.txt", "emulog.txt", "citra_log.txt")


def _newest(folder: Path, patterns=("*.log",), n: int = 3) -> list[Path]:
    try:
        files = [p for pat in patterns for p in folder.glob(pat) if p.is_file()]
    except OSError:
        return []
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:n]


def _unity_logs(root: Path) -> list[tuple[str, Path]]:
    out = []
    for data in root.glob("*_Data"):
        info = data / "app.info"
        if info.is_file():
            lines = info.read_text(encoding="utf-8", errors="replace").splitlines()
            if len(lines) >= 2:
                d = LOCALLOW / lines[0].strip() / lines[1].strip()
                out += [("Player.log", d / "Player.log"), ("Player-prev.log", d / "Player-prev.log")]
    out.append(("BepInEx", root / "BepInEx" / "LogOutput.log"))
    return out


def _unreal_logs(root: Path) -> list[tuple[str, Path]]:
    out = []
    for proj in [p for p in root.iterdir() if p.is_dir() and (p / "Content").is_dir()] if root.is_dir() else []:
        for d in (proj / "Saved" / "Logs", LOCAL / proj.name / "Saved" / "Logs"):
            out += [(f"Unreal · {p.name}", p) for p in _newest(d)]
    return out


def _godot_logs(root: Path) -> list[tuple[str, Path]]:
    base = APPDATA / "Godot" / "app_userdata"
    out = []
    names = {root.name.lower(), *[p.stem.lower() for p in root.glob("*.exe")]}
    if base.is_dir():
        for d in base.iterdir():
            if d.name.lower() in names or d.name.lower().replace(" ", "") in {n.replace(" ", "") for n in names}:
                out += [(f"Godot · {p.name}", p) for p in _newest(d / "logs")]
    for n in names:  # games with their own user folder (application/config/use_custom_user_dir)
        out += [(f"Godot · {p.name}", p) for p in _newest(APPDATA / n / "logs")]
    return out


def candidates(root: Path | str | None, engine: str = "") -> list[dict]:
    """Where this game's logs can be: the engine's known places, then log files in the game folder."""
    root = Path(root) if root else None
    found: list[tuple[str, Path]] = []
    if root and root.is_dir():
        if engine.startswith("unity") or engine in ("klei", "langfolder") or any(root.glob("*_Data")):
            found += _unity_logs(root)
        if engine == "unreal":
            found += _unreal_logs(root)
        if engine == "godot":
            found += _godot_logs(root)
        if engine == "gettext":
            for d in DOCS.glob("My Games/Wesnoth*"):
                found += [(f"Wesnoth · {p.name}", p) for p in _newest(d / "logs")]
        for pat in LOG_NAMES:
            for p in list(root.glob(pat)) + list(root.glob("*/" + pat)):
                if p.is_file():
                    found.append((p.name, p))
    seen, out = set(), []
    for label, p in found:
        key = str(p).lower()
        if key in seen:
            continue
        seen.add(key)
        ok = p.is_file()
        out.append({"label": label, "path": str(p), "exists": ok,
                    "mtime": p.stat().st_mtime if ok else 0, "kb": round(p.stat().st_size / 1024) if ok else 0})
    return sorted(out, key=lambda x: (not x["exists"], -x["mtime"]))


def emulators() -> list[dict]:
    out = []
    for e in EMULATORS:
        paths = list(e.get("paths") or [])
        if e.get("dir"):
            paths += _newest(e["dir"])
        have = [p for p in paths if p.is_file()]
        out.append({"id": e["id"], "name": e["name"], "how": e["how"],
                    "found": [{"path": str(p), "mtime": p.stat().st_mtime, "kb": round(p.stat().st_size / 1024)} for p in have]})
    return out


# ------------------------------------------------------------------ reading
KINDS = {
    "muarrib": re.compile(r"\[(font|chars|text|miss|place|boxes|mirror|fallbacks|display)\]|muarrib|MuarribTMP|XUnity", re.I),
    "error": re.compile(r"exception|\berror\b|\bfailed\b|failure|crash|fatal|access ?violation|null ?reference|"
                        r"nullpointer|segfault|unhandled|abort|stack ?trace|traceback|E/[A-Za-z]", re.I),
    "font": re.compile(r"font|glyph|missing char|character.*not found|\bTMP_|atlas|fallback|unicode|\\u[0-9a-f]{4}|"
                       r"codepoint|ttf|otf|ufont", re.I),
    "warn": re.compile(r"warn|\bW/", re.I),
}
FILE_RX = re.compile(r"[\w./\\:-]+\.(?:assets|bundle|pak|utoc|ucas|rpa|rpyc|rpy|pck|ttf|otf|ufont|fontdata|png|jpg|json|"
                     r"txt|ks|po|mo|locres|dll|xml|csv|bin|dat|iso|cso|elf|self|sprx)\b", re.I)
_STAMP = re.compile(r"^\s*\[?\d{1,4}[-/:.]\d{1,2}[-/:.]\d{1,4}[ T]?\d{0,2}:?\d{0,2}:?\d{0,2}[.,]?\d*\]?|0x[0-9a-f]+|\b\d+\b", re.I)


def kind_of(line: str) -> str:
    for k in ("muarrib", "error", "font", "warn"):
        if KINDS[k].search(line):
            return k
    return ""


def read(path: Path | str, max_lines: int = 20000) -> list[str]:
    raw = Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", errors="replace")
    else:
        for enc in ("utf-8-sig", "cp1256"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("latin-1")
    lines = text.splitlines()
    return lines[-max_lines:]


def norm(line: str) -> str:
    """A line without its times, addresses and numbers, to compare two runs."""
    return re.sub(r"\s+", " ", _STAMP.sub("#", line)).strip().lower()


def analyse(lines: list[str], baseline: list[str] | None = None) -> dict:
    """What the page shows: each line's kind, the counts, the exceptions (with the lines after
    them), the last file the game loaded before the first error (or the end), and the error,
    font and Muarrib lines that the log saved before the Arabization doesn't have."""
    kinds = [kind_of(x) for x in lines]
    counts = {k: kinds.count(k) for k in ("error", "font", "muarrib", "warn")}
    first_err = next((i for i, k in enumerate(kinds) if k == "error"), None)
    stop = first_err if first_err is not None else len(lines)
    last_file = ""
    for i in range(stop - 1, -1, -1):
        m = FILE_RX.search(lines[i])
        if m:
            last_file = {"line": i + 1, "file": m.group(0), "text": lines[i][:300]}
            break
    exceptions = []
    for i, k in enumerate(kinds):
        if k == "error" and re.search(r"exception|traceback|access ?violation|null ?reference|fatal|crash", lines[i], re.I):
            exceptions.append({"line": i + 1, "text": lines[i][:300], "after": [x[:200] for x in lines[i + 1:i + 6]]})
            if len(exceptions) >= 50:
                break
    new = []
    if baseline is not None:
        before = {norm(x) for x in baseline}
        for i, (x, k) in enumerate(zip(lines, kinds)):
            if k in ("error", "font", "muarrib", "warn") and norm(x) not in before:
                new.append(i + 1)
    return {"kinds": kinds, "counts": counts, "first_error": (first_err + 1) if first_err is not None else 0,
            "last_file": last_file, "exceptions": exceptions, "new": new}


# ------------------------------------------------------------------ texts the game showed that the project lacks
_MISS = re.compile(r"\[miss\] \S+ [^:]*: (.*)$")


def _unescape_u(s: str) -> str:
    return re.sub(r"\\u([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), s)


def _xunity_key(line: str) -> str | None:
    """The source text of one XUnity translation-file line («source=translation», = and line
    breaks escaped with a backslash)."""
    if not line or line.startswith("//"):
        return None
    out, i = [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            nxt = line[i + 1]
            out.append({"n": "\n", "r": "\r", "t": "\t"}.get(nxt, nxt))
            i += 2
            continue
        if c == "=":
            return "".join(out)
        out.append(c)
        i += 1
    return None


def seen_texts(root: Path | str) -> dict[str, str]:
    """Texts a Unity game showed while it ran (Muarrib's plugin [miss] lines, XUnity's
    auto-generated translation files): {text: where it was found}."""
    root = Path(root)
    out: dict[str, str] = {}
    log = root / "BepInEx" / "LogOutput.log"
    if log.is_file():
        for line in read(log):
            m = _MISS.search(line)
            if m:
                t = _unescape_u(m.group(1)).strip()
                if t:
                    out.setdefault(t, "MuarribTMP")
    tr = root / "BepInEx" / "Translation"
    if tr.is_dir():
        for f in tr.glob("*/Text/_AutoGeneratedTranslations*.txt"):
            for line in read(f):
                k = _xunity_key(line)
                if k and k.strip():
                    out.setdefault(k, "XUnity")
    return out


ASK_RULES = ("أنت مهندس تشخيص ألعاب. هذا سجل لعبة بعد تعريبها بمُعرّب. حدّد من السجل: آخر ملف حُمّل قبل المشكلة، "
             "وأي خطأ أو تحذير متكرر يخص الخطوط أو النصوص أو الذاكرة، وهل السبب خط مفقود أو نص غير صالح أو مورد لم "
             "يُحمّل. اقترح خطوتين عمليتين للإصلاح مع الدليل من السجل (رقم السطر أو النص الحرفي). لا تخمّن: إن لم يكن "
             "الدليل في السجل فقل ذلك صراحة.")


def ask_text(path: str, lines: list[str], info: dict, problem: str, engine: str, limit: int = 6000) -> str:
    """The message for the assistant: the rules, the problem, the important lines, the log's end."""
    keep = []
    if info.get("last_file"):
        keep.append(f"آخر ملف قبل الخطأ (سطر {info['last_file']['line']}): {info['last_file']['text']}")
    for e in info.get("exceptions", [])[:8]:
        keep.append(f"سطر {e['line']}: {e['text']}\n  " + "\n  ".join(e["after"][:3]))
    important = [f"{i + 1}: {x[:200]}" for i, (x, k) in enumerate(zip(lines, info["kinds"])) if k in ("error", "font", "muarrib")]
    tail = [f"{len(lines) - 40 + i + 1}: {x[:200]}" for i, x in enumerate(lines[-40:])]
    body = "\n".join(keep) + "\n\nأسطر الأخطاء والخطوط ومُعرّب:\n" + "\n".join(important[-80:]) + "\n\nآخر السجل:\n" + "\n".join(tail)
    head = f"{ASK_RULES}\n\nالمحرك: {engine}\nملف السجل: {path}\nالمشكلة: {problem or 'غير محددة'}\n\n"
    return head + body[: max(1000, limit - len(head))]
