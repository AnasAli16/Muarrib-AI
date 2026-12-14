// Font and display: each project's own font, text size, Arabic processing and size markup. Every
// setting starts at its engine's default and is changed for this game only. Every engine shows every
// setting; one its engine doesn't write to the game yet is still saved, with a note saying so.
"use strict";
Pages.display = {
  info: null, faces: {},
  init() {
    $("#dsFont").onchange = () => this.setFont($("#dsFont").value);
    $("#dsFontAdd").onclick = async () => {
      const f = await quiet("pick_file", "Fonts (*.ttf;*.otf)");
      if (!f) return;
      const r = await call("add_font", f);
      if (r?.ok) { await this.setFont(r.file); this.loadFonts(r.file); }
    };
    let timer = null;
    $("#dsSize").oninput = (e) => {
      $("#dsSizeVal").textContent = `${e.target.value}%`;
      clearTimeout(timer);
      timer = setTimeout(() => this.setSize(+e.target.value), 350);
    };
    $("#dsSizeReset").onclick = () => this.setSize(100);
    $("#dsMode").onchange = () => this.save({ mode: $("#dsMode").value });
    let pt = null;
    $("#dsPrevIn").oninput = () => { clearTimeout(pt); pt = setTimeout(() => this.preview(), 200); };
    $("#dsTag").onchange = () => {
      const k = $("#dsTag").value;
      $("#dsCustom").classList.toggle("hidden", k !== "custom");
      if (k === "custom") {
        if (!$("#dsOpen").value) { $("#dsOpen").value = "<size={pct}%>"; $("#dsClose").value = "</size>"; }
        $("#dsOpen").focus();
        return this.tagHint();
      }
      this.save({ size_tag: k });
    };
    $("#dsTagSave").onclick = () => this.save({ size_tag: "custom", size_open: $("#dsOpen").value, size_close: $("#dsClose").value });
  },
  async show() {
    const r = await quiet("display_info");
    if (!r?.ok) return;
    this.render(r);
    this.loadFonts();
  },
  render(r) {
    this.info = r;
    $("#dsFontNote").classList.toggle("hidden", r.font_applies);
    $("#dsSizeNote").classList.toggle("hidden", r.size_applies);
    $("#dsSize").value = r.font_size;
    $("#dsSizeVal").textContent = `${r.font_size}%`;
    const def = r.mode_auto ? t("ds.modeAuto") : t(`ds.m.${r.mode_default}`);
    $("#dsMode").innerHTML = `<option value="">${esc(t("ds.engineDefault", { x: def }))}</option>`
      + r.modes.map((m) => `<option value="${m}">${esc(t(`ds.m.${m}`))}</option>`).join("");
    $("#dsMode").value = r.mode;
    $("#dsMode").disabled = r.target !== "ar";
    $("#dsModeHint").textContent = r.target !== "ar" ? t("ds.modeOther") : t(`ds.h.${r.mode || r.mode_default}`);
    if (!$("#dsPrevIn").value) $("#dsPrevIn").value = t("ds.sample");
    const tags = ["off", ...Object.keys(r.formats), "custom"];
    $("#dsTag").innerHTML = `<option value="">${esc(t("ds.engineDefault", { x: t(`ds.t.${r.size_tag_default}`) }))}</option>`
      + tags.map((k) => `<option value="${k}">${esc(t(`ds.t.${k}`))}</option>`).join("");
    $("#dsTag").value = r.size_tag;
    $("#dsCustom").classList.toggle("hidden", r.size_tag !== "custom");
    if (r.size_tag === "custom") { $("#dsOpen").value = r.size_open; $("#dsClose").value = r.size_close; }
    this.tagHint();
    this.preview();
  },
  tagHint() {
    const e = this.info?.effective || {};
    const k = $("#dsTag").value === "custom" ? "custom" : e.size_tag;
    const ex = e.size_open?.replace("{pct}", "120").replace("{scale}", "1.2") + "…" + e.size_close;
    $("#dsTagHint").innerHTML = !k ? esc(t("ds.tagNone"))
      : k === "custom" ? esc(t("ds.tagCustomHint"))
      : esc(t("ds.tagExample", { x: "\u0000" })).replace("\u0000", `<bdi dir="ltr" class="mono">${esc(ex)}</bdi>`);
  },
  async preview() {
    const r = await quiet("display_preview", $("#dsPrevIn").value, this.info?.mode || "");
    if (r?.ok) $("#dsPrevOut").textContent = r.text;
  },
  async save(values) {
    const r = await call("display_save", values);
    if (!r?.ok) { if (this.info) this.render(this.info); return; }
    if (r.game) App.game = { ...App.game, ...r.game };
    this.render(r);
    toast(App.game?.installed ? t("apply.savedReapply") : t("apply.saved"), "ok");
  },
  async loadFonts(selected) {
    const r = await quiet("font_list");
    if (!r) return;
    this.defFont = r.default;
    $("#dsFont").innerHTML = `<option value="">${esc(t("apply.fontDefault"))}</option>`
      + r.fonts.filter((f) => f.file !== r.default).map((f) => `<option value="${esc(f.file)}">${esc(f.name)}</option>`).join("");
    $("#dsFont").value = selected !== undefined ? selected : r.current;
    this.sample($("#dsFont").value || r.default);
  },
  async sample(file) {
    if (!this.faces[file]) {
      const r = await quiet("font_preview", file);
      if (!r?.ok) return;
      const face = new FontFace("mu-sample-" + Object.keys(this.faces).length, `url(${r.url})`);
      try { await face.load(); } catch (e) { return toast(t("apply.fontBad"), "err"); }
      document.fonts.add(face);
      this.faces[file] = face.family;
    }
    $("#dsSample").style.fontFamily = `"${this.faces[file]}"`;
    $("#dsPrevOut").style.fontFamily = `"${this.faces[file]}"`;
  },
  async setFont(file) {
    const r = await call("set_game_font", file);
    if (!r?.ok) return;
    this.sample(file || this.defFont || "Changa_Bold.ttf");
    toast(App.game?.installed ? t("apply.savedReapply") : t("apply.saved"), "ok");
  },
  async setSize(pct) {
    const r = await call("set_font_size", pct);
    if (!r || r.ok === false) return;
    if (App.game) App.game.font_size = r.font_size;
    $("#dsSize").value = r.font_size;
    $("#dsSizeVal").textContent = `${r.font_size}%`;
    toast(App.game?.installed ? t("apply.savedReapply") : t("apply.saved"), "ok");
  },
};
