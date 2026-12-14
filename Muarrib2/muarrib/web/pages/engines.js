// Translation engines: the list (machine translation, this computer, AI services) and one provider's
// panel: keys (several, rotated on limits), address, model (read from the service), batch sizes, test,
// a trial sentence, default for the app or this project; under the list, the fallback chain.
// LM Studio keeps its own card (server, models, download).
"use strict";
const TIER = { "free": "free", "free tier": "freeTier", "free models": "freeTier", "free (daily limit)": "freeTier",
  "trial key": "freeTier", "self-host free": "free", "paid": "paid", "points": "paid" };
Pages.engines = {
  list: [], cur: null, data: null,
  init() {
    $("#engSearch").oninput = () => this.renderList();
    $("#engList").onclick = (e) => { const b = e.target.closest("[data-pid]"); if (b) this.pick(b.dataset.pid); };
    $("#engDefault").onclick = () => this.setDefault("app");
    $("#engProject").onclick = () => this.setDefault("project");
    $("#engDocs").onclick = () => this.prov()?.docs && call("open_url", this.prov().docs);
    $("#engTest").onclick = () => this.test("");
    $("#engTry").onclick = () => { const v = $("#engTryText").value.trim(); if (v) this.test(v); };
    $("#engModels").onclick = () => this.models();
    $("#engSave").onclick = () => this.save();
    $("#engReset").onclick = () => this.reset();
    $("#engKeysSave").onclick = () => this.saveKeys();
    $("#engTemp").oninput = (e) => ($("#engTempV").textContent = (+e.target.value).toFixed(1));
    $("#fbAdd").onchange = (e) => { if (e.target.value) { this.data.fallback.push(e.target.value); this.saveChain(); } };
    $("#fbList").onclick = (e) => {
      const b = e.target.closest("button[data-act]");
      if (!b) return;
      const i = +b.closest("[data-i]").dataset.i, fb = this.data.fallback;
      if (b.dataset.act === "del") fb.splice(i, 1);
      else { const j = i + (b.dataset.act === "up" ? -1 : 1); if (j < 0 || j >= fb.length) return; [fb[i], fb[j]] = [fb[j], fb[i]]; }
      this.saveChain();
    };
    $("#fbKeep").onclick = async (e) => {
      const el = e.currentTarget, on = !el.classList.contains("on");
      if ((await call("provider_fallback", this.data.fallback, on))?.ok) { el.classList.toggle("on", on); this.data.keep_going = on; }
    };
    // LM Studio card
    $("#lmCheck").onclick = () => this.lmShow();
    $("#lmPrepare").onclick = () => { if (App.busy) return toast(t("status.busyNow"), "err"); call("lm_prepare"); };
    $("#lmDownload").onclick = async () => {
      if (!(await ask({ title: t("lm.downloadTitle"), text: t("lm.downloadText", { m: this.rec || "" }), yes: t("lm.download"), icon: "download" }))) return;
      call("lm_download");
    };
    $("#lmModel").onchange = async () => {
      const v = $("#lmModel").value;
      if ((await call("save_settings", { local_model: v }))?.ok) { App.S.settings.local_model = v; Model.list = null; Model.paint(); toast(t("lm.saved"), "ok"); }
    };
    $("#lmUrl").onchange = async () => {
      const v = $("#lmUrl").value.trim();
      if ((await call("save_settings", { local_url: v }))?.ok) { App.S.settings.local_url = v; toast(t("lm.saved"), "ok"); }
    };
    on("done:lm", () => this.lmShow());
    on("done:lm_download", () => this.lmShow());
  },
  async show() {
    const r = await quiet("providers_list");
    if (!r?.ok) return;
    this.data = r;
    this.list = r.providers;
    if (!this.cur || !this.prov()) this.cur = (App.project && r.project) || r.default || "local";
    this.renderList();
    this.renderChain();
    this.pick(this.cur);
  },
  relabel() { if (this.data) { this.renderList(); this.renderChain(); this.pick(this.cur); } },
  prov(id = this.cur) { return this.list.find((p) => p.id === id); },
  tag(p) {
    if (p.group === "local") return `<span class="badge">${esc(t("eng.tag.local"))}</span>`;
    const k = TIER[p.free_tier];
    return k ? `<span class="badge ${k === "paid" ? "" : "ok"}">${esc(t("eng.tag." + k))}</span>` : "";
  },
  renderList() {
    const q = $("#engSearch").value.trim().toLowerCase();
    const using = (App.project && this.data.project) || this.data.default;
    $("#engList").innerHTML = ["local", "ai", "mt"].map((g) => {
      const items = this.list.filter((p) => p.group === g && (!q || p.name.toLowerCase().includes(q)));
      if (!items.length) return "";
      return `<div class="eng-group">${esc(t("eng.group." + g))}</div>` + items.map((p) => `
        <button class="eng-item${p.id === this.cur ? " active" : ""}" data-pid="${p.id}">
          <span class="dot ${p.ready ? "ok" : ""}" title="${esc(t(p.ready ? "eng.ready" : "eng.needKey"))}"></span>
          <span class="grow truncate">${esc(p.name)}</span>
          ${p.id === using ? icon("star", "sm") : ""}${p.supports === false ? `<span class="badge warn" title="${esc(t("eng.noLangTip", { lang: langName(this.data.target_lang) }))}">${esc(t("eng.noLang"))}</span>` : this.tag(p)}
        </button>`).join("");
    }).join("");
  },
  pick(pid) {
    const p = this.prov(pid);
    if (!p) return;
    this.cur = pid;
    $$("#engList .eng-item").forEach((b) => b.classList.toggle("active", b.dataset.pid === pid));
    const local = pid === "local";
    $("#engName").textContent = p.name;
    $("#engDesc").textContent = t("eng.group." + p.group);
    $("#engUnofficial").classList.toggle("hidden", !p.unofficial);
    $("#engDocs").classList.toggle("hidden", !p.docs);
    $("#engDocs span").textContent = t(p.needs_key ? "eng.getKey" : "eng.docs");
    const isDef = this.data.default === pid, isProj = this.data.project === pid;
    $("#engDefault").disabled = isDef;
    $("#engDefault span").textContent = t(isDef ? "eng.isDefault" : "eng.makeDefault");
    $("#engProject").classList.toggle("hidden", !App.project);
    $("#engProject span").textContent = t(isProj ? "eng.projectUses" : "eng.useForProject");
    $("#engProject").disabled = isProj || p.supports === false;
    $("#engProject").title = p.supports === false ? t("eng.noLangTip", { lang: langName(this.data.target_lang) }) : "";
    $("#lmCard").classList.toggle("hidden", !local);
    if (local) this.lmShow();
    // connection
    const f = new Set(p.fields), c = p.cfg || {};
    $("#engKeysBox").classList.toggle("hidden", !p.needs_key);
    $("#engKeysSaved").innerHTML = p.keys.length
      ? p.keys.map((k) => `<code class="chip mono">${esc(k)}</code>`).join("")
      : `<span class="xs muted">${esc(t(p.needs_key === true ? "eng.noKeys" : "eng.noKeysOptional"))}</span>`;
    $("#engKeys").value = "";
    const field = (id, key) => { $(id).closest(".field").classList.toggle("hidden", !f.has(key)); $(id).value = c[key] ?? ""; };
    field("#engUrl", "url"); $("#engUrl").placeholder = p.url || "https://";
    field("#engRegion", "region");
    field("#engEmail", "email");
    field("#engModel", "model"); $("#engModel").placeholder = p.model || t("eng.modelPh");
    $("#engModels").classList.toggle("hidden", !p.has_models);
    $("#engModelList").innerHTML = "";
    $("#engConn").classList.toggle("hidden", !["url", "region", "email", "model"].some((k) => f.has(k)));
    // the model
    $("#engAiBox").classList.toggle("hidden", !f.has("temperature"));
    $("#engTemp").value = c.temperature ?? 0.2;
    $("#engTempV").textContent = (+$("#engTemp").value).toFixed(1);
    // batches
    for (const k of ["batch_size", "max_chars", "parallel", "timeout", "delay"]) {
      const el = $(`[data-b="${k}"]`);
      el.value = c[k] ?? ""; el.placeholder = p.defaults[k];
    }
    $("#engResult").className = "eng-result hidden";
    $("#engTryOut").textContent = "";
  },
  values() {
    const v = {};
    for (const [id, k] of [["#engUrl", "url"], ["#engRegion", "region"], ["#engEmail", "email"], ["#engModel", "model"]])
      if (!$(id).closest(".field").classList.contains("hidden")) v[k] = $(id).value.trim();
    if (!$("#engAiBox").classList.contains("hidden")) v.temperature = +$("#engTemp").value;
    for (const k of ["batch_size", "max_chars", "parallel", "timeout", "delay"]) {
      const x = $(`[data-b="${k}"]`).value.trim();
      v[k] = x === "" ? "" : +x;
    }
    return v;
  },
  async save(quietly) {
    const v = this.values();
    const r = await call("provider_save", this.cur, v);
    if (r?.ok) {
      this.prov().cfg = Object.fromEntries(Object.entries(v).filter(([, x]) => x !== ""));
      if (!quietly) toast(t("eng.saved"), "ok");
    }
    return r;
  },
  async reset() {
    if (!(await ask({ title: t("eng.resetTitle"), yes: t("eng.reset") }))) return;
    const blank = Object.fromEntries(Object.keys(this.values()).map((k) => [k, ""]));
    if ((await call("provider_save", this.cur, blank))?.ok) { this.prov().cfg = {}; this.pick(this.cur); toast(t("eng.restored"), "ok"); }
  },
  async saveKeys() {
    const keys = $("#engKeys").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    if (!keys.length && !(await ask({ title: t("eng.clearKeysTitle"), yes: t("common.delete"), danger: true }))) return;
    const r = await call("provider_keys", this.cur, keys);
    if (!r?.ok) return;
    const p = this.prov();
    p.keys = r.keys; p.ready = p.needs_key !== true || r.keys.length > 0;
    this.renderList(); this.pick(this.cur);
    toast(t(keys.length ? "eng.keysSaved" : "eng.keysCleared", { n: keys.length }), "ok");
  },
  async models() {
    await this.save(true);
    const b = $("#engModels");
    b.classList.add("loading");
    const r = await call("provider_models", this.cur);
    b.classList.remove("loading");
    if (!r?.ok) return;
    $("#engModelList").innerHTML = r.models.map((m) => `<option value="${esc(m)}"></option>`).join("");
    toast(t("eng.modelsFound", { n: fmt(r.models.length) }), "ok");
    $("#engModel").focus();
  },
  async test(text) {
    await this.save(true);
    const btn = text ? $("#engTry") : $("#engTest");
    btn.classList.add("loading");
    const r = await quiet("provider_test", this.cur, text);
    btn.classList.remove("loading");
    if (text) {
      const out = $("#engTryOut");
      out.textContent = r?.ok ? r.text : (r?.error || "");
      out.classList.toggle("danger-text", !r?.ok);
      return;
    }
    const box = $("#engResult");
    box.className = "eng-result " + (r?.ok ? "ok" : "err");
    box.innerHTML = r?.ok
      ? `${icon("check", "sm")}<span>${esc(t("eng.testOk", { ms: fmt(r.ms) }))}</span><bdi class="grow">${esc(r.text)}</bdi>`
      : `${icon("triangle-alert", "sm")}<span>${esc(r?.error || t("eng.testFail"))}</span>`;
  },
  async setDefault(scope) {
    await this.save(true);
    const r = await call("provider_default", this.cur, scope);
    if (!r?.ok) return;
    if (scope === "project") this.data.project = this.cur; else this.data.default = this.cur;
    this.renderList(); this.pick(this.cur);
    toast(t(scope === "project" ? "eng.projectSet" : "eng.defaultSet", { p: this.prov().name }), "ok");
  },
  // ---- fallback chain
  renderChain() {
    const fb = this.data.fallback;
    $("#fbList").innerHTML = fb.length ? fb.map((pid, i) => `<div class="fb-item" data-i="${i}">
        <span class="fb-n">${i + 1}</span><span class="grow truncate">${esc(this.prov(pid)?.name || pid)}</span>
        <button class="btn icon sm ghost" data-act="up" title="${esc(t("eng.up"))}">${icon("chevron-up", "sm")}</button>
        <button class="btn icon sm ghost" data-act="down" title="${esc(t("eng.down"))}">${icon("chevron-down", "sm")}</button>
        <button class="btn icon sm ghost" data-act="del" title="${esc(t("common.delete"))}">${icon("x", "sm")}</button></div>`).join("")
      : `<div class="xs muted">${esc(t("eng.fbEmpty"))}</div>`;
    $("#fbAdd").innerHTML = `<option value="">${esc(t("eng.fbAdd"))}</option>` + this.list
      .filter((p) => !fb.includes(p.id)).map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
    $("#fbKeep").classList.toggle("on", !!this.data.keep_going);
  },
  async saveChain() {
    const r = await call("provider_fallback", this.data.fallback, null);
    if (r?.ok) this.renderChain();
  },
  // ---- LM Studio
  async lmShow() {
    $("#lmState").innerHTML = `<div class="skeleton" style="width:60%"></div>`;
    $("#lmUrl").value = App.S.settings?.local_url || "http://localhost:1234/v1";
    const r = await quiet("lm_status");
    if (!r) return;
    this.rec = r.recommended_desc;
    if (!r.installed) {
      $("#lmState").innerHTML = `<div class="alert warn">${icon("triangle-alert")}<div>${esc(t("lm.notInstalled"))}</div></div>`;
      $("#lmModel").innerHTML = ""; return;
    }
    const models = r.models || [];
    $("#lmModel").innerHTML = models.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("") || `<option value="">—</option>`;
    if (r.selected && models.includes(r.selected)) $("#lmModel").value = r.selected;
    const dot = (ok) => `<span class="dot ${ok ? "ok" : "off"}"></span>`;
    $("#lmState").innerHTML = `<div class="col gap-2 small">
      <div class="row gap-2">${dot(r.server)}<span>${esc(t(r.server ? "lm.serverOn" : "lm.serverOff"))}</span></div>
      <div class="row gap-2">${dot(r.loaded?.length)}<span>${esc(r.loaded?.length ? t("lm.loaded", { m: r.loaded.join(lang() === "ar" ? "، " : ", ") }) : t("lm.noneLoaded"))}</span></div>
      ${models.length ? "" : `<div class="alert warn">${icon("triangle-alert")}<div>${esc(t("lm.noModels", { m: r.recommended_desc || "" }))}</div></div>`}
      <div class="xs muted">${esc(t("lm.recommended", { m: r.recommended_desc || "" }))}</div></div>`;
  },
};
