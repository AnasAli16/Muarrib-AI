// Translation engines. For now LM Studio (translation on this computer): its state, the main model
// and the server address, and the model recommended for this graphics card. Cloud and other
// engines come next (phase 6) on this page.
"use strict";
Pages.engines = {
  init() {
    $("#lmCheck").onclick = () => this.show();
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
    on("done:lm", () => this.show());
    on("done:lm_download", () => this.show());
  },
  async show() {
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
