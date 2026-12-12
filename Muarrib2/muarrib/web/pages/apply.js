// Apply to the game: the methods the engine supports (inject / replace / separate folder), the text files
// of a game whose engine Muarrib doesn't know, and putting the game back as it was.
"use strict";
const METHOD_ICONS = { inject: "syringe", replace: "replace-all", folder: "folder-output" };

Pages.apply = {
  chosen: "", methods: [], files: [],
  init() {
    $("#btnApply").onclick = () => this.apply();
    $("#btnRemove").onclick = () => this.remove();
    $("#apPickGame").onclick = async () => {
      const p = await quiet("pick_folder");
      if (!p) return;
      const r = await call("project_set_game", p);
      if (r?.ok) { await setProject(r.project, r.game); this.show(); }
    };
    $("#apMethods").onclick = async (e) => {
      const card = e.target.closest(".method");
      if (!card) return;
      const m = this.methods.find((x) => x.id === card.dataset.id);
      if (!m.works) return toast(m.desc, "err");
      if (m.id !== "folder") {
        const r = await call("set_apply_method", m.id);
        if (!r?.ok) return;
      }
      this.chosen = m.id;
      this.renderMethods();
    };
    $("#apOutPick").onclick = async () => { const p = await quiet("pick_folder"); if (p) $("#apOut").value = p; };
    $("#apFilesScan").onclick = () => this.scanFiles();
    $("#apFilesSave").onclick = async () => {
      const paths = $$("#apFiles input:checked").map((c) => c.value);
      const r = await call("text_files_set", paths);
      if (!r?.ok) return;
      toast(t("apply.filesSaved", { n: fmt(r.count) }), "ok");
      call("project_scan");
    };
    $("#apFiles").onchange = () => this.sumFiles();
    $("#apFont").onchange = () => this.setFont($("#apFont").value);
    $("#apFontAdd").onclick = async () => {
      const f = await quiet("pick_file", "Fonts (*.ttf;*.otf)");
      if (!f) return;
      const r = await call("add_font", f);
      if (r?.ok) { await this.setFont(r.file); this.loadFonts(r.file); }
    };
    let timer = null;
    $("#apSize").oninput = (e) => {
      $("#apSizeVal").textContent = `${e.target.value}%`;
      clearTimeout(timer);
      timer = setTimeout(() => this.setSize(+e.target.value), 350);
    };
    $("#apSizeReset").onclick = () => this.setSize(100);
    $("#apServer").onclick = async () => {
      const r = await call("toggle_server");
      if (r?.ok) { this.server = r.server; this.renderServer(); }
    };
    $("#apClear").onclick = () => this.dataDialog();
    $("#clearGo").onclick = () => {
      const kinds = $$("#clearKinds input:checked").map((c) => c.value);
      if (!kinds.length) return;
      $("#dlgClear").close();
      call("clear_cache", kinds);
    };
    on("done:clear_cache", (ok) => { if (ok) { toast(t("clear.done"), "ok"); refreshProject(); } });
    on("done:arabize", () => this.show());
    on("done:remove", () => this.show());
  },
  async show() {
    const has = !!App.game;
    $("#apNoGame").classList.toggle("hidden", has);
    $("#btnApply").disabled = $("#btnRemove").disabled = !has;
    if (!has) {
      $("#apMethods").innerHTML = ""; $("#apGameInfo").innerHTML = "";
      $("#apUnknown").classList.add("hidden"); $("#apFilesCard").classList.add("hidden");
      return;
    }
    const r = await quiet("apply_methods");
    if (!r?.ok) return;
    this.methods = r.methods;
    this.chosen = this.chosen === "folder" ? "folder" : r.chosen;
    $("#apEngine").textContent = r.engine_name;
    $("#apUnknown").classList.toggle("hidden", r.known);
    $("#apFilesCard").classList.toggle("hidden", r.known);
    this.renderMethods();
    this.renderGame();
    this.renderFont();
    this.renderServer();
    if (!r.known && !this.files.length) this.scanFiles();
  },
  renderMethods() {
    $("#apMethods").innerHTML = this.methods.map((m) => `<button class="method${m.works ? "" : " off"}${this.chosen === m.id ? " active" : ""}" data-id="${m.id}">
      <div class="title">${icon(METHOD_ICONS[m.id] || "circle")}<span>${esc(lang() === "en" ? m.label_en : m.label)}</span>
        <span class="grow"></span>${m.works ? (this.chosen === m.id ? icon("circle-check") : "") : `<span class="badge warn">${esc(t("apply.notAvailable"))}</span>`}</div>
      <div class="desc">${esc(m.desc)}</div></button>`).join("");
    $("#apFolderRow").classList.toggle("hidden", this.chosen !== "folder");
  },
  renderGame() {
    const g = App.game || {};
    const rows = [
      [t("apply.path"), `<span class="ltr mono xs">${esc(g.path || "")}</span>`],
      [t("new.engine"), esc(g.engine_name || "")],
      [t("apply.state"), g.installed ? `<span class="badge ok">${esc(t("apply.installed"))}</span>` : `<span class="badge neutral">${esc(t("apply.notInstalled"))}</span>`],
    ];
    let html = rows.map(([k, v]) => `<div class="row"><span class="muted" style="min-width:110px">${esc(k)}</span><span class="grow">${v}</span></div>`).join("");
    if (g.integrity && g.integrity.restored && g.integrity.restored.length) {
      html += `<div class="alert warn" style="margin-top:8px">${icon("triangle-alert")}<div>${esc(t("apply.restored"))}</div></div>`;
    }
    $("#apGameInfo").innerHTML = html;
  },
  // the game's Arabic font and text size: saved in the project, written by the next «apply to game»
  renderFont() {
    const g = App.game || {};
    $("#apFontCard").classList.toggle("hidden", !(g.font_engines || g.font_size_supported));
    $("#apFontRow").classList.toggle("hidden", !g.font_engines);
    $("#apFontSample").classList.toggle("hidden", !g.font_engines);
    $("#apSizeRow").classList.toggle("hidden", !g.font_size_supported);
    $("#apSize").value = g.font_size || 100;
    $("#apSizeVal").textContent = `${g.font_size || 100}%`;
    if (g.font_engines) this.loadFonts();
  },
  async loadFonts(selected) {
    const r = await quiet("font_list");
    if (!r) return;
    this.defFont = r.default;
    $("#apFont").innerHTML = `<option value="">${esc(t("apply.fontDefault"))}</option>`
      + r.fonts.filter((f) => f.file !== r.default).map((f) => `<option value="${esc(f.file)}">${esc(f.name)}</option>`).join("");
    $("#apFont").value = selected !== undefined ? selected : r.current;
    this.sample($("#apFont").value || r.default);
  },
  faces: {},
  async sample(file) {
    if (!this.faces[file]) {
      const r = await quiet("font_preview", file);
      if (!r?.ok) return;
      const face = new FontFace("mu-sample-" + Object.keys(this.faces).length, `url(${r.url})`);
      try { await face.load(); } catch (e) { return toast(t("apply.fontBad"), "err"); }
      document.fonts.add(face);
      this.faces[file] = face.family;
    }
    $("#apFontSample").style.fontFamily = `"${this.faces[file]}"`;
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
    $("#apSize").value = r.font_size;
    $("#apSizeVal").textContent = `${r.font_size}%`;
    toast(App.game?.installed ? t("apply.savedReapply") : t("apply.saved"), "ok");
  },
  // Unity games translated while they run (no text table): the game asks Muarrib's server for each text
  server: false,
  renderServer() {
    const g = App.game || {};
    $("#apServer").classList.toggle("hidden", !(g.is_unity && !g.unity_pretranslate));
    $("#apServerLbl").textContent = t(this.server ? "apply.serverStop" : "apply.serverStart");
  },
  async dataDialog() {
    const r = await call("cache_info");
    if (!r?.ok) return;
    $("#clearKinds").innerHTML = ["translations", "work", "glossary", "tools"].map((k) => {
      const p = r.parts[k] || { files: 0, mb: 0 };
      const size = p.files ? (k === "translations" ? t("clear.count", { n: fmt(r.count), mb: p.mb }) : t("clear.mb", { mb: p.mb })) : t("clear.empty");
      const on = p.files && (k === "work" || k === "tools");
      return `<label class="check"><input type="checkbox" value="${k}" ${on ? "checked" : ""} ${p.files ? "" : "disabled"}>
        <span><b>${esc(t("clear." + k))}</b> <span class="muted">· ${esc(size)}</span></span></label>`;
    }).join("");
    $("#dlgClear").showModal();
  },
  async scanFiles() {
    $("#apFiles").innerHTML = '<div style="padding:12px"><div class="skeleton"></div></div>';
    const r = await call("text_files_scan");
    this.files = r?.files || [];
    $("#apFiles").innerHTML = this.files.map((f) => `<label><input type="checkbox" value="${esc(f.path)}" ${f.chosen ? "checked" : ""}>
      <span class="mono truncate">${esc(f.path)}</span><span class="badge ${f.text ? "accent" : "neutral"}">${esc(t("apply.strings", { n: fmt(f.text), all: fmt(f.strings) }))}</span>
      <span class="xs muted">${f.kb} KB</span></label>`).join("") || `<p class="muted small" style="padding:12px">${esc(t("apply.noFiles"))}</p>`;
    this.sumFiles();
  },
  sumFiles() {
    const on = $$("#apFiles input:checked");
    const n = on.reduce((a, c) => a + (this.files.find((f) => f.path === c.value)?.text || 0), 0);
    $("#apFilesSum").textContent = t("apply.filesChosen", { files: fmt(on.length), n: fmt(n) });
  },
  async apply() {
    if (App.busy) return toast(t("status.busyNow"), "err");
    const yes = await ask({ title: t("apply.confirmTitle"), text: t("apply.confirmText"), yes: t("apply.apply"), icon: "gamepad-2" });
    if (!yes) return;
    const folder = this.chosen === "folder";
    call("arabize", true, false, this.chosen, folder ? $("#apOut").value.trim() : "", folder ? $("#apKeep").checked : true);
  },
  async remove() {
    const yes = await ask({ title: t("apply.removeTitle"), text: t("apply.removeText"), yes: t("apply.remove"), danger: true });
    if (yes) call("remove_arabization");
  },
};
