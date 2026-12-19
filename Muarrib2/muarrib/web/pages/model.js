// The AI model for one job (translate / review / assistant): a button on that job's page that opens
// a small dialog (model, context length, parallel requests, temperature). Saved as soon as it changes.
// The translation engines page (phase 6) takes this over for cloud providers.
"use strict";
const Model = {
  list: null,  // models downloaded in LM Studio, read once
  role: "",
  async models() {
    if (!this.list) {
      const r = await quiet("lm_models");
      this.list = r?.models || [];
    }
    return this.list;
  },
  values(role) {
    const def = App.S.lm_roles?.[role] || {};
    return { ...def, model: "", ...((App.S.settings?.lm_profiles || {})[role] || {}) };
  },
  label(role) {
    const v = this.values(role);
    if (v.server === "strata") return "Strata" + (v.model ? ` · ${v.model}` : "");
    return v.model || App.S.settings?.local_model || t("model.main");
  },
  // <button data-model="assistant"> anywhere in the page gets the current model and opens the dialog
  paint() {
    $$("[data-model]").forEach((b) => {
      b.innerHTML = `${icon("brain", "sm")}<span class="truncate" style="max-width:220px">${esc(this.label(b.dataset.model))}</span>${icon("chevron-down", "sm")}`;
      b.title = t("model.for." + b.dataset.model);
    });
  },
  async open(role, server) {
    this.role = role;
    const def = App.S.lm_roles?.[role] || {}, v = this.values(role);
    // the assistant may run on Strata (a model the Strata app serves) instead of LM Studio
    this.server = role === "assistant" ? (server || v.server || "lmstudio") : "lmstudio";
    $("#mdServerRow").classList.toggle("hidden", role !== "assistant");
    $$("#mdServer button").forEach((b) => b.classList.toggle("active", b.dataset.v === this.server));
    let models, main = App.S.settings?.local_model, err = "";
    if (this.server === "strata") {
      const r = await quiet("lm_models", "strata");
      models = r?.models || [];
      err = r?.ok ? "" : r?.error || "";
      main = "";
    } else models = await this.models();
    const opts = [`<option value="">${esc(t(this.server === "strata" ? "model.strataRunning" : "model.main"))}${main ? ` (${esc(main)})` : ""}</option>`]
      .concat(models.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`));
    if (v.model && !models.includes(v.model)) opts.push(`<option value="${esc(v.model)}">${esc(v.model)}</option>`);
    $("#mdTitle").textContent = t("model.for." + role);
    $("#mdModel").innerHTML = opts.join("");
    $("#mdModel").value = v.model || "";
    const ctxs = [...new Set([...(App.S.lm_contexts || []), +v.context].filter(Boolean))].sort((a, b) => a - b);
    $("#mdContext").innerHTML = ctxs.map((c) => `<option value="${c}">${Math.round(c / 1024)}K</option>`).join("");
    $("#mdContext").value = String(v.context);
    $("#mdParallel").value = v.parallel;
    $("#mdTemp").value = v.temperature;
    $("#mdHint").textContent = this.server === "strata" ? (err || t("model.hint.strata")) : t("model.hint." + role);
    $("#mdNone").classList.toggle("hidden", models.length > 0 || this.server === "strata");
    this.defaults = def;
    $("#dlgModel").showModal();
  },
  async save() {
    const v = { model: $("#mdModel").value, context: parseInt($("#mdContext").value, 10),
      parallel: Math.max(1, Math.min(8, parseInt($("#mdParallel").value, 10) || 1)),
      temperature: Math.max(0, Math.min(1, parseFloat($("#mdTemp").value) || 0)) };
    if (this.role === "assistant" && this.server === "strata") v.server = "strata";
    const r = await call("save_lm_profile", this.role, v);
    if (!r?.ok) return;
    App.S.settings = App.S.settings || {};
    App.S.settings.lm_profiles = { ...(App.S.settings.lm_profiles || {}), [this.role]: v };
    $("#dlgModel").close();
    toast(t("model.saved"), "ok");
    this.paint();
    fire("model:" + this.role, v);
  },
  init() {
    document.addEventListener("click", (e) => {
      const b = e.target.closest("[data-model]");
      if (b) this.open(b.dataset.model);
    });
    $("#mdSave").onclick = () => this.save();
    $("#mdServer").onclick = (e) => {
      const b = e.target.closest("button");
      if (b && b.dataset.v !== this.server) this.open(this.role, b.dataset.v);
    };
    $("#mdReset").onclick = () => {
      const d = this.defaults;
      $("#mdModel").value = ""; $("#mdContext").value = String(d.context);
      $("#mdParallel").value = d.parallel; $("#mdTemp").value = d.temperature;
    };
  },
};
document.addEventListener("DOMContentLoaded", () => Model.init());
