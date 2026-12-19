"""How the translation reaches each engine's game: the methods it supports, with one line each.

inject   the game's files stay as they are; Muarrib adds its own (a mod, a patch pak, a language folder, a plugin)
replace  the game's files are rewritten in their Arabic version; the originals are kept beside them first
folder   the Arabized files are also copied to a folder of their own, to share or copy by hand

Every method is undone by «إزالة التعريب» (Muarrib's user) or «إلغاء التثبيت» (the installer, for players).
"""
from __future__ import annotations

from pathlib import Path

INJECT, REPLACE, FOLDER = "inject", "replace", "folder"

LABELS = {INJECT: "حقن ملفات جديدة", REPLACE: "استبدال ملفات اللعبة", FOLDER: "ملفات في مجلد منفصل"}
LABELS_EN = {INJECT: "Inject new files", REPLACE: "Replace game files", FOLDER: "Files in a separate folder"}

# engine -> {method: (works, one line)}. A method that does not work says why.
_TABLE: dict[str, dict[str, tuple[bool, str]]] = {
    "unreal": {
        INJECT: (True, "حزمة pak جديدة في ~mods تحمّلها اللعبة بعد ملفاتها، فلا يُمس أي ملف أصلي."),
        REPLACE: (False, "ملفات pak الأصلية كبيرة وقد تكون مشفّرة؛ إعادة كتابتها خطر بلا فائدة، والحقن يعطي النتيجة نفسها."),
    },
    "klei": {
        INJECT: (True, "مود نص ومود خط في مجلد مودات اللعبة."),
        REPLACE: (False, "اللعبة تقرأ الترجمات من المودات؛ لا ملف لغة أصلي يُستبدل."),
    },
    "langfolder": {
        INJECT: (True, "مجلد لغة جديد بجانب لغات اللعبة، ومود للخط (مع تعديل صغير على ModLoader.dll بنسخة احتياطية)."),
        REPLACE: (False, "لغات اللعبة في مجلدات مستقلة، فإضافة مجلد أسلم من استبدال الإنجليزية."),
    },
    "celeste": {
        INJECT: (True, "ملف حوار جديد وخط BMFont بجانب ملفات اللغة."),
        REPLACE: (False, "اللعبة تختار ملف الحوار من قائمة اللغات، فلا داعي لاستبدال الإنجليزية."),
    },
    "rpgmaker_mvmz": {
        INJECT: (False, "RPG Maker MV/MZ يقرأ نصوصه من data/*.json فقط، فلا طريقة لإضافة لغة بجانبها."),
        REPLACE: (True, "ملفات data/*.json تُكتب بالعربية، والأصلية في data_backup_original."),
    },
    "rpgmaker_old": {
        INJECT: (False, "النصوص داخل أرشيف اللعبة (rgss3a) وبيانات Ruby؛ لا مكان لملفات إضافية."),
        REPLACE: (True, "الأرشيف يُعاد بناؤه بالنصوص العربية وسكربت المحاذاة، والخطوط تُدمج فيها الحروف؛ الأصل محفوظ .muarrib.bak."),
    },
    "renpy": {
        INJECT: (True, "لغة جديدة في game/tl/muarrib وملف إعداد للخط والاتجاه؛ لا يُعدَّل أي ملف أصلي."),
        REPLACE: (False, "تعديل ملفات .rpy/.rpyc الأصلية قد يكسر اللعبة وحفظاتها؛ لغة Ren'Py المضافة تحل محل الإنجليزية."),
    },
    "tyrano": {
        INJECT: (False, "نصوص Tyrano داخل ملفات السيناريو نفسها (وقد تكون داخل asar/exe)."),
        REPLACE: (True, "ملفات السيناريو و lang.js تُكتب بالعربية مع ملف CSS للاتجاه؛ الأصل .muarrib.bak، والأرشيف يُعاد بناؤه."),
    },
    "gettext": {
        INJECT: (True, "كتالوج عربي (ar.po/ar.mo) بجانب لغات اللعبة، ويختار اللاعب العربية من قائمتها."),
        REPLACE: (False, "اللعبة تدعم لغات متعددة، فإضافة العربية أسلم من استبدال لغة."),
    },
    "godot": {
        INJECT: (False, "مفاتيح ملفات اللغة في Godot مُجزّأة ولا تُعرف، فلا تُضاف لغة جديدة."),
        REPLACE: (True, "العربية مكان نصوص English داخل حزمة pck (أو exe)، والخطوط تُدمج فيها الحروف؛ الأصل .muarrib.bak."),
    },
    "switch": {
        INJECT: (True, "مود LayeredFS في مجلد muarrib_mod (ويُنسخ لمجلد مودات المحاكي)، والعربية مكان الإنجليزية؛ لا يُلمس أي ملف من romfs."),
        REPLACE: (False, "ملفات اللعبة مستخرجة من نسختك وتبقى كما هي؛ المحاكي يقرأ المود فوقها."),
    },
    "n3ds": {
        INJECT: (True, "مود LayeredFS في مجلد muarrib_mod (ويُنسخ لمجلد مودات Citra/Azahar)، والعربية مكان الإنجليزية؛ لا يُلمس أي ملف من romfs."),
        REPLACE: (False, "ملفات اللعبة مستخرجة من نسختك وتبقى كما هي؛ المحاكي يقرأ المود فوقها."),
    },
    "wiiu": {
        INJECT: (True, "حزمة Cemu (graphic pack) في muarrib_mod وتُنسخ لمجلد graphicPacks؛ لا يُلمس أي ملف من اللعبة."),
        REPLACE: (False, "Cemu يقرأ الحزمة فوق ملفات اللعبة، فلا داعي لتعديلها."),
    },
    "wii": {
        INJECT: (False, "Dolphin يشغّل القرص المستخرج كما هو، فلا مكان لملفات إضافية."),
        REPLACE: (True, "ملفات النصوص داخل القرص المستخرج تُكتب بالعربية؛ الأصل .muarrib.bak."),
    },
    "nds": {
        INJECT: (False, "النصوص داخل ملف الـ ROM نفسه."),
        REPLACE: (True, "نسخة معرّبة من الـ ROM بجانبه وباتش BPS للمشاركة؛ الـ ROM الأصلي لا يُمس."),
    },
    "disc": {
        INJECT: (False, "النصوص داخل صورة القرص نفسها."),
        REPLACE: (True, "نسخة معرّبة من صورة القرص بجانبها (مع ملف cue) وباتش BPS للمشاركة؛ الصورة الأصلية لا تُمس."),
    },
    "textfiles": {
        INJECT: (False, "محرك غير معروف: لا طريقة معروفة لإضافة لغة."),
        REPLACE: (True, "الملفات المختارة تُكتب بالعربية، والأصلية .muarrib.bak. قد لا تظهر الحروف إن كان خط اللعبة بلا عربية."),
    },
}

_UNITY_INJECT = "BepInEx و XUnity (تُنزّل تلقائياً) وإضافة مُعرّب للخط والاتجاه؛ النصوص تُترجم أثناء اللعب من الذاكرة عبر «خادم الترجمة»."
_FOLDER = (True, "بعد التطبيق تُنسخ الملفات المعرّبة (المضافة والمستبدلة) إلى مجلد خارج اللعبة بنفس ترتيبها، للمشاركة أو النسخ اليدوي.")


def _unity(root: Path | None) -> dict[str, tuple[bool, str]]:
    table = None
    if root is not None:
        try:
            from ..adapters import cuphead, i2loc
            table = "cuphead" if cuphead.is_cuphead(root) else ("i2" if i2loc.find(root) else None)
        except Exception:  # noqa: BLE001 - detection only
            table = None
    if table:
        where = "LocalizationAsset" if table == "cuphead" else "جدول I2Languages"
        return {INJECT: (True, _UNITY_INJECT),
                REPLACE: (True, f"النصوص تُكتب بالعربية داخل {where} في ملفات اللعبة (الأصل محفوظ)، مع إضافة الخط والاتجاه؛ "
                                "لا حاجة لخادم أثناء اللعب.")}
    return {INJECT: (True, _UNITY_INJECT),
            REPLACE: (False, "لم أجد جدول نصوص معروفاً في ملفات هذه اللعبة؛ نصوصها تُترجم أثناء اللعب فقط.")}


def for_engine(engine: str, root: Path | None = None) -> list[dict]:
    """[{id, label, label_en, works, desc}] for inject, replace and folder."""
    if engine.startswith("unity"):
        table = _unity(root)
    else:
        table = _TABLE.get(engine) or _TABLE["textfiles"]
    out = []
    for m in (INJECT, REPLACE):
        works, desc = table.get(m, (False, "غير متاح لهذا المحرك."))
        out.append({"id": m, "label": LABELS[m], "label_en": LABELS_EN[m], "works": works, "desc": desc})
    out.append({"id": FOLDER, "label": LABELS[FOLDER], "label_en": LABELS_EN[FOLDER], "works": _FOLDER[0],
                "desc": _FOLDER[1]})
    return out


def default(engine: str, root: Path | None = None) -> str:
    """The method used when the project has not chosen one: injection where it works."""
    ms = {m["id"]: m["works"] for m in for_engine(engine, root)}
    return INJECT if ms.get(INJECT) else REPLACE


def check(engine: str, method: str, root: Path | None = None) -> tuple[bool, str]:
    """Whether `method` works for this engine, and the line that says why not."""
    for m in for_engine(engine, root):
        if m["id"] == method:
            return m["works"], m["desc"]
    return False, "طريقة غير معروفة"
