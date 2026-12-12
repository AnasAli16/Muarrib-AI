// Export and import of the open project's translations (core/exchange.py): two dialogs opened from
// the editor. Import shows what would change before anything is written.
"use strict";
const XFMT = {
  xlsx: ["Excel", "*.xlsx"], csv: ["CSV", "*.csv"], tsv: ["TSV", "*.tsv"], json: ["JSON", "*.json"], po: ["Gettext PO", "*.po"],
  xliff: ["XLIFF 1.2", "*.xliff"], xliff2: ["XLIFF 2.0", "*.xlf"], tmx: ["TMX", "*.tmx"], srt: ["SubRip SRT", "*.srt"], vtt: ["WebVTT", "*.vtt"],
};
const XSTATUS = ["untranslated", "translated", "reviewed", "copied", "needs_review"];
const XFIELDS = ["src", "ar", "status", "note"];
const Exchange = {
  file: "", prev: null,
  init() {
    $("#btnExport").onclick = () => this.openExport();
    $("#btnImportTr").onclick = () => this.openImport();
    $("#xpGo").onclick = () => this.doExport();
    $("#imPick").onclick = () => this.pick();
    $("#imGo").onclick = () => this.doImport();
    $("#imMap").onchange = () => this.preview();
    $("#imModes").onchange = () => this.preview();
    $("#imAddNew").onclick = (e) => { e.currentTarget.classList.toggle("on"); this.preview(); };
  },
  // ---------------------------------------------------------------- export
  openExport() {
    $("#xpFmt").innerHTML = Object.entries(XFMT).map(([k, [n]]) => `<option value="${k}">${esc(n)}</option>`).join("");
    $("#xpFmt").value = UI.xfmt || "xlsx";
    $("#xpCols").innerHTML = XFIELDS.map((f) => `<label class="check"><input type="checkbox" value="${f}" ${f === "note" && !UI.xnote ? "" : "checked"}><span>${esc(t("x.col." + f))}</span></label>`).join("");
    $("#xpStat").innerHTML = XSTATUS.map((s) => `<label class="check"><input type="checkbox" value="${s}" checked><span>${esc(t("st." + s))}</span></label>`).join("");
    const n = Pages.translate.sel.size;
    $("#xpSelBox").classList.toggle("hidden", !n);
    $("#xpSel").checked = false;
    $("#xpSelLabel").textContent = t("x.onlySel", { n: fmt(n) });
    $("#dlgExport").showModal();
  },
  async doExport() {
    const f = $("#xpFmt").value, [name, pat] = XFMT[f];
    const cols = $$("#xpCols input:checked").map((i) => i.value);
    const sts = $$("#xpStat input:checked").map((i) => i.value);
    if (!cols.includes("src")) return toast(t("x.needSrc"), "err");
    if (!sts.length) return toast(t("x.needStatus"), "err");
    const ext = pat.slice(1);
    const path = await quiet("pick_save_as", `${App.project.name}${ext}`, `${name} (${pat})`);
    if (!path) return;
    UI.xfmt = f; UI.xnote = cols.includes("note"); uiSave();
    const only = $("#xpSel").checked ? [...Pages.translate.sel] : null;
    const r = await call("export_lines", path, f, cols, sts.length === XSTATUS.length ? null : sts, only);
    if (!r?.ok) return;
    $("#dlgExport").close();
    toast(t("x.exported", { n: fmt(r.count) }), "ok");
  },
  // ---------------------------------------------------------------- import
  openImport() {
    this.file = ""; this.prev = null;
    $("#imFile").textContent = t("x.noFile");
    $("#imBody").classList.add("hidden");
    $("#imGo").disabled = true;
    $("#imAddNew").classList.remove("on");
    $$("#imModes input").forEach((i) => (i.checked = i.value === "keep_reviewed"));
    $("#dlgImportTr").showModal();
  },
  async pick() {
    const all = Object.values(XFMT).map((x) => x[1]).join(";") + ";*.pot;*.txt";
    const f = await quiet("pick_file", `${t("x.files")} (${all})`);
    if (!f) return;
    this.file = f;
    $("#imFile").textContent = f;
    this.prev = null;
    await this.preview(true);
  },
  mapping() {
    const m = {};
    $$("#imMap select").forEach((s) => { if (s.value) m[s.dataset.f] = s.value; });
    return m;
  },
  mode() { return $("#imModes input:checked")?.value || "keep_reviewed"; },
  async preview(fresh) {
    if (!this.file) return;
    const r = await call("import_preview", this.file, fresh ? null : this.mapping(), this.mode(), $("#imAddNew").classList.contains("on"));
    if (!r?.ok) { $("#imBody").classList.add("hidden"); $("#imGo").disabled = true; return; }
    this.prev = r;
    $("#imBody").classList.remove("hidden");
    if (fresh) {
      const opt = (sel) => `<option value="">—</option>` + r.columns.map((c) => `<option value="${esc(c)}"${c === sel ? " selected" : ""}>${esc(c)}</option>`).join("");
      $("#imMap").innerHTML = XFIELDS.map((f) => `<div class="field"><label>${esc(t("x.col." + f))}</label><select class="input sm" data-f="${f}">${opt(r.mapping[f])}</select></div>`).join("");
    }
    const s = r.stats;
    const stat = (k, v, cls = "") => `<div class="stat ${cls}"><div class="stat-n">${fmt(v)}</div><div class="xs muted">${esc(t("x.s." + k))}</div></div>`;
    $("#imStats").innerHTML = stat("rows", s.rows) + stat("matched", s.matched) + stat("new", s.new) + stat("different", s.different)
      + stat("reviewed_hit", s.reviewed_hit, s.reviewed_hit ? "warn" : "") + stat("write", s.write, "accent") + stat("kept", s.kept) + stat("empty", s.empty);
    $("#imSample").innerHTML = r.sample.map((x) => `<div class="im-row"><bdi dir="auto">${esc(x.src)}</bdi><bdi dir="auto">${esc(x.ar) || "<span class='muted'>—</span>"}</bdi></div>`).join("");
    $("#imNoSrc").classList.toggle("hidden", !!r.mapping.src);
    $("#imGo").disabled = !r.mapping.src || !s.write && !s.new;
    $("#imGoLabel").textContent = t("x.importN", { n: fmt(s.write) });
  },
  async doImport() {
    const s = this.prev?.stats;
    if (!s) return;
    if (this.mode() === "replace_all" && s.reviewed_hit &&
        !(await ask({ title: t("x.reviewedTitle"), text: t("x.reviewedText", { n: fmt(s.reviewed_hit) }), yes: t("x.replace"), danger: true }))) return;
    const r = await call("import_apply", this.file, this.mapping(), this.mode(), $("#imAddNew").classList.contains("on"));
    if (!r?.ok) return;
    $("#dlgImportTr").close();
    toast(t("x.imported", { n: fmt(r.stats.write) }), "ok");
    refreshProject();
    if (App.page === "translate") Pages.translate.reload();
  },
};
document.addEventListener("DOMContentLoaded", () => Exchange.init());
