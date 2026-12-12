# خطة برمجة «مُعرّب» (لـ Claude Code)

هذا الملف هو المرجع الذي يعمل منه Claude لبناء النسخة الجديدة. يُقرأ مع `CLAUDE.md` (قواعد المشروع وما تعلمناه من كل محرك)
ومع `docs/ui-brief.md` (شكل الواجهة). كل مرحلة تنتهي باختبارات ناجحة و commit.

## 0. قواعد العمل
- **الأصل لا يُمس:** `E:\Muarrib AI\Muarrib` يبقى كما هو. كل العمل في `E:\Muarrib AI\Muarrib2`.
- **اسم البرنامج «مُعرّب» (Muarrib) فقط** في النافذة والواجهة والمثبّت والملفات؛ `Muarrib2` اسم المجلد وحده، ليبقى بعيداً عن الأصل.
- **الترجمة السحابية مسموحة** في النسخة الجديدة (قرار المستخدم 2026-12-12). LM Studio يبقى المحرك الافتراضي.
  Claude Code نفسه لا يكتب ترجمات عربية للعبة: الصياغة العربية تأتي من المحرك الذي يختاره المستخدم أو من المستخدم.
- **لا تكسر ما يعمل:** كل محرك ألعاب معتمد (القسم 1) يجب أن يكتب نفس الملفات بعد التحويل للمشاريع. اختبارات `tests/` الحالية كلها تبقى ناجحة.
- **مكتبات جديدة أو أدوات تُنزّل:** تُذكر للمستخدم قبل التثبيت.
- **الواجهة:** تُبنى حسب تصميم المصمم حين يصل. قبل وصوله يُبنى المنطق (الخدمة والوحدات والاختبارات) وواجهة بسيطة وظيفية
  بالمتغيرات CSS نفسها، ثم يُطبَّق التصميم في المرحلة 10.
- اكتب كود Python/C# بأداة Write/Edit لا heredoc. شغّل `python -X utf8 -m unittest discover -s tests` بعد كل تعديل.
- Git: commit بعد كل مهمة مكتملة بالمؤلف `Muarrib <muarrib@localhost>` (`git -c user.name=Muarrib -c user.email=muarrib@localhost commit`).

---

## 1. الميزات الموجودة (تُنقل كما هي وتعمل داخل المشاريع)

### محركات الألعاب (`muarrib/adapters`)
| المحرك | الملفات | ملاحظة النقل |
|---|---|---|
| Unreal | `unreal.py`, `locres.py` | فك pak، locres، `~mods/z_ar_P.pak`، مفتاح AES تلقائي |
| Klei (ONI) | `klei.py` + `mods_src/ONIArabicFont` | مود نص + خط، `RtlWrap.cs` |
| langfolder (RoR2) | `langfolder.py` + `mods_src/RoR2ArabicFont` | تعديلات IL على ModLoader.dll |
| Celeste | `celeste.py` | حوار + BMFont |
| RPG Maker MV/MZ | `rpgmaker.py` | `data/*.json` |
| RPG Maker XP/VX/Ace | `rpgmaker_old.py`, `rgss.py`, `rmarshal.py`, `rgss_rtl.rb` | أرشيف RGSSAD، Marshal في مكانه، سكربت «Muarrib RTL» |
| Unity Mono/IL2CPP | `unity.py`, `unity_setup.py`, `unity_fonts.py` | BepInEx + XUnity + MuarribTMP، خادم ترجمة حي |
| Unity + I2 | `i2loc.py` | جدول I2Languages |
| Cuphead | `cuphead.py` | LocalizationAsset |
| Ren'Py 6/7/8 | `renpy.py`, `renpy_files.py` | لغة `muarrib`، معرّفات `.rpyc`، `compute_translates` |
| Tyrano | `tyrano.py`, `asar.py` | `.ks` + `lang.js`، asar/zip/nw |
| Gettext | `gettext_po.py`, `core/pofile.py` | `.po/.mo`، العربية الرسمية |
| Godot 3/4 | `godot.py`, `godot_pck.py`, `godot_res.py` | pck مستقلة أو داخل exe، GDRE Tools |
| ملفات نصية عامة | `textfiles.py` | json/csv/po/kv لأي لعبة غير مدعومة |

### الوحدات الأساسية (`muarrib/core`)
- `detector.py` كشف المحرك · `steam.py` ألعاب Steam وصورها.
- `arabic.py` أوضاع `none/full/rtl/full_rtl/shape/full_base` · `textfilter.py` فصل النص عن الكود.
- `fontmerge.py` (`merge_arabic`، `scale_glyphs`، `_fix_final_yeh`) · `tmpfont.py` أطلس TMP · `bmfont.py` · `osfont.py`.
- خط وحجم لكل لعبة (`game_fonts`, `game_font_sizes`).
- `translator.py`: الدفعات، حماية الرموز، اللهجة، التشكيل، جنس اللاعب، السياق (4 أسطر سابقة)، المتكلم، القاموس `glossary_for`.
- `cache.py` ذاكرة SQLite + `line_order`.
- `names.py` صفحة الأسماء (بيانات اللعبة + الكلمات المتكررة + الإنترنت).
- `prompts.py` تعليمات قابلة للتعديل · `review.py` المدقق (`find_issues`, `auto_review`, `Reviewer`، بحث إنترنت).
- `imagetr.py` تعريب الصور بخمس مراحل + PhotoCraft.
- `assistant.py` المساعد بأدوات واقتراحات وملاحظات اللعبة وسجل المحادثات.
- `browser.py` متصفح Playwright + uBlock · `lmstudio.py` تحميل/تفريغ وأدوار `ROLES`.
- `integrity.py` كشف عودة الملفات الأصلية · `packager.py` مُثبّت للاعبين (bsdiff).

### أفعال الخدمة الحالية (`service.py`)
تعريب كامل، تطبيق من الذاكرة (`arabize(cache_only=True)`)، تصدير فقط، إزالة التعريب، مسح الذاكرة بأنواعها،
خادم ترجمة Unity، الخطوط والحجم، استخراج AES، الملفات النصية، المدقق (تلقائي/ملاحظاتي/كامل، إرجاع للأصل، حذف لإعادة الترجمة)،
الصور، المساعد، المُثبّت، الإعدادات وتعليمات النموذج، المتصفح.

**قاعدة النقل:** كل ما سبق يبقى يعمل؛ الذي يتغير فقط هو مصدر «اللعبة الحالية» (يصبح المشروع المفتوح) ومكان التخزين.

---

## 2. المراحل

### المرحلة 1: إنشاء النسخة
1. `robocopy "Muarrib" "Muarrib2" /E` مع استثناء: `cache chats work output Mods browser_profile browser_profile_lm dist __pycache__` والملف `settings.json`.
2. `.gitignore`: تكرار كل سطر `Muarrib/...` بصيغة `Muarrib2/...`.
3. `Muarrib2/Muarrib.bat` (= `pythonw -X utf8 run.py`)، وعنوان النافذة «مُعرّب» في `webapp.py`.
4. تحديث `CLAUDE.md`: قسم «النسخة الجديدة (Muarrib2)» يشير لهذا الملف، وتعديل قاعدة «محلي فقط» إلى أنها للأصل فقط.
- **قبول:** الاختبارات تنجح من `Muarrib2`، والبرنامج يفتح كالأصل.

### المرحلة 2: أساس الواجهة (لغتان ومظهران وترحيب)
- `web/i18n/ar.json`, `web/i18n/en.json`: كل نص ثابت بمفتاح. سمات `data-i18n`, `data-i18n-title`, `data-i18n-ph`.
  دالة `t(key, vars)` و`applyI18n()` في `app.js`، و`document.documentElement.dir/lang` يتبدّلان.
- `app.css`: كل لون ومسافة وزاوية متغير CSS في `:root[data-theme=dark]` و`:root[data-theme=light]`؛ `system` يتبع
  `matchMedia('(prefers-color-scheme: dark)')` ويستمع لتغيّره. `background_color` للنافذة في `webapp.py` حسب المظهر المحفوظ.
- إعدادات جديدة: `ui_lang`, `theme`, `onboarded` عبر `save_settings`.
- حوار الترحيب 3 خطوات (`<dialog id="welcome">`) كما في موجز التصميم 4.1، وزر «إعادة عرض الترحيب» في الإعدادات.
- رسائل الخدمة (`log`, أخطاء `_bg`): مرحلة أولى تبقى عربية؛ ثانياً تُرسل بمفتاح + متغيرات (`emit("log", key=..., vars=...)`) وتُترجم في الواجهة.
- **اختبار:** `test_i18n.py`: كل مفتاح في `ar.json` موجود في `en.json` والعكس، وكل `data-i18n` في `index.html` له مفتاح.

### المرحلة 3: المشاريع
- `core/projects.py`:
  - `PROJECTS_DIR = APP_DIR / "projects"`؛ المشروع مجلد `<id>/` فيه `project.json`، `translations.db`، `glossary.json`، `notes.txt`، `names.json`، `work/`، `chats/`.
  - `project.json`: `id, name, game_path, engine, source_lang, target_lang, created, updated, shared{sheet_id, url, auto_sync, interval, last_sync}, settings{dialect, tashkeel, player_gender, provider, font, font_size}`.
  - دوال: `create(...)`, `load(id)`, `save(p)`, `list_all()` (مع الإحصاءات من `line_status`)، `rename`, `delete` (للمجلد فقط، لا يمس اللعبة)، `export_zip(id, out)` → `.mproj`، `import_zip(path)` (معرّف جديد إن تعارض، فحص مسارات zip ضد الخروج من المجلد).
- `core/cache.py`: `TranslationCache` يقبل `path=` كاملاً إلى جانب الاسم (التوافق مع الأصل يبقى).
- `service.py`: `open_project(id)` يحل محل `open_game(path)` داخلياً (يستدعي نفس الكشف)، وكل حساب لمسار
  الذاكرة/العمل/المحادثات/الأسماء/القاموس يمر بدالة واحدة `self._pdir(...)`. إعدادات اللعبة التي كانت في `settings.json`
  (`game_fonts`, `game_font_sizes`, `player_gender`) تُقرأ من المشروع.
- **استيراد من مُعرّب الأصلي:** زر «استيراد من مُعرّب» يقرأ `Muarrib/cache/<لعبة>_cache.db` و`work/<لعبة>/` ويحوّلها لمشروع.
- إنشاء مشروع: كشف المحرك، ثم `collect` يسجّل كل النصوص في `line_order` وبحالة `untranslated`.
- لغة هدف غير العربية: `mode = "none"`، ولا دمج خطوط عربية (رسالة في الواجهة).
- **اختبار:** `test_projects.py`: إنشاء، حفظ، قائمة، إعادة تسمية، تصدير `.mproj` ثم استيراده (نفس الأسطر)، رفض zip بمسار `../`.

### المرحلة 4: المحرر وحالات الأسطر
- جدول `line_status(original_text PK, status, note, updated, by)` في نفس قاعدة المشروع.
  الحالات: `untranslated`, `translated`, `reviewed`, `copied`, `needs_review`.
  - `copied` تُحسب تلقائياً عند كل حفظ: الترجمة = الأصل بعد قص المسافات.
  - `reviewed` تقفل السطر: `Translator.translate_all` يتخطاه، والاستيراد والمزامنة لا يستبدلانه إلا بخيار صريح.
  - كل كتابة في الذاكرة (ترجمة، مدقق، مساعد، استيراد) تمر بدالة واحدة `store.set_lines(pairs, source=...)` تحدّث الحالة.
- `service.rows(query, status, regex, case, speaker, has_note, sort, offset, limit)` بناءً على `review_rows`، و`counts()` لكل حالة.
- أفعال: `set_translation(src, ar)`, `set_status(srcs, status)`, `set_note(src, text)`, `copy_source(srcs)`,
  `clear_translation(srcs)`, `translate_lines(srcs | "untranslated" | "all", provider)`، و`find_replace(find, repl, regex, scope)` بمعاينة.
- تراجع/إعادة: سجل عمليات في الذاكرة للجلسة (كل عملية = قائمة `(src, قبل, بعد, حالة قبل, حالة بعد)`).
- البحث بتطبيع عربي (أشكال الحروف، الهمزات، التشكيل) بإعادة استعمال `assistant.fold`.
- الواجهة: جدول بصفحات 200 سطر مع تحميل عند التمرير، تحرير مباشر، قائمة سياق، شريط أفعال جماعية، لوحة جانبية للسطر
  (السياق من `line_order`، مصطلحات القاموس، المتكلم في Ren'Py).
- صفحة المدقق القديمة تُدمج هنا (الجدول) وفي فحص الجودة (المقترحات).
- **اختبار:** `test_status.py`: منسوخ تلقائي، المدقق لا يُعاد ترجمته، التراجع يعيد الحالة، البحث المطبّع يجد «احمد» في «أحمد».

### المرحلة 5: الاستيراد والتصدير
- `core/exchange.py`: `read(path, fmt=None) -> Table(rows=[{src, ar, status?, note?, key?}], columns)` و`write(path, rows, fmt, columns)`.
  الصيغ: XLSX (`openpyxl`)، CSV، TSV (ترميز مكتشف، BOM للعربية في Excel)، JSON (قائمة كائنات أو `{src: ar}`)،
  PO/POT (`core/pofile.py`)، XLIFF 1.2/2.0، TMX، SRT/VTT (النص فقط، التوقيت يُحفظ).
- `preview_import(path, mapping)` يعيد: عدد المطابق، الجديد، المختلف، المدقق المتأثر. `apply_import(path, mapping, mode)`
  بأوضاع `replace_all | empty_only | keep_reviewed`.
- التصدير: الصيغة، الأعمدة، الحالات المشمولة.
- مكتبة جديدة: `openpyxl`.
- **اختبار:** `test_exchange.py`: ذهاب وإياب لكل صيغة بنصوص عربية وأسطر جديدة ورموز `{name}`، وأوضاع الدمج الثلاثة.

### المرحلة 6: محركات الترجمة
- حزمة `core/providers/`:
  - `base.py`: `class Provider` بـ `id, group (mt|local|ai), name, needs_key, free_tier, fields, defaults{batch_size, max_chars, parallel, timeout, delay}`
    و`translate_batch(texts, ctx) -> list[str|None]`، و`test()`، و`models()` حيث يمكن.
  - `registry.py`: `ALL`, `get(id)`, `configured(cfg)`.
  - `prompting.py`: بناء التعليمات من `prompts.get("translate")` + اللهجة + الجنس + القاموس + السياق + المتكلم، **مستخرج من
    `LocalLLMProvider`** ليشترك فيه كل مزوّد AI. وتحليل الرد بالأسطر المرقّمة كما يفعل المحلي الآن.
  - `mt.py`: Google (منقول من `GoogleFreeProvider`)، Lingva (عنوان قابل للتغيير)، MyMemory، Reverso (يُعلَّم «غير رسمي»)،
    LibreTranslate (عنوان + مفتاح)، DeepL Free/Pro، Microsoft Translator (مفتاح + منطقة).
  - `openai_compat.py`: صنف واحد بعنوان مسبق لكل خدمة: OpenAI، OpenRouter، Groq، Mistral، DeepSeek، xAI Grok، Kimi (Moonshot)،
    Venice، Cerebras، DeepInfra، Together، Featherless، Poe، Gemini (نقطته المتوافقة)، Ollama، LM Studio، Cursor (عنوان جسر)، مخصّص.
  - `anthropic_p.py` (مكتبة `anthropic` الموجودة، النموذج الافتراضي `claude-opus-5-5`)، `cohere_p.py` (v2 chat).
  - `local.py`: LM Studio (منقول، يبقى التحميل/التفريغ بـ `lmstudio.profile`)، Argos Translate (اختياري، تنزيل حزمة اللغة)،
    Hugging Face (NLLB / M2M-100 / OPUS-MT عبر `transformers`، اختياري).
  - Puter AI: يعمل من الصفحة (`puter.js` في WebView)؛ الخدمة ترسل الدفعة بحدث وتنتظر الرد عبر `api.puter_result(id, texts)`.
  - NinjaChat و Uncensored AI: تحقّق من وجود واجهة برمجية عامة من موقعهما الرسمي؛ إن لم توجد يظهران كـ «مخصّص» بعنوان يدخله المستخدم.
  - **كل عنوان ونقطة نهاية ونموذج افتراضي يُؤخذ من التوثيق الرسمي وقت التنفيذ**، ويُكتب الرابط تعليقاً بجانبه.
- `Translator.translate_all`: التقسيم بـ `batch_size` **و** `max_chars` معاً؛ المتوازي بـ `parallel`؛ عند 429 تدوير المفتاح التالي ثم انتظار
  تصاعدي؛ عند فشل المزوّد تجربة السلسلة الاحتياطية؛ خيار «لا تتوقف» يكمل ويعلّم الفاشل `needs_review`.
- `core/secrets.py`: تشفير المفاتيح بـ Windows DPAPI (`ctypes` → `CryptProtectData/CryptUnprotectData`) في `secrets.bin`؛ لا مفاتيح في `settings.json` ولا في السجل.
- إعدادات كل مزوّد في `settings.json` ← `providers.<id>` (بلا المفتاح)، والمزوّد الافتراضي للمشروع في `project.json`.
- المدقق والمساعد والأسماء والصور: كل منها يختار مزوّد AI (الافتراضي LM Studio). أدوات المساعد تحتاج نموذجاً يدعم tools؛ يُعلَّم ذلك في القائمة.
- الواجهة: صفحة المحركات كما في موجز التصميم 4.5 (قائمة بمجموعات + لوحة إعدادات + اختبار + سلسلة احتياطية).
- مكتبات اختيارية تُثبّت من صفحة المزوّد عند طلبها فقط: `argostranslate`، `transformers torch sentencepiece`.
- **اختبار:** `test_providers.py`: التقسيم بالعدد والأحرف، تحليل الردود المرقّمة، تدوير المفتاح عند 429، السلسلة الاحتياطية،
  طلب OpenAI-compatible ضد خادم HTTP وهمي محلي (`http.server` في خيط)، DPAPI ذهاب وإياب.

### المرحلة 7: فحص الجودة
- `core/qa.py` (يبني على `review.find_issues`): كل فحص دالة `check_x(src, ar, ctx) -> list[Issue(code, detail, span)]`.
  الفحوص: رموز/وسوم/متغيرات ناقصة أو زائدة، أرقام مختلفة، إنجليزية باقية، فارغ، منسوخ، طول زائد (نسبة)، مسافات بداية/نهاية/مزدوجة،
  ترقيم النهاية، عدد `\n`، مصطلح القاموس غير مستعمل، حروف ليست في خط اللعبة المختار (من `cmap` الخط).
- الاتساق: تجميع بالأصل المطبّع (ترجمات مختلفة)، وبالترجمة (أصول مختلفة).
- فحص AI: دفعات للمزوّد المختار عبر `Reviewer`، النتيجة اقتراحات قبول/رفض/تعديل (مسار `review_apply` الحالي).
- `service.qa_run(checks, provider=None)` مهمة خلفية، `qa_results(filter)`، `qa_ignore(ids)`، `qa_mark(ids)`، `qa_export(path, fmt)`.
- **اختبار:** `test_qa.py`: حالة موجبة وسالبة لكل فحص، والاتساق.

### المرحلة 8: المشروع المشترك (Google Sheets)
- `core/gsheets.py` بـ `google-api-python-client` + `google-auth-oauthlib`:
  - ربط الحساب: المستخدم يختار ملف OAuth client (شرح خطوة بخطوة في الدليل)، تدفق التطبيق المكتبي بالمتصفح، الرمز مشفّر بـ DPAPI.
  - `create_sheet(project)` بأعمدة `ID | Source | Translation | Status | Note | Updated | By` وصف رأس مجمّد، أو `link_sheet(url)`.
  - `sync(project)`: يسحب الصفوف، يقارن بـ `line_status.updated`، الأحدث يفوز؛ `reviewed` لا يُستبدل إلا من صاحب المشروع؛
    يدفع التعديلات المحلية بدفعات `batchUpdate`؛ يعيد ملخصاً (سُحب X، دُفع Y، تعارض Z) للسجل.
  - مزامنة تلقائية اختيارية كل N دقيقة بمؤقت في الخدمة (تتوقف أثناء مهمة أخرى).
- منطق الدمج في دالة نقية `merge(local_rows, remote_rows, owner)` منفصلة عن الشبكة.
- **اختبار:** `test_gsheets.py`: `merge` بكل الحالات (جديد محلي، جديد بعيد، تعارض، مدقق محمي) بلا شبكة.

### المرحلة 9: الدليل وشرح الأدوات
- صفحة «الدليل» من `web/guide/{ar,en}/*.md` (تُعرض بمحوّل Markdown صغير في `app.js`)، قسم لكل صفحة + ربط Google Sheets + إضافة مفتاح لكل نوع مزوّد.
- زر «؟» في رأس كل صفحة يفتح قسمها، و`title` لكل زر أداة من ملفات i18n.

### المرحلة 10: تطبيق التصميم
- حين يصل التصميم: تحويل التوكنز إلى متغيرات CSS، مكوّنات (أزرار، حقول، منسدلة بحث، تبويبات، حوارات، Toast، قائمة سياق، Skeleton)
  كأصناف CSS قابلة لإعادة الاستعمال، وأيقونات SVG في `web/icons/` بدل الإيموجي.
- مراجعة كل الصفحات بالاتجاهين والمظهرين.

### المرحلة 11: البناء والتوزيع
- تحديث `muarrib.spec` و`build_exe.bat` للنسخة الجديدة (المكتبات الجديدة، `web/i18n`، `web/guide`، `web/icons`).
- `README.md` للنسخة الجديدة بلقطات جديدة.

---

## 3. التحقق الشامل (بعد المراحل)
1. الاختبارات كلها: `python -X utf8 -m unittest discover -s tests` من `Muarrib2`.
2. تشغيل البرنامج ومعاينته: حذف `onboarded` لرؤية الترحيب، تبديل اللغة (اتجاه الصفحة) والمظهر.
3. لكل لعبة معتمدة في `CLAUDE.md` (Dawnwalker، ONI، RoR2، Celeste، Hello Charlotte، SuperTux، Neva، Buckshot Roulette):
   «استيراد من مُعرّب» ثم «تطبيق على اللعبة» من الذاكرة، ومقارنة الملفات الناتجة بما يكتبه الأصل (نفس البايتات أو نفس النصوص).
   **المستخدم يجرّب داخل اللعبة**؛ Claude لا يفتح اللعبة ولا يتحكم بها، ويطلب إغلاقها قبل الكتابة.
4. ترجمة 20 سطراً بـ LM Studio وبمزوّد سحابي يضع المستخدم مفتاحه، والتأكد من الحالات والرموز المحمية.
5. تصدير XLSX، تعديله في Excel، استيراده بوضع `keep_reviewed`.
6. فحص الجودة على مشروع فيه أخطاء معروفة.
7. مشروع مشترك: جدول جديد، تعديل من حساب آخر، مزامنة.

## 4. ترتيب الأولوية إن ضاق الوقت
المرحلة 1 ← 3 ← 4 ← 6 (LM Studio + OpenAI-compatible + Google + DeepL أولاً) ← 5 ← 2 ← 7 ← 9 ← 8 ← بقية المزوّدات ← 10 ← 11.
