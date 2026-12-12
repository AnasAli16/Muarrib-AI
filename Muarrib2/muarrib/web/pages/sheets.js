// A shared project on Google Sheets: connect the Google account (an OAuth client file the user makes
// in Google Cloud), make a sheet from the project or join one someone shared, sync now or every N minutes.
"use strict";
const Sheets = {
  st: null,
  init() {
    $("#btnSheets").onclick = () => this.open();
    $("#shClient").onclick = async () => {
      const f = await quiet("pick_file", "OAuth client (*.json)");
      if (!f) return;
      if ((await call("sheets_client", f))?.ok) { toast(t("sh.clientOk"), "ok"); this.refresh(); }
    };
    $("#shConnect").onclick = async () => { if ((await call("sheets_connect"))?.ok) toast(t("sh.waiting")); };
    $("#shDisconnect").onclick = async () => {
      if (!(await ask({ title: t("sh.disconnectTitle"), yes: t("sh.disconnect"), danger: true }))) return;
      await call("sheets_disconnect"); this.refresh();
    };
    $("#shMe").onchange = (e) => call("sheets_me", e.target.value.trim());
    $("#shCreate").onclick = () => call("sheets_create");
    $("#shLink").onclick = async () => {
      const url = $("#shUrl").value.trim();
      if (!url) return $("#shUrl").focus();
      const r = await call("sheets_link", url, $("#shOwner").value.trim());
      if (r?.ok) { this.st = r; this.render(); toast(t("sh.linked"), "ok"); }
    };
    $("#shOpen").onclick = () => this.st?.url && call("open_url", this.st.url);
    $("#shSync").onclick = () => call("sheets_sync");
    $("#shAuto").onchange = (e) => call("sheets_auto", +e.target.value);
    $("#shUnlink").onclick = async () => {
      if (!(await ask({ title: t("sh.unlinkTitle"), text: t("sh.unlinkText"), yes: t("sh.unlink"), danger: true }))) return;
      await call("sheets_unlink"); this.refresh();
    };
    $("#shGuide").onclick = () => call("open_url", "https://developers.google.com/workspace/guides/create-credentials#desktop-app");
    on("done:sheets_connect", (e) => { this.refresh(); toast(e.ok ? t("sh.connected") : e.error, e.ok ? "ok" : "err"); });
    on("done:sheets", (e) => {
      this.refresh();
      if (e.ok && e.result?.stats) {
        const s = e.result.stats;
        toast(t("sh.synced", { p: fmt(s.pulled), u: fmt(s.pushed), a: fmt(s.added), c: fmt(s.conflicts) }), s.conflicts ? "" : "ok");
        if (s.pulled && App.page === "translate") Pages.translate.reload();
        refreshProject();
      }
    });
  },
  open() { this.refresh(); $("#dlgSheets").showModal(); },
  async refresh() {
    const r = await quiet("sheets_state");
    if (!r?.ok) return;
    this.st = r;
    this.render();
  },
  render() {
    const s = this.st;
    const step = !s.has_client ? 1 : !s.connected ? 2 : 3;
    $("#shStepClient").classList.toggle("hidden", step !== 1);
    $("#shStepConnect").classList.toggle("hidden", step !== 2);
    $("#shAccount").classList.toggle("hidden", step !== 3);
    $("#shMe").value = s.me;
    const linked = step === 3 && !!s.sheet;
    $("#shNone").classList.toggle("hidden", step !== 3 || linked);
    $("#shLinked").classList.toggle("hidden", !linked);
    if (linked) {
      $("#shOwnerText").textContent = s.owner ? t(s.owner === s.me ? "sh.ownerMe" : "sh.ownerIs", { n: s.owner }) : t("sh.ownerNone");
      $("#shAuto").value = String(s.auto || 0);
      const ls = s.last_stats || {};
      $("#shLast").textContent = s.last_sync
        ? t("sh.last", { d: new Date(s.last_sync).toLocaleString(LOCALE()), p: fmt(ls.pulled || 0), u: fmt(ls.pushed || 0), a: fmt(ls.added || 0), c: fmt(ls.conflicts || 0) })
        : t("sh.never");
    }
  },
};
document.addEventListener("DOMContentLoaded", () => Sheets.init());
