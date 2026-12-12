// Names: character and place names found in the game's data, its texts and (if wanted) the internet.
// The model suggests the Arabic, the user edits and approves, and approved names enter the project's
// glossary so every line uses the same name. Below: the glossary itself, for other terms.
"use strict";
const NM_MAX = 600;

Pages.names = {
  rows: [], kinds: {}, genders: {},
  init() {
    $("#nmExtract").onclick = () => {
      if (App.busy) return toast(t("status.busyNow"), "err");
      call("names_extract", $("#nmWeb").checked, parseInt($("#nmMin").value, 10) || 3);
    };
    $("#nmSearch").oninput = () => this.render();
    $("#nmPending").onchange = () => this.render();
    $("#nmAdd").onclick = () => this.add();
    $("#nmSuggest").onclick = () => {
      const s = this.selected().filter((x) => !this.find(x)?.approved);
      if (!s.length) return toast(t("nm.pickPending"), "err");
      call("names_suggest", s);
    };
    $("#nmApprove").onclick = async () => {
      const sel = new Set(this.selected());
      const ok = this.rows.filter((n) => sel.has(n.src) && n.ar);
      if (!ok.length) return toast(t("nm.pickWithAr"), "err");
      ok.forEach((n) => (n.approved = true));
      await this.save(ok.map((n) => ({ src: n.src, ar: n.ar, approved: true })), true);
      this.render();
    };
    $("#nmDelete").onclick = async () => {
      const sel = this.selected();
      if (!sel.length) return;
      const yes = await ask({ title: t("nm.deleteTitle", { n: fmt(sel.length) }), text: t("nm.deleteText"), yes: t("nm.delete"), danger: true });
      if (!yes) return;
      await this.save(sel.map((src) => ({ src, deleted: true })));
      this.rows = this.rows.filter((n) => !sel.includes(n.src));
      this.render();
    };
    $("#nmGlossSave").onclick = async () => {
      const r = await call("save_game_glossary", $("#nmGloss").value);
      if (r?.ok) toast(t("nm.glossSaved", { n: fmt(r.count) }), "ok");
    };
    // one listener for the whole table: rows are redrawn often
    const tb = $("#nmTable");
    tb.addEventListener("change", (e) => this.onChange(e));
    tb.addEventListener("click", (e) => this.onClick(e));
    on("done:names", (ok) => { if (ok) { toast(t("nm.ready"), "ok"); this.load(); } });
  },
  async show() { await this.load(); this.loadGlossary(); },
  relabel() { this.render(); },
  async load() {
    const r = await quiet("names_list");
    if (!r?.ok) return;
    this.rows = r.names; this.kinds = r.kinds; this.genders = r.genders || {};
    this.render();
  },
  async loadGlossary() {
    const r = await quiet("game_glossary");
    $("#nmGloss").value = r?.text || "";
  },
  find(src) { return this.rows.find((n) => n.src === src); },
  selected() { return $$("#nmTable input[data-src]:checked").map((c) => c.dataset.src); },
  async save(entries, loud) {
    const r = await call("names_save", entries);
    if (r?.ok) {
      if (loud) toast(t("nm.saved", { ok: fmt(r.approved), wait: fmt(r.pending) }), "ok");
      this.loadGlossary();  // approved names are the glossary's names
    }
    return r;
  },
  render() {
    const q = $("#nmSearch").value.trim().toLowerCase();
    const pending = $("#nmPending").checked;
    const rows = this.rows.filter((n) => (!pending || !n.approved) && (!q || n.src.toLowerCase().includes(q) || (n.ar || "").includes(q)));
    const done = this.rows.filter((n) => n.approved).length;
    $("#nmCount").textContent = this.rows.length
      ? t("nm.count", { n: fmt(this.rows.length), ok: fmt(done), wait: fmt(this.rows.length - done), shown: fmt(rows.length) })
      : "";
    if (!this.rows.length) {
      $("#nmTable").innerHTML = `<div class="empty"><div class="art">${icon("users")}</div><h3>${esc(t("nm.emptyTitle"))}</h3><p>${esc(t("nm.emptyText"))}</p></div>`;
      return;
    }
    const kindName = (k) => t("nm.kind." + k);
    const genderName = (g) => t("nm.gender." + (g || "none"));
    const opts = (keys, cur, name) => keys.map((k) => `<option value="${esc(k)}"${k === cur ? " selected" : ""}>${esc(name(k))}</option>`).join("");
    const src = (s) => esc(t("nm.src." + s) || s);
    let html = `<div class="nm-row head"><input type="checkbox" id="nmAll"><span>${esc(t("nm.colSrc"))}</span><span>${esc(t("nm.colAr"))}</span>
      <span>${esc(t("nm.colKind"))}</span><span title="${esc(t("nm.genderTip"))}">${esc(t("nm.colGender"))}</span><span></span></div>`;
    html += rows.slice(0, NM_MAX).map((n) => `<div class="nm-row${n.approved ? " approved" : ""}" data-src="${esc(n.src)}">
      <input type="checkbox" data-src="${esc(n.src)}">
      <div class="src"><bdi dir="ltr">${esc(n.src)}</bdi><div class="meta">${n.count ? esc(t("nm.times", { n: fmt(n.count) })) + " · " : ""}${(n.sources || []).map(src).join(lang() === "ar" ? "، " : ", ")}</div></div>
      <input class="input sm nm-ar" dir="rtl" value="${esc(n.ar || "")}" placeholder="${esc(t("nm.noSuggestion"))}">
      <select class="input sm nm-kind">${opts(Object.keys(this.kinds), n.kind, kindName)}</select>
      <select class="input sm nm-gender">${opts(Object.keys(this.genders), n.gender || "", genderName)}</select>
      <button class="btn sm ${n.approved ? "success" : ""} nm-ok">${icon(n.approved ? "circle-check" : "check", "sm")}<span>${esc(t(n.approved ? "nm.approved" : "nm.approveOne"))}</span></button>
    </div>`).join("");
    if (rows.length > NM_MAX) html += `<div class="nm-more xs muted">${esc(t("nm.more", { n: fmt(rows.length - NM_MAX) }))}</div>`;
    $("#nmTable").innerHTML = html;
    $("#nmAll").onchange = (e) => $$("#nmTable input[data-src]").forEach((c) => (c.checked = e.target.checked));
  },
  async onChange(e) {
    const row = e.target.closest(".nm-row[data-src]");
    if (!row) return;
    const n = this.find(row.dataset.src);
    if (e.target.classList.contains("nm-ar")) {
      n.ar = e.target.value.trim();
      if (!n.ar) n.approved = false;
      await this.save([{ src: n.src, ar: n.ar, approved: n.approved && !!n.ar }]);
      row.classList.toggle("approved", !!n.approved);
    } else if (e.target.classList.contains("nm-kind")) {
      n.kind = e.target.value; this.save([{ src: n.src, kind: n.kind }]);
    } else if (e.target.classList.contains("nm-gender")) {
      n.gender = e.target.value; this.save([{ src: n.src, gender: n.gender }]);
    }
  },
  async onClick(e) {
    const btn = e.target.closest(".nm-ok");
    if (!btn) return;
    const row = btn.closest(".nm-row");
    const n = this.find(row.dataset.src);
    n.ar = row.querySelector(".nm-ar").value.trim();
    if (!n.approved && !n.ar) return toast(t("nm.writeFirst"), "err");
    n.approved = !n.approved;
    await this.save([{ src: n.src, ar: n.ar, approved: n.approved }]);
    this.render();
  },
  async add() {
    const src = (await ask({ title: t("nm.add"), text: t("nm.addSrc"), input: "", yes: t("common.next"), icon: "plus" }) || "").trim();
    if (!src) return;
    const ar = await ask({ title: src, text: t("nm.addAr"), input: "", yes: t("common.save"), icon: "languages" });
    if (ar === null) return;
    await this.save([{ src, ar: ar.trim(), approved: !!ar.trim() }]);
    this.load();
  },
};
