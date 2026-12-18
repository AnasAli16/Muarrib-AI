"""Muarrib Arabization installer: the program players run.

Muarrib builds it once into MuarribSetup.exe (PyInstaller) and makes each game's installer by
appending a zip payload to that exe (zipfile reads archives with data in front of them).
See muarrib/core/packager.py for the payload layout.

Install: check the game version (SHA-256 of files to patch), back up every file it will touch
into <game>/_muarrib_backup, then add files and apply patches.
Uninstall: put the backups back and delete the added files.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import filedialog, ttk

BACKUP_DIR = "_muarrib_backup"
STATE = "installed.json"


# ---------------------------------------------------------------------------- payload
def payload_path() -> Path:
    if len(sys.argv) > 1 and sys.argv[1].endswith(".zip"):  # for testing: setup_app.py payload.zip
        return Path(sys.argv[1])
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__)


def open_payload() -> zipfile.ZipFile:
    return zipfile.ZipFile(payload_path())


# ---------------------------------------------------------------------------- folders
def documents_dir() -> Path:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
    except Exception:
        return Path.home() / "Documents"


def steam_libraries() -> list[Path]:
    roots: list[Path] = []
    try:
        import winreg
        for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            roots.append(Path(winreg.QueryValueEx(k, name)[0]))
                        except OSError:
                            pass
            except OSError:
                pass
    except Exception:
        pass
    libs: list[Path] = []
    for r in roots:
        vdf = r / "steamapps" / "libraryfolders.vdf"
        libs.append(r)
        if vdf.is_file():
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
    # common spots on other drives
    for drive in "CDEFGHIJ":
        for sub in ("SteamLibrary", "Steam", r"Program Files (x86)\Steam", "Games"):
            libs.append(Path(f"{drive}:\\") / sub)
    seen, out = set(), []
    for l in libs:
        k = str(l).lower()
        if k not in seen:
            seen.add(k)
            out.append(l)
    return out


def find_game(hints: dict) -> Path | None:
    folder, marker = hints.get("steam_folder", ""), hints.get("marker", "")
    for lib in steam_libraries():
        for base in (lib / "steamapps" / "common", lib):
            g = base / folder
            if folder and g.is_dir() and (not marker or (g / marker).exists()):
                return g
    return None


def resolve(root: str, game: Path) -> Path:
    return documents_dir() if root == "documents" else game


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------- install
def install(game: Path, log) -> None:
    import bsdiff4
    z = open_payload()
    m = json.loads(z.read("manifest.json"))
    bdir = game / BACKUP_DIR
    if (bdir / STATE).exists():
        raise RuntimeError("التعريب مثبت مسبقاً. ألغِ التثبيت أولاً إن أردت إعادة تثبيته.")
    # 1) check the game version before touching anything
    for e in m["patch"]:
        target = resolve(e["root"], game) / e["path"]
        if not target.is_file():
            raise RuntimeError(f"ملف اللعبة غير موجود: {e['path']}\nتأكد من اختيار مجلد اللعبة الصحيح.")
        if sha(target) != e["from"]:
            raise RuntimeError(f"نسخة اللعبة مختلفة عن النسخة التي صُنع لها التعريب:\n{e['path']}\n"
                               "حدّث اللعبة أو تحقق من سلامة ملفاتها في Steam ثم أعد المحاولة.")
    state = {"title": m.get("title", ""), "added": [], "backups": []}
    bdir.mkdir(exist_ok=True)

    def backup(root: str, rel: str):
        src = resolve(root, game) / rel
        if src.is_file():
            dst = bdir / root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            state["backups"].append({"root": root, "path": rel})
            return True
        return False

    # 2) patches
    for i, e in enumerate(m["patch"], 1):
        log(f"تعديل ملف ({i}/{len(m['patch'])}): {e['path']}")
        target = resolve(e["root"], game) / e["path"]
        backup(e["root"], e["path"])
        new = bsdiff4.patch(target.read_bytes(), z.read(f"patch/{e['root']}/{e['path']}.bsdiff"))
        target.write_bytes(new)
    # 3) added files
    for i, e in enumerate(m["add"], 1):
        if i % 20 == 0 or i == len(m["add"]):
            log(f"نسخ الملفات ({i}/{len(m['add'])})")
        target = resolve(e["root"], game) / e["path"]
        if not backup(e["root"], e["path"]):
            state["added"].append({"root": e["root"], "path": e["path"]})
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(z.read(f"add/{e['root']}/{e['path']}"))
    (bdir / STATE).write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    log("تم تثبيت التعريب ✓")


def installed_state(game: Path, m: dict) -> str:
    """"" not installed; "ok" installed and the game's files are as the Arabization left them;
    "updated" installed, but the game updated (or Steam repaired its files) since."""
    if not (game / BACKUP_DIR / STATE).exists():
        return ""
    for e in m.get("patch", []):
        target = resolve(e["root"], game) / e["path"]
        if target.is_file() and e.get("to") and sha(target) != e["to"]:
            return "updated"
    return "ok"


def parse_credits(m: dict) -> list[tuple[str, str]]:
    return [(c.get("role", ""), c.get("names", "")) for c in m.get("credits", []) if c.get("names")]


def uninstall(game: Path, log) -> None:
    bdir = game / BACKUP_DIR
    sf = bdir / STATE
    if not sf.exists():
        raise RuntimeError("لا يوجد تعريب مثبت بهذا البرنامج في هذا المجلد.")
    state = json.loads(sf.read_text(encoding="utf-8"))
    for e in state["added"]:
        p = resolve(e["root"], game) / e["path"]
        if p.is_file():
            p.unlink()
        # remove folders the Arabization created, if now empty
        d = p.parent
        stop = resolve(e["root"], game)
        while d != stop and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    for e in state["backups"]:
        src = bdir / e["root"] / e["path"]
        dst = resolve(e["root"], game) / e["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    shutil.rmtree(bdir)
    log("أُلغي تثبيت التعريب وعادت اللعبة كما كانت ✓")


# ---------------------------------------------------------------------------- UI
def msg(title: str, text: str, error: bool = False) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, (0x10 if error else 0x40) | 0x80000 | 0x100000)
    except Exception:
        print(text)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        try:
            self.m = json.loads(open_payload().read("manifest.json"))
        except Exception:
            msg("مُعرّب", "هذا البرنامج لا يحتوي على ملفات تعريب.", True)
            raise SystemExit(1)
        title = self.m.get("title") or "تعريب"
        self.title(title)
        self.geometry("620x380")
        self.resizable(False, False)
        self.configure(bg="#14161c")
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TFrame", background="#14161c")
        st.configure("TLabel", background="#14161c", foreground="#e8e8ee", font=("Segoe UI", 11))
        st.configure("H.TLabel", font=("Segoe UI", 18, "bold"), foreground="#ffffff")
        st.configure("S.TLabel", foreground="#9aa0ad", font=("Segoe UI", 10))
        st.configure("TButton", font=("Segoe UI", 11, "bold"), padding=10)
        st.configure("Go.TButton", background="#2f7d4f", foreground="white")
        st.map("Go.TButton", background=[("active", "#38935d")])
        st.configure("TEntry", fieldbackground="#20232c", foreground="#e8e8ee")

        f = ttk.Frame(self, padding=22)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=title, style="H.TLabel", anchor="e").pack(fill="x")
        sub = "صُنع بواسطة مُعرّب" + (f" — {self.m['author']}" if self.m.get("author") else "")
        if self.m.get("version") or self.m.get("built"):
            sub += "   ·   " + "  ".join(x for x in (f"الإصدار {self.m['version']}" if self.m.get("version") else "",
                                                     self.m.get("built", "")) if x)
        ttk.Label(f, text=sub, style="S.TLabel", anchor="e").pack(fill="x", pady=(2, 14))
        if self.m.get("notes"):
            ttk.Label(f, text=self.m["notes"], anchor="e", justify="right", wraplength=570).pack(fill="x", pady=(0, 10))
        ttk.Label(f, text="مجلد اللعبة", anchor="e").pack(fill="x")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=4)
        found = find_game(self.m.get("game", {}))
        self.path = tk.StringVar(value=str(found) if found else "")
        ttk.Button(row, text="…", width=3, command=self.browse).pack(side="left")
        ttk.Entry(row, textvariable=self.path, font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True, padx=6)
        self.status = ttk.Label(f, text="" if found else "لم أجد اللعبة تلقائياً، اختر مجلدها.",
                                style="S.TLabel", anchor="e", justify="right", wraplength=570)
        self.status.pack(fill="x", pady=8)
        self.bar = ttk.Progressbar(f, mode="indeterminate")  # shown only while working
        btns = ttk.Frame(f)
        btns.pack(fill="x", side="bottom")
        self.b_install = ttk.Button(btns, text="تثبيت التعريب", style="Go.TButton", command=lambda: self.run(install))
        self.b_install.pack(side="right")
        self.b_remove = ttk.Button(btns, text="إلغاء التثبيت", command=lambda: self.run(uninstall))
        self.b_remove.pack(side="right", padx=8)
        if parse_credits(self.m):
            ttk.Button(btns, text="شكر وتقدير", command=self.show_credits).pack(side="left")
        self.refresh_state()

    def browse(self):
        d = filedialog.askdirectory()
        if d:
            self.path.set(d)
            self.refresh_state()

    def refresh_state(self):
        g = Path(self.path.get()) if self.path.get() else None
        st = installed_state(g, self.m) if g and g.is_dir() else ""
        if st == "ok":
            self.status.config(text="التعريب مثبت في هذه اللعبة.")
        elif st == "updated":
            self.status.config(text="تحدّثت اللعبة (أو أصلح Steam ملفاتها) بعد تثبيت التعريب، فبعضه لم يعد يعمل. "
                                    "ألغِ التثبيت ثم ثبّت نسخة التعريب التي تناسب إصدار اللعبة الجديد.")

    def show_credits(self):
        w = tk.Toplevel(self)
        w.title("شكر وتقدير")
        w.configure(bg="#14161c")
        w.resizable(False, False)
        f = ttk.Frame(w, padding=22)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="شكر وتقدير", style="H.TLabel", anchor="center").pack(fill="x", pady=(0, 12))
        for role, names in parse_credits(self.m):
            if role:
                ttk.Label(f, text=role, style="S.TLabel", anchor="center").pack(fill="x", pady=(8, 0))
            ttk.Label(f, text=names, anchor="center", justify="center", wraplength=460).pack(fill="x")
        ttk.Button(f, text="إغلاق", command=w.destroy).pack(pady=(16, 0))

    def log(self, text: str):
        self.after(0, lambda: self.status.config(text=text))

    def run(self, fn):
        g = Path(self.path.get().strip())
        if not g.is_dir():
            msg(self.title(), "اختر مجلد اللعبة أولاً.", True)
            return
        self.b_install.state(["disabled"])
        self.b_remove.state(["disabled"])
        self.bar.pack(fill="x", pady=4, before=self.status)
        self.bar.start(12)

        def work():
            try:
                fn(g, self.log)
                done, err = True, None
            except Exception as e:
                done, err = False, str(e)

            def finish():
                self.bar.stop()
                self.bar.pack_forget()
                self.b_install.state(["!disabled"])
                self.b_remove.state(["!disabled"])
                if err:
                    self.status.config(text="")
                    msg(self.title(), err, True)
                elif fn is install and parse_credits(self.m):
                    self.show_credits()  # thanks to the team once it is installed
            self.after(0, finish)
        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
