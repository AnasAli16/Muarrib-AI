// Font and display (per project): how the translation is written into the game. Every option starts
// at the engine's default; the project keeps what its user changed (service display_info / display_save).
// Text: processing mode, protected codes, line splitting, no-break spaces. Font: ours, its size, lift
// and line height, what happens to each game font, and missing letters. Size markup for the size bar.
"use strict";

const DP_SECTIONS = {
  text: ["preset", "engine", "v4_rules", "text_mode", "protect_auto", "protect_literals", "protect_patterns", "freeze",
    "freeze_auto", "freeze_literals", "freeze_patterns", "order_only"],
  lines: ["wrap_chars", "wrap_px", "font_px", "wrap_sep", "nbsp", "nbsp_char", "code_fixed", "code_chars", "measure_font"],
  font: ["font", "font_size", "raise", "line_height", "needed_only"],
  gfonts: ["font_actions", "font_fit"],
  tag: ["size_tag", "size_open", "size_close"],
  dir: ["flip_lines", "mirror_paragraphs", "mirror_rows", "fit_inside"],
  glyphs: ["glyph_tweaks"],
};

// Options a set of chosen lines can have of its own (named settings); the font options are the project's
const DP_LINE_KEYS = [...DP_SECTIONS.text, ...DP_SECTIONS.lines].filter((k) => k !== "preset");

Pages.display = {
  info: null, o: null, faces: {}, timer: null,
  src: "free", lines: [], idx: 0, draft: {}, view: "game", baView: "game", rows: [],
  init() {
    const save = (v) => this.save(v);
    $("#dpSrc").onclick = (e) => { const b = e.target.closest("button"); if (b) this.setSrc(b.dataset.v); };
    $("#dpPickLines").onclick = () => go("translate");
    $("#dpPrev").onclick = () => this.nav(-1);
    $("#dpNext").onclick = () => this.nav(1);
    $("#dpView").onclick = (e) => { const b = e.target.closest("button"); if (b) { this.view = b.dataset.v; this.preview(); } };
    $("#dpBAView").onclick = (e) => { const b = e.target.closest("button"); if (b) { this.baView = b.dataset.v; this.renderBA(); } };
    $("#dpApplyBtn").onclick = () => this.applyLines();
    $("#dpRestore").onclick = () => this.restoreLines();
    $("#dpRestoreText").onclick = () => this.restoreText();
    $("#dpUseOut").onclick = () => { $("#dpIn").value = $("#dpOut").textContent; this.preview(); };
    $("#dpProfList2").onclick = async (e) => {
      const b = e.target.closest("[data-del]");
      if (!b) return;
      const yes = await ask({ title: t("dp.profDel"), text: t("dp.profDelText", { name: b.dataset.del }), yes: t("dp.profDel"), danger: true });
      if (!yes) return;
      const r = await call("display_profile_delete", b.dataset.del);
      if (r?.ok) { this.set(r); this.loadLines(); }
    };
    $("#dpPreset").onchange = (e) => {
      const v = e.target.value;
      save(v ? { ...this.info.presets[v], preset: v } : { preset: "" });
    };
    $("#dpEngine").onchange = (e) => save({ engine: e.target.value, preset: "" });
    $$("#page-display [data-list]").forEach((ta) => {
      ta.onchange = () => save({ [ta.dataset.list]: ta.value.split("\n").map((x) => x.trim()).filter(Boolean), preset: "" });
    });
    $$("#page-display [data-check]").forEach((c) => { c.onchange = () => save({ [c.dataset.check]: c.checked }); });
    $("#dpNbspChar").onchange = (e) => save({ nbsp_char: e.target.value });
    $("#dpCodeChars").onchange = (e) => save({ code_chars: +e.target.value || 0 });
    $("#dpMeasureFont").onchange = (e) => save({ measure_font: e.target.value.trim() });
    $("#dpCalSave").onclick = () => {
      const name = $("#dpCalName").value.trim();
      if (!name) return $("#dpCalName").focus();
      const v = { ...this.lineOpts(), wrap_chars: +$("#dpCalChars").value || 0 };
      if ($("#dpCalSep").value) v.wrap_sep = $("#dpCalSep").value;
      call("display_apply_lines", [], name, v).then((r) => { if (r?.ok) { this.set(r); toast(t("dp.profSaved", { name: r.name }), "ok"); } });
    };
    $("#dpMode").onchange = (e) => save({ text_mode: e.target.value });
    $("#dpProtectAuto").onclick = (e) => save({ protect_auto: !e.currentTarget.classList.contains("on") });
    $("#dpWrapChars").onchange = (e) => save({ wrap_chars: +e.target.value || 0 });
    $("#dpWrapPx").onchange = (e) => save({ wrap_px: +e.target.value || 0 });
    $("#dpFontPx").onchange = (e) => save({ font_px: +e.target.value || 0 });
    $("#dpSep").onchange = (e) => save({ wrap_sep: e.target.value || "\\n" });
    $("#dpNbsp").onclick = (e) => save({ nbsp: !e.currentTarget.classList.contains("on") });
    $("#dpFont").onchange = (e) => save({ font: e.target.value });
    $("#dpFontAdd").onclick = async () => {
      const f = await quiet("pick_file", "Fonts (*.ttf;*.otf)");
      if (!f) return;
      const r = await call("add_font", f);
      if (r?.ok) save({ font: r.file });
    };
    const slider = (id, key, fmt) => {
      $(id).oninput = (e) => {
        $(id + "Val").textContent = fmt(+e.target.value);
        clearTimeout(this.timer);
        this.timer = setTimeout(() => save({ [key]: +e.target.value }), 400);
      };
    };
    slider("#dpSize", "font_size", (v) => `${v}%`);
    slider("#dpRaise", "raise", (v) => `${v > 0 ? "+" : ""}${v}%`);
    slider("#dpLine", "line_height", (v) => `${v}%`);
    $("#dpGameFonts").onchange = (e) => {
      const sel = e.target.closest("select[data-font]");
      if (!sel) return;
      const acts = { ...(this.o.font_actions || {}) };
      if (sel.value === "add") delete acts[sel.dataset.font]; else acts[sel.dataset.font] = sel.value;
      save({ font_actions: acts });
    };
    $("#dpGameFonts").onclick = (e) => {
      const b = e.target.closest("[data-fit]");
      if (!b) return;
      const fits = new Set(this.o.font_fit || []);
      if (b.classList.contains("on")) fits.delete(b.dataset.fit); else fits.add(b.dataset.fit);
      save({ font_fit: [...fits] });
    };
    $("#dpNeeded").onclick = (e) => save({ needed_only: !e.currentTarget.classList.contains("on") });
    $("#dpPkgFonts").onclick = () => this.packageFonts();
    $("#dpGlyphLoad").onclick = () => this.loadGlyphs();
    $("#dpGlyphUsed").onchange = () => this.renderGlyphs();
    $("#dpGlyphs").onclick = (e) => { const c = e.target.closest("[data-ch]"); if (c) this.pickGlyph(c.dataset.ch); };
    for (const [id, k] of [["#dpGx", "x"], ["#dpGy", "y"], ["#dpGa", "adv"]]) {
      $(id).oninput = (e) => { this.edit[k] = +e.target.value; this.showGlyph(); };
    }
    $("#dpGlyphZero").onclick = () => { this.edit = { x: 0, y: 0, adv: 0 }; this.showGlyph(); };
    $("#dpGlyphSave").onclick = () => {
      const tw = { ...(this.o.glyph_tweaks || {}) };
      if (this.edit.x || this.edit.y || this.edit.adv) tw[this.cur] = { ...this.edit }; else delete tw[this.cur];
      save({ glyph_tweaks: tw }).then(() => this.renderGlyphs());
    };
    $$("#page-display [data-opt]").forEach((b) => { b.onclick = () => save({ [b.dataset.opt]: !b.classList.contains("on") }); });
    $("#dpTag").onchange = (e) => save({ size_tag: e.target.value });
    $("#dpTagOpen").onchange = (e) => save({ size_open: e.target.value });
    $("#dpTagClose").onchange = (e) => save({ size_close: e.target.value });
    $("#page-display").addEventListener("click", async (e) => {
      const r = e.target.closest("[data-reset]");
      if (r) return this.reset(r.dataset.reset.split(","));
      const c = e.target.closest("[data-copy]");
      if (c) { navigator.clipboard.writeText($("#" + c.dataset.copy).textContent); toast(t("dp.copied"), "ok"); }
    });
    $("#dpResetAll").onclick = async () => {
      const yes = await ask({ title: t("dp.resetAll"), text: t("dp.resetAllText"), yes: t("dp.resetAll"), icon: "rotate-ccw" });
      if (yes) this.reset(null);
    };
    $("#dpIn").oninput = () => {
      if (this.src === "lines" && this.lines[this.idx]) this.lines[this.idx].edited = $("#dpIn").value;  // a try only, not saved
      clearTimeout(this.ptimer); this.ptimer = setTimeout(() => this.preview(), 250);
    };
    $("#dpSample").onclick = () => this.sample();
    $("#dpCopy").onclick = () => { navigator.clipboard.writeText($("#dpOut").textContent); toast(t("dp.copied"), "ok"); };
    $("#dpCoverage").onclick = () => this.coverage();
    $("#dpRulerN").oninput = () => this.calibration();
    $("#dpCalApply").onclick = () => {
      const v = { wrap_chars: +$("#dpCalChars").value || 0 };
      if ($("#dpCalSep").value) v.wrap_sep = $("#dpCalSep").value;
      save(v);
      toast(t("dp.calApplied"), "ok");
    };
  },
  async show() {
    const r = await quiet("display_info");
    if (!r?.ok) return;
    this.set(r);
    this.calibration();
    // the lines chosen in the translation table: they open here if there are any
    const n = Pages.translate?.sel?.size || 0;
    if (n && this.src === "free" && !this.shownOnce) this.src = "lines";
    this.shownOnce = true;
    await this.setSrc(this.src, true);
  },
  // ------------------------------------------------------------------ the text the options are tried on
  async setSrc(v, quietly) {
    this.src = v;
    $$("#dpSrc button").forEach((b) => b.classList.toggle("active", b.dataset.v === v));
    const n = Pages.translate?.sel?.size || 0;
    $("#dpSrcLines").textContent = t("dp.srcLines", { n: fmt(n) });
    $("#dpSrcProject").textContent = t("dp.srcProject", { n: fmt(this.info?.lines_total || 0) });
    $("#dpNav").classList.toggle("hidden", v === "free");
    $("#dpSample").classList.toggle("hidden", v !== "free");
    $("#dpBA").classList.toggle("hidden", v === "free");
    $("#dpApply").classList.toggle("hidden", v !== "lines");
    $("#dpRestoreFree").classList.toggle("hidden", v !== "free");
    $("#dpInTitle").textContent = t(v === "free" ? "dp.inFree" : "dp.inLine");
    if (v === "free") {
      $("#dpOrig").textContent = "";
      $("#dpSrcBadge").textContent = t("dp.badgeFree");
      if (!$("#dpIn").value) $("#dpIn").value = t("dp.sampleText");
      this.draft = {};
      this.render();
      return this.preview();
    }
    await this.loadLines();
  },
  async loadLines() {
    let srcs = [];
    if (this.src === "lines") srcs = [...(Pages.translate?.sel || [])];
    else {
      const r = await quiet("rows", "", "both", false, false, ["translated", "reviewed", "needs_review", "copied"], "", false, "order", false, 0, 200);
      srcs = (r?.rows || []).filter((x) => x.ar).map((x) => x.src);
    }
    const r = await quiet("display_lines", srcs, this.src === "lines" ? this.draft : {});
    this.lines = (r?.lines || []).filter((x) => x.ar);
    this.idx = Math.min(this.idx, Math.max(0, this.lines.length - 1));
    // the chosen lines start from the named settings the first of them has
    if (this.src === "lines" && !Object.keys(this.draft).length) {
      const prof = this.lines.find((x) => x.profile)?.profile;
      if (prof) { this.draft = { ...(this.info.options.profiles?.[prof] || {}) }; $("#dpProfName").value = prof; }
    }
    $("#dpProfList").innerHTML = (r?.profiles || []).map((n) => `<option value="${esc(n)}">`).join("");
    $("#dpSrcBadge").textContent = this.src === "lines" ? t("dp.badgeLines", { n: fmt(this.lines.length) }) : t("dp.badgeProject", { n: fmt(this.lines.length) });
    $("#dpApplyTitle").textContent = t("dp.applyOn", { n: fmt(this.lines.length) });
    $("#dpApplyHint").textContent = t("dp.applyHint");
    $("#dpApplyBtn").disabled = $("#dpRestore").disabled = !this.lines.length;
    this.render();
    this.showLine();
    this.renderBA();
  },
  showLine() {
    const l = this.lines[this.idx];
    $("#dpNavPos").textContent = this.lines.length ? t("dp.navPos", { i: fmt(this.idx + 1), n: fmt(this.lines.length) }) : t("dp.noLines");
    $("#dpIn").value = l ? (l.edited ?? l.ar) : "";
    $("#dpOrig").textContent = l ? t("dp.orig", { src: l.src.slice(0, 200) }) + (l.profile ? ` · ${t("dp.hasProfile", { name: l.profile })}` : "") : "";
    $$("#dpBAList .dp-ba-row").forEach((r, k) => r.classList.toggle("cur", k === this.idx));
    this.preview();
  },
  nav(d) {
    if (!this.lines.length) return;
    this.idx = (this.idx + d + this.lines.length) % this.lines.length;
    this.showLine();
  },
  async renderBA() {
    if (this.src === "free") return;
    const r = await quiet("display_lines", this.lines.map((x) => x.src), this.src === "lines" ? this.draft : {});
    const rows = r?.lines || [];
    const raw = this.baView === "raw";
    const visual = r?.mode && r.mode !== "none" && r.mode !== "rtl";  // drawn left to right as given
    $$("#dpBAView button").forEach((b) => b.classList.toggle("active", b.dataset.v === this.baView));
    $("#dpBAList").innerHTML = rows.map((x, k) => `<div class="dp-ba-row${k === this.idx ? " cur" : ""}" data-k="${k}">
      <span class="muted small">${k + 1}</span><span dir="rtl">${esc(x.ar)}</span>
      <span class="${raw ? "mono" : visual ? "after" : ""}" dir="${raw ? "auto" : visual ? "ltr" : "rtl"}">${esc(x.after)}</span></div>`).join("") || `<p class="muted small" style="padding:10px">${esc(t("dp.noLines"))}</p>`;
    $("#dpBAList").onclick = (e) => { const row = e.target.closest("[data-k]"); if (row) { this.idx = +row.dataset.k; this.showLine(); } };
  },
  lineOpts() {
    const o = { ...this.info.options, ...this.draft };
    return Object.fromEntries(DP_LINE_KEYS.map((k) => [k, o[k]]));
  },
  async applyLines() {
    if (!this.lines.length) return;
    const name = $("#dpProfName").value.trim() || t("dp.profDefault");
    const r = await call("display_apply_lines", this.lines.map((x) => x.src), name, this.lineOpts());
    if (!r?.ok) return;
    this.set(r);
    toast(t("dp.applied", { n: fmt(r.count), name: r.name }), "ok");
    this.loadLines();
  },
  async restoreLines() {
    if (!this.lines.length) return;
    const r = await call("display_restore_lines", this.lines.map((x) => x.src));
    if (!r?.ok) return;
    this.draft = {};
    this.set(r);
    toast(t("dp.restored", { n: fmt(this.lines.length) }), "ok");
    this.loadLines();
  },
  async restoreText() {
    const r = await call("display_restore_text", $("#dpIn").value, this.draft);
    if (r?.ok) { $("#dpIn").value = r.text; this.preview(); }
  },
  relabel() { if (this.info) this.render(); },
  set(r) { this.info = r; this.o = this.src === "lines" ? { ...r.options, ...this.draft } : r.options; this.render(); },
  async save(values) {
    // chosen lines: the text options are a draft for them, saved by «تطبيق»; the rest is the project's
    if (this.src === "lines" && Object.keys(values).every((k) => DP_LINE_KEYS.includes(k) || k === "preset")) {
      const { preset, ...rest } = values;
      this.draft = { ...this.draft, ...rest };
      this.o = { ...this.info.options, ...this.draft };
      this.render();
      this.preview();
      this.renderBA();
      return;
    }
    const r = await call("display_save", values);
    if (!r?.ok) return this.render();
    this.set(r);
    refreshProject();  // the game's info (size markup for the size bar)
    this.preview();
    toast(App.game?.installed ? t("apply.savedReapply") : t("apply.saved"), "ok");
  },
  async reset(keys) {
    const r = await call("display_reset", keys);
    if (!r?.ok) return;
    this.set(r);
    refreshProject();
    this.preview();
  },
  render() {
    const i = this.info, o = this.o;
    $("#dpTopText").innerHTML = i.has_game
      ? esc(t("dp.top", { engine: i.engine_name || i.engine }))
      : esc(t("dp.noGame"));
    // what changed, per card
    for (const [sec, keys] of Object.entries(DP_SECTIONS)) {
      const n = keys.filter((k) => i.changed.includes(k) || (k === "font" && o.font) || (k === "font_size" && o.font_size !== 100)).length;
      const b = $(`[data-sec="${sec}"] [data-changed]`);
      if (b) { b.classList.toggle("hidden", !n); b.textContent = t("dp.changed", { n }); }
    }
    // text
    const modeLabel = (m) => t("dp.mode." + m);
    // Gettext and Godot guess per game (the fonts and engine version they ship)
    const def = i.applies.guess ? t("dp.byGame") : modeLabel(i.engine_mode);
    $("#dpMode").innerHTML = `<option value="">${esc(t("dp.engineDefault", { v: def }))}</option>`
      + i.modes.map((m) => `<option value="${m}">${esc(modeLabel(m))}</option>`).join("");
    $("#dpMode").value = o.text_mode || "";
    $("#dpModeDesc").textContent = !o.text_mode && i.applies.guess ? t("dp.byGameDesc") : t("dp.modeDesc." + (o.text_mode || i.engine_mode));
    const textNote = !i.rtl ? t("dp.ltrNote") : !i.applies.text ? t("dp.renpyNote") : "";
    $("#dpTextNote").classList.toggle("hidden", !textNote);
    $("#dpTextNote div").textContent = textNote;
    $("#dpMode").disabled = !i.rtl;
    $("#dpProtectAuto").classList.toggle("on", !!o.protect_auto);
    $$("#page-display [data-list]").forEach((ta) => { if (document.activeElement !== ta) ta.value = (o[ta.dataset.list] || []).join("\n"); });
    $$("#page-display [data-check]").forEach((c) => { c.checked = !!o[c.dataset.check]; });
    $("#dpFreezeBox").classList.toggle("hidden", !o.freeze);
    $("#dpPreset").innerHTML = `<option value="">${esc(t("dp.preset.custom"))}</option>`
      + Object.keys(i.presets || {}).map((k) => `<option value="${k}">${esc(t("dp.preset." + k))}</option>`).join("");
    $("#dpPreset").value = this.src === "lines" ? "" : (o.preset || "");
    $("#dpEngine").innerHTML = (i.engines || []).map((k) => `<option value="${k}">${esc(t("dp.eng." + k))}</option>`).join("");
    $("#dpEngine").value = o.engine || "muarrib";
    $("#dpEngineDesc").textContent = t("dp.engDesc." + (o.engine || "muarrib"));
    $("#dpV4Row").classList.toggle("hidden", o.engine !== "studio");
    $("#dpNbspChar").innerHTML = Object.entries(i.nbsp_chars || {}).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
    $("#dpNbspChar").value = o.nbsp_char || "\u00a0";
    $("#dpCodeChars").value = o.code_chars || 0;
    $("#dpMeasureFont").value = o.measure_font || "";
    // named settings of chosen lines
    const profs = Object.keys(o.profiles || {});
    $("#dpProfiles").classList.toggle("hidden", !profs.length);
    $("#dpProfList2").innerHTML = profs.map((n) => `<div class="dp-prof">${icon("tag", "sm")}<b>${esc(n)}</b>
      <span class="small muted grow">${esc(t("dp.profLines", { n: fmt(i.profile_lines?.[n] || 0) }))}</span>
      <button class="btn ghost sm" data-del="${esc(n)}">${icon("trash-2", "sm")}</button></div>`).join("");
    // lines
    $("#dpWrapChars").value = o.wrap_chars || 0;
    $("#dpWrapPx").value = o.wrap_px || 0;
    $("#dpFontPx").value = o.font_px || 0;
    $("#dpSep").value = o.wrap_sep || "\\n";
    $("#dpNbsp").classList.toggle("on", !!o.nbsp);
    // font
    const fontNote = !i.arabic_script ? t("dp.fontLatin") : !i.applies.font ? t("dp.fontNotYet") : "";
    $("#dpFontNote").classList.toggle("hidden", !fontNote);
    $("#dpFontNote div").textContent = fontNote;
    $("#dpFont").innerHTML = `<option value="">${esc(t("apply.fontDefault"))}</option>`
      + (i.fonts || []).filter((f) => f.file !== i.default).map((f) => `<option value="${esc(f.file)}">${esc(f.name)}</option>`).join("");
    $("#dpFont").value = o.font || "";
    this.fontSample(o.font || i.default || "Changa_Bold.ttf");
    $("#dpSize").value = o.font_size; $("#dpSizeVal").textContent = `${o.font_size}%`;
    $("#dpRaise").value = o.raise; $("#dpRaiseVal").textContent = `${o.raise > 0 ? "+" : ""}${o.raise}%`;
    $("#dpLine").value = o.line_height; $("#dpLineVal").textContent = `${o.line_height}%`;
    $("#dpMetricsHint").textContent = t(i.applies.size ? "dp.metricsHint" : "dp.metricsNotYet");
    $("#dpNeeded").classList.toggle("on", !!o.needed_only);
    // game fonts
    const acts = o.font_actions || {};
    const fits = new Set((o.font_fit || []).map((n) => n.toLowerCase()));
    $("#dpGfHint").textContent = t(i.applies.merge ? "dp.gfHint" : "dp.gfNotYet");
    const seen = new Set((i.game_fonts || []).map((f) => f.path));
    const all = [...(i.game_fonts || []), ...(this.pkg || []).filter((f) => !seen.has(f.path))];
    $("#dpGameFonts").innerHTML = all.map((f) => `<div class="dp-gf">
        ${f.where ? `<span class="badge neutral">${esc(f.where)}</span>` : ""}<span class="grow truncate ltr mono xs" title="${esc(f.path)}">${esc(f.path)}</span><span class="xs muted">${fmt(f.kb)} KB</span>
        <select class="input sm" data-font="${esc(f.name)}" style="width:170px">${["add", "replace", "whole", "skip"].map((a) =>
          `<option value="${a}" ${(acts[f.name] || "add") === a ? "selected" : ""}>${esc(t("dp.act." + a))}</option>`).join("")}</select>
        <label class="row gap-1 xs" title="${esc(t("dp.fitHint"))}"><button class="toggle sm${fits.has(f.name.toLowerCase()) ? " on" : ""}" data-fit="${esc(f.name)}"></button>${esc(t("dp.fit"))}</label></div>`).join("")
      || `<p class="muted small">${esc(t("dp.noGameFonts"))}</p>`;
    // direction
    $$("#page-display [data-opt]").forEach((b) => b.classList.toggle("on", !!o[b.dataset.opt]));
    $("#dpDirHint").textContent = t(i.applies.direction ? "dp.dirHint" : "dp.dirNotYet");
    // size markup
    const tags = ["off", "tmp", "renpy", "custom"];
    $("#dpTag").innerHTML = `<option value="">${esc(t("dp.engineDefault", { v: t("dp.tag." + i.engine_size_tag) }))}</option>`
      + tags.map((x) => `<option value="${x}">${esc(t("dp.tag." + x))}</option>`).join("");
    $("#dpTag").value = o.size_tag || "";
    const kind = o.size_tag || i.engine_size_tag;
    $("#dpTagCustom").classList.toggle("hidden", kind !== "custom");
    $("#dpTagOpen").value = o.size_open || ""; $("#dpTagClose").value = o.size_close || "";
    const ex = { tmp: "<size=120%>…</size>", renpy: "{size=*1.2}…{/size}", custom: `${o.size_open || "…"}…${o.size_close || ""}`, off: "" }[kind] || "";
    $("#dpTagExample").innerHTML = ex ? `${esc(t("dp.tagExample"))} <code class="ltr">${esc(ex.replace("{pct}", "120").replace("{scale}", "1.2"))}</code>` : esc(t("dp.tagOffHint"));
  },
  // the glyph editor: each character of the project's font, moved and spaced in % of the em
  glyphs: null, cur: "", edit: { x: 0, y: 0, adv: 0 },
  async loadGlyphs() {
    $("#dpGlyphSum").textContent = t("dp.checking");
    const r = await call("display_glyphs");
    if (!r?.ok) { $("#dpGlyphSum").textContent = ""; return; }
    this.glyphs = r;
    $("#dpGlyphFont").textContent = r.font;
    $("#dpGlyphWrap").classList.remove("hidden");
    this.renderGlyphs();
    this.pickGlyph(r.chars[0]);
  },
  renderGlyphs() {
    const g = this.glyphs;
    if (!g) return;
    const tw = this.o.glyph_tweaks || {};
    const list = $("#dpGlyphUsed").checked && g.used ? g.chars.slice(0, g.used) : g.chars;
    $("#dpGlyphSum").textContent = t("dp.glyphsSum", { n: fmt(list.length), all: fmt(g.chars.length), moved: fmt(Object.keys(tw).length) });
    $("#dpGlyphs").innerHTML = list.map((c) => `<button class="dp-glyph${tw[c] ? " moved" : ""}${c === this.cur ? " active" : ""}" data-ch="${esc(c)}" title="U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}">${this.glyphSpan(c, tw[c])}</button>`).join("");
  },
  glyphSpan(c, t0) {
    const t1 = t0 || {};
    return `<span style="display:inline-block;transform:translate(${(t1.x || 0) / 100}em,${-(t1.y || 0) / 100}em);margin-inline-end:${(t1.adv || 0) / 100}em">${esc(c)}</span>`;
  },
  pickGlyph(c) {
    if (!c) return;
    this.cur = c;
    this.edit = { x: 0, y: 0, adv: 0, ...((this.o.glyph_tweaks || {})[c] || {}) };
    $$("#dpGlyphs .dp-glyph").forEach((b) => b.classList.toggle("active", b.dataset.ch === c));
    this.showGlyph();
  },
  showGlyph() {
    const c = this.cur, e = this.edit;
    $("#dpGx").value = e.x; $("#dpGy").value = e.y; $("#dpGa").value = e.adv;
    $("#dpGxVal").textContent = `${e.x}%`; $("#dpGyVal").textContent = `${e.y}%`; $("#dpGaVal").textContent = `${e.adv}%`;
    $("#dpGlyphBig").innerHTML = `<span class="base"></span>${this.glyphSpan(c, e)}`;
    $("#dpGlyphCode").textContent = `U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}`;
    // beside other letters as the game draws them (left to right, already joined)
    $("#dpGlyphCtx").innerHTML = `ﺐ${this.glyphSpan(c, e)}ﺐ ${this.glyphSpan(c, e)}ﻼ ـ${this.glyphSpan(c, e)}ـ`;
    const fam = $("#dpFontSample").style.fontFamily;
    $("#dpGlyphBig").style.fontFamily = $("#dpGlyphCtx").style.fontFamily = $("#dpGlyphs").style.fontFamily = fam;
  },
  async packageFonts() {
    $("#dpPkgNote").textContent = t("dp.checking");
    const r = await call("display_package_fonts");
    $("#dpPkgNote").textContent = r?.note || (r?.ok ? t("dp.pkgFound", { n: fmt(r.fonts.length) }) : "");
    if (r?.ok) { this.pkg = r.fonts; this.render(); }
  },
  async fontSample(file) {
    if (!this.faces[file]) {
      const r = await quiet("font_preview", file);
      if (!r?.ok) return;
      const face = new FontFace("mu-dp-" + Object.keys(this.faces).length, `url(${r.url})`);
      try { await face.load(); } catch (e) { return; }
      document.fonts.add(face);
      this.faces[file] = face.family;
    }
    $("#dpFontSample").style.fontFamily = $("#dpOut").style.fontFamily = `"${this.faces[file]}"`;
  },
  async sample() {
    const r = await quiet("rows", "", "both", false, false, ["translated", "reviewed"], "", false, "order", false, Math.floor(Math.random() * 400), 50);
    const rows = (r?.rows || []).filter((x) => x.ar);
    if (rows.length) $("#dpIn").value = rows[Math.floor(Math.random() * rows.length)].ar;
    else if (!$("#dpIn").value) $("#dpIn").value = t("dp.sampleText");
    this.preview();
  },
  async preview() {
    const r = await quiet("display_preview", $("#dpIn").value, this.src === "lines" ? this.draft : {});
    if (!r?.ok) return;
    // «as in the game»: the characters drawn left to right as given; «reversed text»: the string itself
    const visual = r.mode !== "none" && r.mode !== "rtl";
    const raw = this.view === "raw";
    $$("#dpView button").forEach((b) => b.classList.toggle("active", b.dataset.v === this.view));
    const out = $("#dpOut");
    out.textContent = r.text;
    out.dir = raw ? "auto" : visual ? "ltr" : "rtl";
    out.classList.toggle("visual", visual && !raw);
    out.classList.toggle("raw", raw);
    $("#dpModeBadge").textContent = t("dp.mode." + r.mode);
    const w = r.widths || [];
    let html = w.length ? w.map((px, k) => `<span class="badge ${r.max_px && px > r.max_px ? "err" : "neutral"}">${esc(t("dp.lineW", { n: k + 1, px }))}</span>`).join(" ") : "";
    if (r.missing?.length) html += `<div class="alert warn" style="margin-top:6px">${icon("triangle-alert")}<div>${esc(t("dp.missingHere", { chars: r.missing.join(" ") }))}</div></div>`;
    $("#dpWidths").innerHTML = html;
  },
  async coverage() {
    $("#dpCoverageSum").textContent = t("dp.checking");
    const r = await call("display_coverage");
    if (!r?.ok) { $("#dpCoverageSum").textContent = ""; return; }
    $("#dpCoverageSum").textContent = r.chars.length ? t("dp.coverageBad", { font: r.font, n: fmt(r.chars.length), lines: fmt(r.lines) }) : t("dp.coverageOk", { font: r.font });
    $("#dpMissing").innerHTML = r.chars.map((c) => `<span class="dp-ch" title="${esc(c.code)} · ${esc(t("dp.inLines", { n: fmt(c.lines) }))}"><b>${esc(c.char)}</b><small class="ltr">${esc(c.code)}</small></span>`).join("");
  },
  async calibration() {
    const r = await quiet("display_calibration", +$("#dpRulerN").value || 60);
    if (!r?.ok) return;
    $("#dpRuler").textContent = r.ruler;
    $("#dpRuler2").textContent = r.ruler2;
    $("#dpProbe").textContent = r.probe;
    $("#dpSeps").textContent = r.separators.map((s, k) => `${k + 1}=${s}`).join("  ");
    $("#dpCalSep").innerHTML = `<option value="">${esc(t("dp.calSepKeep"))}</option>` + r.separators.map((s, k) => `<option value="${esc(s)}">${k + 1}: ${esc(s)}</option>`).join("");
    if (!$("#dpCalChars").value) $("#dpCalChars").value = this.o?.wrap_chars || "";
  },
};
