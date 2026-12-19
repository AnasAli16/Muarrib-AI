# مُعرّب (Muarrib): تعليمات لأي محادثة جديدة

مُعرّب برنامج المستخدم لتعريب الألعاب على جهازه، في `E:\Muarrib AI\Muarrib`
(النسخة القديمة في `E:\GAMEAR\Muarrib` متروكة، لا تُستعمل ولا تُعدَّل).
**البرنامج هو المنتج، وكل لعبة اختبار له.** كل مشكلة تظهر في لعبة تُحلّ في كود مُعرّب نفسه
(بشكل عام يفيد الألعاب القادمة)، لا بتعديل يدوي لملفات تلك اللعبة فقط.

## النسخة الجديدة (Muarrib2)
- في `E:\Muarrib AI\Muarrib2` تُبنى النسخة الجديدة حسب `docs/dev-plan.md` (المراحل) و`docs/ui-brief.md` (الواجهة)،
  ومثالا الشكل في `docs/مثال لواجهة البرنامج 1.html` و`2.html` (يُنقل الشكل إلى CSS محلي، بلا Tailwind CDN ولا خطوط من الإنترنت).
- اسم البرنامج «مُعرّب» فقط؛ `Muarrib2` اسم المجلد. الأصل `Muarrib` لا يُمس.
- الترجمة السحابية مسموحة في Muarrib2 فقط (2026-12-12)؛ LM Studio الافتراضي، و Claude لا يكتب ترجمات اللعبة.
- محركات الترجمة في `muarrib/core/providers/` (`registry.ALL`)، والمفاتيح مشفّرة بـ DPAPI في `Muarrib2/secrets.bin` (`core/secrets.py`)،
  لا في `settings.json`. المحرك لكل مشروع (`project.settings.provider`) أو الافتراضي (`provider`)، والسلسلة الاحتياطية `fallback`.
- الاستيراد والتصدير `core/exchange.py` (xlsx/csv/json/po/xliff/tmx/srt…)، والمشروع المشترك `core/gsheets.py`: الطريقة السهلة
  كود Apps Script (`gsheets_script.gs`) يلصقه صاحب المشروع في جدوله، والفريق يلصق «رابط الفريق» (رابط Web app + `#` + رمز)؛
  والمتقدمة ملف OAuth client من المستخدم. الروابط والرموز مشفّرة؛
  حجز الأسطر بأرقام عمود # في ورقة `Claims` (كود الجدول v2): المقفل لا يغيّره إلا صاحب الحجز وصاحب المشروع؛ `merge` دالة نقية: الأحدث يفوز، والمدقق لا يغيّره إلا صاحب المشروع).
- الاختبارات: `python -X utf8 -m unittest discover -s tests` من `Muarrib2`.
- **لغة الهدف** (`core/langs.py`): اسم اللغة لتعليمات النموذج (`{lang}` في `prompts.py`)، وكتابتها لفحص الجودة (`find_issues(..., lang)`)،
  واتجاهها: العرض يُعالج للغات اليمين لليسار فقط، ودمج الحروف العربية (`merge_arabic`) للغات بحروف عربية فقط. `langs.current()`
  (يضبطه `_use_project`) تقرؤه المحركات لمجلد اللغة (Gettext، مجلد اللغة، XUnity) وإعداد Ren'Py و CSS Tyrano.
  اللهجة والتشكيل للعربية فقط. رموز اللغات لكل محرك آلي في `mt.py` (`TGT`/`TARGETS`).
  **ملفات المستودع بنهايات أسطر مختلطة:** اكتب بـ `newline=''` أو أعد نهاية الملف الأصلية بعد التعديل من Python.
- **صفحة «الخط والعرض»** (`web/pages/display.js`، `core/display.py`): كل إعداد يبدأ بافتراضي المحرك، والمشروع يحفظ ما غيّره فقط
  (`settings.display`؛ الخط والحجم في `font`/`font_size` كما كانا). `display.set_current()` (من `_display_sync`) يعطي الخيارات لـ
  `arabic.prepare` (حماية الأكواد + أنماط المستخدم، التقسيم بالحروف أو بالبكسل، الفاصل، المسافة الصلبة) و`fontmerge.merge_arabic`
  (لكل خط لعبة: إضافة/استبدال/خطنا كاملاً/تركه، الرفع، ارتفاع السطر) و`tmpfont` (الرفع). `text_mode` يتغلب على `ENGINE_MODE` وتخمين
  Gettext/Godot (`Ctx.fixed_mode`). وسم الحجم المخصص (`{pct}`/`{scale}`) يقرؤه شريط الحجم وفحص الرموز. فحص «أعرض من إطار النص» (`wide`)
  حين يُحدد أقصى عرض وحجم خط اللعبة. محرر الحروف `glyph_tweaks` ({حرف: x/y/adv بنسبة من الـ em}) في `fontmerge._tweak_glyphs`
  و`tmpfont.build` و`bmfont.build`؛ `needed_only` يقصر الدمج والأطلس على حروف الترجمات (`_needed_chars`). إعدادات الاتجاه
  تُكتب لإضافة MuarribTMP في `BepInEx/config/muarrib.tmp.arabic.cfg` (`unity.write_display_config`، الإضافة تقرؤها بـ `Config.Bind`).
  **محركات العكس** (`core/flip.py`): `muarrib` (خوارزمية Unicode، كما كان) و`studio` (عكس كلاسيكي: الكلمات اللاتينية والأرقام والأكواد
  كتل، الأقواس حول العربية تنعكس، تحقق ذاتي واسترجاع `restore`) و`v4` (الكلمات اللاتينية المتتالية معاً، الكود الذي فيه عربي نص)
  و`v22` (القديم البسيط). ليست مطابقة بايتاً ببايت لأداة ArabiFlip (لا نملكها). وخيارات: أكواد نصية، تجميد الأكواد (كل مقطع يُعكس
  وحده)، ترتيب فقط، الكود = أحرف ثابتة، حرف المسافة الصلبة، خط قياس من الجهاز، إعدادات جاهزة (`PRESETS`).
  **إعدادات بأسماء للأسطر**: `profiles` + `line_profiles` {الأصل: الاسم}؛ `_line_settings` يحوّلها لـ `_by_text` {الترجمة: الخيارات}
  فيأخذها `arabic.prepare` بالنص الذي يصله. الترجمة في الجدول لا تتغير.
- **سجل اللعبة** (`core/gamelog.py`، `web/pages/gamelog.js`): أماكن السجلات لكل محرك (Unity من `app.info` إلى LocalLow، BepInEx،
  Unreal `Saved/Logs`، Godot `app_userdata`، Wesnoth، وملفات السجل في مجلد اللعبة) والمحاكيات الثمانية مع طريقة التفعيل، وملفات يضيفها
  المستخدم (`settings.log_files`). التصنيف: أخطاء/خطوط/مُعرّب/تحذيرات، آخر ملف قبل أول خطأ، الاستثناءات، والجديد مقارنة بمرجع
  محفوظ قبل التعريب (`work/<اللعبة>/logs/baseline.log`، الأسطر تُقارن بلا أوقات وأرقام). «اسأل المساعد» يرسل نصاً مختصراً (≤6000 حرف).
- **المرحلة 15:** `cache.line_history` (كل تغيير: القديم، الجديد، المصدر، الوقت؛ `history()`، وبطاقة في لوحة السطر بمقارنة كلمات)،
  دليل الأسلوب `settings.style` (`prompting.style_rules` في الترجمة والمدقق، وفحص `digits`)، مقارنة المحركات `compare_providers`
  والترجمة العكسية `back_translate` (بذاكرة مؤقتة `_one_off` فلا يُمس المشروع)، تقدير التكلفة `core/estimate.py` (الأسعار يكتبها
  المستخدم `settings.prices`، السرعة تُقاس `settings.speeds`)، النص الوهمي `core/pseudo.py` (`arabize(pseudo=True)`)، النصوص الثابتة
  `gamelog.seen_texts` + `cache.append_order`، والذاكرة المشتركة `settings.memory_from` (`_memory_fill` قبل الترجمة، المصدر «memory»).
- **المرحلة 16:** الصور لكل محرك `core/gameimages.py` (`source_for`: Loose، RpgMakerMV بمفتاح System.json، RenpySource يكتب فوق
  الأرشيف ويسجّل في `muarrib_images.json`، GodotSource تُكتب داخل `godot.run`، UnitySource بأسماء `ملف~id~اسم.png`)؛ `_images_module`
  يلفّها بواجهة Tyrano. الخطوط السائبة `core/loosefonts.py` (`LOOSE_FONT_ENGINES`)، كتالوج Unity `core/unitycatalog.py`، `locres.merge`،
  و`core/safety.py` (نسخ الحفظ مرة لكل مشروع `settings.saves_backup`، ومضاد الغش في معلومات اللعبة).
- **المرحلة 17:** `_game_update` في `project_scan` (`core/gameupdate.py`، تقرير `settings.last_update`)، التعديل الحي `live_set`/`_live_push`
  (Ren'Py `renpy.set_live` يكتب `muarrib_live.rpy` بوضع المطوّر، لا يُشحن ويُحذف قبل بناء المُثبّت؛ Unity `unity.write_translations`)،
  المُثبّت (`version`, `built`, `credits` في manifest، و`installed_state` في `installer/setup_app.py`؛ القالب يُبنى بـ `tools/build_installer.bat`)،
  وتقرير الفريق `team_report` (`cache.by_author`؛ مزامنة الجدول تكتب المصدر `sheets:<الاسم>`).
- **المرحلة 18 (السويتش):** `adapters/switch.py` على romfs مستخرج (لا فك تشفير): MSBT (`core/msbt.py`) داخل SARC/Yaz0/zstd
  (`core/nintendo.py`، قواميس `ZsDic.pack.zs`)، العربية مكان نصوص USen/EUen بوضع `full`، وخطوط BFFNT (`core/bffnt.py`، من أداة
  المستخدم `bffnt_arabic.py`). الإخراج مود `muarrib_mod/romfs` ويُنسخ لـ `%APPDATA%/Ryujinx/mods/contents/<id>` و`<yuzu…>/load/<id>`.
  بقية نينتندو بنفس الأساس (`core/ninwalk.py` + `adapters/layeredfs.py`): `n3ds` و`wiiu` (مود/حزمة Cemu)، `wii` (Wii/GC: القرص المستخرج
  يُعدَّل في مكانه)، `nds` (نسخة «(Arabic).nds» + باتش BPS، والـ ROM الأصلي لا يُمس؛ المُثبّت يشحن الباتش فقط، لا اللعبة).
  نسخ الملفات لمجلدات المحاكيات ملفاً ملفاً، والإزالة تحذف ما نسخه فقط.
  **NSP/XCI:** مُعرّب لا يفك التشفير (قاعدة)؛ مجلد الـ NSP يُقرأ من استخراج المحاكي (yuzu وأخواته: Dump RomFS ← `dump/<id>/romfs`،
  أو Ryujinx Extract Data ← romfs في مجلد اللعبة). خطوط Wii و3DS `core/ctrfont.py` (أوراق جديدة، أوراق اللعبة لا تُمس).
  خطوط BFTTF/BFOTF (`core/bfttf.py`: XOR بمفتاح = أول كلمة ^ 0x7F9A0218) تُدمج فيها العربية بـ fontmerge؛ خطوط اللغات الأخرى، وخطوط الرموز (أقل من 20 حرفاً لاتينياً: Symbol، External) تُترك؛ خط العناوين VDL-LogoG (22KB، الحروف الكبيرة فقط) يُدمج.
  البحث يقرأ مجلدات النصوص والخطوط أولاً (Mals, Message, Font…)، والعامة (UI, System…) فقط إن لم توجد نصوص.
  جدول أحجام الموارد (`core/restbl.py`: RESTBL/RSTB) يُكبَّر مدخل كل ملف كبر بالتعريب ويُكتب في المود. الحروف المركّبة تُفك (`bfttf._flatten`).
  **«ملاءمة»** لكل خط في «الخط والعرض» (`settings.display.font_fit`، `display.font_fit`، `fontmerge.vertical_fit`): الحروف العربية تصغر (حتى 60%)
  وترتفع لتبقى بين أعمق حرف لاتيني ورأس الحروف الكبيرة، لخط يقص صندوقه النقاط. الخطوط داخل الأرشيفات تظهر بـ `list_fonts`.
  **TOTK:** عناوين الأماكن بخط `Nin-ZeldaGlyphs-v2-Deco/Plain` (لا Raglan): «ملاءمة» لهما فقط فتكتمل النقاط، وباقي النصوص بحجمها
  (معتمد من المستخدم 2026-12-19). لمعرفة خط نص في لعبة: الأقواس في «(نص تجريبي)» تأتي من خط اللعبة، فشكلها يدل على الخط.
  **Tears of the Kingdom** (dump من yuzu): 40244 نصاً في 1510 ملف MSBT (USen و EUen)، و4 خطوط BFOTF؛ المود في `load/0100F2C0115B6000/Muarrib Arabic`،
  بُني بنص تجريبي في كل سطر، و**يظهر في اللعبة صحيحاً** (2026-12-19: الحروف متصلة والترتيب والأقواس سليمة) بعد إصلاح جدول RESTBL
  (الخط كبر عن مدخله فانهارت اللعبة عند التشغيل). الخطوط المدموجة TrueType داخل ملفات bfotf وتعمل. القوائم والأزرار والحوار والعناوين الكبيرة كلها تظهر بالعربية.
- **سوني** (`adapters/disc.py`): صورة القرص (.bin+.cue لـ PS1، .iso لـ PS2، .iso/.cso لـ PSP) لا تُمس؛ نسخة «(Arabic)» بجانبها (مع cue)
  وباتش BPS (`bps.make_from_ranges`). `core/iso9660.py` يكتب قطاعات PS1 الخام بـ EDC/ECC. النصوص الآن من ملفات النصوص المقروءة داخل القرص فقط؛
  أغلب ألعاب PS1/PS2 نصوصها في أرشيفات خاصة باللعبة (Silent Hill: SILENT/HILL؛ Shadow of the Colossus: NICO.DAT)، والقارئ يقول ذلك.
  **أداة الجداول** (`core/tbl.py`، صفحة «الجداول» `web/pages/tables.js`، تظهر لمحرك `disc` فقط، `settings.tables` = {tbl, free, blocks}):
  عامة لأي ملف في أي قرص، لا شيء خاص بلعبة. جدول `.tbl` (`41=A`، رموز مزدوجة، `/00` نهاية، `*0A` سطر، `F0=[wait]` رمز تحكم محمي)
  أو أبجدية جاهزة (`ascii`، `shift_jis`…) تُعدَّل بأسطر بعدها؛ الرموز المجهولة `{B:xx}` تُكتب كما كانت. البحث النسبي (`relative_search`)،
  النصوص (`scan`)، المؤشرات (`find_pointers`: جدول بترتيب النصوص، وإلا الأساس الذي تتفق عليه أكثر القيم ← `at` أماكن متفرقة).
  الكتلة بمؤشرات تُعاد كتابتها في مساحتها والمؤشرات تتبعها، والنص الذي لا يصله مؤشر معروف يبقى مكانه؛ بلا مؤشرات كل ترجمة بطول أصلها.
  العربية: `free` رموز فارغة يأخذها كل شكل حرف، وقائمتها في «(Arabic codes).tbl» بجانب النسخة (رسمها في خط اللعبة على المستخدم أو أداة خطوط لاحقة).
  مجرَّب قراءة فقط على Silent Hill: الحوار ASCII في `SILENT` (المسافة `_`: الجدول `ascii` + `5F= `)، والمؤشرات لـ 83 من 88 نصاً.
  **الملفات الكبيرة** (NICO.DAT 2.6GB) تُقرأ أجزاءً (`Image.read_range`، والخدمة تحفظ الملف كاملاً فقط إن كان ≤256MB) وتُكتب في مكانها
  (`iso9660.write_patches` بـ EDC/ECC، و`disc._diff_runs` يكتب البايتات المتغيرة فقط). **الأجزاء المضغوطة** zlib/gzip (`tbl.find_streams`،
  الكتلة `stream: {kind, offset}`، والمواصفة في الصفحة `NAME#zlib@offset`) تُفك وتُضغط ثانية في مكانها (أكبر من مكانها = خطأ صريح).
  NICO.DAT غير مضغوط: الشارة ASCII والقوائم صور.
  **خطوط الصور** (`core/bitfont.py`، `settings.tables.fonts`): TIM/TIM2 أو صورة خام 4/8 بت، شبكة خانات من `first`؛ كل شكل عربي أخذ رمزاً
  من `free` يُرسم في خانته بخلفية الخط وحبره وظلاله من لوحته، والحرف بشكله وجهة وصله تُمد بكشيدة حتى حافة الخانة (لا تمطيط).
  Changa يُعطى أشكال Presentation Forms أولاً (`_with_forms`). ترتيب الصور `font_score` (خطوط رفيعة، كثافة متوسطة، أسطر فارغة).
  **الخطوط متغيّرة العرض:** `layout` = `fixed` (كشيدة لحافة الخانة) أو `compact` (الشكل من يسار خانته بعرضه، وجهة غير الموصولة +1)؛
  `measure` يقيس عرض حروف الخط و`find_width_tables` يبحث عن جدول بقيم = العرض + ثابت (±1، ≥85% و≥20 حرفاً منفرداً، تصفية تدريجية:
  80MB في 9 ثوانٍ)، و`widths` {file, offset, first, stride, add, count} يُكتب فيه عرض كل شكل (`disc._write_width_table`).
  **Silent Hill:** خطها TIM 1024×16 عند `0x123800` في `SILENT`، خانات 12×16 من `'` (0x27) إلى `z`، 85 خانة كلها مشغولة (العربية تأخذ خانات
  حروف لاتينية: `free` مثل `41-5A`)، ولا جدول أعراض بصيغة بسيطة (لعلها تقيس الحروف بنفسها: `compact`).
  **نسخة تجربة (2026-12-19):** `Silent Hill (USA) (Arabic).bin/.cue/.bps` بجانب الصورة: 40 كتلة حوار في `SILENT` (تجمعات `~E`، مؤشرات
  متفرقة بنافذة)، 35 منها كُتبت بـ «(نص تجريبي)» مع إبقاء رموز التحكم (`~E ~N ~J0(..) ~C2`، تاب، سطر)، و5 كتل فيها مؤشرات لوسط نصوص
  لم تتسع فبقيت إنجليزية؛ الأشكال في خانات a-h (الحروف الكبيرة للقوائم) بـ `compact`، والأعراض في BODYPROG. **يظهر في اللعبة صحيحاً**
  (2026-12-19، DuckStation: «(نص تجريبي)» متصلة ومرتبة في حوار Harry الأول). النص يبدأ من اليسار (اللعبة ترسم من اليسار)، والرموز المرسومة
  `'`..`z` فقط (84 خانة) فلا تتسع كل أشكال العربية مع الأرقام والرموز.
  مؤشر بنافذة (`ptr.window`): الكتلة تجمع كل مؤشر في النافذة يصل بداية نص فيها (`_window_slots`)، لا المؤشرات للنصوص المعطاة فقط.
  الكتلة التي لا تتسع تبقى بلغتها ويُسجَّل مكانها، والباقي يُكتب.
  **من كود اللعبة المفكوك** (github.com/shdecompilations/silent-hill-decomp: `src/bodyprog/text/text_draw.c`، `include/main/file_table.USA.inc`،
  `tools/silentassets/extract.py`): الخط `1ST/FONT16.TIM` (84 حرفاً من `'` إلى `z`، 4 صفحات × 21 خانة 12px: `page_w=256`)، والأعراض
  `FONT_12X16_GLYPH_WIDTHS` في `1ST/BODYPROG.BIN` (في `SILENT` عند `(0xCF-0x40)*2048`، حجمه `2635*256`) عند `0x120C` بعد فك تمويه
  ملفات 1ST (`xor32`: المفتاح = (المفتاح + 0x01309125) × 0x03A452F7). الرموز فوق `z` لا تُرسم، و`_` مسافة 6px. موقع الملف في `SILENT`
  = (LBA − 0x40) × 2048. الأجزاء المموّهة عامة: `stream {kind: "xor32", offset, size, add, mul}`، و«جزء مموّه» في الصفحة.
  **ملاءمة العربية للخط** (`core/glyphfit.py`): `settings.tables.codes` (رموز التحكم: تبقى في أول السطر وآخره، `prepare_lines`؛ بدونها
  ينتقل ~N/~E لأول السطر)، `align.right` (حشو كل سطر بمسافة اللعبة وخانة شعرة 1px حتى أطول سطر؛ الكتلة التي لا تتسع بالحشو تُكتب بلا محاذاة)،
  `reduce_forms` (المنفصل كالنهائي ثم الأول كالوسطي، فقط ما يوفّر رمزاً)، والنص الذي هو نهاية نص آخر يُشار لداخله. المؤشر المجموع من
  النافذة يُقبل فقط إن وصل لنص فيه حرف (كلمات كود صادفت القيمة رُفضت: كتلة قائمة START كانت ستكسر الكود).
  نصوص `BODYPROG` (القوائم، الحفظ، الأوامر، 150 أداة ووصفها، النتائج) كتل داخل الجزء المموّه؛ `HILL` بلا نصوص (تطابقات ~E صدفة في الصوت).
  **المساعد** لمشاريع الأقراص: `TABLE_TOOLS` + `TABLE_RULES` في `core/assistant.py`، والخدمة `_assistant_tables` (إجابات مختصرة، والمؤشرات
  والصور بمعرّفات p1/i1)، واقتراح واحد `tables` يُضاف لصفحة «الجداول» عند القبول.
- **Strata** (`core/providers/strata.py`، محلي): عنوانه من سجل Strata (`%LOCALAPPDATA%/Strata/runtime/*.server.log`، «ready: …/v1»)،
  ومفتاحه يلصقه المستخدم (لا يُقرأ من ملفات Strata). للترجمة يُختار من «محركات الترجمة»، وللمساعد من نافذة النموذج («الخادم»:
  `lm_profiles.assistant.server = "strata"`، `_assistant_server`)؛ مُعرّب لا يحمّل نماذجه ولا يوقفها.
- **ضبط عربي** (`core/arabtools.py`، `web/pages/atools.js`): أدوات على نص حر أو أسطر محددة أو المشروع، تتخطى الأكواد والأسطر
  المدققة، خطوة تراجع واحدة (`cache.snapshot/restore`). التشكيل بالنموذج المحلي، ويُرفض السطر إن تغيّرت حروفه.
- معاينة الواجهة في المتصفح: `index.html?mock` (بيانات وهمية، `web/mock.js`) أو `python -X utf8 -m muarrib.devserver` ثم `http://127.0.0.1:8766/index.html?dev`
  (الخدمة الحقيقية، والمشاريع والإعدادات في مجلد مؤقت؛ `--real` للحقيقية).

## قواعد المستخدم (إلزامية)
- (للأصل `Muarrib`) الترجمة **محلية فقط** عبر LM Studio. ممنوع Google للترجمة، و**Claude لا يترجم**: أي صياغة
  عربية جديدة تأتي من النموذج المحلي (المراجعة/المساعد في مُعرّب) أو من المستخدم. إزالة سطر
  جديد أو إضافة وسم حجم ليست ترجمة.
- الخط المفضّل **Changa Bold**، والأسماء داخل الجمل عربية بالكامل. يمكن اختيار خط آخر لكل لعبة من صفحة التعريب
  (`settings.json` ← `game_fonts`، الخطوط في `Muarrib/fonts`)؛ المحركات تأخذه عبر `fontmerge.arabic_fonts`
  (ملف واحد أو مجلد). أطلس TextMeshPro في Unity يُبنى من خط اللعبة (`tmpfont.build_for_game`)، والجاهز
  في `tools/unity_tmp` (Changa) يبقى للخط والحجم الافتراضيين.
- **حجم النص العربي لكل لعبة** (`game_font_sizes`): Ren'Py (`ftfont_scale`)، Unity Mono (`Scale` في الأطلس +
  دمج UI.Text)، Unreal (دمج الخطوط)، Klei و RoR2 و Celeste (`fontmerge.scale_glyphs` يكبّر الحروف داخل `font.ttf`
  بنفس ارتفاع السطر). IL2CPP لا يدعمه. `scale` في `merge_arabic` يضرب (1.2 = أكبر 20%) منذ 2026-12-04؛
  قبلها كان يقسم، فتغيّر حجم العربية في Cuphead (أصغر) و Dawnwalker (أكبر) ويُضبط من إعداد الحجم.
  `MERGE_VERSION` في `service.py` يعيد دمج خطوط Unity المدموجة بالطريقة القديمة.
- نموذج LM Studio يُحمَّل فقط عند التعريب/المراجعة/المساعد/خادم الترجمة، ويُفرَّغ بعدها.
- ملفات اللعبة واللعبة نفسها: اطلب إغلاق اللعبة قبل كتابة ملفاتها (ملفات `.assets` والـ DLL مقفلة أثناء التشغيل).
- لا تفتح اللعبة وتتحكم بها.

## التشغيل والبنية
- التشغيل: `Muarrib.bat` (= `pythonw -X utf8 run.py`)، الواجهة القديمة `run.py --classic`.
- Python 3.12 في `C:\Users\ANAS PC\AppData\Local\Programs\Python\Python312`. المتطلبات في `requirements.txt`.
- الواجهة: pywebview (WebView2): `muarrib/webapp.py` + `muarrib/web/{index.html,app.js,app.css}`.
- المنطق كله في `muarrib/service.py` (كائن `Service`): المهام الخلفية `_bg(name, fn)` وأحداث `emit`.
- الإعدادات `Muarrib/settings.json`، الترجمات `Muarrib/cache/<اللعبة>_cache.db` (SQLite: `original_text`, `translated_text`)،
  ملفات العمل `Muarrib/work/`، المحادثات `Muarrib/chats/<اللعبة>/`.

### الوحدات الأساسية (`muarrib/core`)
| الملف | الدور |
|---|---|
| `detector.py` | كشف محرك اللعبة |
| `translator.py` | الترجمة بالدفعات عبر LM Studio، اللهجة والتشكيل، الذاكرة |
| `arabic.py` | `prepare(text, mode)`: تشكيل الحروف وترتيبها (رموز RPG Maker مثل `\C[2]` محمية كاملة، وأزواج اللون تُصحَّح بعد القلب). الأوضاع: `none` (المحرك يدعم العربية)، `full` (تشكيل + ترتيب بصري)، `rtl` (تشكيل مع بقاء الترتيب المنطقي، لـ TMP/إضافتنا)، `full_rtl`، `shape` (تشكيل فقط بلا أي ترتيب: محرك يرتّب بنفسه لكنه يفصل الحروف، مثل متصفح Tyrano)، `full_base` (مثل `full` لكن الحرف المنفصل بشكله الأساسي: خطوط فيها كل أشكال الاتصال إلا المنفصلة، مثل SuperTux) |
| `textfilter.py` | `classify(s)` ← `text`/`code`/`maybe`: يفصل نص اللاعب عن قيم الكود (مسارات، مفاتيح، معرّفات) للمحركات التي تُقرأ نصوصها بالمسح. ترجمة مفتاح يقارنه الكود تكسر اللعبة |
| `fontmerge.py` | دمج حروف Changa العربية في خط اللعبة، `add_presentation_forms`، `_fix_final_yeh` (لا تحذفه: ياء Changa النهائية تُصلح هنا) |
| `tmpfont.py` | أطلس SDF لـ TextMeshPro من Changa (`tools/unity_tmp/arabic_sdf.*`) |
| `lmstudio.py` | التحكم بـ LM Studio عبر `lms` CLI، وإعدادات لكل مهمة `ROLES` (translate/review/assistant) |
| `names.py` | صفحة «الأسماء»: أسماء من بيانات اللعبة (Ren'Py `Character`، RPG Maker `Actors.json`) + كلمات بحرف كبير تتكرر وسط الجمل + صفحات الإنترنت (يقرؤها النموذج)، والنموذج يقترح العربية، والمعتمد يدخل `glossary.json`. يُسأل المستخدم عنها قبل التعريب |
| `prompts.py` | تعليمات النموذج القابلة للتعديل من الإعدادات (الترجمة، المدقق، المساعد، الأسماء): `prompts.get(key)` = نسخة المستخدم من `settings.json` ← `prompts` أو الأصل. الأجزاء المتغيرة (اللعبة، اللهجة، الجنس، القاموس) وصيغ الرد التي يقرؤها الكود تبقى خارجها |
| `review.py` | المدقق، مع بحث إنترنت اختياري (`off/auto/flagged/manual`) |
| `imagetr.py` | تعريب النص المرسوم في الصور، **بمراحل يعتمدها المستخدم** في صفحة «🖼 الصور» (`images.json` ← `stage`): ① تحديد الأماكن: `detect` سريع من البكسلات (الخلفيات السادة/الشفافة، ويرفض إطارات المانغا والصور) أو `Reader.find_boxes` بالنموذج (مربعات 0-1000 تُضبط على حدود الحبر `snap`) ← `boxes`؛ ② المستخدم يحرّك/يكبّر/يحذف/يضيف ويعتمد ← `boxes_ok`؛ ③ `Reader.read_line` يقرأ كل مربع ويصنّفه (speech/caption/ui/sign/sfx/none؛ يُحدَّد للترجمة كلام وسرد وواجهة فقط) ثم الترجمة ← `read`؛ ④ المستخدم يصحّح ويعتمد ← `text_ok`، و**لا يُرسم في اللعبة إلا المعتمد**. ⑤ لكل سطر: مكان تلقائي، أو `fit` داخل مربعه، أو `place` مربع يحدده (تقسيم الأسطر وضبط الحجم)، وحجم/محاذاة/إزاحة/لون. المسح بلون ما حول المربع. PhotoCraft من الأصل أو بعد الرسم (`work/<اللعبة>/images_edit/` تحل محل الرسم). `photocraft-cli` فيه Content-Aware Fill: طريق مستقبلي للخلفيات المعقدة |
| `assistant.py` | المساعد: محادثة بأدوات محدودة، كل تعديل اقتراح يحتاج «قبول» المستخدم. `propose_retranslate`: إعادة ترجمة مجموعة أسطر (بكلمة أو بالمتكلم في Ren'Py، حتى 200) بتعليمة عبر المدقق، وبطاقة يقبل فيها المستخدم سطراً سطراً. البحث (`find_lines`) يتسامح مع نص اللقطات: أشكال الحروف، الكلمات المقلوبة، النقاط الناقصة. ملاحظات اللعبة `work/<اللعبة>/notes.txt` تُرسل مع كل رسالة (حدها 10% من سياق المساعد، وعدّاد رموز تقريبي في الواجهة) |
| `browser.py` | متصفح Playwright Chromium + uBlock Origin Lite (نافذة مصغّرة، لا يتجاوز أبداً تحقق الروبوت) |
| `integrity.py` | يكتشف إن أعاد Steam (فحص السلامة) أو تحديث اللعبة ملفات عدّلها مُعرّب (`.muarrib.bak` + `.muarrib.sha`) |
| `packager.py` | مُثبّت للاعبين الآخرين (bsdiff، لا يشحن ملفات اللعبة كاملة) |

### المحرّكات (`muarrib/adapters`)
| المحرك | الملف | الوضع | الطريقة |
|---|---|---|---|
| Unreal | `unreal.py`, `locres.py` | `none` | فك pak ← ترجمة locres ← `~mods/z_ar_P.pak` (مفتاح AES تلقائي إن أمكن) |
| Klei (ONI) | `klei.py` + `mods_src/ONIArabicFont` | `full` | مود نص + مود خط. `RtlWrap.cs` يعيد لفّ الأسطر لأن TMP كان يعكس ترتيبها |
| langfolder (RoR2) | `langfolder.py` + `mods_src/RoR2ArabicFont` | `rtl` | مجلد لغة + 3 تعديلات IL على ModLoader.dll (نسخة `.bak`) |
| Celeste | `celeste.py` | `full_rtl` | ملف حوار + خط BMFont |
| RPG Maker MV/MZ | `rpgmaker.py` | `full` | ترجمة `data/*.json` مع نسخة احتياطية |
| Unity Mono/IL2CPP | `unity.py`, `unity_setup.py`, `unity_fonts.py` | `rtl` | BepInEx 5 + XUnity (تنزيل تلقائي) + إضافتنا MuarribTMP، وخادم ترجمة حي |
| Unity + I2 Localization | `i2loc.py` | `rtl` | العربية تُكتب في عمود الإنجليزية داخل جدول `I2Languages` (غالباً `resources.assets`) بدل الترجمة الحية؛ القارئ يجد قائمة النصوص بنفسه ويقبل البنية فقط إن قرأ الجدول كاملاً (نسخ I2 تختلف، والمولّد `TypeTreeGeneratorAPI` أخطأ في Neva بحقلين). يبقى BepInEx + MuarribTMP للخط والاتجاه |
| Cuphead (Unity خاص) | `cuphead.py` | `rtl` | ترجمة مسبقة داخل `LocalizationAsset` في `resources.assets` + `_Muarrib.txt`، بلا خادم |
| Ren'Py 8 | `renpy.py`, `renpy_files.py` | `none` | لغة `muarrib` في `game/tl/muarrib/*.rpy` تحل محل لغة المصدر (english) عند التشغيل + `game/muarrib_arabic.rpy` (`config.rtl`، `font_replacement_map` ← Changa). لا يُعدَّل أي ملف أصلي |

| TyranoBuilder / TyranoScript | `tyrano.py`, `asar.py` | `shape` | ترجمة `data/scenario/*.ks` (أسطر النص، `#المتكلم`، `[glink text]`، `[chara_new jname]`…) و`tyrano/lang.js` داخل اللعبة نفسها، أينما كانت: مجلد، `resources/app.asar` (Electron)، zip ملحق بالـ exe أو `package.nw` (NW.js). `data/others/muarrib/muarrib.css` (مربوط من `index.html`) يجعل نافذة الرسائل من اليمين لليسار، ويعطي أسماء خطوط اللعبة حروف خطنا العربية فقط (`unicode-range`). النسخ الأصلية `.muarrib.bak`، والأرشيف يُعاد بناؤه من نسخته الأصلية. **لم يُجرَّب على لعبة حقيقية بعد** |
| RPG Maker XP/VX/VX Ace | `rpgmaker_old.py`, `rgss.py`, `rmarshal.py` | `full` | الأرشيف المشفّر `Game.rgss3a/rgss2a/rgssad` (RGSSAD v1/v3) يُقرأ ويُعاد بناؤه من نسخته الأصلية؛ بيانات Ruby Marshal تُستبدل نصوصها **في مكانها** (الروابط بالفهرس لا بالموضع، فكل بايت آخر يبقى؛ النص المربوط من مكانين يُستبدل مرة). النصوص: 401/405 (أسطر الرسالة **تُجمع وتُترجم كرسالة واحدة ثم تُوزّع على نفس عدد الأسطر**)، 102/402، 320/324/325، وقاعدة البيانات وSystem. الحروف العربية تُدمج في خطوط `Fonts/` بأسمائها فلا يُمس أي سكربت (Hello Charlotte تستعمل «Coder's Crux» حجم 14). RGSS يقصّ الحروف خارج الارتفاع المعلن للخط، فالدمج بـ `merge_arabic(grow=True)` يرفع ascent/descent لتتسع العربية. **المحاذاة لليمين (VX Ace):** سكربت Ruby `rgss_rtl.rb` («Muarrib RTL») يُضاف إلى `Scripts.rvdata2` **قبل `Main` أينما كان** (ما بعد Main لا يعمل، وفي Hello Charlotte سكربت فارغ بعده): `process_character` ينقل كل سطر فيه عربية لحافة النافذة اليمنى، و`Bitmap#draw_text` يحوّل محاذاة النص الكامل العربي من اليسار لليمين (الحرف المفرد يُترك: رسائل). بلا رموز جديدة في Marshal (تُزيح أرقام الرموز) |
| Gettext (`.po`/`.mo`) | `gettext_po.py`, `core/pofile.py` | حسب اللعبة | `display_mode`: لعبة تشحن مكتبة اتجاه (Pango/FriBidi/Raqm/ICU، مثل Wesnoth) ← `none`، وفي غير `none` تُستبدل حروف خطوط اللعبة العربية (`merge_fonts`، `merge_arabic(replace=True)` يلغي حروف الخط العربية فتأخذ حروف خط المستخدم مكانها) بخط اللعبة المختار، مع إعداد الحجم. وخطوط SuperTux المعلّمة `(rtl #t)` ← `full_base` (يرسم النص كما هو من اليسار، وخطه بلا الأشكال المنفصلة فتظهر «?» مع `full`)، وغيرها ← `full`، **والترجمة الرسمية تُعالج كذلك**.  كتالوج عربي بجانب لغات اللعبة: `ar.po` بجانب القالب `messages.pot` (تخطيط flat، SuperTux) أو `<base>/ar/LC_MESSAGES/<domain>.mo` (Wesnoth). المصدر msgids القالب، أو اتحاد msgids كل اللغات بلا قالب. العربية الرسمية الموجودة تُستعمل كما هي ولا يُترجم إلا الناقص؛ الجمع العربي 6 صيغ. اللاعب يختار العربية من قائمة اللعبة. المضاف في `muarrib_gettext.json`، والمستبدل `.muarrib.bak` |
| Godot 3/4 | `godot.py`, `godot_pck.py`, `godot_res.py` | `none` (Godot 4) / `full` (Godot 3) | الحزمة `.pck` مستقلة أو **ملحقة بالـ exe** (ذيل 12 بايت + قسم PE اسمه `pck` يُحدَّث حجمه)، صيغ 1/2/3. ملفات اللغة `*.translation` (OptimizedTranslation: المفاتيح مُجزّأة فقط، النص مضغوط smaz) تُجمع حسب جدول الهاش، **والعربية تُكتب مكان نصوص English** (المفاتيح لا تُعرف فلا تُضاف لغة جديدة)؛ النص المتطابق في كل اللغات (أسماء اللغات) لا يُترجم. Godot 4 فيه TextServerAdvanced (HarfBuzz + ICU) فالنص كما هو. الحروف العربية تُدمج في خطوط `.fontdata` (أغلبها مضغوط RSCC/zstd: يُفك بـ **GDRE Tools** `tools/gdre` ← نص ← ثنائي عادي، ثم يُستبدل `data` وتُحذف `cache/`)، والخطوط >4MB (CJK) تُترك. الحزمة تُكتب من نسختها `.muarrib.bak`: الملفات المعدّلة تُلحق بعد البيانات ويشير إليها الفهرس |

**المحركات الجديدة** تُكتب كوحدة واحدة بواجهة موحّدة (`KEY, NAME, METHOD, MODE, FONT, detect, collect, run, remove, added_paths`) وتُسجَّل في `adapters/engines.py` (`ALL`)؛ الكاشف والخدمة والمُثبّت يقرؤونها من هناك. المحركات القديمة ما زالت موصولة يدوياً في `service.py`.

## خطة المحركات (طلبها المستخدم: كل محركات RuneTranslate الـ19، المستخدم يجلب لعبة تجربة لكل محرك)
الترتيب حسب إمكان العربية: Tyrano/Electron ← Gettext ← RPG Maker XP/VX/Ace ← Godot ← Kirikiri ← Wolf RPG ← SRPG Studio ←
Bakin ← GameMaker، و**أخيراً** محركات Shift-JIS (YU-RIS، AliceSoft، LiveMaker، NScripter، Artemis) ولا تُترك.
المستخدم وافق على تنزيل أدواتها (UberWolf، SRPG-ToolBox، GDRE Tools، rubymarshal…)؛ أي أداة جديدة تُذكر له أولاً.
**ما تعلمناه من RuneTranslate** (مثبّت عند المستخدم في `AppData/Local/RuneTranslate/resources`):
- Unity: UnityPy + **TypeTreeGeneratorAPI** + Il2CppDumper/Cpp2IL. يقرأ كل حقل نصي في كل MonoBehaviour (`assetFile, pathId, field`)
  ثم مصنّف يحذف قيم الكود (36 ألف «نص» في Cuphead أغلبها مفاتيح أصوات). وأداة .NET لنصوص الـ DLL (`rt-managed-strings`).
- Unreal: retoc + oo2core + أداة لإيجاد مفتاح AES. Godot: gdre_tools (نزّلناه: v2.7.4 في `tools/gdre`). Wolf: UberWolfCli. SRPG: srpg-unpacker. LiveMaker: pylivemaker.
- **خدعة محركات Shift-JIS:** خط مولّد توضع فيه حروف اللغة الجديدة مكان رموز كانجي، والنص يُكتب بتلك الرموز
  (`rt-wolf-thai.map.json`: حرف تايلندي ← رمز CJK). بنفس الطريقة يمكن العربية: تشكيل + ترتيب بصري ثم تحويل كل شكل حرف لرمز كانجي.

## Ren'Py: ما تعلمناه
- `.rpa` و`.rpyc` مخللات pickle: تُقرأ في `renpy_files.py` بفئات بديلة خاملة فقط (لا تشغّل كود اللعبة أبداً).
- الترجمة بالمعرّف (`translate <lang> <id>`): نأخذ المعرّفات والنص من الترجمة الإنجليزية في اللعبة إن كانت لغتها الأصلية
  غير إنجليزية. لعبة نصها الأصلي إنجليزي بلا مجلد `tl`: المعرّفات محسوبة جاهزة في **الخانة 2** من كل `.rpyc`
  (السكربت بعد `static_transforms`، كل سطر داخل `translate None <id>`)، و Ren'Py نفسه يقرأ الخانة 2 أولاً.
  النصوص: الحوار + خيارات `Menu.items` + `_("...")` من ملفات `.rpy`. العربية تحل محل `default_translates`
  و`strings[None]` فتظهر مباشرة بلا اختيار لغة.
- المترجم يرسل مع كل دفعة 4 أسطر سابقة للسياق (خيار)، و Ren'Py يرسل دائماً المتكلم ملاحظةً للنموذج: اسمه الظاهر من
  `define x = Character("...")` وجنسه من صفحة الأسماء، و«spoken by the player» لشخصية اسمها `[player_name]`.
  جنس اللاعب لكل لعبة (`settings.json` ← `player_gender`) قاعدة في تعليمات المترجم والمدقق.
- القاموس يُرسل للنموذج مع كل دفعة **بالأسماء الموجودة في نصوصها فقط** (`glossary_for`)، لا كاملاً.
- الترجمة العربية الرسمية إن وُجدت: سطورها الصالحة تدخل الذاكرة، وأسماء الشخصيات تدخل القاموس. كثيراً ما تضع علامات
  الترقيم في أول السطر (لعبة بلا RTL): `unflip_punctuation` يعيدها، لأننا نشغّل `config.rtl`.
- Ren'Py يرفض تكرار المعرّف أو `old` في نفس اللغة، لذلك نكتب لغة مستقلة `muarrib`، ثم في `init 1500` تأخذ مكان لغة المصدر في جدول `translator.language_translates`. **لا تفرض `config.language`**: ألعاب كثيرة لها قائمة لغات خاصة (Tiny Bunny) وكود يعتمد على اسم اللغة، فلغة جديدة تُتجاوز أو تكسر ذلك الكود. اللاعب يختار English من قائمة اللعبة فيرى العربية.
- Ren'Py قبل 8.1 (بلا HarfBuzz): `config.rtl` يقلب كل قطعة نص (بين الوسوم `{color}`/`{b}`) وحدها ويرصّ القطع من اليسار،
  فنرقّع `Layout.__init__`/`rtl_paragraph` وقت التشغيل في `muarrib_arabic.rpy` (يُتخطى إن اختلف الكود). وألعاب القالب
  تؤجّل أوامر `style` لما بعد كودنا (`config.defer_styles`)، فالمحاذاة لليمين تُعاد من `config.change_language_callbacks`.
  للتجربة بلا تشغيل اللعبة: `lib/py3-windows-x86_64/python.exe` فيه `_renpybidi` و`renpy.text.textsupport` مدمجة.
- **Ren'Py 6/7 (Python 2، مثل ألعاب Winged Cloud: Sakura Angels 6.99، Sakura Spirit 6.17):** لا تُحفظ المعرّفات في `.rpyc`، فـ `renpy_files.compute_translates` يحسبها كما يفعل `Restructurer` عند التحميل (md5 لـ `Say.get_code` + `\r\n`، بعد اسم آخر label غير مخفي، و`_1` عند التكرار). طابقت 3226 معرّفاً من 3226 في الترجمة اليابانية لـ Sakura Angels. ولا يوجد فيها `config.ftfont_scale` ولا وحدة `gui`: الإعداد يتحقق منهما، ونسخة `muarrib_changa_old.ttf` فيها الحجم وارتفاع السطر، وبلا `gui` يُعطى `say_dialogue` محاذاة يمين و`xfill`.
- لا تهرّب المسافات بـ `\ ` في النصوص: Ren'Py يقيّم بعض النصوص كـ Python فتظهر تحذيرات `invalid escape sequence` في `log.txt`.
- إزالة التعريب تعيد English إنجليزية كما كانت.

## Unity: ما تعلمناه (مهم لأي لعبة Unity قادمة)
- **إضافة MuarribTMP** (`mods_src/MuarribTMP/Plugin.cs`، تُبنى بـ `dotnet build -c Release -o out -p:GameDir=<لعبة فيها BepInEx 5> -p:GameManaged=<Cuphead_Data\Managed>` (مكتبات Unity القديمة حتى تعمل في الألعاب القديمة والجديدة) وتُنسخ إلى
  `tools/unity_tmp/` وإلى `BepInEx/plugins/MuarribTMP/` في اللعبة):
  - **TMP 3.x (Unity 2022، Neva):** لا يوجد `TMPro.FaceInfo/TMP_Glyph`، فالخط يُبنى بـ `BuildNew` من أنواع `UnityEngine.TextCore` (`m_GlyphTable`, `m_CharacterTable`, `m_Version=1.1.0`، مستطيل الحرف يُقاس من أسفل الأطلس)، و`ForceMeshUpdate` له معاملات اختيارية فقط. وقائمة الخطوط الاحتياطية اسمها `m_FallbackFontAssetTable` (لا `fallbackFontAssets`). سجل `[chars]`/`[fallbacks]` يبيّن الخط الذي رسم كل حرف.
  - تضيف خط Changa SDF احتياطياً لكل خطوط TMP، وتقلب كل سطر ملفوف (TMP القديم و UI.Text لا يعرفان RTL).
  - **المحاذاة:** تُقلب فقط للنصوص متعددة الأسطر (فقرات). القلب **بالاسم** Left↔Right وليس بالرقم
    (TMP القديم يرقّم الخيارات 0..n). Center لا يُمس.
  - **الصفوف (عنوان: قيمة):** نص سطر واحد بمحاذاة جانبية → تُعكس اللوحة كاملة. إن كانت الأعمدة تحت كائن
    عادي بلا RectTransform (قوائم Cuphead) تُعكس كمجموعة حول **مركز البطاقة**، ثم داخل كل عمود.
  - **FitInside:** عنوان أطول من البطاقة يُصغَّر خطه ليبقى داخلها (UI.Text).
  - `<size=N%>` في الترجمة: يعمل في TMP، والإضافة تحوّله لبكسل في UI.Text.
  - سجلات تشخيص في `BepInEx/LogOutput.log`: `[font]`, `[text]` (النص بصيغة `\uXXXX`)، `[place]`, `[boxes]`, `[mirror]`.
    **استعملها بدل التخمين** قبل أي إصلاح تخطيط.
- **أطلس TMP** (`core/tmpfont.py`): `GAP=16` بين الحروف (حواف TMP تتسع مع مواد الحدود)، `SCALE=0.8`، `RAISE=0.05`،
  ومقاييس سطر عادية (Ascender 0.95 / Descender 0.25 em). مقاييس Changa الأصلية كانت تضاعف ارتفاع السطر.
- **خطوط UI.Text** (`adapters/unity_fonts.py`): تُدمج حروف Changa داخل خطوط اللعبة بحجم `UI_SCALE=0.85`، في:
  ملفات `.assets` و `level*`، و`Resources/unity default resources` (خط Arial المدمج يُعطى Changa كاملاً)،
  و**حِزم `StreamingAssets`** (Cuphead يحمّل خطوطه الفعلية منها، يُحفظ LZ4، يتخطى خطوط >3MB).
  الخطوط التي فيها عربية لا تُدمج ثانية، فـ `Service._unity_fonts` يحفظ مفتاح الخط والحجم (`work/<اللعبة>/unity_fonts.key`)
  وإن تغيّر يستدعي `unity_fonts.restore(root)` قبل الدمج.
- ملف XUnity يتجاهل `Key = Value` (يجب `Key=Value`).
- أخطاء `ConnectFailure` في سجل Cuphead من XUnity لأن خادم الترجمة مغلق: غير مؤذية (الترجمة مسبقة).

## إعادة تطبيق التعريب بلا نموذج
`Service().open_game(path)` ثم `arabize(cache_only=True)` (نفس زر «تطبيق على اللعبة»). يعيد كتابة نصوص اللعبة والخطوط من الذاكرة.
تعديل ترجمة واحدة: `TranslationCache(اسم_اللعبة).put_many({src: ar})` ثم إعادة التطبيق.

## حالة الألعاب
| اللعبة | الحالة |
|---|---|
| The Blood of Dawnwalker (Unreal) | معتمدة |
| Oxygen Not Included (Klei) | معتمدة، ترتيب الأسطر مُصلح |
| Risk of Rain 2 (langfolder) | معتمدة |
| Celeste | معتمدة |
| Cuphead (Unity) | قيد العمل، انظر الأسفل |
| Scarlet Hollow (Ren'Py 8.0.3، إنجليزية الأصل بلا tl) | قراءة مدعومة: 45171 سطراً فريداً (712 ألف كلمة) + 10256 نصاً للواجهة. المقدمة مترجمة (~2880 نصاً)، والحروف والاتجاه والمحاذاة معتمدة من المستخدم. الباقي لم يُترجم |
| Forever Time (TyranoBuilder، Electron بمجلد مفتوح، يابانية الأصل) | القراءة مجرّبة: 685 نصاً (582 سطر حوار، أسماء المتكلمين، الخيارات، رسائل lang.js). اللعبة داخل `Forever_Time-win32-x64` تحت مجلد Steam. لم تُجرَّب داخل اللعبة بعد |
| Hello Charlotte (RPG Maker VX Ace) | معتمدة من المستخدم (الرسائل والقوائم والأدوات والحفظ والخيارات): 5108 نصاً (946 رسالة مجمّعة)، الحروف كاملة (`grow=True`)، والمحاذاة لليمين بسكربت «Muarrib RTL» (عرض السطر يُقاس حرفاً حرفاً كما يُرسم). |
| SuperTux 0.7 (Gettext flat) | معتمدة من المستخدم: 8 كتالوجات، 1542 نصاً (العربية الرسمية 938 + المترجم 604)، وضع `full_base`، وحروف Changa مكان حروف `SuperTux-Medium.ttf` العربية. اللغة تُختار من خيارات ← فئة Locale (يسار Video)، و«تعطيل الشبكة» يوقف خطأ تنزيل حزمة اللغة |
| Battle for Wesnoth (Gettext lc) | العربية الرسمية كاملة تقريباً (21303 نصاً، لا شيء ناقص) |
| Neva (Unity 2022.3 Mono، TMP 3، I2 Localization) | معتمدة من المستخدم: 197 نصاً في جدول I2 داخل `resources.assets`، الحروف والاتجاه صحيحة (بعد دعم TMP 3 في MuarribTMP) |
| Tiny Bunny (Ren'Py 8.4، أصلها روسي) | قيد التجربة: مُطبّقة من الذاكرة (4844 سطراً عربياً من 15032)، العربية تظهر باختيار English. ترجمة عربية رسمية ناقصة (1156 سطراً صالحاً) |
| Sakura Angels (Ren'Py 6.99.3) و Sakura Spirit (6.17.3) | القراءة مجرّبة: 3226 و2239 سطر حوار (+28 و69 نصاً للواجهة). لم تُجرَّبا داخل اللعبة بعد |
| Buckshot Roulette (Godot 4.1.1، الحزمة داخل الـ exe) | معتمدة من المستخدم: 193 نصاً في 3 ملفات لغة (`multiplayer24` هو المحمّل من الإعدادات)، العربية مكان English، والحروف في 18 خطاً |

## أفكار مؤجلة (طلبها المستخدم، لا تُنفَّذ قبل أن يطلبها)
- **ترجمة السبتايتل/الحوار فقط:** كل محرك يصنّف نصوصه (حوار / واجهة وقوائم)، وخيار في صفحة التعريب: الكل / الحوار
  فقط / الواجهة فقط، وفلتر بنفس التصنيف في المدقق. الصعوبة: Ren'Py سهل (الكتل مقابل `strings`)، RPG Maker سهل
  (أحداث الخرائط 401 مقابل قاعدة البيانات)، Celeste ملفه حوار كله، Klei من مفاتيح `STRINGS.UI`، Unreal يختلف
  بالألعاب (عرض أقسام locres ليختار المستخدم)، Unity/XUnity صعب (الترجمة حية بلا نوع للنص). البداية بـ Ren'Py.
- **تكبير عدة أسطر محددة في المدقق** (مربعات الاختيار + أحجام على السطر كاملاً).

## ملاحظات عمل
- **Git** في `E:\Muarrib AI` (بيانات المستخدم والأدوات الضخمة مستثناة في `.gitignore`). احفظ commit بعد كل تغيير مكتمل.
- **الاختبارات** في `Muarrib/tests` (`run_tests.bat` أو `python -X utf8 -m unittest discover -s tests` من `Muarrib`):
  شغّلها بعد أي تعديل، وأضف اختباراً لكل خطأ يُصلح أو محرّك جديد.
- heredoc في أداة Bash يفسد الشرطة المائلة في كود Python/C#: اكتب الكود بأداة Write/Edit.
- مسار المستخدم فيه مسافة (`C:\Users\ANAS PC`): Chromium لا يعمل من هناك، لذلك هو في `Muarrib/tools/ms-playwright`.
