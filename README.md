<div dir="rtl">

# مُعرّب (Muarrib)

**برنامج لتعريب ألعاب الكمبيوتر على جهازك.** يكتشف محرك اللعبة تلقائياً، ويستخرج نصوصها، ويترجمها بنموذج ذكاء اصطناعي يعمل على جهازك عبر [LM Studio](https://lmstudio.ai)، ثم يعيدها إلى اللعبة مع خط عربي بحروف متصلة واتجاه من اليمين لليسار.

- **الترجمة محلية بالكامل:** لا ترسل نصوص اللعبة إلى أي خدمة على الإنترنت.
- **لا يغيّر ملفات اللعبة بلا رجعة:** يحفظ نسخة من كل ملف يعدّله، وزر «إزالة التعريب» يعيد اللعبة كما كانت.
- **يحل مشاكل العربية في الألعاب:** الحروف المنفصلة، والكلام المقلوب، والمحاذاة، والخطوط التي لا تحوي حروفاً عربية.

![اختيار لعبة](docs/screens/01_games.png)

---

## التنزيل والتشغيل (بلا تثبيت Python)

1. نزّل `Muarrib-windows.zip` من صفحة [الإصدارات (Releases)](../../releases/latest).
2. فك الضغط في أي مجلد تملك صلاحية الكتابة فيه، مثل `D:\Muarrib`. **لا تضعه داخل `Program Files`**: البرنامج يحفظ إعداداته وترجماته بجانبه.
3. شغّل `Muarrib.exe`.

**المتطلبات:**
- Windows 10 أو 11 (64-bit)، مع Microsoft Edge WebView2. يكون مثبتاً مسبقاً في أغلب الأجهزة، وإن لم يكن فنزّله من [موقع Microsoft](https://developer.microsoft.com/microsoft-edge/webview2/).
- [LM Studio](https://lmstudio.ai) مع نموذج لغوي يجيد العربية (مثل Gemma أو Qwen). البرنامج يحمّل النموذج عند الترجمة ويفرّغه بعدها.
- إن نبّه Windows SmartScreen أن البرنامج غير معروف، فاضغط «مزيد من المعلومات» ← «تشغيل على أي حال»، لأن البرنامج غير موقّع رقمياً.

---

## طريقة الاستعمال

1. **اختر اللعبة:** يعرض البرنامج ألعاب Steam المثبتة، أو اختر مجلد أي لعبة أخرى.
2. **صفحة التعريب:** يعرض محرك اللعبة وطريقة تعريبها. اختر اللهجة والخط وحجمه وجنس اللاعب، ثم اضغط «تعريب».
3. **الأسماء:** يستخرج أسماء الشخصيات والأماكن، ويقترح لها النموذج صيغة عربية تعتمدها أنت، فتبقى موحّدة في كل الترجمة.
4. **التدقيق:** راجع كل سطر وعدّله، أو اطلب من النموذج إعادة ترجمة ما تحدده بملاحظاتك، ثم «تطبيق على اللعبة».
5. **المساعد:** محادثة مع النموذج عن ترجمة اللعبة، وكل تعديل يقترحه يحتاج موافقتك.
6. **برنامج التثبيت:** يصنع مثبّتاً صغيراً لتعريبك يشاركه الآخرون، ولا يحتوي ملفات اللعبة نفسها.

| التعريب | التدقيق |
|---|---|
| ![صفحة التعريب](docs/screens/02_arabize.png) | ![صفحة التدقيق](docs/screens/03_review.png) |
| **الأسماء** | **المساعد** |
| ![صفحة الأسماء](docs/screens/04_names.png) | ![صفحة المساعد](docs/screens/05_assistant.png) |

![الإعدادات](docs/screens/06_settings.png)

---

## المحركات المدعومة

| المحرك | أمثلة جُرّبت |
|---|---|
| Unreal Engine 4/5 | The Blood of Dawnwalker |
| Unity (Mono و IL2CPP، و I2 Localization) | Neva، Cuphead |
| Ren'Py (6 و 7 و 8) | Scarlet Hollow، Tiny Bunny |
| RPG Maker MV/MZ | |
| RPG Maker XP/VX/VX Ace | Hello Charlotte |
| Godot 3/4 | Buckshot Roulette |
| Gettext (`.po`/`.mo`) | SuperTux، Battle for Wesnoth |
| TyranoBuilder / TyranoScript | Forever Time |
| Klei (Oxygen Not Included) | Oxygen Not Included |
| Risk of Rain 2 | Risk of Rain 2 |
| Celeste | Celeste |

ومحركات أخرى في الطريق: Kirikiri، Wolf RPG، SRPG Studio، GameMaker وغيرها.

---

## التشغيل من الكود

```
cd Muarrib
pip install -r requirements.txt
python -X utf8 run.py
```

- الاختبارات: `python -X utf8 -m unittest discover -s tests` من مجلد `Muarrib`.
- بناء نسخة EXE: `pip install pyinstaller` ثم `build_exe.bat` (النتيجة في `Muarrib/dist/Muarrib`).

## أدوات مرفقة في النسخة الجاهزة

- [repak](https://github.com/trumank/repak) (MIT/Apache-2.0): ملفات pak في Unreal.
- [AESDumpster](https://github.com/GHFear/AESDumpster): مفاتيح AES في Unreal.
- [uBlock Origin Lite](https://github.com/uBlockOrigin/uBOL-home) (GPL-3.0): حجب الإعلانات في متصفح البحث.
- خط [Changa](https://fonts.google.com/specimen/Changa) (SIL Open Font License).
- **ينزّلها البرنامج عند الحاجة:** [GDRE Tools](https://github.com/GDRETools/gdsdecomp) لألعاب Godot، و BepInEx و XUnity.AutoTranslator لألعاب Unity، ومتصفح Chromium عبر Playwright للبحث في الإنترنت.

</div>
