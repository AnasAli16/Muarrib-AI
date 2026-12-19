// A stand-in service for previewing the interface in a browser (index.html?mock). Never used in the app.
"use strict";
(function () {
  if (!/[?&]mock\b/.test(location.search)) return;
  const lines = [
    ["Press {button_start} to begin your ascent.", "اضغط {button_start} لتبدأ رحلة الصعود.", "reviewed", "", "Hornet"],
    ["You dare tread upon Pharloom, little spider?\\nYour silk will unravel here.", "أتجرئين على وطء أرض فارلوم أيتها العنكبوتة الصغيرة؟\\nسيتلاشى حريرك هنا.", "translated", "مخاطبة أنثى", "Lace"],
    ["Grants +{amount}% Nail damage when HP is below 25%.", "يمنح ضرر مسمار إضافي عندما تقل الصحة.", "needs_review", "", ""],
    ["OK", "OK", "copied", "", ""],
    ["Sing loud, sing clear, until the Citadel gates open!", "", "untranslated", "", "Sherma"],
    ["A traveler! It has been ages since anyone came down the well.", "", "untranslated", "", "Elder"],
    ["Show me you can accept this kingdom's past, <b>{PLAYER_NAME}</b>!", "أرني أنك قادر على تقبّل ماضي هذه المملكة يا <b>{PLAYER_NAME}</b>!", "translated", "", ""],
  ];
  for (let i = 0; i < 60; i++) lines.push([`Item description number ${i + 1}: a relic of the old kingdom.`, i % 3 ? `وصف الغرض رقم ${i + 1}: أثر من المملكة القديمة.` : "", i % 3 ? "translated" : "untranslated", "", ""]);
  const counts = () => {
    const c = { untranslated: 0, translated: 0, reviewed: 0, copied: 0, needs_review: 0 };
    lines.forEach((l) => c[l[2]]++);
    c.total = lines.length;
    c.progress = Math.round((100 * (c.translated + c.reviewed + c.copied)) / c.total);
    return c;
  };
  let project = null;
  const projects = [
    { id: "silksong-1a2b3c", name: "Hollow Knight: Silksong", engine: "unity_il2cpp", engine_name: "Unity (IL2CPP)", source_lang: "en", target_lang: "ar", updated: "2026-12-12T20:10:00", game_path: "D:\\Steam\\Silksong", game_found: true, shared: {}, settings: {} },
    { id: "celeste-9f8e7d", name: "Celeste", engine: "celeste", engine_name: "Celeste", source_lang: "en", target_lang: "ar", updated: "2026-12-01T10:00:00", game_path: "D:\\Steam\\Celeste", game_found: false, shared: {}, settings: {} },
    { id: "disc-5c6d7e", name: "PS1 Disc Game", engine: "disc", engine_name: "PlayStation / PSP (صورة قرص)", source_lang: "en", target_lang: "ar", updated: "2026-12-19T10:00:00", game_path: "E:\\PS1\\Game", game_found: true, shared: {}, settings: {} },
  ];
  projects.forEach((p) => { p.stats = counts(); });
  projects[1].stats = { untranslated: 120, translated: 800, reviewed: 3000, copied: 40, needs_review: 12, total: 3972, progress: 97 };
  const ok = (x = {}) => Promise.resolve({ ok: true, ...x });
  const hexRows = (off) => Array.from({ length: 32 }, (_, i) => ({ offset: off + i * 16, hex: "10 31 3E 01 13 3E 3E 41 FF 27 34 3B 3B 3E FF 00", text: "AnO Dooq.Hello.." }));
  const api = {
    tables_get: () => ok({ tbl: "ascii", free: "E0-FF", blocks: [{ file: "SILENT", start: 0x1200, end: 0x5800, ptr: { start: 0x1000, count: 128, size: 4, endian: "little", base: 0x80010000 } }],
      files: [{ path: "SYSTEM.CNF", size: 68 }, { path: "SLUS_007.07", size: 1 << 19 }, { path: "SILENT", size: 76 << 20 }, { path: "HILL", size: 434 << 20 }] }),
    tables_read: (f, off) => ok({ size: 76 << 20, rows: hexRows(off || 0) }),
    tables_relative: () => ok({ found: [{ offset: 0x1234, shift: -49, table: "10=A\n11=B\n" }, { offset: 0x9a00, shift: -49, table: "10=A\n" }] }),
    tables_scan: () => ok({ size: 76 << 20, strings: [{ offset: 0x1200, length: 10, text: "Open Door" }, { offset: 0x120a, length: 12, text: "Hello\nThere[wait]" }, { offset: 0x1216, length: 4, text: "Bye" }, { offset: 0x121a, length: 9, text: "Inventory" }] }),
    tables_streams: () => ok({ end: 0x4000000, streams: [{ offset: 0x1234, csize: 900, size: 4096, kind: "zlib", taste: "Open Door | Hello There", spec: "SILENT#zlib@4660" }] }),
    tables_images: () => ok({ end: 0x4000000, images: [{ kind: "TIM", offset: 0x800, pix: 0x82c, width: 256, height: 128, bpp: 4, file: "SILENT", pal: { offset: 0x814, count: 16, kind: "ps1" } }] }),
    tables_font_preview: () => ok({ assigned: 11, outside: 0, missing: "", before: "", after: "" }),
    tables_pointers: () => ok({ found: [{ start: 0x1000, count: 128, size: 4, endian: "little", base: 0x80010000 }] }),
    tables_test: () => ok({ count: 128, used: 9800, room: 17408, strings: [{ offset: 0x1200, length: 10, text: "Open Door" }, { offset: 0x120a, length: 12, text: "Hello There[wait]" }] }),
    state: () => Promise.resolve({ settings: { onboarded: false }, project, game: project ? { path: project.game_path, engine_name: project.engine_name, installed: false } : null,
      dialects: { msa: "فصحى", gulf: "خليجي" }, tashkeel: { keep: "كما يكتبه النموذج", none: "بدون تشكيل" }, player_genders: { male: "ذكر", female: "أنثى" }, review_web_modes: { off: 1, auto: 1, flagged: 1, manual: 1 }, lm_contexts: [4096, 8192, 16384, 32768, 65536, 131072, 204800, 262144, 393216, 524288], lm_roles: { translate: { context: 8192, parallel: 4, temperature: 0.2 }, review: { context: 16384, parallel: 2, temperature: 0.1 }, assistant: { context: 32768, parallel: 1, temperature: 0.3 } } }),
    save_settings: () => ok(),
    projects_list: () => ok({ projects: projects.map((p) => ({ ...p, open: project && project.id === p.id })) }),
    project_open: (id) => { project = { ...projects.find((p) => p.id === id), stats: counts() }; return ok({ project, game: { path: project.game_path, engine_name: project.engine_name, installed: false, font_engines: true, font_size_supported: true, font_size: 110, is_unity: true, size_tag: "tmp" } }); },
    font_list: () => ok({ fonts: [{ file: "Changa_Bold.ttf", name: "Changa Bold" }, { file: "Cairo.ttf", name: "Cairo Bold" }], current: "", default: "Changa_Bold.ttf" }),
    cache_info: () => ok({ name: "Silksong", count: 67, parts: { translations: { files: 1, mb: 0.4 }, work: { files: 12, mb: 33.1 }, glossary: { files: 2, mb: 0 }, tools: { files: 0, mb: 0 } } }),
    toggle_server: () => ok({ server: true }),
    lm_status: () => ok({ installed: true, models: ["qwen3-30b-a3b", "gemma-3-27b-it"], server: false, loaded: [], recommended_desc: "Qwen3 30B A3B (18 GB)", selected: "qwen3-30b-a3b" }),
    prompts_list: () => ok({ prompts: [{ key: "translate", text: "You translate video game text into Arabic.\n- Keep {codes} as they are.", default: "You translate video game text into Arabic.", edited: true }, { key: "review", text: "Review.", default: "Review.", edited: false }] }),
    review_rows: (q, onlyIssues, off, lim) => ok({ total: 67, matched: 2, rows: [
      { src: "Grants +{amount}% Nail damage when HP is below 25%.", ar: "يمنح ضرر مسمار إضافي عندما تقل الصحة.", codes: ["codes"], kept: false },
      { src: "Visit the Bellhart market for Silk Spools.", ar: "زر سوق Bellhart لشراء بكرات الحرير.", codes: ["latin", "glossary"], kept: false }] }),
    images_list: () => ok({ total: 214, checked: 214, items: [
      { name: "Sprites/UI/title_logo.png", stage: "read", missing: 0, edited: false, lines: [{ box: [60, 40, 580, 130], text: "HOLLOW KNIGHT", ar: "فارس الفراغ", kind: "ui", style: {} }, { box: [200, 260, 440, 300], text: "PRESS START", ar: "اضغط للبدء", kind: "ui", style: { fit: true } }] },
      { name: "Sprites/UI/menu_bg.png", stage: "boxes", missing: 0, edited: false, lines: [{ box: [20, 20, 200, 60], text: "", ar: "", style: {} }] },
      { name: "Sprites/Maps/map_dirtmouth.png", stage: "text_ok", missing: 1, edited: true, lines: [] }] }),
    image_view: () => { const svg = (t) => "data:image/svg+xml;utf8," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"><rect width="640" height="360" fill="#1b2433"/><text x="320" y="105" font-size="60" fill="#e9eef7" text-anchor="middle" font-family="Georgia">${t[0]}</text><text x="320" y="290" font-size="26" fill="#9fb3cf" text-anchor="middle">${t[1]}</text></svg>`);
      return ok({ original: svg(["HOLLOW KNIGHT", "PRESS START"]), result: svg(["فارس الفراغ", "اضغط للبدء"]), width: 640, height: 360, edited: false }); },
    lm_models: () => ok({ models: ["qwen3-30b-a3b", "gemma-3-27b-it"] }),
    game_notes: () => ok({ text: "هورنت أنثى\nتجنّب الشتائم القاسية", limit: 3276, context: 32768 }),
    assistant_proposals: () => ok({ proposals: [
      { id: 1, kind: "fix", status: "accepted", english: "OK", old: "OK", arabic: "حسناً" },
      { id: 2, kind: "glossary", status: "pending", english: "Silk", old: "", arabic: "الحرير" },
      { id: 3, kind: "batch", status: "pending", instruction: "خاطب هورنت بصيغة المؤنث", lines: 2, speaker: "Lace", items: [
        { english: "You dare tread upon Pharloom?", old: "أتجرؤ على وطء فارلوم؟", arabic: "أتجرئين على وطء فارلوم؟" },
        { english: "Your silk will unravel here.", old: "سيتلاشى حريرك هنا.", arabic: "سيتلاشى حريركِ هنا." }] }] }),
    names_list: () => ok({ names: [{ src: "Hornet", ar: "هورنت", kind: "character", gender: "female", count: 412, sources: ["engine", "text"], approved: true }, { src: "Pharloom", ar: "فارلوم", kind: "place", gender: "", count: 88, sources: ["text", "web"], approved: false }, { src: "Lace", ar: "", kind: "character", gender: "", count: 51, sources: ["text"], approved: false }], kinds: { character: 1, place: 1, name: 1 }, genders: { "": 1, male: 1, female: 1 } }),
    game_glossary: () => Promise.resolve({ text: "Hornet = هورنت\nSilk = الحرير" }),
    game_art: () => Promise.resolve(""),
    steam_games: () => Promise.resolve([{ name: "Hollow Knight", path: "D:\\Steam\\Hollow Knight", appid: "367520" }]),
    detect_game: (p) => ok({ path: p, engine: "unity_mono", engine_name: "Unity (Mono)", supported: true, name: "Hollow Knight" }),
    counts: () => ok({ counts: counts(), undo: "تعديل ترجمة", redo: "" }),
    rows: (q, field, rx, cs, st, sp, notes, sort, desc, off, lim) => {
      let out = lines.map((l, i) => ({ n: i + 1, src: l[0], ar: l[1], status: l[2], note: l[3], speaker: l[4], issues: l[2] === "needs_review" ? ["codes"] : [] }));
      if (st && st.length) out = out.filter((r) => st.includes(r.status));
      if (q) out = out.filter((r) => r.src.toLowerCase().includes(q.toLowerCase()) || r.ar.includes(q));
      return ok({ rows: out.slice(off, off + lim), matched: out.length, total: lines.length, offset: off });
    },
    line_detail: (src) => { const i = lines.findIndex((l) => l[0] === src); const l = lines[i];
      return ok({ src, ar: l[1], status: l[2], note: l[3], n: i + 1, speaker: l[4], before: lines.slice(Math.max(0, i - 2), i).map((x) => ({ src: x[0], ar: x[1] })),
        after: lines.slice(i + 1, i + 3).map((x) => ({ src: x[0], ar: x[1] })), glossary: { Pharloom: "فارلوم" }, similar: [{ src: "Your silk will fade here.", ar: "سيتلاشى حريرك هنا.", score: 84 }] }); },
    set_translation: (src, ar) => { const l = lines.find((x) => x[0] === src); l[1] = ar; l[2] = ar ? (ar === src ? "copied" : "translated") : "untranslated"; return ok({ status: l[2], counts: counts() }); },
    set_status: (srcs, st) => { lines.filter((l) => srcs.includes(l[0])).forEach((l) => { l[2] = st; }); return ok({ counts: counts() }); },
    apply_methods: () => ok({ engine_name: project?.engine_name, known: true, chosen: "inject", methods: [
      { id: "inject", label: "حقن ملفات جديدة", label_en: "Inject new files", works: true, desc: "BepInEx و XUnity وإضافة مُعرّب للخط والاتجاه." },
      { id: "replace", label: "استبدال ملفات اللعبة", label_en: "Replace game files", works: false, desc: "لم أجد جدول نصوص معروفاً في ملفات هذه اللعبة." },
      { id: "folder", label: "ملفات في مجلد منفصل", label_en: "Files in a separate folder", works: true, desc: "تُنسخ الملفات المعرّبة إلى مجلد خارج اللعبة." }] }),
  };
  const handler = { get: (o, k) => o[k] || (() => ok()) };
  setTimeout(() => {
    window.pywebview = { api: new Proxy(api, handler) };
    window.dispatchEvent(new Event("pywebviewready"));
  }, 50);
})();
