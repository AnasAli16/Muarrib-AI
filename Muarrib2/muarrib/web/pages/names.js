// Terms: the project's fixed translations (a glossary). Each term has its options: whole word only,
// case sensitive, standalone (a line that is just the term gets it without the model), enabled, and
// how many lines use it. Names found in the game's data, its texts and (if wanted) the internet come
// in disabled with the model's suggestion; the user checks and enables them.
"use strict";
const TM_MAX = 800;

Pages.names = {
  rows: [], kinds: {}, genders: {}, sel: new Set(), last: null, editing: null,
  init() {
    $("#nmExtract").onclick = () => {
      if (App.busy) return toast(t("status.busyNow"), "err");
      call("names_extract", $("#nmWeb").checked, parseInt($("#nmMin").value, 10) || 3);
    };
    $("#nmSearch").oninput = () => this.render();
    $("#nmFilter").onchange = () => this.render();
    $("#nmAdd").onclick = () => this.openForm(null);
    $("#nmEdit").onclick = () => { const s = [...this.sel]; if (s.length === 1) this.openForm(this.find(s[0])); else toast(t("tm.pickOne"), "err"); };
    $("#nmDelete").onclick = () => this.remove();
    $("#nmSuggest").onclick = () => {
      const s = [...this.sel].filter((x) => !this.find(x)?.approved);
      if (!s.length) return toast(t("nm.pickPending"), "err");
      call("names_suggest", s);
    };
    $("#nmAllOn").onclick = () => this.setAll(true);
    $("#nmAllOff").onclick = () => this.setAll(false);
    $("#nmExport").onclick = async () => {
      const path = await quiet("pick_save_as", `${App.project?.name || "terms"} - terms.xlsx`, "Excel (*.xlsx);CSV (*.csv);JSON (*.json)");
      if (!path) return;
      const r = await call("names_export", path);
      if (r?.ok) toast(t("tm.exported", { n: fmt(r.count) }), "ok");
    };
    $("#nmFromProject").onclick = async (e) => {
      const r = await quiet("memory_sources");
      const list = r?.projects || [];
      if (!list.length) return toast(t("mem.none"), "err");
      menuFor(e.currentTarget, list.map((p) => ({ label: p.name, icon: "folder-kanban", run: async () => {
        const x = await call("terms_from_project", p.id);
        if (x?.ok) { toast(t("mem.termsAdded", { n: fmt(x.count) }), "ok"); this.load(); }
      } })));
    };
    $("#nmImport").onclick = async () => {
      const f = await quiet("pick_file", `${t("tm.files")} (*.xlsx;*.csv;*.tsv;*.json)`);
      if (!f) return;
      const r = await call("names_import", f);
      if (r?.ok) { toast(t("tm.imported", { n: fmt(r.count) }), "ok"); this.load(); }
    };
    $("#tfSave").onclick = () => this.saveForm();
    $$("#dlgTerm [data-opt]").forEach((c) => c.addEventListener("change", () => {}));
    // the table: a first click selects (ctrl adds, shift a range), a click on the line already selected
    // opens its editing; the check toggles «enabled»
    const tb = $("#nmTable");
    tb.addEventListener("click", (e) => this.onClick(e));
    on("done:names", (e) => { if (e.ok) { toast(t("nm.ready"), "ok"); this.load(); } });
  },
  async show() { await this.load(); },
  relabel() { this.render(); },
  async load() {
    const r = await quiet("names_list");
    if (!r?.ok) return;
    this.rows = r.names; this.kinds = r.kinds; this.genders = r.genders || {};
    this.sel = new Set([...this.sel].filter((s) => this.find(s)));
    this.render();
  },
  find(src) { return this.rows.find((n) => n.src === src); },
  async save(entries) {
    const r = await call("names_save", entries);
    return r;
  },
  shown() {
    const q = $("#nmSearch").value.trim().toLowerCase();
    const f = $("#nmFilter").value;
    return this.rows.filter((n) => (f === "all" || (f === "on" ? n.approved : !n.approved))
      && (!q || n.src.toLowerCase().includes(q) || (n.ar || "").toLowerCase().includes(q)));
  },
  render() {
    const rows = this.shown();
    const on = this.rows.filter((n) => n.approved).length;
    $("#nmBadge").textContent = t("tm.count", { n: fmt(this.rows.length) });
    $("#nmCount").textContent = this.rows.length ? t("tm.counts", { on: fmt(on), off: fmt(this.rows.length - on), shown: fmt(rows.length) }) : "";
    $("#nmEdit").disabled = this.sel.size !== 1;
    $("#nmDelete").disabled = !this.sel.size;
    if (!this.rows.length) {
      $("#nmTable").innerHTML = `<div class="empty"><div class="art">${icon("book-a")}</div><h2>${esc(t("tm.emptyTitle"))}</h2><p>${esc(t("tm.emptyText"))}</p></div>`;
      return;
    }
    const tick = (v) => (v ? `<span class="tm-tick">${icon("check", "sm")}</span>` : "");
    let html = `<table class="tm-table"><thead><tr>
      <th class="tm-src">${esc(t("tm.colSrc"))}</th><th>${esc(t("tm.colAr"))}</th>
      <th class="tm-c">${esc(t("tm.colWhole"))}</th><th class="tm-c">${esc(t("tm.colCase"))}</th><th class="tm-c">${esc(t("tm.colAlone"))}</th>
      <th class="tm-c">${esc(t("tm.colOn"))}</th><th class="tm-c">${esc(t("tm.colUse"))}</th></tr></thead><tbody>`;
    html += rows.slice(0, TM_MAX).map((n) => `<tr data-src="${esc(n.src)}" class="${this.sel.has(n.src) ? "sel" : ""}${n.approved ? "" : " off"}">
      <td class="tm-src"><bdi dir="ltr">${esc(n.src)}</bdi>${n.kind !== "name" || n.gender ? `<span class="xs muted"> · ${esc(t("nm.kind." + n.kind))}${n.gender ? " · " + esc(t("nm.gender." + n.gender)) : ""}</span>` : ""}</td>
      <td dir="auto">${n.ar ? esc(n.ar) : `<span class="muted">${esc(t("nm.noSuggestion"))}</span>`}</td>
      <td class="tm-c">${tick(n.whole_word)}</td><td class="tm-c">${tick(n.case)}</td><td class="tm-c">${tick(n.standalone)}</td>
      <td class="tm-c"><button class="tm-on${n.approved ? " on" : ""}" data-act="toggle" title="${esc(t(n.approved ? "tm.disable" : "tm.enable"))}">${icon(n.approved ? "circle-check" : "circle", "sm")}</button></td>
      <td class="tm-c muted">${n.usage ? fmt(n.usage) : "—"}</td></tr>`).join("");
    html += `</tbody></table>`;
    if (rows.length > TM_MAX) html += `<div class="nm-more xs muted">${esc(t("nm.more", { n: fmt(rows.length - TM_MAX) }))}</div>`;
    $("#nmTable").innerHTML = html;
  },
  async onClick(e) {
    const tr = e.target.closest("tr[data-src]");
    if (!tr) return;
    const src = tr.dataset.src;
    if (e.target.closest("[data-act=toggle]")) return this.toggle(this.find(src));
    if (e.shiftKey && this.last) {
      const list = this.shown().map((n) => n.src);
      const [a, b] = [list.indexOf(this.last), list.indexOf(src)].sort((x, y) => x - y);
      list.slice(a, b + 1).forEach((s) => this.sel.add(s));
    } else if (e.ctrlKey || e.metaKey) {
      this.sel.has(src) ? this.sel.delete(src) : this.sel.add(src);
    } else {
      if (this.sel.size === 1 && this.sel.has(src)) return this.openForm(this.find(src));  // second click: edit
      this.sel = new Set([src]);
    }
    this.last = src;
    this.render();
  },
  async toggle(n) {
    if (!n.approved && !n.ar) { toast(t("nm.writeFirst"), "err"); return this.openForm(n); }
    n.approved = !n.approved;
    if ((await this.save([{ src: n.src, ar: n.ar, approved: n.approved }]))?.ok) this.render();
  },
  async setAll(on) {
    const list = this.shown().filter((n) => (on ? !n.approved && n.ar : n.approved));
    if (!list.length) return;
    const r = await this.save(list.map((n) => ({ src: n.src, ar: n.ar, approved: on })));
    if (r?.ok) { list.forEach((n) => (n.approved = on)); this.render(); toast(t(on ? "tm.allOn" : "tm.allOff", { n: fmt(list.length) }), "ok"); }
  },
  async remove() {
    const sel = [...this.sel];
    if (!sel.length) return;
    const yes = await ask({ title: t("nm.deleteTitle", { n: fmt(sel.length) }), text: t("nm.deleteText"), yes: t("nm.delete"), danger: true });
    if (!yes) return;
    await this.save(sel.map((src) => ({ src, deleted: true })));
    this.rows = this.rows.filter((n) => !sel.includes(n.src));
    this.sel.clear();
    this.render();
  },
  // ---- add / edit
  async openForm(n, prefill) {
    if (!Object.keys(this.kinds).length) await this.load();  // the page may not have been opened yet
    this.editing = n;
    $("#tfTitle").textContent = t(n ? "tm.editTitle" : "tm.newTitle");
    $("#tfSrc").value = n?.src || prefill || "";
    $("#tfAr").value = n?.ar || "";
    $("#tfWhole").checked = n ? !!n.whole_word : true;
    $("#tfCase").checked = n ? !!n.case : false;
    $("#tfAlone").checked = n ? !!n.standalone : true;
    $("#tfOn").checked = n ? !!n.approved : true;
    $("#tfKind").innerHTML = Object.keys(this.kinds).map((k) => `<option value="${k}">${esc(t("nm.kind." + k))}</option>`).join("");
    $("#tfKind").value = n?.kind || "name";
    $("#tfGender").innerHTML = Object.keys(this.genders).map((g) => `<option value="${g}">${esc(t("nm.gender." + (g || "none")))}</option>`).join("");
    $("#tfGender").value = n?.gender || "";
    $("#tfErr").classList.add("hidden");
    $("#dlgTerm").showModal();
    (prefill ? $("#tfAr") : $("#tfSrc")).focus();
  },
  async saveForm() {
    const src = $("#tfSrc").value.trim(), ar = $("#tfAr").value.trim();
    const err = (k) => { $("#tfErrText").textContent = t(k); $("#tfErr").classList.remove("hidden"); };
    if (!src) return err("tm.needSrc");
    if ($("#tfOn").checked && !ar) return err("tm.needAr");
    const old = this.editing;
    if ((!old || old.src !== src) && this.find(src)) return err("tm.exists");
    const e = { src: old ? old.src : src, ar, approved: $("#tfOn").checked && !!ar, whole_word: $("#tfWhole").checked,
      case: $("#tfCase").checked, standalone: $("#tfAlone").checked, kind: $("#tfKind").value, gender: $("#tfGender").value };
    if (old && old.src !== src) e.src_new = src;
    const r = await this.save([e]);
    if (!r?.ok) return;
    $("#dlgTerm").close();
    this.sel = new Set([src]);
    await this.load();
    if (App.page === "translate") { Pages.translate.reload(true); if (Pages.translate.cur) Pages.translate.showSide(Pages.translate.cur); }
    toast(t("tm.saved"), "ok");
  },
};
