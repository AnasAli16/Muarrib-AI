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
    $("#apServer").onclick = async () => {
      const r = await call("toggle_server");
      if (r?.ok) { this.server = r.server; this.renderServer(); }
    };
    $("#apClear").onclick = () => this.dataDialog();
    $("#apSavesOpen").onclick = () => call("saves_open");
    $("#apLive").onclick = async () => {
      const r = await call("live_set", !this.live?.on);
      if (r?.ok) { this.live = r; this.renderLive(); toast(t(r.on ? (r.engine === "renpy" ? "live.onRenpy" : "live.onUnity") : "live.off"), "ok"); }
    };
    on("live", (e) => toast(t("live.written", { key: e.key }), "ok"));
    $("#apPseudo").onclick = async () => {
      if (App.busy) return toast(t("status.busyNow"), "err");
      const yes = await ask({ title: t("ps.title"), text: t("ps.text"), yes: t("ps.yes"), icon: "ruler" });
      if (!yes) return;
      call("arabize", false, false, this.chosen === "folder" ? "" : this.chosen, "", true, true);
    };
    $("#clearGo").onclick = () => {
      const kinds = $$("#clearKinds input:checked").map((c) => c.value);
      if (!kinds.length) return;
      $("#dlgClear").close();
      call("clear_cache", kinds);
    };
    on("done:clear_cache", (e) => { if (e.ok) { toast(t("clear.done"), "ok"); refreshProject(); } });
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
    quiet("live_state").then((r) => { this.live = r; this.renderLive(); });
    const g = App.game || {};
    $("#apAnticheat").classList.toggle("hidden", !(g.anticheat || []).length);
    $("#apAnticheatText").textContent = t("ac.warn", { names: (g.anticheat || []).join("، ") });
    const sb = g.saves_backup || "";
    $("#apSaves").classList.toggle("hidden", !sb);
    $("#apSavesText").textContent = sb === "none" ? t("sv.none") : t("sv.done", { path: sb });
    $("#apSavesOpen").classList.toggle("hidden", !sb || sb === "none");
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
  renderLive() {
    const r = this.live || {};
    $("#apLive").classList.toggle("hidden", !r.supported);
    $("#apLive").classList.toggle("primary", !!r.on);
    $("#apLiveLbl").textContent = t(r.on ? "live.stop" : "live.start");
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
    const ac = App.game?.anticheat || [];
    const yes = await ask({ title: t("apply.confirmTitle"), text: (ac.length ? t("ac.warn", { names: ac.join("، ") }) + "\n\n" : "") + t("apply.confirmText"),
      yes: t("apply.apply"), icon: ac.length ? "triangle-alert" : "gamepad-2", danger: !!ac.length });
    if (!yes) return;
    const folder = this.chosen === "folder";
    call("arabize", true, false, this.chosen, folder ? $("#apOut").value.trim() : "", folder ? $("#apKeep").checked : true);
  },
  async remove() {
    const yes = await ask({ title: t("apply.removeTitle"), text: t("apply.removeText"), yes: t("apply.remove"), danger: true });
    if (yes) call("remove_arabization");
  },
};
