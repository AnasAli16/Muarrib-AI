// مُعرّب: the page's core. Talks to Python through window.pywebview.api (webapp.py -> service.py).
// Pages live in pages/*.js and register themselves in Pages.
"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const Pages = {};
const App = { api: null, S: null, project: null, game: null, busy: false, job: "", page: "projects" };

// ------------------------------------------------------------------ language
const UI = (() => { try { return JSON.parse(localStorage.getItem("muarrib.ui") || "{}"); } catch { return {}; } })();
function uiSave() { localStorage.setItem("muarrib.ui", JSON.stringify(UI)); }
function lang() { return UI.lang === "en" ? "en" : "ar"; }
function t(key, vars) {
  const dict = (window.I18N || {})[lang()] || {};
  let s = dict[key] ?? (window.I18N.ar || {})[key] ?? key;
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m));
  return s;
}
const LOCALE = () => (lang() === "ar" ? "ar-EG-u-nu-latn" : "en-US");
function fmt(n) { return Number(n || 0).toLocaleString(LOCALE()); }
// "source ← target" reads the right way in both directions
function arrow() { return document.documentElement.dir === "rtl" ? "←" : "→"; }
function applyI18n(root = document) {
  $$("[data-i18n]", root).forEach((el) => { el.textContent = t(el.dataset.i18n); });
  $$("[data-i18n-title]", root).forEach((el) => { el.title = t(el.dataset.i18nTitle); el.setAttribute("aria-label", el.title); });
  $$("[data-i18n-ph]", root).forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
}
function setLang(l, save = true) {
  UI.lang = l === "en" ? "en" : "ar";
  uiSave();
  document.documentElement.lang = UI.lang;
  document.documentElement.dir = UI.lang === "en" ? "ltr" : "rtl";
  applyI18n();
  setPageHead();
  Pages[App.page]?.relabel?.();
  SizeBar.relabel();
  if (App.project) setProject(App.project);
  $$("[data-lang-seg] button, #setLang button").forEach((b) => b.classList.toggle("active", b.dataset.v === UI.lang));
  if (save && App.api) call("save_settings", { ui_lang: UI.lang });
}

// ------------------------------------------------------------------ theme
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
function applyTheme() {
  const m = UI.theme || "system";
  document.documentElement.dataset.theme = m === "system" ? (darkQuery.matches ? "dark" : "light") : m;
}
function setTheme(m, save = true) {
  UI.theme = ["light", "dark"].includes(m) ? m : "system";
  uiSave();
  applyTheme();
  $$("#setTheme button, #wTheme button").forEach((b) => b.classList.toggle("active", b.dataset.v === UI.theme));
  if (save && App.api) call("save_settings", { theme: UI.theme });
}
darkQuery.addEventListener("change", applyTheme);

// ------------------------------------------------------------------ icons (Lucide, built into icons.js)
function icon(name, cls = "") {
  const body = (window.ICONS || {})[name];
  if (!body) return "";
  return `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
}
function hydrateIcons(root = document) {
  $$("i[data-icon]", root).forEach((el) => {
    const svg = icon(el.dataset.icon, el.className);
    if (svg) el.outerHTML = svg;
  });
}

// ------------------------------------------------------------------ calling the service
async function call(name, ...args) {
  if (!App.api) return { ok: false, error: "no api" };
  try {
    const r = await App.api[name](...args);
    if (r && r.ok === false && r.error) toast(r.error, "err");
    return r;
  } catch (e) {
    toast(String(e?.message || e), "err");
    return { ok: false, error: String(e) };
  }
}
async function quiet(name, ...args) {  // no toast on error
  try { return await App.api[name](...args); } catch (e) { return { ok: false, error: String(e) }; }
}

// ------------------------------------------------------------------ events from the service
const listeners = {};
function on(type, fn) { (listeners[type] = listeners[type] || []).push(fn); }
function fire(type, e) { (listeners[type] || []).forEach((fn) => { try { fn(e); } catch (err) { console.error(err); } }); }
window.muarribEvents = (batch) => {
  for (const e of batch) {
    if (e.type === "log") log(e.text);
    else if (e.type === "progress") progress(e.done, e.total);
    else if (e.type === "busy") setBusy(e.busy, e.job);
    else if (e.type === "done") {
      if (!e.ok && e.error) toast(e.error, "err");
      fire("done", e);
      fire("done:" + e.job, e);
    } else fire(e.type, e);
  }
};

// ------------------------------------------------------------------ status bar, log, toasts
const logLines = [];
function log(text) {
  logLines.push(text);
  if (logLines.length > 3000) logLines.splice(0, 500);
  const pre = $("#logText");
  pre.textContent = logLines.join("\n");
  pre.scrollTop = pre.scrollHeight;
  $("#sbText").textContent = String(text).split("\n")[0];
}
function progress(done, total) {
  const pct = total ? Math.round((100 * done) / total) : 0;
  $("#sbBarWrap").classList.remove("hidden");
  $("#sbPct").classList.remove("hidden");
  $("#sbBar").style.width = pct + "%";
  $("#sbPct").textContent = `${fmt(done)}/${fmt(total)}`;
}
function setBusy(b, job) {
  App.busy = b; App.job = b ? job : "";
  $("#statusbar").classList.toggle("busy", b);
  $("#sbStop").classList.toggle("hidden", !b);
  if (!b) {
    $("#sbBarWrap").classList.add("hidden");
    $("#sbPct").classList.add("hidden");
  } else $("#sbText").textContent = t("job." + job) !== "job." + job ? t("job." + job) : t("status.working");
  fire("busy", { busy: b, job });
}
function toast(msg, kind = "info", ms = 4500) {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = icon(kind === "ok" ? "circle-check" : kind === "err" ? "circle-x" : "info") + `<span>${esc(msg)}</span>`;
  const box = $("#toasts");
  box.append(el);
  // shown again on top of the top layer, so it stays above a dialog opened after it (showModal)
  if (box.showPopover) { try { box.hidePopover(); } catch {} try { box.showPopover(); } catch {} }
  setTimeout(() => { el.remove(); if (!box.childElementCount && box.hidePopover) try { box.hidePopover(); } catch {} },
    kind === "err" ? ms * 1.6 : ms);
}

// ------------------------------------------------------------------ menus and dialogs
let menuClose = null;
function openMenu(items, x, y) {
  const m = $("#menu");
  m.innerHTML = "";
  for (const it of items) {
    if (it === "-") { m.insertAdjacentHTML("beforeend", '<div class="menu-sep"></div>'); continue; }
    const b = document.createElement("button");
    b.className = "menu-item" + (it.danger ? " danger" : "");
    b.innerHTML = (it.icon ? icon(it.icon, "sm") : "") + `<span>${esc(it.label)}</span>` + (it.kbd ? `<span class="kbd">${esc(it.kbd)}</span>` : "");
    if (it.disabled) b.disabled = true;
    b.onclick = () => { closeMenu(); it.run && it.run(); };
    m.append(b);
  }
  m.classList.remove("hidden");
  const r = m.getBoundingClientRect();
  m.style.left = Math.max(6, Math.min(x, innerWidth - r.width - 6)) + "px";
  m.style.top = Math.max(6, Math.min(y, innerHeight - r.height - 6)) + "px";
  setTimeout(() => {
    menuClose = (e) => { if (!m.contains(e.target)) closeMenu(); };
    document.addEventListener("mousedown", menuClose);
  });
}
function closeMenu() {
  $("#menu").classList.add("hidden");
  if (menuClose) document.removeEventListener("mousedown", menuClose);
  menuClose = null;
}
function menuFor(btn, items) {
  const r = btn.getBoundingClientRect();
  const rtl = document.documentElement.dir === "rtl";
  openMenu(items, rtl ? r.right - 210 : r.left, r.bottom + 4);
}
// yes → true (or the input's text); cancel → false (null with an input). With `no`, a second answer:
// that button says `no` and gives "no", while closing the dialog still gives false.
function ask({ title, text = "", yes = t("common.ok"), no = null, danger = false, input = null, icon: ic = null }) {
  return new Promise((resolve) => {
    const d = $("#dlgAsk");
    $("#askTitle").textContent = title;
    $("#askText").textContent = text;
    const inp = $("#askInput");
    inp.classList.toggle("hidden", input === null);
    inp.value = input ?? "";
    const y = $("#askYes");
    y.textContent = yes;
    y.className = "btn " + (danger ? "danger" : "primary");
    $("#askNo").textContent = no || t("common.cancel");
    const svgSlot = $("#askIcon");
    if (svgSlot) svgSlot.outerHTML = `<span id="askIcon">${icon(ic || (danger ? "triangle-alert" : "circle-help"))}</span>`;
    const done = (v) => { d.close(); y.onclick = $("#askNo").onclick = null; resolve(v); };
    y.onclick = () => done(input === null ? true : inp.value);
    $("#askNo").onclick = () => done(no ? "no" : input === null ? false : null);
    d.onclose = () => resolve(input === null ? false : null);
    d.showModal();
    if (input !== null) { inp.focus(); inp.select(); }
  });
}
document.addEventListener("click", (e) => {
  const c = e.target.closest("[data-close]");
  if (c) c.closest("dialog")?.close();
});

// ------------------------------------------------------------------ navigation
function setPageHead() {
  const p = App.page;
  $("#pageTitle").textContent = Pages[p]?.title?.() || t(`page.${p}.title`);
  $("#pageDesc").textContent = Pages[p]?.desc?.() || t(`page.${p}.desc`);
}
function go(page) {
  const btn = $(`.nav-item[data-page="${page}"]`);
  if (btn?.classList.contains("disabled")) { toast(t("nav.needProject")); return; }
  App.page = page;
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  const real = $("#page-" + page) ? page : "soon";
  $$(".page").forEach((s) => s.classList.toggle("active", s.id === "page-" + real));
  $$(".page-actions").forEach((a) => a.classList.toggle("hidden", a.dataset.for !== page));
  setPageHead();
  Pages[page]?.show?.();
}
function updateNav() {
  const has = !!App.project;
  $$(".nav-item[data-needs=project]").forEach((b) => {
    b.classList.toggle("disabled", !has);
    b.title = has ? "" : t("nav.needProject");
  });
  $(".nav-item[data-page=tables]")?.classList.toggle("hidden", (App.project?.engine || App.game?.engine) !== "disc");
}

// ------------------------------------------------------------------ the open project
function langName(code) {
  if (!code || code === "auto") return t("lang.auto");
  try { return new Intl.DisplayNames([lang()], { type: "language" }).of(code) || code; } catch { return code; }
}
function initials(name) { return (String(name).match(/[\p{L}\p{N}]/gu) || ["?"]).slice(0, 2).join("").toUpperCase(); }
async function artUrl(appid) {
  if (!appid) return "";
  App._art = App._art || {};
  if (!(appid in App._art)) App._art[appid] = (await quiet("game_art", appid)) || "";
  return App._art[appid];
}
async function setProject(p, game) {
  App.project = p || null;
  if (game !== undefined) App.game = game;
  updateNav();
  const card = $("#pcard");
  card.classList.toggle("hidden", !p);
  if (!p) return;
  $("#pcardName").textContent = p.name;
  $("#pcardSub").textContent = `${p.engine_name || App.game?.engine_name || p.engine || "—"} · ${langName(p.source_lang)} ${arrow()} ${langName(p.target_lang)}`;
  if (App.page) setPageHead();  // the open page's title may show the project (name, languages)
  const pct = p.stats?.progress ?? 0;
  $("#pcardBar").style.width = pct + "%";
  $("#pcardPct").textContent = pct + "%";
  const th = $("#pcardThumb");
  th.textContent = initials(p.name);
  th.style.backgroundImage = "";
  const url = await artUrl(p.appid);
  if (url) { th.textContent = ""; th.style.backgroundImage = `url(${url})`; }
  const n = p.stats?.untranslated || 0;
  const badge = $("#navUntranslated");
  badge.textContent = n > 999 ? Math.round(n / 1000) + "k" : n;
  badge.classList.toggle("hidden", !n);
}
async function refreshProject() {
  const s = await quiet("state");
  if (s) { App.S = s; await setProject(s.project, s.game); }
}

// ------------------------------------------------------------------ welcome (first run)
let wStep = 1;
function welcomeShow(step = 1) {
  wStep = step;
  $$("#welcome [data-step]").forEach((s) => s.classList.toggle("hidden", +s.dataset.step !== step));
  $$("#wDots i").forEach((d, i) => d.classList.toggle("on", i === step - 1));
  $("#wBack").style.visibility = step === 1 ? "hidden" : "visible";
  $("#wNext").textContent = step === 3 ? t("welcome.start") : t("common.next");
  $("#wNext").classList.toggle("lg", step === 3);
  $$("#wLang button").forEach((b) => b.classList.toggle("active", b.dataset.v === lang()));
  $$("#wTheme button").forEach((b) => b.classList.toggle("active", b.dataset.v === (UI.theme || "system")));
  if (!$("#welcome").open) $("#welcome").showModal();
}
function initWelcome() {
  $("#wLang").onclick = (e) => { const b = e.target.closest("button"); if (b) { setLang(b.dataset.v); welcomeShow(1); } };
  $("#wTheme").onclick = (e) => { const b = e.target.closest("button"); if (b) { setTheme(b.dataset.v); welcomeShow(2); } };
  $("#wBack").onclick = () => welcomeShow(Math.max(1, wStep - 1));
  $("#wNext").onclick = () => {
    if (wStep < 3) return welcomeShow(wStep + 1);
    $("#welcome").close();
    UI.onboarded = true; uiSave();
    call("save_settings", { onboarded: true });
  };
  $("#welcome").addEventListener("cancel", (e) => e.preventDefault());
}

// ------------------------------------------------------------------ start
function initShell() {
  hydrateIcons();
  applyI18n();
  $("#nav").onclick = (e) => { const b = e.target.closest(".nav-item"); if (b) go(b.dataset.page); };
  $("#collapse").onclick = () => { $("#app").classList.toggle("collapsed"); UI.collapsed = $("#app").classList.contains("collapsed"); uiSave(); };
  if (UI.collapsed) $("#app").classList.add("collapsed");
  $("#pcard").onclick = () => go("translate");
  $("#sbStop").onclick = () => call("stop");
  $("#sbLog").onclick = () => $("#logpanel").classList.toggle("hidden");
  $("#logClose").onclick = () => $("#logpanel").classList.add("hidden");
  $("#logClear").onclick = () => { logLines.length = 0; $("#logText").textContent = ""; };
  $("#logCopy").onclick = () => { navigator.clipboard.writeText(logLines.join("\n")); toast(t("common.copied"), "ok"); };
  $("#helpBtn").onclick = () => toast(t("help.soon"));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeMenu();
  });
  initWelcome();
  Object.values(Pages).forEach((p) => p.init && p.init());
}

async function start(api) {
  App.api = api;
  const s = await quiet("state");
  App.S = s || {};
  const st = App.S.settings || {};
  // the program's saved choices win over this window's (first run on a new machine: welcome)
  if (st.ui_lang && st.ui_lang !== UI.lang) setLang(st.ui_lang, false);
  if (st.theme && st.theme !== UI.theme) setTheme(st.theme, false);
  else setTheme(UI.theme || "system", false);
  setLang(lang(), false);
  await setProject(App.S.project, App.S.game);
  if (!App.S.project && st.last_project) {
    const r = await quiet("project_open", st.last_project);
    if (r && r.ok) await setProject(r.project, r.game);
  }
  go(App.project ? "translate" : "projects");
  if (!(st.onboarded || UI.onboarded)) welcomeShow(1);
}

document.addEventListener("DOMContentLoaded", initShell);
window.addEventListener("pywebviewready", () => start(window.pywebview.api));
