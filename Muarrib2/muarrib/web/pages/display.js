// Font and display (per project): how the translation is written into the game. Every option starts
// at the engine's default; the project keeps what its user changed (service display_info / display_save).
// Text: processing mode, protected codes, line splitting, no-break spaces. Font: ours, its size, lift
// and line height, what happens to each game font, and missing letters. Size markup for the size bar.
"use strict";

const DP_SECTIONS = {
  text: ["text_mode", "protect_auto", "protect_patterns"],
  lines: ["wrap_chars", "wrap_px", "font_px", "wrap_sep", "nbsp"],
  font: ["font", "font_size", "raise", "line_height"],
  gfonts: ["font_actions"],
  tag: ["size_tag", "size_open", "size_close"],
};

Pages.display = {
  info: null, o: null, faces: {}, timer: null,
  init() {
    const save = (v) => this.save(v);
    $("#dpMode").onchange = (e) => save({ text_mode: e.target.value });
    $("#dpProtectAuto").onclick = (e) => save({ protect_auto: !e.currentTarget.classList.contains("on") });
    $("#dpPatterns").onchange = (e) => save({ protect_patterns: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) });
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
    $("#dpIn").oninput = () => { clearTimeout(this.ptimer); this.ptimer = setTimeout(() => this.preview(), 250); };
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
    if (!$("#dpIn").value) await this.sample(); else this.preview();
  },
  relabel() { if (this.info) this.render(); },
  set(r) { this.info = r; this.o = r.options; this.render(); },
  async save(values) {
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
    if (document.activeElement !== $("#dpPatterns")) $("#dpPatterns").value = (o.protect_patterns || []).join("\n");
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
    // game fonts
    const acts = o.font_actions || {};
    $("#dpGfHint").textContent = t(i.applies.merge ? "dp.gfHint" : "dp.gfNotYet");
    $("#dpGameFonts").innerHTML = (i.game_fonts || []).map((f) => `<div class="dp-gf">
        <span class="grow truncate ltr mono xs" title="${esc(f.path)}">${esc(f.path)}</span><span class="xs muted">${fmt(f.kb)} KB</span>
        <select class="input sm" data-font="${esc(f.name)}" style="width:170px">${["add", "replace", "whole", "skip"].map((a) =>
          `<option value="${a}" ${(acts[f.name] || "add") === a ? "selected" : ""}>${esc(t("dp.act." + a))}</option>`).join("")}</select></div>`).join("")
      || `<p class="muted small">${esc(t("dp.noGameFonts"))}</p>`;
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
    const r = await quiet("display_preview", $("#dpIn").value, {});
    if (!r?.ok) return;
    const visual = r.mode !== "none" && r.mode !== "rtl";  // the game draws the characters left to right as given
    const out = $("#dpOut");
    out.textContent = r.text;
    out.dir = visual ? "ltr" : "rtl";
    out.classList.toggle("visual", visual);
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
    $("#dpProbe").textContent = r.probe;
    $("#dpSeps").textContent = r.separators.map((s, k) => `${k + 1}=${s}`).join("  ");
    $("#dpCalSep").innerHTML = `<option value="">${esc(t("dp.calSepKeep"))}</option>` + r.separators.map((s, k) => `<option value="${esc(s)}">${k + 1}: ${esc(s)}</option>`).join("");
    if (!$("#dpCalChars").value) $("#dpCalChars").value = this.o?.wrap_chars || "";
  },
};
