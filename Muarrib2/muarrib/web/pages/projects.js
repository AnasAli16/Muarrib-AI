// Projects: the list of translation projects, creating one for a game, importing (.mproj and the original Muarrib).
"use strict";
const LANGS = ["ar", "en", "ja", "zh", "ko", "ru", "fr", "de", "es", "pt", "it", "tr", "pl", "uk", "nl", "sv", "no", "da", "fi",
  "cs", "sk", "hu", "ro", "bg", "el", "he", "fa", "ur", "hi", "bn", "ta", "te", "th", "vi", "id", "ms", "tl", "sw", "am",
  "az", "kk", "uz", "ka", "hy", "sr", "hr", "sl", "lt", "lv", "et", "ca", "eu", "gl", "ga", "cy", "is", "mk", "sq", "be",
  "mn", "ne", "si", "km", "lo", "my", "ps", "ku", "so", "ha", "yo", "ig", "zu", "af", "mt", "eo", "la"];
const ARAB_SCRIPT = ["ar", "fa", "ur", "ps", "ku"];  // written in Arabic letters (core/langs.py)
const HEBREW_LIKE = ["he"];  // right to left without Arabic letters
const ST_ORDER = ["reviewed", "translated", "copied", "needs_review", "untranslated"];

Pages.projects = {
  list: [],
  view: localStorage.getItem("muarrib.projView") || "cards",
  init() {
    $("#btnNewProject").onclick = $("#btnNewProject2").onclick = () => NewProject.open();
    $("#btnImportProject").onclick = () => ImportProject.open();
    $("#btnImportOld").onclick = () => ImportOld.open();
    $("#projSearch").oninput = () => this.render();
    $("#projSort").onchange = () => this.render();
    $("#projView").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      this.view = b.dataset.v;
      localStorage.setItem("muarrib.projView", this.view);
      this.render();
    };
    NewProject.init(); ImportProject.init(); ImportOld.init();
  },
  async show() {
    if (!this.list.length) $("#projGrid").innerHTML = '<div class="card"><div class="skeleton" style="width:60%"></div><div class="skeleton" style="margin-top:10px"></div></div>'.repeat(3);
    const r = await quiet("projects_list");
    this.list = (r && r.projects) || [];
    this.render();
  },
  relabel() { this.render(); },
  render() {
    $$("#projView button").forEach((b) => b.classList.toggle("active", b.dataset.v === this.view));
    const q = $("#projSearch").value.trim().toLowerCase();
    let list = this.list.filter((p) => !q || p.name.toLowerCase().includes(q) || (p.game_path || "").toLowerCase().includes(q));
    const sort = $("#projSort").value;
    if (sort === "name") list.sort((a, b) => a.name.localeCompare(b.name));
    else if (sort === "progress") list.sort((a, b) => (b.stats?.progress || 0) - (a.stats?.progress || 0));
    const grid = $("#projGrid");
    grid.className = this.view === "list" ? "plist" : "grid-cards";
    $("#projEmpty").classList.toggle("hidden", this.list.length > 0);
    grid.innerHTML = list.map((p) => this.card(p)).join("") ||
      (this.list.length ? `<p class="muted">${esc(t("projects.noMatch"))}</p>` : "");
    grid.onclick = (e) => {
      const card = e.target.closest(".proj");
      if (!card) return;
      const p = this.list.find((x) => x.id === card.dataset.id);
      if (e.target.closest(".more")) { e.stopPropagation(); return this.menu(p, e.target.closest(".more")); }
      this.open(p.id);
    };
    grid.oncontextmenu = (e) => {
      const card = e.target.closest(".proj");
      if (!card) return;
      e.preventDefault();
      const p = this.list.find((x) => x.id === card.dataset.id);
      openMenu(this.menuItems(p), e.clientX, e.clientY);
    };
    for (const p of list) {
      if (!p.appid) continue;
      artUrl(p.appid).then((url) => {
        const c = grid.querySelector(`.proj[data-id="${CSS.escape(p.id)}"] .cover`);
        if (url && c) { c.style.backgroundImage = `url(${url})`; c.querySelector(".ic")?.remove(); }
      });
    }
  },
  card(p) {
    const s = p.stats || {};
    const total = s.total || 0;
    const stack = total ? ST_ORDER.map((k) => s[k] ? `<i style="width:${(100 * s[k]) / total}%;background:var(--st-${k})"></i>` : "").join("") : "";
    const legend = ST_ORDER.filter((k) => s[k]).map((k) =>
      `<span><i style="background:var(--st-${k})"></i>${esc(t("st." + k))} ${fmt(s[k])}</span>`).join("");
    const when = p.updated ? new Date(p.updated).toLocaleDateString(LOCALE(), { day: "numeric", month: "short", year: "numeric" }) : "";
    return `<div class="proj${p.open ? " open" : ""}" data-id="${esc(p.id)}">
      <div class="cover">${icon("gamepad-2")}
        <div class="tags">${p.open ? `<span class="badge accent">${esc(t("projects.openNow"))}</span>` : ""}
          ${p.game_found ? "" : `<span class="badge err">${esc(t("projects.gameMissing"))}</span>`}
          ${p.shared?.sheet_id ? `<span class="badge neutral">${icon("users", "sm")}</span>` : ""}</div>
        <button class="btn icon sm more" title="${esc(t("common.more"))}">${icon("ellipsis", "sm")}</button></div>
      <div class="body">
        <div class="${this.view === "list" ? "grow" : ""}">
          <div class="name truncate">${esc(p.name)}</div>
          <div class="small muted truncate">${esc(p.engine_name || p.engine || t("projects.unknownEngine"))} · ${esc(langName(p.source_lang))} ${arrow()} ${esc(langName(p.target_lang))}</div>
        </div>
        <div class="${this.view === "list" ? "grow" : "col"}" style="gap:6px">
          <div class="row between small"><span>${esc(t("projects.lines", { n: fmt(total) }))}</span><b class="mono">${s.progress || 0}%</b></div>
          <div class="stack">${stack}</div>
          ${this.view === "list" ? "" : `<div class="legend">${legend}</div>`}
        </div>
        <div class="xs muted">${esc(t("projects.updated", { d: when }))}</div>
      </div></div>`;
  },
  menuItems(p) {
    return [
      { label: t("projects.open"), icon: "folder-open", run: () => this.open(p.id) },
      { label: t("projects.rename"), icon: "pencil", run: () => this.rename(p) },
      { label: t("projects.export"), icon: "file-up", run: () => this.export(p) },
      { label: t("projects.openGame"), icon: "folder", disabled: !p.game_found, run: () => call("reveal", p.game_path) },
      "-",
      { label: t("projects.delete"), icon: "trash-2", danger: true, run: () => this.remove(p) },
    ];
  },
  menu(p, btn) { menuFor(btn, this.menuItems(p)); },
  async open(id) {
    const r = await call("project_open", id);
    if (!r || !r.ok) return;
    await setProject(r.project, r.game);
    if (r.warning) toast(r.warning);
    go("translate");
  },
  async rename(p) {
    const name = await ask({ title: t("projects.rename"), input: p.name, yes: t("common.save") });
    if (!name || name === p.name) return;
    const r = await call("project_update", p.id, { name });
    if (r?.ok) { if (App.project?.id === p.id) setProject(r.project); this.show(); }
  },
  async export(p) {
    const out = await quiet("pick_save_as", `${p.name}.mproj`, "Muarrib project (*.mproj)");
    if (!out) return;
    const r = await call("project_export", p.id, out);
    if (r?.ok) toast(t("projects.exported", { path: r.path }), "ok");
  },
  async remove(p) {
    const yes = await ask({ title: t("projects.deleteTitle", { name: p.name }), text: t("projects.deleteText"), yes: t("projects.delete"), danger: true });
    if (!yes) return;
    const r = await call("project_delete", p.id);
    if (r?.ok) {
      if (App.project?.id === p.id) setProject(null, null);
      toast(t("projects.deleted"), "ok");
      this.show();
    }
  },
};

// ------------------------------------------------------------------ «create project» dialog
const NewProject = {
  det: null, timer: null, games: null,
  init() {
    const langOpts = (sel, auto) => {
      sel.innerHTML = (auto ? `<option value="auto">${esc(t("lang.auto"))}</option>` : "") +
        LANGS.map((c) => `<option value="${c}">${esc(langName(c))} (${c})</option>`).join("");
    };
    this.fillLangs = () => { langOpts($("#newSrc"), true); langOpts($("#newTgt"), false); };
    $("#newBrowse").onclick = async () => { const p = await quiet("pick_folder"); if (p) { $("#newPath").value = p; this.detect(); } };
    $("#newPath").oninput = () => { clearTimeout(this.timer); this.timer = setTimeout(() => this.detect(), 450); };
    $("#newSteam").onclick = () => this.steam();
    $("#newSwap").onclick = () => {
      const s = $("#newSrc").value, g = $("#newTgt").value;
      if (s === "auto") return;
      $("#newSrc").value = g; $("#newTgt").value = s; this.checkTarget();
    };
    $("#newTgt").onchange = () => this.checkTarget();
    $("#newCreate").onclick = () => this.create();
    $("#newShared").onclick = (e) => e.currentTarget.classList.toggle("on");
  },
  open() {
    this.fillLangs();
    this.det = null;
    $("#newPath").value = ""; $("#newName").value = ""; $("#newShared").classList.remove("on");
    $("#newSrc").value = "auto"; $("#newTgt").value = "ar";
    $("#newDetect").classList.add("hidden");
    $("#newSteamList").classList.add("hidden");
    $("#newCreate").disabled = true;
    this.checkTarget();
    $("#dlgNew").showModal();
  },
  checkTarget() {
    // what changes with the target language (core/langs.py): Arabic letters, right to left, or neither
    const tl = $("#newTgt").value;
    const key = tl === "ar" ? "" : ARAB_SCRIPT.includes(tl) ? "new.arabScript" : HEBREW_LIKE.includes(tl) ? "new.rtlLang" : "new.notArabic";
    $("#newNotAr").classList.toggle("hidden", !key);
    if (key) $("#newNotAr div").textContent = t(key);
  },
  async detect() {
    const path = $("#newPath").value.trim();
    const box = $("#newDetect");
    if (!path) { box.classList.add("hidden"); $("#newCreate").disabled = true; return; }
    box.className = "detect";
    box.innerHTML = `<span class="spinner"></span>${esc(t("new.detecting"))}`;
    const r = await quiet("detect_game", path);
    if ($("#newPath").value.trim() !== path) return;
    this.det = r && r.ok ? r : null;
    if (!this.det) {
      box.className = "detect bad";
      box.innerHTML = icon("triangle-alert") + esc(r?.error || t("new.notFound"));
      $("#newCreate").disabled = true;
      return;
    }
    box.className = "detect " + (r.supported ? "ok" : "bad");
    box.innerHTML = icon(r.supported ? "circle-check" : "triangle-alert") +
      `<span>${esc(t("new.engine"))}: <b>${esc(r.engine_name)}</b>${r.supported ? "" : " — " + esc(t("new.unsupported"))}</span>`;
    if (!$("#newName").value.trim() || $("#newName").dataset.auto === "1") { $("#newName").value = r.name; $("#newName").dataset.auto = "1"; }
    $("#newCreate").disabled = false;
  },
  async steam() {
    const list = $("#newSteamList");
    if (!list.classList.contains("hidden")) { list.classList.add("hidden"); return; }
    list.classList.remove("hidden");
    list.innerHTML = `<div class="search">${icon("search", "sm")}<input class="input" id="steamQ" placeholder="${esc(t("new.searchGames"))}"></div><div id="steamItems" class="col" style="gap:2px"></div>`;
    this.games = this.games || (await quiet("steam_games")) || [];
    const draw = () => {
      const q = $("#steamQ").value.toLowerCase();
      $("#steamItems").innerHTML = this.games.filter((g) => !q || g.name.toLowerCase().includes(q)).slice(0, 80).map((g) =>
        `<button class="steam-item" data-path="${esc(g.path)}" data-id="${esc(g.appid)}"><div class="thumb"></div><span class="grow truncate">${esc(g.name)}</span></button>`).join("")
        || `<p class="muted small">${esc(t("new.noGames"))}</p>`;
      $$("#steamItems .steam-item").forEach((b) => artUrl(b.dataset.id).then((u) => { if (u) b.querySelector(".thumb").style.backgroundImage = `url(${u})`; }));
    };
    $("#steamQ").oninput = draw;
    $("#steamItems").onclick = (e) => {
      const b = e.target.closest(".steam-item");
      if (!b) return;
      $("#newPath").value = b.dataset.path;
      $("#newName").dataset.auto = "1";
      list.classList.add("hidden");
      this.detect();
    };
    draw();
  },
  async create() {
    if (!this.det) return;
    const btn = $("#newCreate");
    btn.classList.add("loading");
    const r = await call("project_create", this.det.path, $("#newName").value.trim(), $("#newSrc").value, $("#newTgt").value, null, true);
    btn.classList.remove("loading");
    if (!r?.ok) return;
    $("#dlgNew").close();
    await setProject(r.project, r.game);
    toast(t("new.created"), "ok");
    go("translate");
    if ($("#newShared").classList.contains("on")) Sheets.open();  // make or join the shared sheet
  },
};
$("#newName")?.addEventListener("input", (e) => { e.target.dataset.auto = "0"; });

// ------------------------------------------------------------------ «import project» (.mproj)
const ImportProject = {
  init() {
    $("#impBrowse").onclick = async () => {
      const p = await quiet("pick_file", "Muarrib project (*.mproj)");
      if (!p) return;
      $("#impPath").value = p;
      const r = await call("project_peek", p);
      const box = $("#impPeek");
      box.classList.toggle("hidden", !r?.ok);
      $("#impGo").disabled = !r?.ok;
      if (r?.ok) box.innerHTML = `<b>${esc(r.name)}</b><span class="small muted">${esc(langName(r.source_lang))} ${arrow()} ${esc(langName(r.target_lang))} · ${esc(r.engine || "")}</span>`;
    };
    $("#impGo").onclick = async () => {
      const r = await call("project_import", $("#impPath").value);
      if (!r?.ok) return;
      $("#dlgImport").close();
      toast(t("imp.done"), "ok");
      Pages.projects.show();
    };
  },
  open() { $("#impPath").value = ""; $("#impPeek").classList.add("hidden"); $("#impGo").disabled = true; $("#dlgImport").showModal(); },
};

// ------------------------------------------------------------------ «import from the original Muarrib»
const ImportOld = {
  init() {},
  async open() {
    $("#oldList").innerHTML = '<div class="skeleton"></div>';
    $("#dlgOld").showModal();
    const r = await call("muarrib_old_list");
    if (!r?.ok) { $("#oldList").innerHTML = `<p class="muted">${esc(r?.error || "")}</p>`; return; }
    $("#oldList").innerHTML = r.games.map((g, i) => `<div class="elevated row" style="padding:10px 12px" data-i="${i}">
        <div class="grow"><b>${esc(g.name)}</b><div class="xs muted ltr truncate">${esc(g.game_path || t("old.noPath"))}</div></div>
        <span class="badge neutral">${g.mb} MB</span>
        <button class="btn sm primary">${esc(t("old.import"))}</button></div>`).join("") || `<p class="muted">${esc(t("old.none"))}</p>`;
    $("#oldList").onclick = async (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const g = r.games[+b.closest("[data-i]").dataset.i];
      let path = g.game_path;
      if (!path) path = (await quiet("pick_folder")) || "";
      b.classList.add("loading");
      const res = await call("muarrib_old_import", g.name, path);
      b.classList.remove("loading");
      if (res?.ok) { b.disabled = true; b.textContent = t("old.done"); Pages.projects.show(); }
    };
  },
};
