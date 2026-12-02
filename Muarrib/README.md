# مُعرّب — أداة تعريب الألعاب

أداة تكشف محرك اللعبة تلقائياً وتختار طريقة التعريب المناسبة له.

## التشغيل
```
pip install -r requirements.txt
python run.py
```

## المحركات المدعومة
| المحرك | الطريقة |
|---|---|
| Unreal Engine 4/5 | فك `.pak` ← ترجمة `.locres` ← حزم `~mods/z_ar_P.pak` |
| Unity (Mono / IL2CPP) | BepInEx + XUnity.AutoTranslator موصول بخادم مُعرّب المحلي (ترجمة حية) |
| RPG Maker MV/MZ | ترجمة `data/*.json` مباشرة مع نسخة احتياطية |
| أي محرك آخر | ملفات JSON / CSV / PO / INI / TXT بعد استخراجها |

## أدوات خارجية (ضعها في مجلد `tools/`)
- `repak.exe` — لفك وحزم ملفات pak في Unreal: https://github.com/trumank/repak
- أو `UnrealPak.exe` كبديل للحزم
- لألعاب Unity: ملف zip يحتوي BepInEx + XUnity.AutoTranslator بالنسخة المناسبة للعبة

## معالجة النص العربي
- **بدون**: للمحركات التي تدعم العربية بنفسها (Unreal الحديثة غالباً)
- **ربط + قلب**: لـ Unity و RPG Maker وأغلب المحركات القديمة

## ملاحظات
- الترجمات تُحفظ في `cache/<اسم اللعبة>_cache.db` ويمكن مراجعتها وتعديلها من تبويب «مراجعة الترجمات».
- يُحفظ مفتاح Claude API في `settings.json` كنص عادي، فلا تشارك هذا الملف مع أحد.
