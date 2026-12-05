// Muarrib UI. Talks to Python through window.pywebview.api (see webapp.py / service.py).
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
let api = null;
let S = null;            // state from service.state()
let game = null;         // current game info
let busy = false;
let rvOffset = 0;
let rvRows = [];
let proposals = [];

// ------------------------------------------------------------------ helpers
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "show" + (err ? " err" : "");
  clearTimeout(t._h);
  t._h = setTimeout(() => (t.className = ""), 4200);
}
function log(text) {
  const d = document.createElement("div");
  d.textContent = text;
  if (/^خطأ|error/i.test(text)) d.className = "err";
  const box = $("#log");
  box.appendChild(d);
  while (box.childElementCount > 1500) box.firstChild.remove();
  box.scrollTop = box.scrollHeight;
}
async function call(name, ...args) {
  try {
    const r = await api[name](...args);
    if (r && r.ok === false && r.error) toast(r.error, true);
    return r;
  } catch (e) {
    toast(String(e), true);
    return { ok: false, error: String(e) };
  }
}
function fill(sel, map, value) {
  sel.innerHTML = "";
  for (const [k, v] of Object.entries(map)) {
    const o = document.createElement("option");
    o.value = k; o.textContent = v;
    sel.appendChild(o);
  }
  if (value !== undefined) sel.value = value;
}
function esc(s) { return String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

// ------------------------------------------------------------------ navigation
function go(page) {
  $$("nav a").forEach(a => a.classList.toggle("active", a.dataset.page === page));
  $$(".page").forEach(p => p.classList.toggle("active", p.id === "page-" + page));
  if (page === "review" && game) loadReview(true);
  if (page === "names" && game) loadNames();
  if (page === "images" && game) loadImages();
  if (page === "assistant" && game) loadNotes();
  if (page === "installer" && game) loadInstaller();
  if (page === "settings") { loadLm(); loadPrompts(); }
  if (["arabize", "names", "review", "assistant"].includes(page)) ensureModels();
}
$$("nav a").forEach(a => (a.onclick = () => go(a.dataset.page)));

// ------------------------------------------------------------------ events from Python
window.muarribEvents = (batch) => {
  for (const e of batch) {
    if (e.type === "log") log(e.text);
    else if (e.type === "assistant_step") $("#chatStep").textContent = e.text;
    else if (e.type === "notice") toast(e.text);
    else if (e.type === "progress") {
      const pct = e.total ? Math.round((100 * e.done) / e.total) : 0;
      $(".progress").classList.remove("busy");
      $("#progBar").style.width = pct + "%";
      $("#progText").textContent = `${e.done} / ${e.total}`;
    } else if (e.type === "busy") setBusy(e.busy, e.job);
    else if (e.type === "done") onDone(e);
  }
};
function setBusy(b, job) {
  busy = b;
  $("#btnStop").classList.toggle("hidden", !b);
  $(".progress").classList.toggle("busy", b);
  if (!b) { $("#progText").textContent = ""; }
  else { $("#progBar").style.width = "0"; $("#console").classList.add("open"); }
  $$("button.primary, #btnApply, #btnRemove, #btnCache, #btnImages, .mode").forEach(x => (x.disabled = b));
}
function onDone(e) {
  if (!e.ok) {
    toast(e.error || "فشلت العملية", true);
    if (e.job === "assistant") { $("#chatStep").textContent = ""; chatMsg("خطأ: " + (e.error || ""), "bot"); }
    return;
  }
  const r = e.result || {};
  if (r.game) setGame(r.game);
  if (e.job === "arabize") toast("انتهى التعريب ✓");
  if (e.job === "remove") toast("أُزيل التعريب");
  if (e.job === "images_detect" || e.job === "images_read") {
    toast(e.job === "images_detect" ? "انتهى تحديد الأماكن: راجعها واعتمدها" : "انتهى الاستخراج والترجمة: راجع النص واعتمده");
    if ($("#page-images").classList.contains("active")) loadImages();
  }
  if (e.job === "clear_cache") toast("مُسحت ذاكرة اللعبة");
  if (e.job === "assistant") {
    $("#chatStep").textContent = ""; chatMsg(r.answer || "", "bot"); renderAsstProps(r.proposals || []);
    if (r.chat) setChatHeader(r.chat.id, r.chat.title);
  }
  if (e.job === "review") showProposals(r.proposals || []);
  if (e.job === "names") { toast("جاهزة للمراجعة: اعتمد الأسماء أو عدّلها"); loadNames(); }
  if (e.job === "review_lookup" && (r.proposals || []).length) {
    // add to the proposals already shown (a newer proposal for the same line replaces the old one)
    const keep = proposals.filter(p => !r.proposals.some(n => n.src === p.src));
    showProposals(keep.concat(r.proposals));
  }
  if (e.job === "installer") {
    $("#instResult").innerHTML = `<p>✓ تم إنشاء البرنامج:</p><code>${esc(r.path)}</code> <button class="ghost small" id="btnReveal">فتح المجلد</button>`;
    $("#btnReveal").onclick = () => call("reveal", r.path);
    toast("تم إنشاء برنامج التثبيت ✓");
  }
  if (e.job === "lm" || e.job === "lm_download") loadLm();
}

// ------------------------------------------------------------------ games page
async function loadGames() {
  const list = await call("steam_games");
  const box = $("#games");
  box.innerHTML = "";
  if (!list || !list.length) { box.innerHTML = `<div class="muted">لم أجد ألعاب Steam. اختر مجلد اللعبة يدوياً.</div>`; return; }
  for (const g of list) box.appendChild(gameCard(g.name, g.path, "", g.appid));
  filterGames();
}
function gameCard(name, path, sub, appid) {
  const b = document.createElement("button");
  b.className = "game";
  b.dataset.name = name.toLowerCase();
  b.innerHTML = `<div class="art"></div><div class="meta"><b>${esc(name)}</b><small>${esc(sub || path)}</small></div>`;
  b.onclick = () => openGame(path);
  if (appid) call("game_art", appid).then(u => { if (u) b.querySelector(".art").style.backgroundImage = `url("${u}")`; });
  return b;
}
function filterGames() {
  const q = $("#gameFilter").value.trim().toLowerCase();
  $$("#games .game").forEach(c => c.classList.toggle("hidden", q && !c.dataset.name.includes(q)));
}
$("#gameFilter").oninput = filterGames;
$("#btnPickFolder").onclick = async () => { const p = await call("pick_folder"); if (p) openGame(p); };

function renderRecent() {
  const box = $("#recent");
  box.innerHTML = "";
  const rec = (S && S.recent) || [];
  $("#recentTitle").classList.toggle("hidden", !rec.length);
  for (const r of rec) box.appendChild(gameCard(r.name, r.path, `${r.engine} · ${r.path}`, r.appid));
}

async function openGame(path) {
  const r = await call("open_game", path);
  if (!r || !r.ok) return;
  setGame(r.game);
  newChatView();  // conversations belong to a game: a new game starts on a new one
  S = await call("state");
  renderRecent();
  go("arabize");
}

document.addEventListener("click", async e => {
  if (e.target.id !== "btnReapply" || !game) return;
  const lost = game.integrity || {};
  const r = await call("arabize", !(lost.updated || []).length, false);
  if (r && r.ok === false) toast(r.error);
});

function setGame(g) {
  game = g;
  document.body.classList.toggle("has-game", !!g);
  if (!g) return;
  $("#gName").textContent = g.name;
  $("#gEngine").textContent = g.engine_name + (g.unity_kind ? ` — ${g.unity_kind}` : "") + `  ·  ${g.path}`;
  $("#gMethod").textContent = g.method;
  $("#gStats").textContent = `ترجمات محفوظة لهذه اللعبة: ${g.cached}`;
  const badge = $("#gBadge");
  badge.textContent = g.installed ? "التعريب مثبت ✓" : "غير معرّبة";
  badge.className = "badge" + (g.installed ? " ok" : "");
  const lost = g.integrity || {};
  const restored = (lost.restored || []).length, updated = (lost.updated || []).length;
  $("#gLost").classList.toggle("hidden", !(restored || updated));
  if (restored || updated) {
    badge.textContent = "التعريب أُزيل جزئياً";
    badge.className = "badge warn";
    $("#gLostText").textContent = restored
      ? `أعاد Steam (فحص سلامة ملفات اللعبة) أو برنامج آخر ${restored} من ملفات اللعبة التي عدّلها مُعرّب إلى أصلها، `
        + "فاختفى جزء من التعريب (الخطوط العربية أو النصوص). إعادة التعريب تستعمل الترجمات المحفوظة ولا تحتاج النموذج."
      : `تحدّثت اللعبة وتغيّر ${updated} من ملفاتها التي عدّلها مُعرّب. أعد التعريب ليُطبَّق على النسخة الجديدة `
        + "(تُترجم النصوص الجديدة فقط، والباقي من الترجمات المحفوظة).";
  }
  $("#btnServer").classList.toggle("hidden", !(g.is_unity && !g.unity_pretranslate));
  $("#btnArabize").disabled = busy || !g.supported;
  $("#btnImages").classList.toggle("hidden", !g.images_supported);
  $("#gSizeCard").classList.toggle("hidden", !g.font_size_supported);
  $("#gFontCard").classList.toggle("hidden", !g.font_engines);
  if (g.font_engines) loadFonts();
  showSize(g.font_size || 100, false);
  const sg = $("#sideGame");
  sg.classList.add("show");
  sg.innerHTML = `<b>${esc(g.name)}</b><span class="muted">${esc(g.engine_name)}</span>`;
  call("game_glossary").then(x => ($("#gGlossary").value = (x && x.text) || ""));
  if (S && S.player_genders) fill($("#qPlayer"), S.player_genders, g.player_gender || "");
}
$("#qPlayer").onchange = async () => {
  const r = await call("set_player_gender", $("#qPlayer").value);
  if (r && r.ok) { game.player_gender = $("#qPlayer").value; toast("حُفظ جنس اللاعب لهذه اللعبة"); }
};

// ------------------------------------------------------------------ arabize page
async function quickSave() {
  await call("save_settings", { dialect: $("#qDialect").value, tashkeel: $("#qTashkeel").value, provider: $("#qProvider").value,
    translate_context: $("#qContext").checked });
}
["#qDialect", "#qTashkeel", "#qProvider", "#qContext"].forEach(s => ($(s).onchange = quickSave));
// Before translating: the game's names should be found and approved first, so every line uses the
// same Arabic names. The user may go on without them (asked once per game while Muarrib is open).
const namesSkipped = new Set();
function startArabize() { call("arabize", false, $("#optExport").checked); }
$("#btnArabize").onclick = async () => {
  const n = game && !namesSkipped.has(game.path) ? await call("names_list") : null;
  if (n && n.ok && (!n.extracted || n.pending)) {
    $("#namesDlgText").textContent = !n.extracted
      ? "لم تُستخرج أسماء الشخصيات والأماكن في هذه اللعبة بعد. استخراجها واعتمادها قبل التعريب يجعل كل الأسطر تستعمل نفس الأسماء العربية."
      : `${n.pending} اسماً لم تُعتمد بعد. الأسماء غير المعتمدة لا تدخل القاموس، فقد يترجمها النموذج بأشكال مختلفة.`;
    $("#namesDlg").showModal();
    return;
  }
  startArabize();
};
$("#btnNamesGo").onclick = () => { $("#namesDlg").close(); go("names"); };
$("#btnNamesSkip").onclick = () => { $("#namesDlg").close(); namesSkipped.add(game.path); startArabize(); };

// ------------------------------------------------------------------ names page
let nmRows = [], nmKinds = {}, nmGenders = {};
const NM_SOURCES = { engine: "بيانات اللعبة", text: "النصوص", web: "الإنترنت", glossary: "القاموس", user: "أضفته" };
async function loadNames() {
  const r = await call("names_list");
  if (!r || !r.ok) return;
  nmRows = r.names; nmKinds = r.kinds; nmGenders = r.genders || {};
  renderNames();
}
async function saveNames(entries, quiet) {
  const r = await call("names_save", entries);
  if (r && r.ok) {
    if (!quiet) toast(`المعتمد: ${r.approved} | غير المعتمد: ${r.pending}`);
    call("game_glossary").then(x => ($("#gGlossary").value = (x && x.text) || ""));
  }
  return r;
}
function renderNames() {
  const q = $("#nmSearch").value.trim().toLowerCase();
  const pendingOnly = $("#nmPending").checked;
  const rows = nmRows.filter(n => (!pendingOnly || !n.approved) && (!q || n.src.toLowerCase().includes(q) || (n.ar || "").includes(q)));
  const done = nmRows.filter(n => n.approved).length;
  $("#nmCount").textContent = nmRows.length
    ? `${nmRows.length} اسماً: ${done} معتمد، ${nmRows.length - done} ينتظر قرارك. المعروض ${rows.length}.`
    : "لا أسماء بعد. اضغط «استخراج الأسماء».";
  const t = $("#nmTable");
  t.innerHTML = `<div class="tr head"><input type="checkbox" id="nmAll" title="تحديد كل المعروض"><span>الاسم في اللعبة</span><span>بالعربية (انقر للتعديل)</span><span>النوع</span><span title="جنس الشخصية: يُخبَر به النموذج مع كل سطر تقوله (Ren'Py)">الجنس</span><span>الحالة</span></div>`;
  for (const n of rows.slice(0, 600)) {
    const d = document.createElement("div");
    d.className = "tr" + (n.approved ? " approved" : "");
    const kinds = Object.entries(nmKinds).map(([k, v]) => `<option value="${k}"${k === n.kind ? " selected" : ""}>${esc(v)}</option>`).join("");
    d.innerHTML = `<input type="checkbox" data-src="${esc(n.src)}">
      <div class="src">${esc(n.src)}<div class="meta">${n.count ? `${n.count} مرة · ` : ""}${(n.sources || []).map(s => esc(NM_SOURCES[s] || s)).join("، ")}</div></div>
      <input class="nm-ar" dir="rtl" value="${esc(n.ar || "")}" placeholder="بلا اقتراح بعد">
      <select class="nm-kind">${kinds}</select>
      <select class="nm-gender">${Object.entries(nmGenders).map(([k, v]) => `<option value="${k}"${k === (n.gender || "") ? " selected" : ""}>${esc(v)}</option>`).join("")}</select>
      <button class="ghost small nm-ok">${n.approved ? "✓ معتمد" : "اعتماد"}</button>`;
    const ar = d.querySelector(".nm-ar");
    ar.onchange = async () => { n.ar = ar.value.trim(); await saveNames([{ src: n.src, ar: n.ar, approved: n.approved && !!n.ar }], true); if (!n.ar) n.approved = false; renderNames(); };
    d.querySelector(".nm-kind").onchange = e => { n.kind = e.target.value; saveNames([{ src: n.src, kind: n.kind }], true); };
    d.querySelector(".nm-gender").onchange = e => { n.gender = e.target.value; saveNames([{ src: n.src, gender: n.gender }], true); };
    d.querySelector(".nm-ok").onclick = async () => {
      n.ar = ar.value.trim();
      if (!n.approved && !n.ar) { toast("اكتب الاسم بالعربية أولاً", true); return; }
      n.approved = !n.approved;
      await saveNames([{ src: n.src, ar: n.ar, approved: n.approved }], true);
      renderNames();
    };
    t.appendChild(d);
  }
  if (rows.length > 600) t.insertAdjacentHTML("beforeend", `<div class="tr muted small">… و${rows.length - 600} غيرها: استعمل البحث.</div>`);
  $("#nmAll").onchange = e => $$("#nmTable .tr:not(.head) input[type=checkbox]").forEach(cb => (cb.checked = e.target.checked));
}
function nmSelected() { return $$("#nmTable input[type=checkbox][data-src]:checked").map(cb => cb.dataset.src); }
$("#nmSearch").oninput = renderNames;
$("#nmPending").onchange = renderNames;
$("#btnNmExtract").onclick = () => call("names_extract", $("#nmWeb").checked, parseInt($("#nmMin").value, 10) || 3);
$("#btnNmSuggest").onclick = () => {
  const s = nmSelected().filter(x => !(nmRows.find(n => n.src === x) || {}).approved);
  if (!s.length) { toast("حدّد أسماء غير معتمدة أولاً", true); return; }
  call("names_suggest", s);
};
$("#btnNmApprove").onclick = async () => {
  const sel = new Set(nmSelected());
  const ok = nmRows.filter(n => sel.has(n.src) && n.ar);
  if (!ok.length) { toast("حدّد أسماء لها اسم عربي", true); return; }
  ok.forEach(n => (n.approved = true));
  await saveNames(ok.map(n => ({ src: n.src, ar: n.ar, approved: true })));
  renderNames();
};
$("#btnNmDelete").onclick = async () => {
  const sel = nmSelected();
  if (!sel.length) return;
  await saveNames(sel.map(src => ({ src, deleted: true })), true);
  nmRows = nmRows.filter(n => !sel.includes(n.src));
  renderNames();
};
$("#btnNmAdd").onclick = async () => {
  const src = (prompt("الاسم كما يظهر في اللعبة (بالإنجليزية):") || "").trim();
  if (!src) return;
  const ar = (prompt(`اسم «${src}» بالعربية (اتركه فارغاً ليقترحه النموذج):`) || "").trim();
  await saveNames([{ src, ar, approved: !!ar }], true);
  loadNames();
};
$("#btnApply").onclick = () => call("arabize", true, $("#optExport").checked);
$("#btnImages").onclick = () => go("images");
// Arabic text size per game: saved at once, written to the game by «apply saved translations»
function showSize(pct, changed) {
  $("#gSize").value = pct;
  $("#gSizeVal").textContent = `${pct}%`;
  // the button only matters once the game has the Arabization in it
  $("#btnSizeApply").classList.toggle("hidden", !(changed && game && game.installed));
}
let sizeTimer = null;
async function saveSize(pct) {
  const r = await call("set_font_size", pct);
  if (!r || r.ok === false) return;  // call() already showed the error
  if (game) game.font_size = r.font_size;
  showSize(r.font_size, true);
  if (!game.installed) toast(`سيُستعمل حجم ${r.font_size}% عند التعريب`);
}
$("#gSize").oninput = e => {
  $("#gSizeVal").textContent = `${e.target.value}%`;
  clearTimeout(sizeTimer);
  sizeTimer = setTimeout(() => saveSize(+e.target.value), 350);
};
$("#btnSizeReset").onclick = () => saveSize(100);
$("#btnSizeApply").onclick = async () => {
  const r = await call("arabize", true, false);
  if (r && r.ok !== false) $("#btnSizeApply").classList.add("hidden");
};
$("#btnRemove").onclick = () => { if (confirm("إزالة التعريب وإعادة ملفات اللعبة الأصلية؟ الترجمات تبقى محفوظة.")) call("remove_arabization"); };
// ------------------------------------------------------------------ assistant page
let chatImage = null;  // data: URL of the attached screenshot
let chatThumb = null;  // a small copy of it, kept in the conversation history
let chatId = null;     // the open conversation (null until its first message is saved)
// Light formatting for the model's replies: **bold**, `code`, and > quote markers removed
function renderReply(text) {
  return esc(text)
    .replace(/^&gt; ?/gm, "")
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/`([^`\n]+)`/g, "<code>$1</code>");
}
function chatMsg(text, who, img) {
  const d = document.createElement("div");
  d.className = "msg " + who;
  if (who === "bot") {
    d.innerHTML = renderReply(text);
  } else {
    d.textContent = text;
  }
  if (img) { const i = document.createElement("img"); i.src = img; i.alt = "لقطة شاشة"; d.appendChild(i); }
  $("#chatLog").appendChild(d);
  $("#chatLog").scrollTop = $("#chatLog").scrollHeight;
}
// Screenshots go to a model with a small context: shrink them to 1280 px wide first
function attachImage(file) {
  if (!file || !file.type.startsWith("image/")) return;
  const fr = new FileReader();
  fr.onload = () => {
    const im = new Image();
    im.onload = () => {
      const k = Math.min(1, 1280 / im.width);
      const c = document.createElement("canvas");
      c.width = Math.round(im.width * k); c.height = Math.round(im.height * k);
      c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
      chatImage = c.toDataURL("image/jpeg", 0.9);
      // a small copy for the conversation history
      const k2 = Math.min(1, 360 / im.width), t = document.createElement("canvas");
      t.width = Math.round(im.width * k2); t.height = Math.round(im.height * k2);
      t.getContext("2d").drawImage(im, 0, 0, t.width, t.height);
      chatThumb = t.toDataURL("image/jpeg", 0.75);
      const box = $("#chatImgBox"); box.innerHTML = "";
      const th = document.createElement("img"); th.src = chatImage; th.alt = "لقطة مرفقة"; box.appendChild(th);
      $("#chatImg").classList.remove("hidden");
    };
    im.src = fr.result;
  };
  fr.readAsDataURL(file);
}
function clearImage() { chatImage = null; chatThumb = null; $("#chatImg").classList.add("hidden"); $("#chatImgBox").innerHTML = ""; }
$("#chatFile").onchange = e => { attachImage(e.target.files[0]); e.target.value = ""; };
$("#btnImgDel").onclick = clearImage;
$("#chatIn").addEventListener("paste", e => {
  const f = [...(e.clipboardData || {}).files || []].find(x => x.type.startsWith("image/"));
  if (f) { e.preventDefault(); attachImage(f); }
});
$("#chatIn").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); } });
$("#btnChatSend").onclick = sendChat;
$("#chatWeb").onchange = async () => {
  await call("save_settings", { assistant_web: $("#chatWeb").checked });
  S.settings.assistant_web = $("#chatWeb").checked;
};
async function sendChat() {
  const text = $("#chatIn").value.trim();
  if ((!text && !chatImage) || busy) return;
  chatMsg(text || "ما المشكلة في هذه اللقطة؟", "user", chatImage);
  const r = await call("assistant_send", text, chatImage, chatThumb, $("#chatWeb").checked);
  if (r && r.ok) { $("#chatIn").value = ""; clearImage(); $("#chatStep").textContent = "يفكر… (أول رسالة تحمّل النموذج، دقيقة تقريباً)"; }
}

// ---- conversation history
function setChatHeader(id, title) {
  chatId = id || null;
  $("#chatTitle").textContent = title || "محادثة جديدة";
  $("#btnChatRename").classList.toggle("hidden", !chatId);
  $("#btnChatDelete").classList.toggle("hidden", !chatId);
}
function newChatView() {
  $("#chatLog").innerHTML = "";
  chatMsg("محادثة جديدة. كيف أساعدك؟", "bot");
  renderAsstProps([]);
  setChatHeader(null, "");
}
$("#btnChatReset").onclick = async () => { await call("assistant_reset"); newChatView(); };

async function openChat(id) {
  const r = await call("assistant_open", id);
  if (!r || !r.ok) return;
  $("#chatLog").innerHTML = "";
  for (const m of r.display) chatMsg(m.text || (m.img ? "لقطة شاشة" : ""), m.who, m.img || null);
  renderAsstProps(r.proposals || []);
  setChatHeader(r.id, r.title);
  $("#historyDlg").close();
}
async function renameChat(id, current) {
  const t = prompt("اسم المحادثة:", current || "");
  if (t === null || !t.trim()) return false;
  const r = await call("assistant_rename", id, t.trim());
  if (r && r.ok && id === chatId) $("#chatTitle").textContent = t.trim();
  return !!(r && r.ok);
}
async function deleteChat(id, title) {
  if (!confirm(`حذف المحادثة «${title || ""}» نهائياً؟ الاقتراحات التي قبلتها تبقى مطبّقة.`)) return false;
  const r = await call("assistant_delete", id);
  if (!r || !r.ok) return false;
  if (id === chatId) newChatView();
  toast("حُذفت المحادثة");
  return true;
}
function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleDateString("ar", { day: "numeric", month: "short" }) + " " + d.toLocaleTimeString("ar", { hour: "2-digit", minute: "2-digit" });
}
async function loadHistory() {
  const q = $("#histSearch").value.trim();
  const box = $("#histList");
  const rows = q ? ((await call("assistant_search", q)) || {}).results || []
                 : ((await call("assistant_list")) || {}).chats || [];
  box.innerHTML = rows.length ? "" : `<p class="muted small">${q ? "لا نتائج." : "لا محادثات محفوظة لهذه اللعبة بعد."}</p>`;
  for (const c of rows) {
    const d = document.createElement("div");
    d.className = "hist-row" + (c.id === chatId ? " current" : "");
    const meta = [fmtDate(c.updated), c.count ? `${c.count} رسالة` : "", c.pending ? `${c.pending} اقتراح معلّق` : ""].filter(Boolean).join(" · ");
    d.innerHTML = `<div><b>${esc(c.title || "بلا عنوان")}</b><small>${esc(meta)}</small>${c.snippet ? `<div class="snip">${esc(c.snippet)}</div>` : ""}</div>
      <div class="acts"><button class="ghost small" data-act="rename">إعادة تسمية</button><button class="danger ghost small" data-act="delete">حذف</button></div>`;
    d.onclick = e => { if (!e.target.closest("button")) openChat(c.id); };
    d.querySelector('[data-act="rename"]').onclick = async () => { if (await renameChat(c.id, c.title)) loadHistory(); };
    d.querySelector('[data-act="delete"]').onclick = async () => { if (await deleteChat(c.id, c.title)) loadHistory(); };
    box.appendChild(d);
  }
}
let histTimer = null;
$("#histSearch").oninput = () => { clearTimeout(histTimer); histTimer = setTimeout(loadHistory, 250); };
$("#btnChatHistory").onclick = () => { $("#histSearch").value = ""; loadHistory(); $("#historyDlg").showModal(); };
$("#btnHistClose").onclick = () => $("#historyDlg").close();
$("#btnChatRename").onclick = () => renameChat(chatId, $("#chatTitle").textContent);
$("#btnChatDelete").onclick = () => deleteChat(chatId, $("#chatTitle").textContent);
const PROP_KIND = { fix: "تصحيح ترجمة", glossary: "إضافة للقاموس", replace: "استبدال في كل الترجمات", reapply: "تطبيق على اللعبة",
  batch: "إعادة ترجمة مجموعة", note: "ملاحظة للعبة" };

// ------------------------------------------------------------------ game notes (assistant page)
// About how many tokens the notes cost the model each message (same estimate as Python's)
function estimateTokens(t) {
  const ar = (t.match(/[؀-ۿﭐ-﷿ﹰ-﻿]/g) || []).length;
  const other = t.replace(/\s/g, "").length - ar;
  return Math.ceil(ar / 2.5 + other / 4 + (t.match(/\n/g) || []).length);
}
let notesLimit = 0, notesCtx = 0;
function showNotesCount() {
  const n = estimateTokens($("#gNotes").value.trim());
  const pill = $("#notesCount");
  pill.textContent = `≈ ${n} / ${notesLimit} رمز · سياق المساعد ${notesCtx}`;
  pill.title = "تقدير تقريبي لعدد الرموز (التوكن) التي تأخذها الملاحظات من سياق المساعد مع كل رسالة. الحد 10% من السياق.";
  pill.classList.toggle("over", n > notesLimit);
}
async function loadNotes() {
  const r = await call("game_notes");
  if (!r || !r.ok) return;
  notesLimit = r.limit; notesCtx = r.context;
  $("#gNotes").value = r.text || "";
  showNotesCount();
}
$("#gNotes").oninput = showNotesCount;
$("#btnNotesSave").onclick = async () => {
  const r = await call("save_game_notes", $("#gNotes").value);
  if (r && r.ok) { notesLimit = r.limit; notesCtx = r.context; showNotesCount(); toast("حُفظت ملاحظات اللعبة"); }
};
// A group retranslation: every line with a checkbox and editable new text; accepting saves the checked ones
function batchCard(p, d) {
  const who = [p.speaker && `المتكلم: ${p.speaker}`, p.search && `البحث: ${p.search}`].filter(Boolean).join(" · ");
  d.insertAdjacentHTML("beforeend", `<div class="new-instr">${esc(p.instruction)}</div>
    <div class="kind">${p.lines} سطراً${who ? " · " + esc(who) : ""}</div><div class="batch"></div>`);
  const list = d.querySelector(".batch");
  const pending = p.status === "pending";
  for (const it of p.items) {
    const row = document.createElement("div");
    row.className = "brow" + (!pending && !it.accepted ? " off" : "");
    row.innerHTML = `${pending ? `<input type="checkbox" checked>` : `<span>${it.accepted ? "✓" : "✗"}</span>`}
      <div><div class="en">${esc(it.english)}</div><div class="old">${esc(it.old)}</div>
      <div class="new"${pending ? ' contenteditable="true"' : ""}>${esc(it.arabic)}</div></div>`;
    row._item = it;
    list.appendChild(row);
  }
  if (!pending) return;
  const bar = document.createElement("div");
  bar.className = "row gap"; bar.style.marginTop = "8px";
  bar.innerHTML = `<button class="primary small">قبول المحدد</button><button class="ghost small">تحديد الكل</button><button class="ghost small">رفض الكل</button>`;
  const [ok, all, no] = bar.querySelectorAll("button");
  all.onclick = () => {
    const boxes = $$(".brow input", list), on = boxes.some(b => !b.checked);
    boxes.forEach(b => (b.checked = on));
  };
  ok.onclick = async () => {
    const kept = $$(".brow", list).filter(r => r.querySelector("input").checked)
      .map(r => ({ english: r._item.english, arabic: r.querySelector(".new").textContent.trim() }));
    if (!kept.length) { toast("حدّد سطراً واحداً على الأقل", true); return; }
    const r = await call("assistant_decide", p.id, true, kept);
    if (r && r.ok) { toast(`حُفظت ${kept.length} ترجمة ✓`); refreshAsstProps(); }
  };
  no.onclick = async () => { await call("assistant_decide", p.id, false, null); refreshAsstProps(); };
  d.appendChild(bar);
}
function renderAsstProps(list) {
  const box = $("#asstProps");
  box.innerHTML = "";
  if (!list.length) { box.innerHTML = `<p class="muted small">لا اقتراحات بعد.</p>`; return; }
  for (const p of [...list].reverse()) {
    const d = document.createElement("div");
    d.className = "aprop";
    let body = "";
    if (p.kind === "fix") body = `<div class="en">${esc(p.english)}</div>${p.old ? `<div class="old">${esc(p.old)}</div>` : ""}<div class="new">${esc(p.arabic)}</div>${p.reason ? `<div class="kind">${esc(p.reason)}</div>` : ""}`;
    else if (p.kind === "glossary") body = `<div class="en">${esc(p.english)}</div>${p.old ? `<div class="old">${esc(p.old)}</div>` : ""}<div class="new">${esc(p.arabic)}</div>`;
    else if (p.kind === "replace") body = `<div class="old">${esc(p.old_arabic)}</div><div class="new">${esc(p.new_arabic)}</div><div class="kind">${p.lines} سطراً</div>`;
    else if (p.kind === "note") body = `<div class="new">${esc(p.text)}</div><div class="kind">تُضاف لملاحظات اللعبة ويتذكرها المساعد في كل محادثة</div>`;
    else if (p.kind === "reapply") body =`<div>إعادة بناء التعريب من الترجمات المحفوظة ليظهر ما قبلته في اللعبة.</div>`;
    d.innerHTML = `<div class="kind">#${p.id} · ${PROP_KIND[p.kind] || p.kind}</div>${body}`;
    if (p.kind === "batch") {
      batchCard(p, d);
      if (p.status !== "pending") d.insertAdjacentHTML("beforeend", `<div class="done">${p.status === "accepted" ? "✓ مقبول" : "✗ مرفوض"}</div>`);
    } else if (p.status === "pending") {
      const nw = d.querySelector(".new");
      if (nw) nw.contentEditable = "true";  // the user may adjust the text before accepting
      const row = document.createElement("div");
      row.className = "row gap"; row.style.marginTop = "8px";
      row.innerHTML = `<button class="primary small">قبول</button><button class="ghost small">رفض</button>`;
      const [ok, no] = row.querySelectorAll("button");
      ok.onclick = async () => {
        const r = await call("assistant_decide", p.id, true, nw ? nw.textContent : null);
        if (r && r.ok) { toast("طُبّق الاقتراح ✓"); refreshAsstProps(); }
      };
      no.onclick = async () => { await call("assistant_decide", p.id, false, null); refreshAsstProps(); };
      d.appendChild(row);
    } else {
      d.insertAdjacentHTML("beforeend", `<div class="done">${p.status === "accepted" ? "✓ مقبول" : "✗ مرفوض"}</div>`);
    }
    box.appendChild(d);
  }
}
async function refreshAsstProps() {
  const r = await call("assistant_proposals");
  if (r) renderAsstProps(r.proposals || []);
  loadNotes();  // an accepted note shows in the notes card
}

// per-game cache: saved translations, work files, downloaded tools, glossary
const KIND_LABELS = { translations: "الترجمات المحفوظة", work: "ملفات العمل (نصوص مستخرجة وخطوط)",
  tools: "الأدوات المنزّلة لها (BepInEx و XUnity)", glossary: "قاموس الأسماء وملاحظات اللعبة" };
$("#btnCache").onclick = async () => {
  const r = await call("cache_info");
  if (!r || !r.ok) return;
  $("#cacheGame").textContent = r.name;
  $$("#cacheDlg input[data-kind]").forEach(box => {
    const k = box.dataset.kind, p = r.parts[k] || { files: 0, mb: 0 };
    const extra = k === "translations" ? `${r.count} ترجمة، ` : "";
    box.nextElementSibling.textContent = `${KIND_LABELS[k]}: ${p.files ? `${extra}${p.mb} م.ب` : "فارغ"}`;
    box.disabled = !p.files;
    if (!p.files) box.checked = false;
  });
  $("#cacheDlg").showModal();
};
$("#btnCacheNo").onclick = () => $("#cacheDlg").close();
$("#btnCacheGo").onclick = () => {
  const kinds = $$("#cacheDlg input[data-kind]:checked").map(b => b.dataset.kind);
  if (!kinds.length) return;
  $("#cacheDlg").close();
  call("clear_cache", kinds);
};
$("#btnSaveGloss").onclick = async () => { const r = await call("save_game_glossary", $("#gGlossary").value); if (r && r.ok) toast(`حُفظ القاموس (${r.count})`); };
$("#btnServer").onclick = async () => {
  const r = await call("toggle_server");
  if (r && r.ok) $("#btnServer").textContent = r.server ? "إيقاف خادم الترجمة" : "تشغيل خادم الترجمة";
};

// ------------------------------------------------------------------ review page
async function loadReview(reset) {
  if (reset) { rvOffset = 0; rvRows = []; }
  const r = await call("review_rows", $("#rvSearch").value, $("#rvIssues").checked, rvOffset, 200);
  if (!r) return;
  rvRows = reset ? r.rows : rvRows.concat(r.rows);
  rvOffset = rvRows.length;
  $("#rvCount").textContent = `المعروض ${rvRows.length} من ${r.matched} (المجموع ${r.total})`;
  $("#rvMore").classList.toggle("hidden", rvRows.length >= r.matched);
  renderReview();
}
function renderReview() {
  const t = $("#rvTable");
  t.innerHTML = `<div class="tr head"><input type="checkbox" id="rvAll" title="تحديد كل الأسطر المعروضة"><span>النص الأصلي</span><span>الترجمة (انقر للتعديل${game && game.size_tag ? "، وحدّد كلمات لتكبيرها أو تصغيرها" : ""})</span></div>`;
  rvRows.forEach((row, i) => {
    const d = document.createElement("div");
    d.className = "tr";
    d.innerHTML = `<input type="checkbox" data-i="${i}"><div class="src">${esc(row.src)}</div>
      <div class="ar" contenteditable="true" dir="rtl">${esc(row.ar)}</div>
      ${row.kept ? `<div class="issues"><span class="tag kept">بالنص الأصلي</span></div>` : ""}
      ${row.issues.length ? `<div class="issues">${row.issues.map(x => `<span class="tag">${esc(x)}</span>`).join("")}</div>` : ""}
      <div class="note hidden"><input placeholder="ما الخطأ في هذه الترجمة؟ (مثال: المعنى خطأ، الاسم يجب أن يكون …)"></div>`;
    const ar = d.querySelector(".ar");
    ar._save = async () => {
      const v = ar.innerText.replace(/\n$/, "");
      if (v !== row.ar) { row.ar = v; await call("review_save", row.src, v); toast("حُفظ التعديل"); }
    };
    ar.onblur = () => { hideSizeBar(); ar._save(); };
    const cb = d.querySelector("input[type=checkbox]");
    cb.onchange = () => d.querySelector(".note").classList.toggle("hidden", !cb.checked);
    if (S.settings.review_web === "manual") {
      // search the internet for this line, then the model proposes a fix
      const b = document.createElement("button");
      b.className = "ghost small lookup";
      b.title = "ابحث في الإنترنت عن معنى هذا السطر ثم اقترح تصحيحاً";
      b.textContent = "🔎";
      b.onclick = () => call("review_lookup", row.src, row.ar, d.querySelector(".note input").value.trim());
      d.querySelector(".src").appendChild(b);
    }
    t.appendChild(d);
  });
  // select every shown row (without opening each row's note box)
  $("#rvAll").onchange = e => $$("#rvTable .tr:not(.head) input[type=checkbox]").forEach(cb => (cb.checked = e.target.checked));
}
// Resize part of a translation: select words in a translation cell and a small bar offers sizes.
// The markup depends on the engine (game.size_tag): TMP/UI.Text "<size=120%>" or Ren'Py "{size=*1.2}".
const SIZE_STEPS = [80, 120, 150, 200];
const SIZE_ANY = /<size=[^<>\n]{1,20}>|<\/size>|\{size=[^{}\n]{1,20}\}|\{\/size\}/g;
function sizeTags(pct) {
  if (game && game.size_tag === "renpy") return [`{size=*${+(pct / 100).toFixed(2)}}`, "{/size}"];
  return [`<size=${pct}%>`, "</size>"];
}
// Offsets of the selection inside the cell's plain text (cells hold text only, no elements)
function selOffsets(cell) {
  const sel = window.getSelection();
  if (!sel.rangeCount) return null;
  const r = sel.getRangeAt(0);
  if (!cell.contains(r.startContainer) || !cell.contains(r.endContainer)) return null;
  const pre = document.createRange();
  pre.selectNodeContents(cell);
  pre.setEnd(r.startContainer, r.startOffset);
  const start = pre.toString().length;
  return { start, end: start + r.toString().length };
}
// Wrap text[start:end] in a size tag. Size tags already inside the selection, or wrapping exactly
// that selection, are replaced instead of nested; pct = 0 only removes them.
function applySize(text, start, end, pct) {
  let before = text.slice(0, start), mid = text.slice(start, end), after = text.slice(end);
  // the selection usually leaves out the tags around it: take them in when they wrap it exactly
  const open = before.match(/(<size=[^<>\n]{1,20}>|\{size=[^{}\n]{1,20}\})$/);
  const close = after.match(/^(<\/size>|\{\/size\})/);
  if (open && close) { before = before.slice(0, -open[0].length); after = after.slice(close[0].length); }
  // keep the spaces at the edges of the selection outside the tag
  const lead = mid.match(/^\s*/)[0], trail = mid.slice(lead.length).match(/\s*$/)[0];
  mid = mid.slice(lead.length, mid.length - trail.length).replace(SIZE_ANY, "");
  if (!mid) return text;
  const [o, c] = pct ? sizeTags(pct) : ["", ""];
  return before + lead + o + mid + c + trail + after;
}
function sizeBar() {
  let bar = $("#sizeBar");
  if (bar) return bar;
  bar = document.createElement("div");
  bar.id = "sizeBar";
  bar.className = "size-bar hidden";
  bar.innerHTML = SIZE_STEPS.map(p => `<button class="ghost small" data-p="${p}" title="حجم ${p}% من النص العادي">${p < 100 ? "أصغر" : "أكبر"} ${p}%</button>`).join("")
    + `<button class="ghost small" data-p="0" title="أزل وسم الحجم من الجزء المحدد">الحجم العادي</button>`;
  // keep the selection and the cell's focus while clicking the bar
  bar.onmousedown = e => e.preventDefault();
  bar.onclick = e => {
    const b = e.target.closest("button");
    const cell = bar._cell;
    if (!b || !cell) return;
    const o = selOffsets(cell);
    if (!o || o.start === o.end) return;
    const text = cell.textContent;
    const out = applySize(text, o.start, o.end, +b.dataset.p);
    if (out === text) return;
    cell.textContent = out;
    hideSizeBar();
    cell._save();
  };
  document.body.appendChild(bar);
  return bar;
}
function hideSizeBar() { const b = $("#sizeBar"); if (b) b.classList.add("hidden"); }
document.addEventListener("selectionchange", () => {
  if (!game || !game.size_tag) return hideSizeBar();
  const sel = window.getSelection();
  const node = sel.rangeCount && sel.getRangeAt(0).commonAncestorContainer;
  const cell = node && (node.nodeType === 1 ? node : node.parentElement).closest("#rvTable .ar[contenteditable]");
  if (!cell || sel.isCollapsed) return hideSizeBar();
  const bar = sizeBar(), rect = sel.getRangeAt(0).getBoundingClientRect();
  bar._cell = cell;
  bar.classList.remove("hidden");
  bar.style.top = Math.max(8, rect.top - bar.offsetHeight - 8) + "px";
  bar.style.left = Math.max(8, Math.min(window.innerWidth - bar.offsetWidth - 8, rect.left + rect.width / 2 - bar.offsetWidth / 2)) + "px";
});

// Per-game Arabic font: a list of the fonts folder's Arabic fonts, with a sample in the chosen one
const fontFaces = {};
async function loadFonts(selected) {
  const r = await call("font_list");
  if (!r) return;
  const sel = $("#gFont");
  sel.innerHTML = `<option value="">الافتراضي (Changa Bold)</option>`
    + r.fonts.filter(f => f.file !== r.default).map(f => `<option value="${esc(f.file)}">${esc(f.name)}</option>`).join("");
  sel.value = selected !== undefined ? selected : r.current;
  showFontSample(sel.value || r.default);
}
async function showFontSample(file) {
  const box = $("#gFontSample");
  if (!fontFaces[file]) {
    const r = await call("font_preview", file);
    if (!r || !r.ok) return;
    const face = new FontFace("muarrib-sample-" + Object.keys(fontFaces).length, `url(${r.url})`);
    try { await face.load(); } catch (e) { return toast("تعذر عرض هذا الخط", true); }
    document.fonts.add(face);
    fontFaces[file] = face.family;
  }
  box.style.fontFamily = `"${fontFaces[file]}"`;
}
$("#gFont").onchange = async () => {
  const v = $("#gFont").value;
  const r = await call("set_game_font", v);
  if (r && r.ok) { toast("حُفظ خط هذه اللعبة. اضغط «تطبيق الترجمات المحفوظة» ليظهر فيها"); showFontSample(v || "Changa_Bold.ttf"); }
};
$("#btnFontAdd").onclick = async () => {
  const p = await call("pick_file", "ملفات الخطوط (*.ttf;*.otf)");
  if (!p) return;
  const r = await call("add_font", p);
  if (r && r.ok) {
    await call("set_game_font", r.file);
    loadFonts(r.file);
    toast("أُضيف الخط واختير لهذه اللعبة");
  }
};

// Review's internet search: off / the model decides / every flagged line / only from the 🔎 button
function fillReviewWeb() {
  const sel = $("#rvWeb");
  if (!sel || !S.review_web_modes) return;
  fill(sel, S.review_web_modes, S.settings.review_web || "off");
}
$("#rvWeb").onchange = async () => {
  const v = $("#rvWeb").value;
  await call("save_settings", { review_web: v });
  S.settings.review_web = v;
  renderReview();
  toast(v === "off" ? "البحث في الإنترنت متوقف للتدقيق" : "حُفظ: " + S.review_web_modes[v]);
};
function selectedRows() {
  return $$("#rvTable input[type=checkbox]:checked").map(cb => {
    const row = rvRows[+cb.dataset.i];
    const note = cb.closest(".tr").querySelector(".note input").value.trim();
    return { src: row.src, ar: row.ar, note };
  });
}
let rvTimer = null;
$("#rvSearch").oninput = () => { clearTimeout(rvTimer); rvTimer = setTimeout(() => loadReview(true), 300); };
$("#rvIssues").onchange = () => loadReview(true);
$("#rvMore").onclick = () => loadReview(false);
$("#btnRvDelete").onclick = async () => {
  const sel = selectedRows();
  if (!sel.length) return toast("حدد أسطراً أولاً", true);
  if (!confirm(`حذف ${sel.length} ترجمة لتُعاد ترجمتها في التعريب القادم؟`)) return;
  await call("review_delete", sel.map(s => s.src));
  loadReview(true);
};
$("#btnRvKeep").onclick = async () => {
  const sel = selectedRows();
  if (!sel.length) return toast("حدد أسطراً أولاً", true);
  if (!confirm(`إرجاع ${sel.length} سطراً للنص الأصلي؟ ستظهر في اللعبة بلغتها الأصلية بعد «تطبيق على اللعبة».`)) return;
  const r = await call("review_keep_original", sel.map(x => x.src));
  if (r && r.ok) { toast(`أُرجع ${r.count} سطراً للنص الأصلي`); loadReview(true); }
};
$("#btnRvApply").onclick = () => call("arabize", true, false);
$("#btnNotesSend").onclick = () => {
  const sel = selectedRows();
  if (!sel.length) return toast("حدد الأسطر واكتب ملاحظتك لكل منها", true);
  call("review_model", "notes", sel);
};
$$(".mode").forEach(b => (b.onclick = () => {
  const m = b.dataset.mode;
  if (m === "notes") {
    toast("حدد الأسطر في الجدول، اكتب ملاحظتك تحت كل سطر، ثم اضغط «أرسل المحدد مع ملاحظاتي»");
    $("#rvSearch").focus();
    return;
  }
  if (m === "full" && !confirm("المراجعة الكاملة تمر على كل الترجمات وقد تأخذ وقتاً طويلاً. متابعة؟")) return;
  call("review_model", m);
}));
function showProposals(list) {
  proposals = list;
  $("#proposals").classList.toggle("hidden", !list.length);
  $("#propCount").textContent = list.length;
  if (!list.length) { toast("لم يقترح النموذج أي تصحيح"); return; }
  const box = $("#propList");
  box.innerHTML = "";
  list.forEach((p, i) => {
    const d = document.createElement("div");
    d.className = "prop";
    d.innerHTML = `<input type="checkbox" checked data-i="${i}"><div>
      <div class="src">${esc(p.src)}</div>
      <div class="old">${esc(p.ar)}</div>
      <div class="new" contenteditable="true" dir="rtl">${esc(p.fix)}</div>
      ${p.why ? `<div class="why">${esc(p.why)}</div>` : ""}</div>`;
    box.appendChild(d);
  });
  go("review");
  $("#proposals").scrollIntoView({ behavior: "smooth" });
}
$("#btnAcceptAll").onclick = () => $$("#propList input").forEach(c => (c.checked = true));
$("#btnSaveProps").onclick = async () => {
  const acc = $$("#propList .prop").filter(d => d.querySelector("input").checked).map(d => {
    const p = proposals[+d.querySelector("input").dataset.i];
    return { src: p.src, ar: d.querySelector(".new").innerText.trim() };
  });
  if (!acc.length) return toast("لم تحدد أي تصحيح", true);
  const r = await call("review_apply", acc);
  if (r && r.ok) {
    toast(`حُفظ ${r.count} تصحيحاً. اضغط «تطبيق على اللعبة» لتظهر.`);
    $("#proposals").classList.add("hidden");
    loadReview(true);
  }
};

// ------------------------------------------------------------------ installer page
async function loadInstaller() {
  const r = await call("installer_info");
  const box = $("#instInfo");
  if (!r || !r.ok) { box.innerHTML = `<p class="muted">${esc((r && r.error) || "")}</p>`; return; }
  if (!r.added && !r.patched.length) {
    box.innerHTML = `<p>لا يوجد تعريب مثبت في هذه اللعبة بعد. عرّبها أولاً من صفحة «التعريب».</p>`;
    $("#btnBuild").disabled = true;
    return;
  }
  $("#btnBuild").disabled = busy;
  box.innerHTML = `<h2>محتوى التعريب</h2>
    <p>${r.added} ملف مضاف (${Math.round(r.size_kb / 1024 * 10) / 10} MB)` +
    (r.patched.length ? ` · ${r.patched.length} ملف من ملفات اللعبة معدّل: <code>${r.patched.map(esc).join("</code> <code>")}</code>` : "") + `</p>` +
    (r.template ? "" : `<p class="tag">قالب برنامج التثبيت غير موجود: شغّل tools\\build_installer.bat مرة واحدة.</p>`);
  if (!$("#instTitle").value) $("#instTitle").value = r.default_title;
  if (!$("#instOut").value) $("#instOut").value = r.default_out;
}
$("#btnInstOut").onclick = async () => { const p = await call("pick_save", $("#instOut").value.split(/[\\/]/).pop()); if (p) $("#instOut").value = p; };
$("#btnBuild").onclick = () => call("build_installer", $("#instTitle").value, $("#instAuthor").value, $("#instNotes").value, $("#instOut").value);

// ------------------------------------------------------------------ text files page
$("#btnTfPick").onclick = async () => { const p = await call("pick_file"); if (p) $("#tfPath").value = p; };
$("#btnTfScan").onclick = async () => {
  const list = await call("scan_text_files");
  const box = $("#tfList");
  box.innerHTML = list && list.length ? "" : `<p class="muted">لم أجد ملفات نصية.</p>`;
  (list || []).forEach(p => { const a = document.createElement("a"); a.textContent = p; a.onclick = () => ($("#tfPath").value = p); box.appendChild(a); });
};
$("#btnTfGo").onclick = () => call("translate_text_file", $("#tfPath").value, $("#tfInPlace").checked);

// ------------------------------------------------------------------ settings page
async function loadLm() {
  $("#lmStatus").textContent = "جاري الفحص…";
  const r = await call("lm_status");
  if (!r) return;
  if (!r.installed) { $("#lmStatus").innerHTML = "LM Studio غير مثبت. نزّله من lmstudio.ai ثم أعد فتح مُعرّب."; return; }
  const sel = $("#sModel");
  sel.innerHTML = "";
  (r.models || []).forEach(m => { const o = document.createElement("option"); o.value = o.textContent = m; sel.appendChild(o); });
  if (r.selected && r.models.includes(r.selected)) sel.value = r.selected;
  lmModels = r.models || [];
  renderRoleBoxes();
  const parts = [r.server ? "الخادم يعمل ✓" : "الخادم متوقف (يُشغَّل تلقائياً عند التعريب)",
    r.loaded && r.loaded.length ? `المحمّل: ${r.loaded.join("، ")}` : "لا يوجد نموذج محمّل"];
  if (!r.models.length) parts.push(`⚠ لا يوجد نموذج ترجمة. الموصى به لجهازك: ${r.recommended_desc}`);
  $("#lmStatus").textContent = parts.join("   |   ");
}
$("#btnLmRefresh").onclick = loadLm;
$("#btnBrowser").onclick = () => call("browser_open");

// ------------------------------------------------------------------ the model's instructions (settings)
let prList = [];
function prCurrent() { return prList.find(p => p.key === $("#prKey").value); }
function prShow() {
  const p = prCurrent();
  if (!p) return;
  $("#prDesc").textContent = p.desc;
  $("#prText").value = p.text;
  $("#prEdited").classList.toggle("hidden", !p.edited);
  $("#prPreview").classList.add("hidden");
  prCountShow();
}
function prCountShow() {
  const p = prCurrent(), t = $("#prText").value;
  const changed = p && t.trim() !== p.default.trim();
  $("#prCount").textContent = `≈ ${estimateTokens(t)} رمز${changed ? " · يختلف عن الأصل" : ""}`;
}
async function loadPrompts() {
  const r = await call("prompts_list");
  if (!r || !r.ok) return;
  const keep = $("#prKey").value;
  prList = r.prompts;
  fill($("#prKey"), Object.fromEntries(prList.map(p => [p.key, p.label + (p.edited ? " ✎" : "")])), keep || prList[0].key);
  prShow();
}
$("#prKey").onchange = prShow;
$("#prText").oninput = prCountShow;
$("#btnPrSave").onclick = async () => {
  const r = await call("save_prompt", $("#prKey").value, $("#prText").value);
  if (r && r.ok) { toast(r.edited ? "حُفظت التعليمات المعدّلة" : "التعليمات كالأصل"); loadPrompts(); }
};
$("#btnPrReset").onclick = async () => {
  if (!confirm("إرجاع هذه التعليمات لنصها الأصلي؟")) return;
  const r = await call("reset_prompt", $("#prKey").value);
  if (r && r.ok) { toast("أُعيدت التعليمات الأصلية"); loadPrompts(); }
};
$("#btnPrPreview").onclick = async () => {
  const box = $("#prPreview");
  if (!box.classList.contains("hidden")) { box.classList.add("hidden"); return; }
  const r = await call("prompt_preview", $("#prKey").value);
  if (!r || !r.ok) return;
  box.textContent = `≈ ${r.tokens} رمز\n\n${r.text}`;
  box.classList.remove("hidden");
};
$("#sHeadless").onchange = async () => {
  const on = $("#sHeadless").checked;
  const r = await call("set_browser_headless", on);
  if (r && r.ok) { S.settings.browser_headless = on; toast(on ? "المتصفح بلا نافذة" : "المتصفح بنافذة مصغّرة"); }
};
$("#btnLmPrepare").onclick = async () => { await saveSettings(true); call("lm_prepare"); };
$("#btnLmDownload").onclick = () => { if (confirm("تنزيل النموذج الموصى به؟ الحجم عدة غيغابايت.")) call("lm_download"); };
$("#btnFindAes").onclick = () => call("find_aes");

// per-job model choice, shown on the page of each job: Arabize (translate), Review, Assistant.
// The model and its advanced settings apply to that job only and are saved as soon as they change.
let lmModels = null;  // downloaded models, read once from LM Studio when a picker is first shown
async function ensureModels() {
  if (lmModels) return;
  const r = await call("lm_models");
  lmModels = (r && r.models) || [];
  renderRoleBoxes();
}
function roleValues(role) {
  const def = S.lm_roles[role];
  return { ...def, model: "", ...((S.settings.lm_profiles || {})[role] || {}) };
}
function fillRoleBox(box) {
  const role = box.dataset.role, def = S.lm_roles[role], v = roleValues(role);
  const models = lmModels || [];
  const main = S.settings.local_model ? ` (${esc(S.settings.local_model)})` : "";
  const opts = [`<option value="">النموذج الأساسي${main}</option>`]
    .concat(models.map(m => `<option value="${esc(m)}">${esc(m)}</option>`));
  if (v.model && !models.includes(v.model)) opts.push(`<option value="${esc(v.model)}">${esc(v.model)}</option>`);
  const ctx = S.lm_contexts.map(c => `<option value="${c}">${c.toLocaleString("en")}</option>`).join("");
  const forJob = def.label.startsWith("ال") ? "لل" + def.label.slice(2) : "لـ" + def.label;  // ل + ال = لل
  box.innerHTML = `<label>نموذج الذكاء الاصطناعي ${esc(forJob)} <select data-k="model">${opts.join("")}</select></label>
    <details class="adv"><summary>إعدادات متقدمة</summary>
      <p class="muted small">${esc(def.hint)}</p>
      <div class="adv-grid">
        <label>طول السياق (رموز) <select data-k="context">${ctx}</select></label>
        <label>طلبات في وقت واحد <input data-k="parallel" type="number" min="1" max="8" step="1"></label>
        <label>الحرارة (أقل = أدق وأثبت) <input data-k="temperature" type="number" min="0" max="1" step="0.05"></label>
      </div>
      <button class="ghost small" data-reset>القيم الافتراضية</button>
    </details>`;
  const q = k => box.querySelector(`[data-k="${k}"]`);
  q("model").value = v.model || ""; q("context").value = String(v.context);
  q("parallel").value = v.parallel; q("temperature").value = v.temperature;
  box.querySelectorAll("[data-k]").forEach(el => (el.onchange = () => saveRole(box)));
  box.querySelector("[data-reset]").onclick = () => {
    q("model").value = ""; q("context").value = String(def.context);
    q("parallel").value = def.parallel; q("temperature").value = def.temperature;
    saveRole(box);
  };
}
async function saveRole(box) {
  const role = box.dataset.role, g = k => box.querySelector(`[data-k="${k}"]`).value;
  const v = { model: g("model"), context: parseInt(g("context"), 10),
    parallel: Math.max(1, Math.min(8, parseInt(g("parallel"), 10) || 1)),
    temperature: Math.max(0, Math.min(1, parseFloat(g("temperature")) || 0)) };
  const r = await call("save_lm_profile", role, v);
  if (r && r.ok) {
    S.settings.lm_profiles = { ...(S.settings.lm_profiles || {}), [role]: v };
    toast(`حُفظ نموذج ${S.lm_roles[role].label} ✓`);
    if (role === "assistant" && game) loadNotes();  // the notes' limit follows the assistant's context
  }
}
function renderRoleBoxes() {
  if (!S || !S.lm_roles) return;
  document.querySelectorAll(".role-box").forEach(fillRoleBox);
}

function loadSettingsForm() {
  const s = S.settings;
  renderRoleBoxes();
  fillReviewWeb();
  $("#chatWeb").checked = !!s.assistant_web;
  fill($("#sProvider"), S.providers, s.provider || "local");
  fill($("#sDialect"), S.dialects, s.dialect || "msa");
  fill($("#sTashkeel"), S.tashkeel, s.tashkeel || "keep");
  fill($("#sMode"), S.modes, s.mode || "full");
  fill($("#qProvider"), S.providers, s.provider || "local");
  fill($("#qDialect"), S.dialects, s.dialect || "msa");
  fill($("#qTashkeel"), S.tashkeel, s.tashkeel || "keep");
  $("#qContext").checked = !!s.translate_context;
  $("#sSource").value = s.source_lang || "en";
  $("#sLocalUrl").value = s.local_url || "http://localhost:1234/v1";
  $("#sHeadless").checked = s.browser_headless !== false;
  $("#sGlossary").value = s.glossary_text || "";
  $("#sFontDir").value = s.font_dir || "";
  $("#sExportDir").value = s.export_dir || "";
  $("#sAes").value = s.aes_key || "";
  $("#sPakVer").value = s.pak_version || "";
  $("#sReextract").checked = !!s.reextract;
  $("#sBepZip").value = s.bepinex_zip || "";
}
async function saveSettings(quiet) {
  const v = {
    provider: $("#sProvider").value, dialect: $("#sDialect").value, tashkeel: $("#sTashkeel").value,
    mode: $("#sMode").value, source_lang: $("#sSource").value.trim() || "en", local_url: $("#sLocalUrl").value.trim(),
    local_model: $("#sModel").value || "", glossary_text: $("#sGlossary").value, font_dir: $("#sFontDir").value.trim(),
    export_dir: $("#sExportDir").value.trim(), aes_key: $("#sAes").value.trim(), pak_version: $("#sPakVer").value.trim(),
    reextract: $("#sReextract").checked, bepinex_zip: $("#sBepZip").value.trim(), api_key: $("#sApiKey").value.trim(),
  };
  await call("save_settings", v);
  S = await call("state");
  loadSettingsForm();
  if (!quiet) toast("حُفظت الإعدادات ✓");
}
$("#btnSaveSettings").onclick = () => saveSettings(false);

// ------------------------------------------------------------------ console
$("#btnLogToggle").onclick = () => $("#console").classList.toggle("open");
$("#btnStop").onclick = () => call("stop");

// ------------------------------------------------------------------ start
window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  S = await call("state");
  loadSettingsForm();
  renderRecent();
  if (S.game) setGame(S.game);
  setBusy(S.busy);
  loadGames();
});

// ------------------------------------------------------------------ images: stages and review
let imgItems = [], imgCur = null, imgLines = [], imgSize = { w: 1, h: 1 }, imgSel = -1, imgPlaceFor = -1;
const STAGE_LABELS = { "": "بلا نص", boxes: "① تنتظر اعتماد الأماكن", boxes_ok: "③ تنتظر الاستخراج",
  read: "④ تنتظر اعتماد النص", text_ok: "✓ معتمدة" };
const TEXT_KINDS = { speech: "كلام", caption: "سرد/تعليمات", ui: "واجهة/زر", sign: "لافتة", sfx: "مؤثر صوتي", none: "لا نص" };
const ALIGN_LABELS = { auto: "تلقائي", right: "يمين", center: "وسط", left: "يسار" };
const PLACE_LABELS = { auto: "تلقائي", fit: "داخل المربع", custom: "مربع أحدده" };

async function loadImages() {
  const r = await call("images_list", $("#imgAll").checked);
  if (!r || !r.ok) { $("#imgList").innerHTML = ""; $("#imgCount").textContent = (r && r.error) || ""; return; }
  imgItems = r.items;
  const by = s => r.items.filter(it => it.stage === s).length;
  const missing = r.items.reduce((n, it) => n + it.missing, 0);
  $("#imgCount").textContent = r.checked
    ? `صور اللعبة: ${r.total} · فُحصت: ${r.checked} · تنتظر اعتماد الأماكن: ${by("boxes")} · تنتظر الاستخراج: ${by("boxes_ok")}`
      + ` · تنتظر اعتماد النص: ${by("read")} · معتمدة: ${by("text_ok")} · أسطر بلا ترجمة: ${missing}`
    : `صور اللعبة: ${r.total}. ابدأ بـ «① تحديد سريع» على كل الصور، ثم «تحديد بالذكاء الاصطناعي» لما بقي (مثل المانغا).`;
  renderImgList();
  // reload the open image from what was saved: a job (detect, read) changes its boxes and text
  // (every button that reloads saves the user's edits first)
  if (imgCur && imgItems.some(it => it.name === imgCur)) openImage(imgCur);
}

function shownItems() {
  const f = $("#imgFilter").value;
  return imgItems.filter(it => !f || (f === "missing" ? it.missing > 0 : it.stage === f));
}

function renderImgList() {
  const list = $("#imgList");
  list.innerHTML = "";
  for (const it of shownItems()) {
    const b = document.createElement("button");
    b.className = "img-item" + (it.name === imgCur ? " active" : "");
    b.title = it.name;
    b.innerHTML = `<b>${esc(it.name.split("/").pop())}</b><small>${STAGE_LABELS[it.stage] || ""}`
      + (it.lines.length ? ` · ${it.lines.length} مربع` : "")
      + (it.missing ? ` · <span class="warn">${it.missing} بلا ترجمة</span>` : "")
      + (it.edited ? " · ✏️" : "") + "</small>";
    b.onclick = () => openImage(it.name);
    list.append(b);
  }
}

async function openImage(name, keep) {
  const it = imgItems.find(x => x.name === name);
  if (!it) return;
  if (!keep || imgCur !== name) { imgLines = JSON.parse(JSON.stringify(it.lines)); imgSel = -1; imgPlaceFor = -1; }
  imgCur = name;
  renderImgList();
  $("#imgEditor").classList.remove("hidden");
  $("#imgName").textContent = name.split("/").pop();
  $("#imgName").title = name;
  $("#imgStageBadge").textContent = STAGE_LABELS[it.stage] || "";
  renderImgLines();
  await showImage(null);
}

function lineState() {
  return imgLines.map(l => ({ box: l.box, text: l.text || "", ar: l.ar || "", kind: l.kind || "",
    use: l.use === undefined ? true : !!l.use, style: l.style || {} }));
}

async function showImage(lines) {
  const r = await call("image_view", imgCur, lines);
  if (!r || !r.ok) return;
  $("#imgOrig").src = r.original;
  $("#imgResult").src = r.result;
  imgSize = { w: r.width, h: r.height };
  $("#imgDiscard").classList.toggle("hidden", !r.edited);
  $("#imgEditedNote").textContent = r.edited
    ? "لهذه الصورة نسخة PhotoCraft: تُستعمل في اللعبة كما هي حتى تلغيها." : "";
  drawImgBoxes();
}

const pct = (v, total) => (100 * v / total) + "%";
function boxStyle(el, [x0, y0, x1, y1]) {
  Object.assign(el.style, { left: pct(x0, imgSize.w), top: pct(y0, imgSize.h),
    width: pct(x1 - x0, imgSize.w), height: pct(y1 - y0, imgSize.h) });
}

function drawImgBoxes() {
  const wrap = $("#imgBoxes"), places = $("#imgPlaces");
  wrap.innerHTML = ""; places.innerHTML = "";
  imgLines.forEach((l, i) => {
    const d = document.createElement("div");
    d.className = "img-box edit" + (l.use === false ? " off" : "") + (i === imgSel ? " sel" : "");
    boxStyle(d, l.box);
    d.dataset.i = i;
    d.innerHTML = `<span>${i + 1}</span><i class="grip" data-grip="1"></i>`;
    wrap.append(d);
    const pl = (l.style || {}).place;
    if (pl) { const p = document.createElement("div"); p.className = "img-box place"; boxStyle(p, pl);
      p.innerHTML = `<span>${i + 1}</span>`; places.append(p); }
  });
  $("#imgPlaceHint").textContent = imgPlaceFor >= 0 ? `← اسحب هنا مكان ترجمة السطر ${imgPlaceFor + 1}` : "";
}

function renderImgLines() {
  const t = $("#imgLines");
  t.innerHTML = `<div class="tr head"><div>#</div><div title="يُترجم">✓</div><div>النوع</div><div>النص في الصورة</div>
    <div>العربية</div><div>المكان</div><div>الحجم</div><div>المحاذاة</div><div>↔</div><div>↕</div><div>اللون</div><div></div></div>`;
  imgLines.forEach((l, i) => {
    const st = l.style || (l.style = {});
    const place = st.place ? "custom" : st.fit ? "fit" : "auto";
    const row = document.createElement("div");
    row.className = "tr" + (i === imgSel ? " sel" : "");
    row.innerHTML = `<div>${i + 1}</div>
      <div><input type="checkbox" data-k="use" ${l.use === false ? "" : "checked"} title="يُترجم ويُرسم (بلا علامة: يبقى كما هو)"></div>
      <div><select data-k="kind"><option value=""></option>${Object.entries(TEXT_KINDS).map(([k, v]) =>
        `<option value="${k}" ${l.kind === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>
      <div><input class="src-in" data-k="text" value="${esc(l.text || "")}" placeholder="(لم يُستخرج بعد)"></div>
      <div class="row"><input data-k="ar" value="${esc(l.ar || l.tr || "")}" placeholder="${l.text ? "لا توجد ترجمة بعد" : "اكتب العربية"}">
        <button class="ghost small" data-k="copy" title="نسخ الترجمة (لـ PhotoCraft)">⧉</button></div>
      <div><select data-k="place">${Object.entries(PLACE_LABELS).map(([k, v]) =>
        `<option value="${k}" ${place === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>
      <div><input type="number" min="6" max="400" data-k="size" value="${st.size || ""}" placeholder="تلقائي"></div>
      <div><select data-k="align">${Object.entries(ALIGN_LABELS).map(([k, v]) =>
        `<option value="${k}" ${(st.align || "auto") === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>
      <div><input type="number" data-k="dx" value="${st.dx || ""}" placeholder="0" title="إزاحة أفقية بالبكسل"></div>
      <div><input type="number" data-k="dy" value="${st.dy || ""}" placeholder="0" title="إزاحة عمودية بالبكسل"></div>
      <div><input data-k="color" value="${esc(st.color || "")}" placeholder="تلقائي" title="#rrggbb"></div>
      <div><button class="ghost small" data-k="del" title="حذف المربع">✕</button></div>`;
    row.onclick = (e) => { if (e.target === row || e.target.tagName === "DIV") { imgSel = i; drawImgBoxes(); markSel(); } };
    row.querySelectorAll("[data-k]").forEach(inp => {
      const k = inp.dataset.k;
      if (k === "del") { inp.onclick = () => delLine(i); return; }
      if (k === "copy") { inp.onclick = () => { navigator.clipboard.writeText(l.ar || l.tr || ""); toast("نُسخت الترجمة"); }; return; }
      inp.onchange = inp.oninput = () => {
        if (k === "use") { l.use = inp.checked; drawImgBoxes(); }
        else if (k === "kind") l.kind = inp.value;
        else if (k === "text") l.text = inp.value;
        else if (k === "ar") l.ar = inp.value;
        else if (k === "align") st.align = inp.value;
        else if (k === "color") st.color = inp.value.trim();
        else if (k === "place") {
          delete st.fit; delete st.place;
          if (inp.value === "fit") st.fit = true;
          if (inp.value === "custom") { imgPlaceFor = i; toast("اسحب على الصورة العربية مكان هذه الترجمة"); }
          drawImgBoxes();
        } else st[k] = inp.value === "" ? "" : Number(inp.value);
      };
    });
    t.append(row);
  });
}

function markSel() { $$("#imgLines .tr:not(.head)").forEach((r, i) => r.classList.toggle("sel", i === imgSel)); }
function delLine(i) { imgLines.splice(i, 1); imgSel = -1; renderImgLines(); drawImgBoxes(); }

// mouse on the original: drag empty space = new box, drag a box = move, its corner grip = resize
// mouse on the Arabic result (after choosing «مربع أحدده»): drag = where that line's Arabic goes
(function () {
  let op = null;
  const pos = (img, e) => {
    const r = img.getBoundingClientRect();
    return [Math.max(0, Math.min(imgSize.w, Math.round((e.clientX - r.left) * imgSize.w / r.width))),
            Math.max(0, Math.min(imgSize.h, Math.round((e.clientY - r.top) * imgSize.h / r.height)))];
  };
  const norm = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
  $("#imgStage").onmousedown = (e) => {
    if (!imgCur) return;
    e.preventDefault();
    const p = pos($("#imgOrig"), e);
    const boxEl = e.target.closest(".img-box.edit");
    if (boxEl) {
      const i = Number(boxEl.dataset.i);
      imgSel = i; markSel();
      op = { kind: e.target.dataset.grip ? "resize" : "move", i, start: p, box: imgLines[i].box.slice() };
    } else {
      op = { kind: "new", start: p };
      $("#imgDrag").classList.remove("hidden");
      boxStyle($("#imgDrag"), [p[0], p[1], p[0], p[1]]);
    }
    drawImgBoxes();
  };
  $("#imgStageResult").onmousedown = (e) => {
    if (!imgCur || imgPlaceFor < 0) return;
    e.preventDefault();
    const p = pos($("#imgResult"), e);
    op = { kind: "place", start: p };
    $("#imgPlaceDrag").classList.remove("hidden");
    boxStyle($("#imgPlaceDrag"), [p[0], p[1], p[0], p[1]]);
  };
  window.addEventListener("mousemove", (e) => {
    if (!op) return;
    if (op.kind === "new") boxStyle($("#imgDrag"), norm(op.start, pos($("#imgOrig"), e)));
    else if (op.kind === "place") boxStyle($("#imgPlaceDrag"), norm(op.start, pos($("#imgResult"), e)));
    else {
      const p = pos($("#imgOrig"), e), dx = p[0] - op.start[0], dy = p[1] - op.start[1], b = op.box;
      imgLines[op.i].box = op.kind === "move" ? [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]
        : [b[0], b[1], Math.max(b[0] + 4, b[2] + dx), Math.max(b[1] + 4, b[3] + dy)];
      drawImgBoxes();
    }
  });
  window.addEventListener("mouseup", (e) => {
    if (!op) return;
    const o = op; op = null;
    if (o.kind === "new") {
      $("#imgDrag").classList.add("hidden");
      const box = norm(o.start, pos($("#imgOrig"), e));
      if (box[2] - box[0] >= 4 && box[3] - box[1] >= 4) {
        imgLines.push({ box, text: "", ar: "", use: true, style: {} });
        imgSel = imgLines.length - 1;
      }
    } else if (o.kind === "place") {
      $("#imgPlaceDrag").classList.add("hidden");
      const box = norm(o.start, pos($("#imgResult"), e));
      if (box[2] - box[0] >= 4 && box[3] - box[1] >= 4) (imgLines[imgPlaceFor].style ||= {}).place = box;
      imgPlaceFor = -1;
    }
    renderImgLines(); drawImgBoxes();
  });
  window.addEventListener("keydown", (e) => {
    if (e.key !== "Delete" || imgSel < 0 || !$("#page-images").classList.contains("active")) return;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
    delLine(imgSel);
  });
})();

function targetNames() {
  return $("#imgScope").value === "one" ? (imgCur ? [imgCur] : []) : shownItems().map(it => it.name);
}
async function saveCur(stage) {
  if (!imgCur) return true;
  const r = await call("image_save", imgCur, lineState(), stage === undefined ? null : stage);
  return r && r.ok;
}

$("#imgFilter").onchange = renderImgList;
$("#imgAll").onchange = async () => { await saveCur(); loadImages(); };
$("#imgPreview").onclick = () => showImage(lineState());
$("#imgSave").onclick = async () => { if (await saveCur()) { toast("حُفظت"); await loadImages(); } };
$("#imgDetectFast").onclick = async () => {
  const one = $("#imgScope").value === "one";
  if (one && !imgCur) return toast("اختر صورة", true);
  if (one && imgLines.length && !confirm("استبدال مربعات هذه الصورة بما يُكتشف؟")) return;
  call("images_detect", one ? [imgCur] : null, "fast");
};
$("#imgDetectAi").onclick = async () => {
  const one = $("#imgScope").value === "one";
  if (one && !imgCur) return toast("اختر صورة", true);
  if (one && imgLines.length && !confirm("استبدال مربعات هذه الصورة بما يجده النموذج؟")) return;
  if (!one && !confirm("يبحث النموذج عن النص في كل صورة لم تُعتمد أماكنها بعد (قد يأخذ وقتاً). متابعة؟")) return;
  call("images_detect", one ? [imgCur] : null, "ai");
};
$("#imgApproveBoxes").onclick = async () => {
  if ($("#imgScope").value === "one") { if (await saveCur("boxes_ok")) { toast("اعتُمدت الأماكن"); loadImages(); } return; }
  const names = shownItems().filter(it => it.stage === "boxes").map(it => it.name);
  if (!names.length) return toast("لا توجد صور تنتظر اعتماد الأماكن في القائمة", true);
  if (!confirm(`اعتماد أماكن ${names.length} صورة كما هي؟`)) return;
  await call("images_stage", names, "boxes_ok"); loadImages();
};
$("#imgReadBtn").onclick = async () => {
  if ($("#imgScope").value === "one") {
    if (!imgCur) return toast("اختر صورة", true);
    await saveCur("boxes_ok");
    return call("images_read", [imgCur]);
  }
  // the images shown in the list that have boxes (approved, or read before and to read again)
  const names = shownItems().filter(it => ["boxes_ok", "read"].includes(it.stage)).map(it => it.name);
  if (!names.length) return toast("لا توجد في القائمة صور أماكنها معتمدة", true);
  const again = shownItems().filter(it => it.stage === "read").length;
  if (again && !confirm(`استخراج نص ${names.length} صورة (منها ${again} قُرئت من قبل وستُقرأ ثانية)؟`)) return;
  call("images_read", names);
};
$("#imgApproveText").onclick = async () => {
  if ($("#imgScope").value === "one") { if (await saveCur("text_ok")) { toast("اعتُمد النص: «تطبيق على اللعبة» يرسمها"); loadImages(); } return; }
  const names = shownItems().filter(it => it.stage === "read").map(it => it.name);
  if (!names.length) return toast("لا توجد صور تنتظر اعتماد النص في القائمة", true);
  if (!confirm(`اعتماد نص ${names.length} صورة كما هو؟`)) return;
  await call("images_stage", names, "text_ok"); loadImages();
};
$("#imgEdit").onclick = async () => {
  await saveCur();
  const r = await call("image_open_editor", imgCur, "result");
  if (r && r.ok) { toast("احفظ في PhotoCraft في نفس الملف، ثم «تطبيق على اللعبة»."); loadImages(); }
};
$("#imgEditOrig").onclick = async () => {
  await saveCur();
  const r = await call("image_open_editor", imgCur, "original");
  if (r && r.ok) { toast("الصورة الأصلية في PhotoCraft: انسخ الترجمة من الجدول (⧉) واحفظ في نفس الملف."); loadImages(); }
};
$("#imgDiscard").onclick = async () => {
  if (!confirm("حذف نسخة PhotoCraft والعودة للرسم الآلي لهذه الصورة؟")) return;
  await call("image_discard_edit", imgCur);
  loadImages();
};
$("#imgApply").onclick = () => call("arabize", true, false);
