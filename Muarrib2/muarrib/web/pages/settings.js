// Settings: interface language and theme, the welcome again, translation options, this project's
// options, the model's instructions, the glossary for every game, and advanced paths and keys.
"use strict";
Pages.settings = {
  prompts: [],
  init() {
    $("#setTabs").onclick = (e) => {
      const b = e.target.closest("button");
      if (b) this.tab(b.dataset.tab);
    };
    $("#setLang").onclick = (e) => { const b = e.target.closest("button"); if (b) setLang(b.dataset.v); };
    $("#setTheme").onclick = (e) => { const b = e.target.closest("button"); if (b) setTheme(b.dataset.v); };
    $("#setWelcome").onclick = () => welcomeShow(1);
    $("#setDialect").onchange = (e) => this.save({ dialect: e.target.value });
    $("#setTashkeel").onchange = (e) => this.save({ tashkeel: e.target.value });
    this.toggle("#setContext", "translate_context");
    $("#setGender").onchange = (e) => call("set_player_gender", e.target.value);
    const saveStyle = () => call("style_save", { numbers: $("#stNumbers").value, names: $("#stNames").value, notes: $("#stNotes").value })
      .then((r) => { if (r?.ok) toast(t("style.saved"), "ok"); });
    $("#stNumbers").onchange = saveStyle;
    $("#memList").onchange = () => call("memory_link", $$("#memList input:checked").map((c) => c.value)).then((r) => { if (r?.ok) toast(t("mem.saved"), "ok"); });
    $("#stNames").onchange = $("#stNotes").onchange = saveStyle;
    // the model's instructions
    $("#prKey").onchange = () => this.prShow();
    $("#prText").oninput = () => this.prCount();
    $("#prSave").onclick = async () => {
      const r = await call("save_prompt", $("#prKey").value, $("#prText").value);
      if (r?.ok) { toast(t(r.edited ? "pr.saved" : "pr.isDefault"), "ok"); this.loadPrompts(); }
    };
    $("#prReset").onclick = async () => {
      if (!(await ask({ title: t("pr.resetTitle"), yes: t("pr.reset") }))) return;
      const r = await call("reset_prompt", $("#prKey").value);
      if (r?.ok) { toast(t("pr.restored"), "ok"); this.loadPrompts(); }
    };
    $("#prPreviewBtn").onclick = async () => {
      const box = $("#prPreview");
      if (!box.classList.contains("hidden")) return box.classList.add("hidden");
      const r = await call("prompt_preview", $("#prKey").value);
      if (!r?.ok) return;
      box.textContent = `≈ ${fmt(r.tokens)} tokens\n\n${r.text}`;
      box.classList.remove("hidden");
    };
    // glossary for every game
    $("#glText").oninput = () => this.glCount();
    $("#glSave").onclick = async () => {
      const r = await this.save({ glossary_text: $("#glText").value });
      if (r?.ok) toast(t("gl.saved", { n: fmt(this.glTerms()) }), "ok");
    };
    // advanced
    $("#advHeadless").onclick = async (e) => {
      const on = !e.currentTarget.classList.contains("on");
      const r = await call("set_browser_headless", on);
      if (r?.ok) { e.currentTarget.classList.toggle("on", on); App.S.settings.browser_headless = on; }
    };
    $("#advBrowser").onclick = () => call("browser_open");
    this.toggle("#advReextract", "reextract");
    $$("[data-tabpage=advanced] input[data-k]").forEach((inp) => {
      inp.onchange = async () => { if ((await this.save({ [inp.dataset.k]: inp.value.trim() }))?.ok) toast(t("settings.saved"), "ok"); };
    });
    $("#advFindAes").onclick = () => call("find_aes");
    on("done:aes", (e) => { if (e.ok) this.show(); });
  },
  tab(name) {
    $$("#setTabs button").forEach((x) => x.classList.toggle("active", x.dataset.tab === name));
    $$("[data-tabpage]").forEach((p) => p.classList.toggle("hidden", p.dataset.tabpage !== name));
    if (name === "prompts" && !this.prompts.length) this.loadPrompts();
  },
  toggle(sel, key) {
    $(sel).onclick = async (e) => {
      const el = e.currentTarget, on = !el.classList.contains("on");
      if ((await this.save({ [key]: on }))?.ok) el.classList.toggle("on", on);
    };
  },
  async save(values) {
    const r = await call("save_settings", values);
    if (r?.ok) Object.assign(App.S.settings, values);
    return r;
  },
  async show() {
    $$("#setLang button").forEach((b) => b.classList.toggle("active", b.dataset.v === lang()));
    $$("#setTheme button").forEach((b) => b.classList.toggle("active", b.dataset.v === (UI.theme || "system")));
    const s = (await quiet("state")) || {};
    App.S = s;
    const st = s.settings || {};
    const opts = (sel, map, val) => {
      sel.innerHTML = Object.entries(map || {}).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
      sel.value = val ?? "";
    };
    opts($("#setDialect"), s.dialects, st.dialect || "msa");
    opts($("#setTashkeel"), s.tashkeel, st.tashkeel || "keep");
    $("#setContext").classList.toggle("on", !!st.translate_context);
    opts($("#setGender"), { "": t("settings.genderNone"), ...(s.player_genders || {}) }, s.game?.player_gender || "");
    $("#setGender").disabled = !s.game;
    quiet("memory_sources").then((r) => {
      $("#memList").innerHTML = (r?.projects || []).map((p) => `<label class="check"><input type="checkbox" value="${esc(p.id)}" ${p.linked ? "checked" : ""}>
        <span>${esc(p.name)} <span class="xs muted">· ${esc(p.engine)} · ${esc(t("mem.count", { n: fmt(p.translated) }))}${p.same_lang ? "" : " · " + esc(t("mem.otherLang"))}</span></span></label>`).join("")
        || `<p class="xs muted">${esc(t(r?.ok ? "mem.none" : "mem.noProject"))}</p>`;
    });
    quiet("style_get").then((r) => {
      const st = r?.style || {};
      $("#stNumbers").value = st.numbers || ""; $("#stNames").value = st.names || ""; $("#stNotes").value = st.notes || "";
      ["#stNumbers", "#stNames", "#stNotes"].forEach((id) => { $(id).disabled = !r?.project; });
    });
    $("#glText").value = st.glossary_text ?? Object.entries(st.glossary || {}).map(([k, v]) => `${k} = ${v}`).join("\n");
    this.glCount();
    $("#advHeadless").classList.toggle("on", st.browser_headless !== false);
    $("#advReextract").classList.toggle("on", !!st.reextract);
    $$("[data-tabpage=advanced] input[data-k]").forEach((inp) => (inp.value = st[inp.dataset.k] || ""));
  },
  relabel() { if (this.prompts.length) this.loadPrompts(); this.glCount(); },
  // ---- the model's instructions
  async loadPrompts() {
    const r = await quiet("prompts_list");
    if (!r?.ok) return;
    const keep = $("#prKey").value;
    this.prompts = r.prompts;
    $("#prKey").innerHTML = r.prompts.map((p) => `<option value="${p.key}">${esc(t("pr." + p.key))}${p.edited ? " ✎" : ""}</option>`).join("");
    $("#prKey").value = keep && r.prompts.some((p) => p.key === keep) ? keep : r.prompts[0].key;
    this.prShow();
  },
  cur() { return this.prompts.find((p) => p.key === $("#prKey").value); },
  prShow() {
    const p = this.cur();
    if (!p) return;
    $("#prDesc").textContent = t("pr." + p.key + ".desc");
    $("#prText").value = p.text;
    $("#prEdited").classList.toggle("hidden", !p.edited);
    $("#prPreview").classList.add("hidden");
    this.prCount();
  },
  prCount() {
    const p = this.cur(), v = $("#prText").value;
    const changed = p && v.trim() !== p.default.trim();
    $("#prCount").textContent = t("pr.tokens", { n: fmt(estimateTokens(v)) }) + (changed ? " · " + t("pr.differs") : "");
  },
  // ---- glossary for every game
  glTerms() { return $("#glText").value.split("\n").filter((l) => /^[^=]*\S[^=]*=\s*\S/.test(l)).length; },
  glCount() { $("#glCount").textContent = t("gl.count", { n: fmt(this.glTerms()) }); },
};
