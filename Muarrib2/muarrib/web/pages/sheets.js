// A shared project on Google Sheets. Three ways in:
// - owner: a new sheet with a small script Muarrib gives (Apps Script web app), no Google Cloud;
// - join: paste the link the owner shares;
// - advanced: the user's own Google Cloud OAuth client (sign in from Muarrib).
// Then sync now or every N minutes.
"use strict";
const Sheets = {
  st: null, way: "owner",
  init() {
    $("#btnSheets").onclick = () => this.open();
    $("#btnSync").onclick = () => this.sync();
    $("#shMe").onchange = (e) => call("sheets_me", e.target.value.trim());
    $("#shWays").onclick = (e) => { const b = e.target.closest("button"); if (b) this.setWay(b.dataset.way); };
    // owner: new sheet + script
    $("#shNewSheet").onclick = () => call("open_url", "https://sheets.new");
    $("#shCopyCode").onclick = async () => {
      const r = await call("sheets_script_code");
      if (!r?.ok) return;
      await navigator.clipboard.writeText(r.code);
      toast(t("sh.codeCopied"), "ok");
    };
    $("#shScriptGo").onclick = async () => {
      const u = $("#shScriptUrl").value.trim();
      if (!u) return $("#shScriptUrl").focus();
      const b = $("#shScriptGo");
      b.classList.add("loading");
      const r = await call("sheets_script_connect", u);
      b.classList.remove("loading");
      if (r?.ok) { this.st = r; this.render(); toast(t("sh.linkedUploading"), "ok"); }
    };
    // join
    $("#shJoinGo").onclick = async () => {
      const l = $("#shJoinLink").value.trim();
      if (!l) return $("#shJoinLink").focus();
      const b = $("#shJoinGo");
      b.classList.add("loading");
      const r = await call("sheets_join", l, $("#shJoinOwner").value.trim());
      b.classList.remove("loading");
      if (r?.ok) { this.st = r; this.render(); toast(t("sh.linked"), "ok"); }
    };
    // advanced: OAuth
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
    $("#shCreate").onclick = () => call("sheets_create");
    $("#shLink").onclick = async () => {
      const url = $("#shUrl").value.trim();
      if (!url) return $("#shUrl").focus();
      const r = await call("sheets_link", url, $("#shOwner").value.trim());
      if (r?.ok) { this.st = r; this.render(); toast(t("sh.linked"), "ok"); }
    };
    $("#shGuide").onclick = () => call("open_url", "https://developers.google.com/workspace/guides/create-credentials#desktop-app");
    // linked
    $("#shCopyLink").onclick = async () => { await navigator.clipboard.writeText($("#shShare").value); toast(t("common.copied"), "ok"); };
    $("#shOpen").onclick = () => this.st?.url && call("open_url", this.st.url);
    $("#shSync").onclick = () => this.sync();
    $("#shAuto").onchange = (e) => call("sheets_auto", +e.target.value);
    $("#shUnlink").onclick = async () => {
      if (!(await ask({ title: t("sh.unlinkTitle"), text: t("sh.unlinkText"), yes: t("sh.unlink"), danger: true }))) return;
      await call("sheets_unlink"); this.refresh();
    };
    on("done:sheets_connect", (e) => { this.refresh(); if (e.ok) toast(t("sh.connected"), "ok"); });  // errors: app.js
    on("done:sheets", (e) => {
      $("#btnSync").classList.remove("loading");
      this.refresh();
      if (!e.ok) return;
      if (e.result?.stats) {
        const s = e.result.stats;
        toast(t("sh.synced", { p: fmt(s.pulled), u: fmt(s.pushed), a: fmt(s.added), c: fmt(s.conflicts) }), s.conflicts ? "" : "ok");
        if (s.pulled && App.page === "translate") Pages.translate.reload();
        refreshProject();
      } else if (e.result?.linked) toast(t("sh.linked"), "ok");
    });
  },
  open() { this.refresh(); $("#dlgSheets").showModal(); },
  async sync() {
    if (App.busy) return toast(t("status.busyNow"), "err");
    $("#btnSync").classList.add("loading");  // before: a quick sync can end before the call returns
    const r = await call("sheets_sync");
    if (r?.ok === false) $("#btnSync").classList.remove("loading");
  },
  toolbar() {  // the editor's «sync now» and reservations show only for a linked project
    $("#btnSync").classList.toggle("hidden", !this.st?.linked);
    $("#bulkClaim").classList.toggle("hidden", !this.st?.linked);
    Claims.refresh();
    $("#btnSheets").classList.toggle("active", !!this.st?.linked);
  },
  setWay(w) {
    this.way = w;
    $$("#shWays button").forEach((b) => b.classList.toggle("active", b.dataset.way === w));
    $$("[data-wayp]").forEach((p) => p.classList.toggle("hidden", p.dataset.wayp !== w));
  },
  async refresh() {
    const r = await quiet("sheets_state");
    if (!r?.ok) return;
    this.st = r;
    this.render();
  },
  render() {
    const s = this.st;
    this.toolbar();
    $("#shMe").value = s.me;
    $("#shLinked").classList.toggle("hidden", !s.linked);
    $("#shSetup").classList.toggle("hidden", !!s.linked);
    this.setWay(this.way);
    // the advanced way's own steps
    const step = !s.has_client ? 1 : !s.connected ? 2 : 3;
    $("#shStepClient").classList.toggle("hidden", step !== 1);
    $("#shStepConnect").classList.toggle("hidden", step !== 2);
    $("#shAccount").classList.toggle("hidden", step !== 3);
    if (!s.linked) return;
    $("#shShareBox").classList.toggle("hidden", !s.share_link);
    $("#shShare").value = s.share_link || "";
    $("#shOpen").classList.toggle("hidden", !s.url);
    $("#shOwnerText").textContent = s.owner ? t(s.owner === s.me ? "sh.ownerMe" : "sh.ownerIs", { n: s.owner }) : t("sh.ownerNone");
    $("#shAuto").value = String(+s.auto || 0);
    const ls = s.last_stats || {};
    $("#shLast").textContent = s.last_sync
      ? t("sh.last", { d: new Date(s.last_sync).toLocaleString(LOCALE()), p: fmt(ls.pulled || 0), u: fmt(ls.pushed || 0), a: fmt(ls.added || 0), c: fmt(ls.conflicts || 0) })
      : t("sh.never");
  },
};
document.addEventListener("DOMContentLoaded", () => Sheets.init());
