// Line reservations in a shared project: who works on which line numbers. Each person's lines show
// their name in their color; a locked reservation can't be changed by anyone but its owner and the
// project's owner; an unlocked one warns before editing. Kept in the shared sheet («Claims» tab).
"use strict";
const Claims = {
  st: null, okd: new Set(), edit: null,
  init() {
    $("#btnClaims").onclick = () => this.openList();
    $("#clNew").onclick = () => this.openForm(null);
    $("#clRefresh").onclick = () => this.refresh(true);
    $("#clList").onclick = (e) => {
      const b = e.target.closest("button[data-act]");
      if (!b) return;
      const c = this.st.claims.find((x) => x.id === b.closest("[data-id]").dataset.id);
      if (!c) return;
      if (b.dataset.act === "show") { $("#dlgClaims").close(); go("translate"); Pages.translate.setRange(c.from, c.to); }
      if (b.dataset.act === "edit") this.openForm(c);
      if (b.dataset.act === "free") this.release(c);
    };
    $("#cfLock").onclick = (e) => e.currentTarget.classList.toggle("on");
    $("#cfColors").onclick = (e) => {
      const b = e.target.closest("[data-c]");
      if (!b) return;
      $$("#cfColors [data-c]").forEach((x) => x.classList.toggle("on", x === b));
    };
    $("#cfSave").onclick = () => this.save();
    $("#cfFree").onclick = () => this.edit && this.release(this.edit, true);
    $("#clCopyCode").onclick = async () => {
      const r = await call("sheets_script_code");
      if (r?.ok) { await navigator.clipboard.writeText(r.code); toast(t("sh.codeCopied"), "ok"); }
    };
    on("done:sheets", () => this.refresh(false));  // a sync may bring new reservations: redraw the table
  },
  async refresh(fromSheet) {
    const r = await quiet(fromSheet ? "claims_refresh" : "claims_state");
    if (!r?.ok) return;
    this.st = r;
    $("#btnClaims").classList.toggle("hidden", !r.linked);
    if ($("#dlgClaims").open) this.renderList();
    if (App.page === "translate" && fromSheet !== undefined) Pages.translate.reload(true);
  },
  others() { return (this.st?.claims || []).filter((c) => c.name !== this.st.me); },
  // ---- list
  async openList() {
    await this.refresh(true);
    this.renderList();
    $("#dlgClaims").showModal();
  },
  renderList() {
    const s = this.st;
    $("#clOld").classList.toggle("hidden", s.supported);
    $("#clNew").disabled = !s.supported;
    const can = (c) => c.name === s.me || s.is_owner;
    $("#clList").innerHTML = s.claims.length ? s.claims.map((c) => `<div class="cl-item" data-id="${esc(c.id)}" style="--cl:${esc(c.color || "#6366f1")}">
        <span class="cl-dot"></span>
        <div class="grow"><div class="bold small">${esc(c.name)}${c.name === s.me ? ` <span class="xs muted">(${esc(t("cl.you"))})</span>` : ""}</div>
          <div class="xs muted">${esc(t("cl.range", { a: fmt(c.from), b: fmt(c.to), n: fmt(c.to - c.from + 1) }))}${c.locked ? " · " + esc(t("cl.locked")) : ""}</div></div>
        ${c.locked ? icon("lock", "sm") : ""}
        <button class="btn sm ghost" data-act="show">${icon("eye", "sm")}<span>${esc(t("cl.show"))}</span></button>
        ${can(c) ? `<button class="btn sm ghost" data-act="edit">${icon("pencil", "sm")}<span>${esc(t("cl.edit"))}</span></button>
        <button class="btn sm ghost" data-act="free">${icon("unlock", "sm")}<span>${esc(t("cl.free"))}</span></button>` : ""}
      </div>`).join("") : `<div class="hint">${esc(t("cl.none"))}</div>`;
  },
  // ---- reserve / change
  reserveSelection() {
    const sel = Pages.translate.rows.filter((r) => Pages.translate.sel.has(r.src)).map((r) => r.n);
    if (!sel.length) return;
    this.openForm(null, Math.min(...sel), Math.max(...sel));
  },
  async openForm(c, a, b) {
    if (!this.st) await this.refresh();
    if (!this.st.supported) return this.openList();
    this.edit = c;
    $("#cfErr").classList.add("hidden");
    $("#cfTitle").textContent = t(c ? "cl.editTitle" : "cl.newTitle");
    $("#cfFrom").value = c ? c.from : (a || "");
    $("#cfTo").value = c ? c.to : (b || "");
    $("#cfFrom").max = $("#cfTo").max = this.st.lines;
    $("#cfLock").classList.toggle("on", !!c?.locked);
    $("#cfFree").classList.toggle("hidden", !c);
    const color = c?.color || this.st.color;
    $("#cfColors").innerHTML = this.st.palette.map((p) => `<button class="cf-color${p === color ? " on" : ""}" data-c="${p}" style="--cl:${p}" aria-label="${p}"></button>`).join("");
    $("#cfColorBox").classList.toggle("hidden", !!c && c.name !== this.st.me);
    $("#dlgClaim").showModal();
  },
  async save() {
    const claim = { id: this.edit?.id || "", from: +$("#cfFrom").value, to: +$("#cfTo").value,
      locked: $("#cfLock").classList.contains("on"), color: $("#cfColors .on")?.dataset.c || "" };
    if (!claim.from || !claim.to) return $("#cfFrom").focus();
    const b = $("#cfSave");
    b.classList.add("loading");
    const r = await quiet("claim_save", claim);
    b.classList.remove("loading");
    if (!r?.ok) {
      $("#cfErrText").textContent = r?.error || t("cl.failed");
      $("#cfErr").classList.remove("hidden");
      return;
    }
    this.st = r;
    $("#dlgClaim").close();
    toast(t("cl.saved", { a: fmt(r.claim.from), b: fmt(r.claim.to) }), "ok");
    Pages.translate.sel.clear();
    this.after();
  },
  async release(c, fromForm) {
    if (!(await ask({ title: t("cl.freeTitle", { a: fmt(c.from), b: fmt(c.to) }), yes: t("cl.free") }))) return;
    const r = await call("claim_release", c.id);
    if (!r?.ok) return;
    this.st = r;
    if (fromForm) $("#dlgClaim").close();
    toast(t("cl.freed"), "ok");
    this.after();
  },
  after() {
    if ($("#dlgClaims").open) this.renderList();
    if (App.page === "translate") Pages.translate.reload(true);
  },
  // ---- before editing a line someone else reserved
  async mayEdit(row) {
    const c = row?.claim;
    if (!c || c.mine) return true;
    if (c.blocked) { toast(t("cl.lockedBy", { n: c.name }), "err"); return false; }
    if (this.okd.has(c.id)) return true;
    const yes = await ask({ title: t("cl.busyTitle", { n: c.name }), text: t("cl.busyText", { a: fmt(c.from), b: fmt(c.to) }),
      yes: t("cl.editAnyway"), no: t("cl.back"), icon: "users" });
    if (yes === true) this.okd.add(c.id);
    return yes === true;
  },
  // ---- before translating many lines: others' reservations skipped or included
  async othersChoice() {
    const o = this.others();
    if (!o.length) return "skip";
    const names = [...new Set(o.map((c) => c.name))].join(lang() === "ar" ? "، " : ", ");
    const r = await ask({ title: t("cl.skipTitle"), text: t("cl.skipText", { n: names }), yes: t("cl.skip"), no: t("cl.include"), icon: "users" });
    return r === true ? "skip" : r === "no" ? "include" : null;
  },
};
document.addEventListener("DOMContentLoaded", () => Claims.init());
