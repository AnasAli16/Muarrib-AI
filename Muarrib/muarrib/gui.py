"""Muarrib desktop interface (tkinter, ships with Python)."""
from __future__ import annotations

import json
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from . import rtlbox as messagebox
from .adapters import celeste, cuphead, klei, langfolder, rpgmaker, textfiles, unity, unity_fonts, unity_setup, unreal
from .core import arabic, lmstudio
from .core.cache import TranslationCache
from .core.detector import detect
from .core.translator import TASHKEEL, Settings, Translator

APP_DIR = Path(__file__).resolve().parents[1]
SETTINGS_FILE = APP_DIR / "settings.json"
WORK_DIR = APP_DIR / "work"

PROVIDER_LABELS = {
    "local": "LM Studio على جهازك (مجاني، بدون إنترنت)",
    "google": "Google (مجاني، جودة أقل)",
    "claude": "Claude (أعلى جودة، مدفوع)",
}
# Text processing each engine needs: Unreal shapes Arabic itself (HarfBuzz); most others don't
ENGINE_MODE = {"unreal": "none", "klei": "full", "langfolder": "rtl", "celeste": "full_rtl",
               "unity_mono": "rtl", "unity_il2cpp": "rtl"}  # Unity: the MuarribTMP plugin lays lines out right-to-left  # Klei's own Arabic mode is buggy, so Muarrib shapes it
FONTS_DIR = APP_DIR / "fonts"
DIALECT_LABELS = {"msa": "فصحى", "gulf": "خليجي", "egyptian": "مصري", "levantine": "شامي"}


def _one_line(text: str, limit: int = 160) -> str:
    """Tree rows hold one line: show line breaks as ⏎ and cut very long texts."""
    t = text.replace("\r", "").replace("\n", " ⏎ ")
    return t if len(t) <= limit else t[:limit] + "…"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(d: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("مُعرّب - تعريب الألعاب")
        self.geometry("980x700")
        self.minsize(820, 560)
        self.cfg = load_settings()
        self.detection = None
        self.server: unity.TranslationServer | None = None
        self._stop = threading.Event()
        self._q: queue.Queue = queue.Queue()

        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        self.option_add("*Font", ("Segoe UI", 10))
        style.configure("Big.TButton", font=("Segoe UI", 11, "bold"), padding=8)
        # Rows tall enough for the font at any screen scaling (the default clips text on HiDPI)
        from tkinter import font as tkfont
        line = tkfont.Font(family="Segoe UI", size=10).metrics("linespace")
        style.configure("Treeview", rowheight=int(line * 1.5), font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        self._rows: dict[str, tuple[str, str]] = {}  # tree item -> full (source, translation)

        self._build()
        self.after(100, self._drain)

    # ------------------------------------------------------------------ layout
    def _build(self):
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="مجلد اللعبة:").pack(side="right")
        self.game_var = tk.StringVar(value=self.cfg.get("last_game", ""))
        ttk.Entry(top, textvariable=self.game_var, justify="left").pack(side="right", fill="x", expand=True, padx=6)
        ttk.Button(top, text="استعراض…", command=self._browse).pack(side="right")
        ttk.Button(top, text="فحص اللعبة", command=self._detect).pack(side="right", padx=6)

        self.info = ttk.Label(self, text="اختر مجلد اللعبة ثم اضغط «فحص اللعبة»", padding=(10, 0),
                              anchor="e", justify="right", wraplength=900)
        self.info.pack(fill="x")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=8)
        self.nb = nb
        self._tab_translate(nb)
        self._tab_review(nb)
        self._tab_settings(nb)

        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x")
        self.log_box = tk.Text(bottom, height=9, wrap="word", font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=False, pady=(6, 0))
        self.log_box.tag_configure("rtl", justify="right")

    def _tab_translate(self, nb):
        f = ttk.Frame(nb, padding=12)
        nb.add(f, text="  التعريب  ")
        self.method_lbl = ttk.Label(f, text="", anchor="e", justify="right", wraplength=880,
                                    font=("Segoe UI", 11))
        self.method_lbl.pack(fill="x", pady=(0, 10))

        # Unreal options
        self.ue_frame = ttk.LabelFrame(f, text="خيارات Unreal Engine", padding=8)
        self.aes_var = tk.StringVar(value=self.cfg.get("aes_key", ""))
        self.extracted_var = tk.StringVar()
        self.pakver_var = tk.StringVar(value=self.cfg.get("pak_version", ""))
        self.font_dir_var = tk.StringVar(value=self.cfg.get("font_dir", str(FONTS_DIR)))
        self.reextract_var = tk.BooleanVar(value=False)
        r = self._row(self.ue_frame, "مفتاح AES (إن كانت مشفرة):", self.aes_var)
        ttk.Button(r, text="استخراج تلقائي", command=self._find_aes).pack(side="right")
        self._row(self.ue_frame, "مجلد مستخرج مسبقاً (اختياري):", self.extracted_var, browse_dir=True)
        self._row(self.ue_frame, "إصدار pak لـ repak (مثل V11، اختياري):", self.pakver_var)
        ub = ttk.Frame(self.ue_frame)
        ub.pack(fill="x", pady=4)
        ttk.Checkbutton(ub, text="إعادة استخراج النصوص (بعد تحديث اللعبة)", variable=self.reextract_var).pack(side="right")

        # Unity options
        self.unity_frame = ttk.LabelFrame(f, text="خيارات Unity", padding=8)
        self.pkg_var = tk.StringVar(value=self.cfg.get("bepinex_zip", ""))
        self.font_var = tk.StringVar(value=self.cfg.get("unity_font", "Muarrib Arabic"))
        self._row(self.unity_frame, "حزمة BepInEx+XUnity (اختياري، تُنزّل تلقائياً):", self.pkg_var, browse_file=True)
        self._row(self.unity_frame, "خط بديل يدعم العربية:", self.font_var)
        ub = ttk.Frame(self.unity_frame)
        ub.pack(fill="x", pady=4)
        ttk.Button(ub, text="تثبيت تلقائي في اللعبة", command=self._unity_install).pack(side="right")
        self.server_btn = ttk.Button(ub, text="تشغيل خادم الترجمة", command=self._toggle_server)
        self.server_btn.pack(side="right", padx=6)

        # Text files
        self.text_frame = ttk.LabelFrame(f, text="ملفات نصية (أي محرك)", padding=8)
        self.file_var = tk.StringVar()
        self.inplace_var = tk.BooleanVar(value=False)
        self._row(self.text_frame, "الملف:", self.file_var, browse_file=True)
        ttk.Checkbutton(self.text_frame, text="استبدال الملف الأصلي (مع نسخة .bak)",
                        variable=self.inplace_var).pack(anchor="e")
        ttk.Button(self.text_frame, text="ابحث عن ملفات نصية في اللعبة", command=self._scan).pack(anchor="e", pady=4)

        ex = ttk.Frame(f)
        ex.pack(fill="x", side="bottom", pady=(6, 0))
        self.export_var = tk.BooleanVar(value=self.cfg.get("export_only", False))
        self.export_dir_var = tk.StringVar(value=self.cfg.get("export_dir", str(APP_DIR / "output")))
        ttk.Checkbutton(ex, text="تصدير فقط (لا تثبّت في اللعبة) إلى:", variable=self.export_var).pack(side="right")
        ttk.Entry(ex, textvariable=self.export_dir_var).pack(side="right", fill="x", expand=True, padx=6)
        ttk.Button(ex, text="…", width=3,
                   command=lambda: self.export_dir_var.set(filedialog.askdirectory() or self.export_dir_var.get())).pack(side="right")
        bar = ttk.Frame(f)
        bar.pack(fill="x", side="bottom", pady=(10, 0))
        self.go_btn = ttk.Button(bar, text="ابدأ التعريب", style="Big.TButton", command=self._start)
        self.go_btn.pack(side="right")
        ttk.Button(bar, text="إيقاف", command=self._stop.set).pack(side="right", padx=6)
        ttk.Button(bar, text="ترجم ملفاً نصياً", command=self._start_textfile).pack(side="left")
        ttk.Button(bar, text="إزالة التعريب من اللعبة", command=self._remove_mod).pack(side="left", padx=6)
        ttk.Button(bar, text="إعادة البناء بدون ترجمة", command=lambda: self._start(cache_only=True)).pack(side="left")

    def _tab_review(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text="  مراجعة الترجمات  ")
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Button(bar, text="تحديث", command=self._load_review).pack(side="right")
        self.search_var = tk.StringVar()
        ttk.Entry(bar, textvariable=self.search_var).pack(side="right", fill="x", expand=True, padx=6)
        ttk.Label(bar, text="بحث:").pack(side="right")
        ttk.Button(bar, text="حذف المحدد (لإعادة ترجمته)", command=self._delete_selected).pack(side="left")
        self.tree = ttk.Treeview(f, columns=("src", "ar"), show="headings")
        self.tree.heading("src", text="النص الأصلي")
        self.tree.heading("ar", text="الترجمة (انقر مرتين للتعديل)")
        self.tree.column("src", width=420)
        self.tree.column("ar", width=420, anchor="e")
        self.tree.pack(fill="both", expand=True, pady=6)
        self.tree.bind("<Double-1>", self._edit_row)
        self.review_count = ttk.Label(f, text="")
        self.review_count.pack(anchor="e")

    def _tab_settings(self, nb):
        f = ttk.Frame(nb, padding=12)
        nb.add(f, text="  الإعدادات  ")
        self.provider_var = tk.StringVar(value=PROVIDER_LABELS.get(self.cfg.get("provider"), PROVIDER_LABELS["local"]))
        self.local_url_var = tk.StringVar(value=self.cfg.get("local_url", "http://localhost:1234/v1"))
        self.dialect_var = tk.StringVar(value=DIALECT_LABELS[self.cfg.get("dialect", "msa")])
        self.tashkeel_var = tk.StringVar(value=TASHKEEL[self.cfg.get("tashkeel", "keep")])
        self.mode_var = tk.StringVar(value=arabic.MODES[self.cfg.get("mode", "full")])
        self.src_var = tk.StringVar(value=self.cfg.get("source_lang", "en"))
        self.key_var = tk.StringVar(value=self.cfg.get("api_key", ""))
        self._combo(f, "مزود الترجمة:", self.provider_var, list(PROVIDER_LABELS.values()))
        self._combo(f, "اللهجة:", self.dialect_var, list(DIALECT_LABELS.values()))
        self._combo(f, "التشكيل:", self.tashkeel_var, list(TASHKEEL.values()))
        self._combo(f, "معالجة النص العربي:", self.mode_var, list(arabic.MODES.values()))
        self._row(f, "لغة اللعبة الأصلية (رمز):", self.src_var)
        self._row(f, "مجلد الخط العربي (ttf/otf):", self.font_dir_var, browse_dir=True)
        lm = ttk.LabelFrame(f, text="LM Studio (الترجمة على جهازك)", padding=8)
        lm.pack(fill="x", pady=8)
        self._row(lm, "عنوان الخادم:", self.local_url_var)
        self.model_var = tk.StringVar(value=self.cfg.get("local_model", ""))
        r = ttk.Frame(lm)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text="النموذج:", width=44, anchor="e").pack(side="right")
        self.model_box = ttk.Combobox(r, textvariable=self.model_var, state="readonly")
        self.model_box.pack(side="right", fill="x", expand=True, padx=6)
        lb = ttk.Frame(lm)
        lb.pack(fill="x", pady=4)
        ttk.Button(lb, text="فحص الاتصال", command=self._lm_refresh).pack(side="right")
        ttk.Button(lb, text="تشغيل الخادم وتحميل النموذج", command=self._lm_prepare_bg).pack(side="right", padx=6)
        ttk.Button(lb, text="تنزيل النموذج الموصى به", command=self._lm_download).pack(side="right")
        self.lm_status = ttk.Label(lm, text="", anchor="e", justify="right", wraplength=860)
        self.lm_status.pack(fill="x")
        self._row(f, "مفتاح Claude API (أو اتركه فارغاً لاستخدام ANTHROPIC_API_KEY):", self.key_var, show="•")
        ttk.Label(f, text="قاموس المصطلحات (سطر لكل مصطلح:  English = عربي)", anchor="e").pack(fill="x", pady=(10, 2))
        self.gloss_txt = tk.Text(f, height=8, wrap="none")
        self.gloss_txt.pack(fill="both", expand=True)
        self.gloss_txt.insert("1.0", self.cfg.get("glossary_text", ""))
        ttk.Button(f, text="حفظ الإعدادات", command=self._save).pack(anchor="e", pady=8)
        self.after(300, self._lm_refresh)

    def _row(self, parent, label, var, browse_dir=False, browse_file=False, show=None) -> ttk.Frame:
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text=label, width=44, anchor="e").pack(side="right")
        ttk.Entry(r, textvariable=var, show=show or "").pack(side="right", fill="x", expand=True, padx=6)
        if browse_dir:
            ttk.Button(r, text="…", width=3,
                       command=lambda: var.set(filedialog.askdirectory() or var.get())).pack(side="right")
        if browse_file:
            ttk.Button(r, text="…", width=3,
                       command=lambda: var.set(filedialog.askopenfilename() or var.get())).pack(side="right")
        return r

    def _combo(self, parent, label, var, values):
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text=label, width=44, anchor="e").pack(side="right")
        ttk.Combobox(r, textvariable=var, values=values, state="readonly").pack(side="right", fill="x", expand=True, padx=6)

    # ------------------------------------------------------------------ helpers
    def log(self, msg: str):
        self._q.put(("log", msg))

    def _progress(self, done, total):
        self._q.put(("progress", (done, total)))

    def _drain(self):
        try:
            while True:
                kind, val = self._q.get_nowait()
                if kind == "log":
                    self.log_box.insert("end", val + "\n", "rtl" if arabic.has_arabic(val) else ())
                    self.log_box.see("end")
                elif kind == "progress":
                    d, t = val
                    self.progress["maximum"] = max(t, 1)
                    self.progress["value"] = d
                elif kind == "aes":
                    self.aes_var.set(val)
                    save_settings(self._gather())
                elif kind == "lm":
                    self._lm_show(*val)
                elif kind == "done":
                    self.go_btn.state(["!disabled"])
                    self._load_review()
        except queue.Empty:
            pass
        self.after(100, self._drain)

    def _key(self, label_map, label):
        return next(k for k, v in label_map.items() if v == label)

    def _gather(self) -> dict:
        gloss = {}
        for line in self.gloss_txt.get("1.0", "end").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() and v.strip():
                    gloss[k.strip()] = v.strip()
        return {
            **self.cfg,
            "last_game": self.game_var.get(),
            "provider": self._key(PROVIDER_LABELS, self.provider_var.get()),
            "dialect": self._key(DIALECT_LABELS, self.dialect_var.get()),
            "tashkeel": self._key(TASHKEEL, self.tashkeel_var.get()),
            "mode": self._key(arabic.MODES, self.mode_var.get()),
            "source_lang": self.src_var.get().strip() or "en",
            "api_key": self.key_var.get().strip(),
            "local_url": self.local_url_var.get().strip(),
            "glossary_text": self.gloss_txt.get("1.0", "end").rstrip(),
            "glossary": gloss,
            "aes_key": self.aes_var.get().strip(),
            "pak_version": self.pakver_var.get().strip(),
            "bepinex_zip": self.pkg_var.get().strip(),
            "unity_font": self.font_var.get().strip(),
            "font_dir": self.font_dir_var.get().strip(),
            "local_model": self.model_var.get().strip(),
            "export_only": self.export_var.get(),
            "export_dir": self.export_dir_var.get().strip(),
        }

    def _save(self):
        self.cfg = self._gather()
        save_settings(self.cfg)
        self.log("تم حفظ الإعدادات")

    def _game_name(self) -> str:
        # Unreal games are keyed by project name, so the cache survives a folder rename
        d = self.detection
        if d and Path(self.game_var.get()) == d.root and d.extra.get("project"):
            return d.extra["project"]
        return Path(self.game_var.get()).name or "default"

    def _translator(self) -> Translator:
        c = self._gather()
        if c["local_url"]:
            os.environ["MUARRIB_LOCAL_URL"] = c["local_url"]
        if c["local_model"]:
            os.environ["MUARRIB_LOCAL_MODEL"] = c["local_model"]
        if c["api_key"]:
            os.environ["ANTHROPIC_API_KEY"] = c["api_key"]
        # Per-game glossary (work/<game>/glossary.json), with the Settings tab's entries on top
        gloss = {}
        gfile = WORK_DIR / self._game_name() / "glossary.json"
        if gfile.exists():
            try:
                gloss = json.loads(gfile.read_text(encoding="utf-8"))
                self.log(f"قاموس اللعبة: {len(gloss)} مصطلح")
            except Exception as e:
                self.log(f"تعذر قراءة {gfile.name}: {e}")
        gloss.update(c["glossary"])
        s = Settings(game_name=self._game_name(), provider=c["provider"], dialect=c["dialect"],
                     source_lang=c["source_lang"], glossary=gloss, tashkeel=c["tashkeel"])
        return Translator(s, log=self.log)

    def _bg(self, fn):
        self._stop.clear()
        self.go_btn.state(["disabled"])

        def runner():
            try:
                fn()
            except Exception as e:
                self.log(f"خطأ: {e}")
            finally:
                self._q.put(("done", None))

        threading.Thread(target=runner, daemon=True).start()

    # ------------------------------------------------------------------ actions
    def _browse(self):
        d = filedialog.askdirectory()
        if d:
            self.game_var.set(d)
            self._detect()

    def _detect(self):
        try:
            self.detection = detect(self.game_var.get())
        except Exception as e:
            messagebox.showerror("مُعرّب", str(e))
            return
        d = self.detection
        self.info.config(text=f"المحرك: {d.engine_name}   |   الدليل: {', '.join(d.evidence)}")
        self.method_lbl.config(text=f"الطريقة المقترحة: {d.method}")
        for fr in (self.ue_frame, self.unity_frame, self.text_frame):
            fr.pack_forget()
        if d.engine == "unreal":
            self.ue_frame.pack(fill="x", pady=4)
            if d.extra.get("iostore"):
                self.log("اللعبة تستخدم IoStore (utoc/ucas). سنحزم ملف pak عادياً يحتوي locres وهذا يعمل في أغلب الألعاب.")
        elif d.engine.startswith("unity"):
            self.unity_frame.pack(fill="x", pady=4)
            kind = unity_setup.detect(d.root)
            self.log(f"نوع اللعبة: Unity {kind.label}. زر «تثبيت تلقائي» ينزّل BepInEx و XUnity المناسبين ويثبتهما.")
        self.text_frame.pack(fill="x", pady=4)
        mode = ENGINE_MODE.get(d.engine, "full")
        self.mode_var.set(arabic.MODES[mode])
        self.log(f"معالجة النص العربي المناسبة لهذا المحرك: {arabic.MODES[mode]}")
        self.cfg["last_game"] = self.game_var.get()
        save_settings(self._gather())
        self._load_review()

    def _start(self, cache_only: bool = False):
        if not self.detection:
            self._detect()
            if not self.detection:
                return
        d = self.detection
        c = self._gather()
        save_settings(c)
        tr = self._translator()
        work = WORK_DIR / self._game_name()

        needs_model = c["provider"] == "local" and not cache_only
        export = None
        if c["export_only"]:
            export = Path(c["export_dir"] or APP_DIR / "output") / self._game_name()
            export.mkdir(parents=True, exist_ok=True)
            self.log(f"تصدير فقط إلى: {export} (اللعبة لن تُعدّل)")

        if d.engine == "unreal":
            ext = Path(self.extracted_var.get()) if self.extracted_var.get().strip() else None
            paks = Path(d.extra["paks_dir"])

            def job():
                aes = c["aes_key"]
                game_paks = [p for p in paks.rglob("*.pak") if "~mods" not in p.parts]
                if not aes and game_paks and unreal.pak_needs_key(
                        unreal.find_tool("repak.exe"), max(game_paks, key=lambda p: p.stat().st_size)):
                    aes = unreal.find_aes_key(d.root, paks, self.log)
                    if aes is None:
                        raise RuntimeError("لم أجد مفتاح AES يفتح ملفات اللعبة. ابحث عنه وأدخله يدوياً.")
                    self._q.put(("aes", aes))
                if needs_model:
                    self._lm_prepare()
                unreal.run(d.root, paks, work, tr, c["mode"], aes or None, ext, c["source_lang"],
                           c["pak_version"] or None, self.log, self._progress, self._stop.is_set,
                           font_dir=Path(c["font_dir"]) if c["font_dir"] else None,
                           cache_only=cache_only, reextract=self.reextract_var.get(), export_dir=export)
                if export:
                    os.startfile(export)
                self.log("انتهى. شغّل اللعبة واختر الإنجليزية لغةً للنص.")
            self._bg(job)
        elif d.engine == "klei":
            def job():
                if needs_model:
                    self._lm_prepare()
                klei.run(d.root, tr, c["mode"], self.log, self._progress, self._stop.is_set, cache_only,
                         Path(c["font_dir"]) if c["font_dir"] else None, export)
                if export:
                    os.startfile(export)
            self._bg(job)
        elif d.engine == "langfolder":
            def job():
                if needs_model:
                    self._lm_prepare()
                langfolder.run(d.root, tr, c["mode"], self.log, self._progress, self._stop.is_set,
                               cache_only, export, Path(c["font_dir"]) if c["font_dir"] else None)
                if export:
                    os.startfile(export)
            self._bg(job)
        elif d.engine == "celeste":
            def job():
                if needs_model:
                    self._lm_prepare()
                celeste.run(d.root, tr, c["mode"], self.log, self._progress, self._stop.is_set,
                            cache_only, export, Path(c["font_dir"]) if c["font_dir"] else None)
                if export:
                    os.startfile(export)
            self._bg(job)
        elif d.engine == "rpgmaker_mvmz":
            self._bg(lambda: rpgmaker.run(Path(d.extra["data_dir"]), tr, c["mode"], self.log,
                                          self._progress, self._stop.is_set))
        elif d.engine.startswith("unity") and cuphead.is_cuphead(d.root):
            def job():
                if needs_model:
                    self._lm_prepare()
                if not (d.root / "BepInEx").exists():
                    unity_setup.auto_install(d.root, WORK_DIR / "_downloads", unity.install_package,
                                             self.log, self._progress)
                    unity.configure_xunity(d.root, font=c["unity_font"], source_lang=c["source_lang"], log=self.log)
                cuphead.run(d.root, tr, c["mode"], self.log, self._progress, self._stop.is_set, cache_only)
                self.log("تم. شغّل اللعبة مباشرة، لا حاجة لخادم الترجمة.")
            self._bg(job)
        elif d.engine.startswith("unity"):
            messagebox.showinfo("مُعرّب", "في ألعاب Unity: اضغط «تثبيت تلقائي في اللعبة» ثم شغّل خادم الترجمة، وبعدها شغّل اللعبة. "
                                          "الترجمة تحدث أثناء اللعب.")
        else:
            messagebox.showinfo("مُعرّب", "لهذا المحرك: استخدم «ابحث عن ملفات نصية» ثم «ترجم ملفاً نصياً».")

    def _start_textfile(self):
        p = self.file_var.get().strip()
        if not p or not Path(p).is_file():
            messagebox.showwarning("مُعرّب", "اختر ملفاً نصياً أولاً")
            return
        c = self._gather()
        tr = self._translator()
        self._bg(lambda: textfiles.translate_file(Path(p), tr, c["mode"], self.inplace_var.get(), None,
                                                  self.log, self._progress, self._stop.is_set))

    def _scan(self):
        root = Path(self.game_var.get())
        if not root.is_dir():
            return
        files = textfiles.scan(root)
        self.log(f"وُجد {len(files)} ملف نصي محتمل:")
        for p in files[:60]:
            self.log(f"  {p.relative_to(root)}  ({p.stat().st_size // 1024} KB)")
        if files:
            self.file_var.set(str(files[0]))

    def _unity_install(self):
        root = Path(self.game_var.get())
        c = self._gather()
        save_settings(c)

        def job():
            if c["bepinex_zip"]:
                unity.install_package(root, Path(c["bepinex_zip"]), self.log)
                kind = unity_setup.detect(root)
            else:
                kind = unity_setup.auto_install(root, WORK_DIR / "_downloads", unity.install_package,
                                                self.log, self._progress)
            unity.configure_xunity(root, font=c["unity_font"], source_lang=c["source_lang"], log=self.log)
            if not kind.il2cpp:
                unity.install_tmp_plugin(root, self.log)
                unity_fonts.patch(root, log=self.log)
            if kind.il2cpp:
                self.log("أول تشغيل للعبة IL2CPP مع BepInEx 6 يأخذ عدة دقائق (يجهّز ملفاته مرة واحدة).")
            self.log("تم. شغّل خادم الترجمة ثم شغّل اللعبة.")

        self._bg(job)

    def _toggle_server(self):
        if self.server:
            self.server.stop()
            self.server = None
            self.server_btn.config(text="تشغيل خادم الترجمة")
            return
        c = self._gather()
        try:
            self.server = unity.TranslationServer(self._translator(), c["mode"], log=self.log)
            self.server.start()
            self.server_btn.config(text="إيقاف خادم الترجمة")
        except OSError as e:
            self.log(f"تعذر تشغيل الخادم: {e}")
            self.server = None

    # ------------------------------------------------------------------ Unreal extras
    def _find_aes(self):
        d = self.detection
        if not d or d.engine != "unreal":
            messagebox.showinfo("مُعرّب", "افحص لعبة Unreal أولاً")
            return

        def job():
            k = unreal.find_aes_key(d.root, Path(d.extra["paks_dir"]), self.log)
            if k is None:
                self.log("لم يفتح أي مفتاح ملفات اللعبة. ابحث عن المفتاح على الإنترنت وأدخله يدوياً.")
            else:
                self._q.put(("aes", k))
        self._bg(job)

    def _remove_mod(self):
        d = self.detection
        if not d or d.engine not in ("unreal", "klei", "langfolder", "celeste"):
            return
        if d.engine == "celeste":
            dlg = celeste.find_dialog(d.root)
            path = dlg / celeste.FILE_NAME if dlg else Path("-")
        elif d.engine == "langfolder":
            root = langfolder.find_language_root(d.root)
            path = root / langfolder.LANG if root else Path("-")
        else:
            path = unreal.mod_path(Path(d.extra["paks_dir"])) if d.engine == "unreal" else klei.mod_dir(d.root)
        if not path.exists():
            messagebox.showinfo("مُعرّب", "لا يوجد تعريب مثبت في هذه اللعبة")
            return
        if messagebox.askyesno("مُعرّب", f"حذف ملف التعريب؟\n{path}\n\nالترجمات تبقى محفوظة ويمكن إعادة البناء لاحقاً."):
            if d.engine == "unreal":
                unreal.remove_mod(Path(d.extra["paks_dir"]))
            elif d.engine == "langfolder":
                langfolder.remove(d.root)
            elif d.engine == "celeste":
                celeste.remove(d.root)
            else:
                klei.remove_mod(d.root)
            self.log("أُزيل التعريب. اللعبة عادت للإنجليزية.")

    # ------------------------------------------------------------------ LM Studio
    def _lm_refresh(self):
        def job():
            try:
                models = lmstudio.downloaded()
                up = lmstudio.server_ok(self.local_url_var.get() or "http://localhost:1234/v1")
                active = lmstudio.loaded() if up else []
                self._q.put(("lm", (models, up, active, None)))
            except Exception as e:
                self._q.put(("lm", ([], False, [], str(e))))
        threading.Thread(target=job, daemon=True).start()

    def _lm_show(self, models, up, active, err):
        if err:
            self.lm_status.config(text=f"⚠ {err}")
            return
        keys = [m["key"] for m in models]
        self.model_box["values"] = keys
        rec, _, desc = lmstudio.recommend(lmstudio.gpu_memory_gb())
        if self.model_var.get() not in keys:
            self.model_var.set(rec if rec in keys else (keys[0] if keys else ""))
        state = "الخادم يعمل ✓" if up else "الخادم متوقف (سيُشغَّل تلقائياً عند بدء التعريب)"
        loaded_txt = f"المحمّل الآن: {', '.join(active)}" if active else "لا يوجد نموذج محمّل"
        hint = "" if rec in keys else f"   |   الموصى به لجهازك: {desc} (اضغط «تنزيل النموذج الموصى به»)"
        self.lm_status.config(text=f"{state}   |   {loaded_txt}{hint}")

    def _lm_prepare(self):
        """Make sure the server runs and the chosen model is loaded (called from a worker thread)."""
        url = self.local_url_var.get() or "http://localhost:1234/v1"
        if not lmstudio.server_ok(url):
            self.log("تشغيل خادم LM Studio…")
            lmstudio.start_server()
        model = self.model_var.get()
        if not model:
            models = [m["key"] for m in lmstudio.downloaded()]
            if not models:
                raise RuntimeError("لا يوجد نموذج في LM Studio. اضغط «تنزيل النموذج الموصى به» في الإعدادات.")
            model = models[0]
        if model not in lmstudio.loaded():
            self.log(f"تحميل النموذج {model} إلى كرت الشاشة (دقيقة تقريباً)…")
            lmstudio.load(model)
        os.environ["MUARRIB_LOCAL_MODEL"] = model
        self.log(f"LM Studio جاهز: {model}")
        self._lm_refresh()

    def _lm_prepare_bg(self):
        self._bg(self._lm_prepare)

    def _lm_download(self):
        key, catalog, desc = lmstudio.recommend(lmstudio.gpu_memory_gb())
        if key in [m["key"] for m in lmstudio.downloaded()]:
            messagebox.showinfo("مُعرّب", f"النموذج الموصى به موجود مسبقاً: {desc}")
            return
        if not messagebox.askyesno("مُعرّب", f"تنزيل {desc}؟ الحجم عدة غيغابايت."):
            return

        def job():
            self.log(f"تنزيل {catalog}…")
            proc = lmstudio.download(catalog)
            for line in proc.stdout:
                t = line.decode("utf-8", errors="replace").strip()
                if t and ("%" in t or "Download" in t or "rror" in t):
                    self.log(t[-120:])
            if proc.wait() != 0:
                raise RuntimeError("فشل التنزيل")
            self.log("اكتمل التنزيل")
            self.model_var.set(key)
            self._lm_refresh()
        self._bg(job)

    # ------------------------------------------------------------------ review
    def _load_review(self):
        self.tree.delete(*self.tree.get_children())
        self._rows.clear()
        cache = TranslationCache(self._game_name())
        q = self.search_var.get().strip().lower()
        rows = cache.all()
        shown = 0
        for src, ar in rows:
            if q and q not in src.lower() and q not in ar:
                continue
            item = self.tree.insert("", "end", values=(_one_line(src), _one_line(ar)))
            self._rows[item] = (src, ar)
            shown += 1
            if shown >= 3000:
                break
        self.review_count.config(text=f"المعروض {shown} من {len(rows)}")

    def _edit_row(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        src, ar = self._rows[item]
        win = tk.Toplevel(self)
        win.title("تعديل الترجمة")
        ttk.Label(win, text=src, wraplength=500, padding=8).pack()
        e = tk.Text(win, height=5, width=70)
        e.insert("1.0", ar)
        e.pack(padx=8)

        def ok():
            new = e.get("1.0", "end").rstrip("\n")
            TranslationCache(self._game_name()).put_many({src: new})
            self.tree.item(item, values=(_one_line(src), _one_line(new)))
            self._rows[item] = (src, new)
            win.destroy()

        ttk.Button(win, text="حفظ", command=ok).pack(pady=8)

    def _delete_selected(self):
        cache = TranslationCache(self._game_name())
        for item in self.tree.selection():
            cache.delete(self._rows.pop(item)[0])
            self.tree.delete(item)


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
