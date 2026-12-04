"""Detect which engine a game folder was built with, and recommend a translation method."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

ENGINES = {
    "unreal": "Unreal Engine",
    "klei": "Klei / Unity (ملف ترجمة رسمي)",
    "langfolder": "Unity (مجلدات لغات JSON)",
    "celeste": "XNA/FNA (ملفات Dialog نصية + خطوط BMFont)",
    "unity_mono": "Unity (Mono)",
    "unity_il2cpp": "Unity (IL2CPP)",
    "rpgmaker_mvmz": "RPG Maker MV/MZ",
    "rpgmaker_old": "RPG Maker XP/VX/Ace",
    "renpy": "Ren'Py",
    "godot": "Godot",
    "gamemaker": "GameMaker",
    "unknown": "غير معروف",
}

METHODS = {
    "unreal": "استخراج ملفات .locres وترجمتها ثم حزمها في ملف مود (z_ar_P.pak)",
    "klei": "ترجمة strings_template.pot الرسمي إلى مود strings.po، مع ربط الحروف وترتيبها من مُعرّب وخط اللعبة العربي",
    "langfolder": "إضافة مجلد لغة عربية (ar) بجانب لغات اللعبة الرسمية، مع خط عربي احتياطي",
    "celeste": "إضافة لغة عربية (Arabic.txt) مع خط عربي نقطي مولّد من خطك، والتفاف الأسطر من اليمين",
    "unity_mono": "ترجمة حية: BepInEx + XUnity.AutoTranslator موصول بخادم مُعرّب المحلي",
    "unity_il2cpp": "ترجمة حية: BepInEx (نسخة IL2CPP) + XUnity.AutoTranslator موصول بخادم مُعرّب المحلي",
    "rpgmaker_mvmz": "ترجمة ملفات data/*.json مباشرة (الحوار، الخيارات، الأسماء، الأوصاف)",
    "rpgmaker_old": "أرشيف مشفّر: فكّه أولاً (RPG Maker Decrypter) ثم استخدم أداة الملفات النصية",
    "renpy": "لغة عربية جديدة بملفات الترجمة الرسمية لـ Ren'Py (tl)، مع خط Changa واتجاه من اليمين لليسار",
    "godot": "فك ملف .pck (GDRE Tools) ثم ترجم ملفات .csv بأداة الملفات النصية",
    "gamemaker": "data.win: صدّر النصوص بـ UndertaleModTool ثم استخدم أداة الملفات النصية",
    "unknown": "ابحث عن ملفات نصية (json/csv/po/txt) داخل اللعبة وترجمها بالأداة العامة",
}


@dataclass
class Detection:
    engine: str
    root: Path
    evidence: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    @property
    def engine_name(self) -> str:
        m = _module(self.engine)
        return m.NAME if m else ENGINES.get(self.engine, self.engine)

    @property
    def method(self) -> str:
        m = _module(self.engine)
        return m.METHOD if m else METHODS.get(self.engine, METHODS["unknown"])


def _module(key: str):
    """The engine module for engines registered in adapters/engines.py."""
    from ..adapters import engines
    return engines.by_key(key)


def _first(root: Path, pattern: str, limit_depth: int = 4) -> Path | None:
    for p in root.rglob(pattern):
        try:
            if len(p.relative_to(root).parts) <= limit_depth:
                return p
        except ValueError:
            continue
    return None


def detect(path: str | Path) -> Detection:
    root = Path(path)
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        raise FileNotFoundError(f"Folder not found: {root}")

    # Unreal Engine: Content/Paks with .pak or .utoc files
    pak = _first(root, "*.pak") or _first(root, "*.utoc")
    if pak and "Paks" in pak.parts:
        d = Detection("unreal", root, [f"Found {pak.relative_to(root)}"])
        d.extra["paks_dir"] = str(pak.parent)
        d.extra["iostore"] = any(pak.parent.glob("*.utoc"))
        # The project folder name is the one right above Content
        parts = pak.relative_to(root).parts
        if "Content" in parts:
            idx = parts.index("Content")
            d.extra["project"] = parts[idx - 1] if idx > 0 else root.name
        return d

    # Klei games ship an official translation template (Oxygen Not Included, ...)
    pot = list(root.glob("*_Data/StreamingAssets/strings/strings_template.pot"))
    if pot:
        d = Detection("klei", root, [f"Found {pot[0].relative_to(root)}"])
        d.extra["project"] = pot[0].parents[2].name[:-len("_Data")]
        return d

    # Unity games with StreamingAssets/Language/<lang>/*.json (Risk of Rain 2, ...)
    for lang_dir in root.glob("*_Data/StreamingAssets/Language"):
        if (lang_dir / "en").is_dir() and any((lang_dir / "en").glob("*.json")):
            d = Detection("langfolder", root, [f"Found {lang_dir.relative_to(root)}"])
            return d

    # Celeste-style Dialog/*.txt languages with BMFont fonts (XNA/FNA)
    for dialog in (root / "Content" / "Dialog", root / "Dialog"):
        eng = dialog / "English.txt"
        if eng.is_file() and (dialog / "Fonts").is_dir():
            head = eng.read_text(encoding="utf-8-sig", errors="ignore")[:4000]
            if "LANGUAGE=" in head and "BEGIN=" in head:
                d = Detection("celeste", root, [f"Found {eng.relative_to(root)}"])
                d.extra["project"] = root.name
                return d

    # Unity
    if (root / "UnityPlayer.dll").exists() or any(root.glob("*_Data")):
        data_dirs = [p for p in root.glob("*_Data") if p.is_dir()]
        il2cpp = (root / "GameAssembly.dll").exists()
        eng = "unity_il2cpp" if il2cpp else "unity_mono"
        ev = ["UnityPlayer.dll" if (root / "UnityPlayer.dll").exists() else "*_Data folder"]
        if il2cpp:
            ev.append("GameAssembly.dll (IL2CPP)")
        d = Detection(eng, root, ev)
        if data_dirs:
            d.extra["data_dir"] = str(data_dirs[0])
        d.extra["bepinex_installed"] = (root / "BepInEx").exists()
        return d

    # RPG Maker MV / MZ
    for cand in (root / "www" / "data", root / "data"):
        if (cand / "System.json").exists() and (cand / "Map001.json").exists() or (cand / "CommonEvents.json").exists():
            return Detection("rpgmaker_mvmz", root, [f"Found {cand.relative_to(root)}/System.json"],
                             {"data_dir": str(cand)})

    # Older RPG Maker
    for name in ("Game.rgss3a", "Game.rgss2a", "Game.rgssad"):
        if (root / name).exists():
            return Detection("rpgmaker_old", root, [name])

    # Ren'Py
    if (root / "renpy").is_dir() and (root / "game").is_dir():
        return Detection("renpy", root, ["renpy/ + game/ folders"])

    # Engines with their own module (adapters/engines.py)
    from ..adapters import engines
    m, extra = engines.detect(root)
    if m:
        extra = dict(extra)
        return Detection(m.KEY, root, extra.pop("evidence", [m.NAME]), extra)

    # Godot
    pck = _first(root, "*.pck", 2)
    if pck:
        return Detection("godot", root, [f"Found {pck.name}"])

    # GameMaker
    if (root / "data.win").exists():
        return Detection("gamemaker", root, ["data.win"])

    return Detection("unknown", root, ["No known engine signature found"])
