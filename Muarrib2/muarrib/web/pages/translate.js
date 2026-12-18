// The translation editor: status counters, filters, the table (paged, edited in place), the side panel.
"use strict";
const STATUSES = ["untranslated", "translated", "reviewed", "copied", "needs_review"];
// game codes shown as tokens: {name} [name] <tag> \n %s \C[2] {{x}} $var
const TOKEN_RE = /\{\{[^{}\n]{1,40}\}\}|\{[^{}\s][^{}\n]{0,40}\}|\[[^\[\]\n]{1,30}\]|<\/?[A-Za-z][^<>\n]{0,40}>|\\[nrt]|\\[A-Za-z]+\[[^\]]*\]|\\[A-Za-z{}|.!<>^$]|%[-+0-9.]*[sdif]|\$[A-Za-z_]\w*/g;
function tokens(text) {
  const s = String(text ?? "");
  let out = "", last = 0;
  for (const m of s.matchAll(TOKEN_RE)) {
    out += esc(s.slice(last, m.index)) + `<span class="tok">${esc(m[0])}</span>`;
    last = m.index + m[0].length;
  }
  return out + esc(s.slice(last));
}
// Underline the project's terms in a line's (already escaped and tokenised) HTML: only in text, not in tags.
function markTerms(html, terms) {
  if (!terms?.length) return html;
  const rx = terms.map((x) => {
    const e = x.src.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    return { re: new RegExp(x.whole ? `(?<![\\p{L}\\p{N}_])${e}(?![\\p{L}\\p{N}_])` : e, x.case ? "gu" : "giu"), ar: x.ar };
  });
  return html.split(/(<[^>]*>)/).map((part) => {
    if (part.startsWith("<")) return part;
    for (const { re, ar } of rx) part = part.replace(re, (m) => `\u0001${m}\u0002${ar}\u0003`);
    return part.replace(/\u0001([^\u0002]*)\u0002([^\u0003]*)\u0003/g, (_, m, ar) => `<span class="term-mark" title="${esc(ar)}">${m}</span>`);
  }).join("");
}

const RTL_LANGS = new Set(["ar", "fa", "ur", "ps", "ku"]);

Pages.translate = {
  rows: [], offset: 0, matched: 0, total: 0, loading: false, cur: null, sel: new Set(), lastIdx: -1,
  status: "", regex: false, case: false, notes: false, counts: {}, editing: null, timer: null,
  title() { return App.project ? App.project.name : t("page.translate.title"); },
  desc() {
    const p = App.project;
    return p ? `${langName(p.source_lang)} ${arrow()} ${langName(p.target_lang)} · ${p.engine_name || ""}` : t("page.translate.desc");
  },
  init() {
    $("#edSearch").oninput = () => { clearTimeout(this.timer); this.timer = setTimeout(() => this.reload(), 250); };
    $("#edField").onchange = $("#edSort").onchange = () => this.reload();
    $("#edTermMiss").onclick = (e) => { this.termMiss = !this.termMiss; e.currentTarget.classList.toggle("active", this.termMiss); this.reload(); };
    $("#sdGloss").onmousedown = (e) => { if (e.target.closest("[data-ins]")) e.preventDefault(); };  // keep the open edit box
    $("#sdGloss").onclick = (e) => { const x = e.target.closest("[data-ins]"); if (x) this.insertTerm(x.dataset.ins); };
    TermAdd.init();
    on("lines_changed", () => { if (App.page === "translate") this.reload(true); refreshProject(); });
    $("#edFrom").oninput = $("#edTo").oninput = () => { clearTimeout(this.timer); this.timer = setTimeout(() => this.reload(), 300); };
    const tog = (id, key) => { $(id).onclick = () => { this[key] = !this[key]; $(id).classList.toggle("primary", this[key]); this.reload(); }; };
    tog("#edRegex", "regex"); tog("#edCase", "case"); tog("#edNotes", "notes");
    $("#stChips").onclick = (e) => { const c = e.target.closest(".chip"); if (c) { this.status = c.dataset.st; this.renderChips(); this.reload(); } };
    $("#tableWrap").onscroll = () => {
      const w = $("#tableWrap");
      if (w.scrollTop + w.clientHeight > w.scrollHeight - 400) this.more();
    };
    const body = $("#gridBody");
    body.onclick = (e) => this.onClick(e);
    body.oncontextmenu = (e) => this.onContext(e);
    $("#selAll").onchange = (e) => { this.rows.forEach((r) => e.target.checked ? this.sel.add(r.src) : this.sel.delete(r.src)); this.paintSel(); };
    $("#bulkbar").onclick = (e) => { const b = e.target.closest("[data-bulk]"); if (b) this.bulk(b.dataset.bulk, b); };
    $("#btnSide").onclick = () => { $("#side").classList.toggle("hidden"); localStorage.setItem("muarrib.side", $("#side").classList.contains("hidden") ? "0" : "1"); };
    if (localStorage.getItem("muarrib.side") === "0") $("#side").classList.add("hidden");
    $("#btnUndo").onclick = () => this.undo(false);
    $("#btnRedo").onclick = () => this.undo(true);
    $("#btnScan").onclick = () => call("project_scan");
    $("#btnTranslate").onclick = () => this.translate("untranslated");
    $("#btnTranslateMenu").onclick = (e) => menuFor(e.currentTarget, [
      { label: t("ed.translateUntranslated"), icon: "sparkles", run: () => this.translate("untranslated") },
      { label: t("ed.translateSel"), icon: "list-checks", disabled: !this.sel.size, run: () => this.translate([...this.sel]) },
      { label: t("ed.translateAll"), icon: "refresh-cw", run: () => this.translateAll() },
      { label: t("est.menu"), icon: "gauge", run: () => Estimate.open() },
      { label: t("cmp.menu"), icon: "arrow-left-right", disabled: !this.sel.size && !this.cur, run: () => Compare.open(this.sel.size ? [...this.sel] : [this.cur]) },
      "-",
      { label: `${t("model.for.translate")}: ${Model.label("translate")}`, icon: "brain", run: () => Model.open("translate") },
    ]);
    $("#btnFindReplace").onclick = () => FindReplace.open();
    // side panel
    $("#sdStates").onclick = (e) => { const b = e.target.closest("[data-st]"); if (b && !b.disabled) this.setLineStatus(b.dataset.st); };
    $("#sdNoteSave").onclick = async () => {
      if (!this.cur) return;
      await this.note(this.cur, $("#sdNote").value);
      this.noteSaved = $("#sdNote").value;
      toast(t("ed.noteSaved"), "ok");
    };
    $("#sdNoteCancel").onclick = () => { $("#sdNote").value = this.noteSaved || ""; };
    $("#sdCompare").onclick = () => this.cur && Compare.open([this.cur]);
    $("#sdBack").onclick = async () => {
      if (!this.cur || !this.sideLine?.ar) return toast(t("cmp.noTr"), "err");
      $("#sdBackOut").classList.remove("hidden");
      $("#sdBackOut").textContent = t("dp.checking");
      call("back_translate", this.cur, this.sideLine.ar);
    };
    on("done:back_translate", (e) => {
      if (!e.ok || e.result?.src !== this.cur) return;
      $("#sdBackOut").innerHTML = `<div class="xs muted" dir="rtl">${esc(t("cmp.backBy", { p: e.result.provider }))}</div>${esc(e.result.text || t("cmp.noBack"))}`;
    });
    $("#sdHist").onclick = async (e) => {
      const b = e.target.closest("[data-back]");
      if (!b || !this.cur) return;
      const h = this.sideLine?.history?.[+b.dataset.back];
      if (!h) return;
      const r = await call("set_translation", this.cur, h.new);
      if (r?.ok !== false) { toast(t("ed.histRestored"), "ok"); this.reload?.(); this.showSide(this.cur); }
    };
    $("#sdGlossGo").onclick = () => go("names");
    $("#sdRetr").onclick = () => this.cur && this.translate([this.cur]);
    document.addEventListener("keydown", (e) => {
      if (App.page !== "translate" || e.target.closest("textarea, input, dialog")) return;
      if (e.ctrlKey && e.key.toLowerCase() === "z") { e.preventDefault(); this.undo(false); }
      else if (e.ctrlKey && e.key.toLowerCase() === "y") { e.preventDefault(); this.undo(true); }
      else if (e.ctrlKey && e.key.toLowerCase() === "f") { e.preventDefault(); $("#edSearch").focus(); }
      else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && this.cur) { e.preventDefault(); this.step(e.key === "ArrowDown" ? 1 : -1); }
      else if (e.key === "Enter" && this.cur) { e.preventDefault(); this.edit(this.cur); }
    });
    on("done:translate", () => this.reload(true));
    on("done:scan", async (e) => {
      await refreshProject();
      if (App.page === "translate") this.show(); else this.reload();
      const u = e.ok && e.result?.update;
      if (u) {  // the game updated: what changed, and where to look
        const go = await ask({ title: t("upd.title"), text: t("upd.text", { added: fmt(u.added), removed: fmt(u.removed), changed: fmt(u.changed), fresh: fmt(u.new) }),
          yes: t("upd.review"), no: t("common.close"), icon: "refresh-cw" });
        if (go) { this.status = "needs_review"; this.renderChips?.(); this.reload(); }
      }
    });
    FindReplace.init();
  },
  show() {
    const p = App.project;
    if (!p) return;
    Sheets.refresh();  // the toolbar's sync button and the reservations
    const tgt = p.target_lang || "ar";
    $("#tgtLangLabel").textContent = `(${langName(tgt)})`;
    $("#srcLangLabel").textContent = `(${langName(p.source_lang)})`;
    this.tgtRtl = RTL_LANGS.has(tgt);
    this.srcRtl = RTL_LANGS.has(p.source_lang);
    if (this.project !== p.id) { this.project = p.id; this.sel.clear(); this.cur = null; this.status = ""; this.showSide(null); }
    this.reload();
  },
  relabel() { this.renderChips(); this.render(); if (this.cur) this.showSide(this.cur); },
  range() { return [+$("#edFrom").value || 0, +$("#edTo").value || 0]; },
  setRange(a, b) { $("#edFrom").value = a || ""; $("#edTo").value = b || ""; this.reload(); },
  query() {
    return [$("#edSearch").value, $("#edField").value, this.regex, this.case, this.status ? [this.status] : [], "", this.notes, $("#edSort").value, false];
  },
  // from another page: show this line (searched by its text) and open it in the side panel
  async jumpTo(src) {
    $("#edSearch").value = src.length > 120 ? src.slice(0, 120) : src;
    $("#edField").value = "src";
    this.status = "";
    await this.reload();
    this.cur = src;
    this.render();
    this.showSide(src);
  },
  async reload(keepScroll = false) {
    if (!App.project) return;
    const top = $("#tableWrap").scrollTop;
    this.offset = 0; this.loading = true;
    if (!keepScroll) $("#gridBody").innerHTML = this.skeleton();
    const seq = (this.seq = (this.seq || 0) + 1);  // a newer reload wins over an older one still running
    const [r, c] = await Promise.all([quiet("rows", ...this.query(), 0, Math.max(200, keepScroll ? this.rows.length : 200), ...this.range(), !!this.termMiss), quiet("counts")]);
    if (seq !== this.seq) return;
    this.loading = false;
    if (c?.ok) this.setCounts(c);
    if (!r?.ok) { if (r?.error) toast(r.error, "err"); return; }
    this.rows = r.rows; this.matched = r.matched; this.total = r.total; this.offset = r.rows.length;
    // a redraw (an automatic sync, a reservation) must not lose a translation being typed
    const box = this.editing && $("#gridBody td.ar textarea");
    const keep = box ? { src: this.editing, val: box.value, a: box.selectionStart, b: box.selectionEnd } : null;
    this.render();
    if (keep && this.rowOf(keep.src)) {
      await this.edit(keep.src, true);
      const ta = $("#gridBody td.ar textarea");
      if (ta) { ta.value = keep.val; ta.setSelectionRange(keep.a, keep.b); }
    }
    if (keepScroll) $("#tableWrap").scrollTop = top; else $("#tableWrap").scrollTop = 0;
  },
  async more() {
    if (this.loading || this.offset >= this.matched) return;
    this.loading = true;
    const r = await quiet("rows", ...this.query(), this.offset, 200, ...this.range(), !!this.termMiss);
    this.loading = false;
    if (!r?.ok) return;
    this.rows = this.rows.concat(r.rows);
    this.offset += r.rows.length;
    $("#gridBody").insertAdjacentHTML("beforeend", r.rows.map((x) => this.rowHtml(x)).join(""));
    this.footer();
  },
  skeleton() {
    return Array.from({ length: 8 }, () => `<tr><td></td><td><div class="skeleton" style="width:24px"></div></td><td><div class="skeleton"></div></td><td><div class="skeleton" style="width:70%"></div></td><td><div class="skeleton" style="width:60px"></div></td><td></td></tr>`).join("");
  },
  setCounts(c) {
    this.counts = c.counts || {};
    $("#btnUndo").disabled = !c.undo; $("#btnUndo").title = c.undo ? `${t("ed.undo")}: ${c.undo}` : t("ed.undo");
    $("#btnRedo").disabled = !c.redo; $("#btnRedo").title = c.redo ? `${t("ed.redo")}: ${c.redo}` : t("ed.redo");
    if (App.project) { App.project.stats = this.counts; setProject(App.project); }
    this.renderChips();
  },
  renderChips() {
    const c = this.counts;
    const chip = (st, label, n, color) => `<button class="chip${this.status === st ? " active" : ""}" data-st="${st}">${color ? `<span class="dot" style="background:${color}"></span>` : ""}${esc(label)} <span class="n">${fmt(n)}</span></button>`;
    $("#stChips").innerHTML = chip("", t("st.all"), c.total || 0) +
      STATUSES.map((s) => chip(s, t("st." + s), c[s] || 0, `var(--st-${s})`)).join("") +
      `<span class="grow"></span><div class="row small" style="min-width:180px"><div class="bar grow"><i class="fill" style="width:${c.progress || 0}%"></i></div><b class="mono">${c.progress || 0}%</b></div>`;
  },
  rowHtml(r) {
    const cls = [this.sel.has(r.src) ? "sel" : "", this.cur === r.src ? "cur" : "", r.status === "reviewed" ? "locked" : "", r.issues?.length ? "warn" : ""].join(" ");
    const ar = r.ar ? tokens(r.ar) : `<span class="ph">${esc(t("ed.clickToTranslate"))}</span>`;
    const st = `<span class="badge st st-${r.status}">${r.status === "reviewed" ? icon("lock", "sm") : ""}${esc(t("st." + r.status))}</span>`
      + (r.claim ? `<span class="claim-chip${r.claim.mine ? " mine" : ""}" style="--cl:${esc(r.claim.color || "#6366f1")}" title="${esc(t(r.claim.locked ? "cl.chipLocked" : "cl.chip", { n: r.claim.name }))}">${r.claim.locked ? icon("lock", "sm") : ""}${esc(r.claim.name)}</span>` : "");
    return `<tr class="${cls}${r.claim ? " claimed" : ""}" data-src="${esc(r.src)}"${r.claim ? ` style="--cl:${esc(r.claim.color || "#6366f1")}"` : ""}>
      <td><input type="checkbox" ${this.sel.has(r.src) ? "checked" : ""}></td>
      <td class="num">${r.n}</td>
      <td class="src${this.srcRtl ? " rtl-src" : ""}">${r.speaker ? `<span class="meta">${esc(r.speaker)}</span>` : ""}${markTerms(tokens(r.src), r.terms)}</td>
      <td class="ar${this.tgtRtl ? "" : " ltr-target"}">${ar}${(r.issues || []).map((i) => `<span class="issue">${icon("triangle-alert", "sm")} ${esc(t("issue." + i))}</span>`).join("")}</td>
      <td>${st}</td>
      <td class="note"><button class="btn ghost icon sm${r.note ? " has" : ""}" data-act="note" title="${esc(r.note || t("ed.addNote"))}">${icon("message-square", "sm")}</button></td></tr>`;
  },
  render() {
    this.editing = null;  // the rows are drawn again: no edit box is open any more
    $("#gridBody").innerHTML = this.rows.map((r) => this.rowHtml(r)).join("");
    $("#edEmpty").classList.toggle("hidden", this.rows.length > 0);
    $("#grid").classList.toggle("hidden", !this.rows.length && !this.loading);
    if (!this.total) { $("#edEmpty h2").textContent = t("ed.noLinesTitle"); $("#edEmpty p").textContent = t("ed.noLinesText"); }
    else { $("#edEmpty h2").textContent = t("ed.emptyTitle"); $("#edEmpty p").textContent = t("ed.emptyText"); }
    this.footer();
    this.paintSel();
  },
  footer() {
    $("#loadMore").textContent = this.matched > this.offset ? t("ed.loading") :
      (this.matched ? t("ed.shown", { n: fmt(this.matched), total: fmt(this.total) }) : "");
  },
  rowOf(src) { return this.rows.find((r) => r.src === src); },
  trOf(src) { return $(`#gridBody tr[data-src="${CSS.escape(src)}"]`); },
  paintSel() {
    $$("#gridBody tr").forEach((tr) => {
      const on = this.sel.has(tr.dataset.src);
      tr.classList.toggle("sel", on);
      tr.querySelector("input").checked = on;
      tr.classList.toggle("cur", tr.dataset.src === this.cur);
    });
    const n = this.sel.size;
    $("#bulkbar").classList.toggle("hidden", !n);
    $("#bulkCount").textContent = t("ed.selected", { n: fmt(n) });
    $("#selAll").checked = n > 0 && this.rows.every((r) => this.sel.has(r.src));
  },
  onClick(e) {
    const tr = e.target.closest("tr[data-src]");
    if (!tr) return;
    const src = tr.dataset.src;
    const idx = this.rows.findIndex((r) => r.src === src);
    if (e.target.matches("input[type=checkbox]")) {
      if (e.shiftKey && this.lastIdx >= 0) {
        const [a, b] = [Math.min(idx, this.lastIdx), Math.max(idx, this.lastIdx)];
        for (let i = a; i <= b; i++) this.sel.add(this.rows[i].src);
      } else e.target.checked ? this.sel.add(src) : this.sel.delete(src);
      this.lastIdx = idx;
      return this.paintSel();
    }
    if (e.target.closest("textarea")) return;
    if (e.target.closest("[data-act=note]")) return this.askNote(src);
    if (e.target.closest(".st")) return this.statusMenu([src], e.target.closest(".st"));
    // a first click selects the line; a click on the translation of the line already selected edits it
    if (e.target.closest("td.ar") && this.cur === src) return this.edit(src);
    this.select(src);
  },
  onContext(e) {
    const tr = e.target.closest("tr[data-src]");
    if (!tr) return;
    e.preventDefault();
    const src = tr.dataset.src;
    if (!this.sel.has(src)) this.select(src);
    const srcs = this.sel.has(src) && this.sel.size > 1 ? [...this.sel] : [src];
    openMenu([
      { label: t("ed.translateThis"), icon: "sparkles", run: () => this.translate(srcs) },
      { label: t("ed.copySrc"), icon: "copy", run: () => this.copySrc(srcs) },
      { label: t("ed.markReviewed"), icon: "lock", run: () => this.setStatus(srcs, "reviewed") },
      { label: t("ed.markNeedsReview"), icon: "flag", run: () => this.setStatus(srcs, "needs_review") },
      { label: t("ed.addNote"), icon: "message-square", run: () => this.askNote(src) },
      "-",
      { label: t("ed.findSimilar"), icon: "search", run: () => { $("#edSearch").value = src.split(/\s+/).slice(0, 3).join(" "); this.reload(); } },
      { label: t("ed.copyText"), icon: "clipboard", run: () => navigator.clipboard.writeText(src) },
      "-",
      { label: t("ed.clear"), icon: "eraser", danger: true, run: () => this.clear(srcs) },
    ], e.clientX, e.clientY);
  },
  select(src) {
    if (this.cur === src) return;
    this.cur = src;
    this.paintSel();
    this.showSide(src);
  },
  step(d) {
    const i = this.rows.findIndex((r) => r.src === this.cur);
    const n = this.rows[i + d];
    if (!n) return;
    this.select(n.src);
    this.trOf(n.src)?.scrollIntoView({ block: "nearest" });
  },
  async edit(src, again) {
    const tr = this.trOf(src);
    const r = this.rowOf(src);
    if (!tr || !r || this.editing === src) return;
    if (!again && !(await Claims.mayEdit(r))) return;
    this.editing = src;
    const td = tr.querySelector("td.ar");
    td.innerHTML = `<textarea data-size>${esc(r.ar)}</textarea>`;
    const ta = td.querySelector("textarea");
    ta.style.height = Math.max(54, ta.scrollHeight + 4) + "px";
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
    const finish = async (save) => {
      if (this.editing !== src) return;
      this.editing = null;
      if (save && ta.value !== r.ar) await this.save(src, ta.value);
      else this.repaint(src);
    };
    ta.onkeydown = (e) => {
      if (e.key === "Escape") { e.preventDefault(); finish(false); }
      else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); finish(true).then(() => { this.step(1); }); }
      else if (e.key === "Tab") { e.preventDefault(); finish(true).then(() => { this.step(e.shiftKey ? -1 : 1); this.edit(this.cur); }); }
    };
    // the size bar's number box takes the focus for a moment: the edit stays open, and ends when the
    // focus leaves both
    const leave = (e) => {
      const to = e.relatedTarget;
      if (to === ta) return;
      if (SizeBar.inBar(to)) { to.addEventListener("blur", leave, { once: true }); return; }
      finish(true);
    };
    ta.onblur = leave;
  },
  repaint(src) {
    const tr = this.trOf(src);
    const r = this.rowOf(src);
    if (tr && r) tr.outerHTML = this.rowHtml(r);
  },
  async save(src, ar) {
    if (!(await Claims.mayEdit(this.rowOf(src)))) return this.repaint(src);
    const r = await call("set_translation", src, ar);
    if (!r?.ok) return;
    const row = this.rowOf(src);
    if (row) { row.ar = ar; row.status = r.status; row.issues = []; }
    this.repaint(src);
    this.setCounts(r);
    if (this.cur === src) this.showSide(src);
  },
  async afterChange(r, srcs) {
    if (!r?.ok) return;
    this.setCounts(r);
    await this.reload(true);
    if (this.cur && srcs.includes(this.cur)) this.showSide(this.cur);
  },
  // the line panel's status box: «untranslated» clears the translation and «copied» puts the
  // original in its place, so both ask first
  async setLineStatus(st) {
    const d = this.sideLine;
    if (!d || !this.cur) return;
    // clicking the current «translated» / «copied» confirms it: its warnings go away
    if (st === d.status) return ["translated", "copied"].includes(st) ? this.setStatus([this.cur], st) : undefined;
    if (st === "untranslated" && d.ar.trim()) {
      if (!(await ask({ title: t("ed.clearTitle"), text: t("ed.clearText"), yes: t("ed.clear"), danger: true }))) return;
      return this.clear([this.cur]);
    }
    if (st === "copied") {
      if (d.ar.trim() === d.src.trim()) return this.setStatus([this.cur], "copied");
      if (d.ar.trim() && !(await ask({ title: t("ed.copyTitle"), text: t("ed.copyText"), yes: t("ed.copySrc") }))) return;
      return this.copySrc([this.cur]);
    }
    return this.setStatus([this.cur], st);
  },
  async setStatus(srcs, st) { this.afterChange(await call("set_status", srcs, st), srcs); },
  async copySrc(srcs) { this.afterChange(await call("copy_source", srcs), srcs); },
  async clear(srcs) { this.afterChange(await call("clear_translation", srcs), srcs); },
  async undo(redo) {
    const r = await call(redo ? "redo" : "undo");
    if (r?.ok && r.label) toast(t(redo ? "ed.redone" : "ed.undone", { what: r.label }));
    this.afterChange(r, this.cur ? [this.cur] : []);
  },
  statusMenu(srcs, btn) {
    menuFor(btn, STATUSES.map((s) => ({ label: t("st." + s), icon: s === "reviewed" ? "lock" : "circle", run: () => this.setStatus(srcs, s) })));
  },
  async askNote(src) {
    const r = this.rowOf(src);
    const text = await ask({ title: t("ed.note"), input: r?.note || "", yes: t("common.save") });
    if (text === null) return;
    this.note(src, text);
  },
  async note(src, text) {
    const r = await call("set_note", src, text);
    if (!r?.ok) return;
    const row = this.rowOf(src);
    if (row) { row.note = text.trim(); this.repaint(src); }
  },
  bulk(what, btn) {
    const srcs = [...this.sel];
    if (what === "none") { this.sel.clear(); return this.paintSel(); }
    if (what === "translate") return this.translate(srcs);
    if (what === "reviewed") return this.setStatus(srcs, "reviewed");
    if (what === "status") return this.statusMenu(srcs, btn);
    if (what === "copy") return this.copySrc(srcs);
    if (what === "claim") return Claims.reserveSelection();
    if (what === "clear") return this.clear(srcs);
  },
  async translate(which) {
    if (App.busy) return toast(t("status.busyNow"), "err");
    if (!(await this.namesFirst())) return;
    const others = await Claims.othersChoice();
    if (!others) return;
    await call("translate_lines", which, false, others);
  },
  async translateAll() {
    const yes = await ask({ title: t("ed.translateAll"), text: t("ed.translateAllText"), yes: t("ed.translateAll") });
    if (!yes || !(await this.namesFirst())) return;
    const others = await Claims.othersChoice();
    if (others) call("translate_lines", "all", true, others);
  },
  // Names found and approved first make every line use the same Arabic names. Asked once per project
  // while Muarrib is open; "go on" translates without them.
  namesSkipped: new Set(),
  async namesFirst() {
    const id = App.project?.id;
    if (!id || this.namesSkipped.has(id)) return true;
    const n = await quiet("names_list");
    if (!n?.ok || (n.extracted && !n.pending)) return true;
    const a = await ask({ title: t("ed.namesTitle"), icon: "users", yes: t("ed.namesGo"), no: t("ed.namesSkip"),
      text: n.extracted ? t("ed.namesPending", { n: fmt(n.pending) }) : t("ed.namesNone") });
    if (a === true) { go("names"); return false; }
    if (a === "no") { this.namesSkipped.add(id); return true; }
    return false;
  },
  // put a term's fixed Arabic at the cursor of the line being edited (opens the edit box if needed)
  async insertTerm(ar) {
    if (!this.cur) return;
    let ta = $("#gridBody td.ar textarea");
    if (!ta || this.editing !== this.cur) { await this.edit(this.cur); ta = $("#gridBody td.ar textarea"); }
    if (!ta) return;
    ta.focus();
    const a = ta.selectionStart ?? ta.value.length, b = ta.selectionEnd ?? a;
    const before = ta.value.slice(0, a);
    const pad = before && !/\s$/.test(before) ? " " : "";
    ta.setRangeText(pad + ar, a, b, "end");
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  },
  async showSide(src) {
    $("#sideEmpty").classList.toggle("hidden", !!src);
    $("#sideBody").classList.toggle("hidden", !src);
    if (!src) return;
    const d = await quiet("line_detail", src);
    if (!d?.ok || this.cur !== src) return;
    $("#sdN").textContent = "#" + d.n;
    this.sideLine = d;
    // the line's status: the five, the current one marked; «translated» needs a translation
    $("#sdStates").innerHTML = STATUSES.map((s) => `<button class="sd-state${s === d.status ? " on" : ""}" data-st="${s}" style="--c:var(--st-${s})"
        ${s === "translated" && !d.ar.trim() ? "disabled" : ""}><span class="dot"></span>${s === "reviewed" ? icon("lock", "sm") : ""}${esc(t("st." + s))}</button>`).join("");
    $("#sdNote").value = this.noteSaved = d.note || "";
    $("#sdBackOut").classList.add("hidden");
    $("#sdSpeakerCard").classList.toggle("hidden", !d.speaker);
    $("#sdSpeaker").textContent = d.speaker || "";
    const g = d.terms || [];
    $("#sdGlossN").textContent = fmt(g.length);
    // each term in the line, and whether the translation uses its fixed Arabic
    $("#sdGloss").innerHTML = g.length ? g.map((x) => `<div class="sd-term${d.ar && !x.used ? " miss" : ""}" data-ins="${esc(x.ar)}" title="${esc(t("ed.insertTip"))}">
        <bdi dir="ltr" class="sd-term-src">${esc(x.src)}</bdi><span class="muted">${arrow()}</span><b dir="auto">${esc(x.ar)}</b>
        ${d.ar && !x.used ? `<span class="badge warn" title="${esc(t("ed.termMissTip"))}">${icon("triangle-alert", "sm")}${esc(t("ed.termMiss"))}</span>` : ""}</div>`).join("")
      : `<div class="xs muted">${esc(t("ed.noTerms"))}</div>`;
    // every change of the translation, newest first: what changed (word diff), who and when
    const h = d.history || [];
    $("#sdHistN").textContent = fmt(h.length);
    $("#sdHist").innerHTML = h.length ? h.map((x, k) => `<div class="sd-hist">
        <div class="row gap-2 xs muted"><span>${esc(histBy(x.by))}</span><span class="grow"></span><span>${esc(histWhen(x.at))}</span></div>
        <div class="sd-diff" dir="auto">${wordDiff(x.old, x.new)}</div>
        ${x.new !== d.ar ? `<button class="btn ghost sm" data-back="${k}">${icon("undo-2", "sm")}${esc(t("ed.histBack"))}</button>` : `<span class="badge ok">${esc(t("ed.histNow"))}</span>`}
      </div>`).join("") : `<div class="xs muted">${esc(t("ed.histNone"))}</div>`;
  },
};

// ------------------------------------------------------------------ compare providers
const Compare = {
  srcs: [], res: null,
  init() {
    $("#cmpRun").onclick = () => this.run();
    $("#cmpList").onclick = async (e) => {
      const b = e.target.closest("[data-pick]");
      if (!b) return;
      const [k, pid] = b.dataset.pick.split("|");
      const src = this.srcs[+k], ar = this.res?.[pid]?.[src];
      if (!ar) return;
      const r = await call("set_translation", src, ar);
      if (r?.ok === false) return;
      b.closest(".cmp-line").querySelectorAll(".cmp-cand").forEach((c) => c.classList.toggle("picked", c.dataset.pid === pid));
      toast(t("cmp.picked"), "ok");
      Pages.translate.reload?.();
    };
    on("done:compare", (e) => { if (e.ok && e.result?.compare) { this.res = e.result.compare; this.names = e.result.names; this.render(); } });
  },
  async open(srcs) {
    this.srcs = srcs.slice(0, 20);
    this.res = null;
    const r = await quiet("providers_list");
    const list = (r?.providers || []).filter((p) => p.ready && p.supports !== false);
    const def = [(App.project && r.project) || r.default, ...(r.fallback || [])];
    $("#cmpProviders").innerHTML = list.map((p) => `<label class="check"><input type="checkbox" value="${esc(p.id)}" ${def.includes(p.id) ? "checked" : ""}><span>${esc(p.name)}</span></label>`).join("");
    $("#cmpCount").textContent = t("cmp.count", { n: fmt(this.srcs.length) });
    this.render();
    $("#dlgCompare").showModal();
  },
  run() {
    const pids = $$("#cmpProviders input:checked").map((c) => c.value).slice(0, 3);
    if (!pids.length) return toast(t("cmp.pick"), "err");
    $("#cmpList").innerHTML = `<div class="skeleton"></div><div class="skeleton" style="margin-top:8px"></div>`;
    call("compare_providers", this.srcs, pids);
  },
  render() {
    const res = this.res;
    $("#cmpList").innerHTML = this.srcs.map((s, k) => `<div class="cmp-line"><div class="src">${esc(s)}</div>
      ${res ? Object.keys(res).map((pid) => `<div class="cmp-cand" data-pid="${esc(pid)}"><span class="who">${esc(this.names?.[pid] || pid)}</span>
        <span class="grow" dir="auto">${esc(res[pid][s] || "—")}</span>
        ${res[pid][s] ? `<button class="btn sm" data-pick="${k}|${esc(pid)}">${esc(t("cmp.use"))}</button>` : ""}</div>`).join("") : ""}</div>`).join("");
  },
};
document.addEventListener("DOMContentLoaded", () => Compare.init());

// ------------------------------------------------------------------ cost and time before translating
const Estimate = {
  which: "untranslated",
  init() {
    $("#estWhich").onclick = (e) => { const b = e.target.closest("button"); if (b) { this.which = b.dataset.v; this.load(); } };
    $("#estTable").onchange = async (e) => {
      const row = e.target.closest("[data-pid]");
      if (!row) return;
      const [a, b] = row.querySelectorAll("input");
      await call("set_price", row.dataset.pid, a.value, b ? b.value : 0);
      this.load();
    };
  },
  open() { this.which = Pages.translate.sel.size ? "sel" : "untranslated"; $("#dlgEstimate").showModal(); this.load(); },
  async load() {
    $$("#estWhich button").forEach((b) => b.classList.toggle("active", b.dataset.v === this.which));
    const r = await call("translate_estimate", this.which === "sel" ? [...Pages.translate.sel] : this.which);
    if (!r?.ok) return;
    $("#estTotals").innerHTML = ["lines", "words", "chars"].map((k) => `<span class="badge neutral">${esc(t("est." + k, { n: fmt(r[k]) }))}</span>`).join("");
    const time = (s) => (s == null ? `<span class="muted">${esc(t("est.timeUnknown"))}</span>` : s < 60 ? t("est.sec", { n: s }) : s < 3600 ? t("est.min", { n: Math.round(s / 60) }) : t("est.hour", { n: (s / 3600).toFixed(1) }));
    const cost = (p) => (p.cost == null ? (p.group === "mt" ? esc(p.note || "—") : `<span class="muted">${esc(t("est.typePrice"))}</span>`) : p.cost === 0 ? esc(t("est.free")) : `$${p.cost}`);
    $("#estTable").innerHTML = `<div class="est-row head"><span>${esc(t("est.engine"))}</span><span>${esc(t("est.size"))}</span><span>${esc(t("est.price"))}</span><span>${esc(t("est.cost"))}</span><span>${esc(t("est.time"))}</span></div>`
      + r.providers.map((p) => `<div class="est-row${p.current ? " cur" : ""}" data-pid="${esc(p.id)}">
        <span><b>${esc(p.name)}</b>${p.current ? ` <span class="badge accent">${esc(t("est.current"))}</span>` : ""}</span>
        <span class="small">${p.group === "mt" ? esc(t("est.chars", { n: fmt(p.chars) })) : p.group === "local" ? esc(t("est.batches", { n: fmt(p.batches) })) : esc(t("est.tokens", { a: fmt(p.tokens_in), b: fmt(p.tokens_out) }))}</span>
        <span class="row gap-1">${p.group === "local" ? `<span class="muted small">${esc(t("est.free"))}</span>` : p.group === "mt"
          ? `<input class="input sm num" type="number" min="0" step="0.01" value="${p.price.in || ""}" title="${esc(t("est.perMChars"))}"><span class="xs muted">${esc(t("est.perMChars"))}</span>`
          : `<input class="input sm num" type="number" min="0" step="0.01" value="${p.price.in || ""}" title="${esc(t("est.in"))}"><input class="input sm num" type="number" min="0" step="0.01" value="${p.price.out || ""}" title="${esc(t("est.out"))}"><span class="xs muted">${esc(t("est.perMTokens"))}</span>`}</span>
        <span>${cost(p)}</span><span class="small">${time(p.seconds)}</span></div>`).join("");
  },
};
document.addEventListener("DOMContentLoaded", () => Estimate.init());

// ------------------------------------------------------------------ team report
const TeamReport = {
  init() {
    $("#btnTeam").onclick = () => this.open();
    $("#teamCopy").onclick = () => { navigator.clipboard.writeText(this.text || ""); toast(t("dp.copied"), "ok"); };
  },
  who(p) {
    if (p.kind === "person") return p.name;
    const k = "ed.by." + (p.name || "other");
    const s = t(k);
    return s === k ? p.name : s;
  },
  async open() {
    const r = await call("team_report");
    if (!r?.ok) return;
    const c = r.counts || {};
    const bar = (pct) => `<div class="tr-bar"><i style="width:${pct}%"></i></div>`;
    const lines = [];
    let html = `<div class="lg-chips">${["translated", "reviewed", "needs_review", "untranslated"].map((s) =>
      `<span class="badge neutral">${esc(t("st." + s))}: ${fmt(c[s] || 0)}</span>`).join("")}<span class="badge neutral">${esc(t("tr.notes", { n: fmt(r.notes) }))}</span></div>`;
    html += `<div class="bold">${esc(t("tr.people"))}</div><div class="est-table">`
      + `<div class="est-row head tr-row"><span>${esc(t("tr.who"))}</span><span>${esc(t("tr.done"))}</span><span>${esc(t("st.reviewed"))}</span><span>${esc(t("st.needs_review"))}</span></div>`
      + r.people.filter((p) => p.done || p.needs_review || p.me).map((p) => {
        lines.push(`${this.who(p)}: ${p.done} / ${p.reviewed} / ${p.needs_review}`);
        return `<div class="est-row tr-row${p.me ? " cur" : ""}"><span>${p.kind === "person" ? icon("user", "sm") : icon("cpu", "sm")} ${esc(this.who(p))}</span>
          <span>${fmt(p.done)}</span><span>${fmt(p.reviewed)}</span><span>${fmt(p.needs_review)}</span></div>`;
      }).join("") + `</div>`;
    if (r.claims.length) {
      html += `<div class="bold">${esc(t("tr.claims"))}</div><div class="est-table">` + r.claims.map((x) => {
        lines.push(`${x.name} (${x.from}-${x.to}): ${x.pct}%`);
        return `<div class="est-row tr-claim"><span><span class="dot" style="background:${esc(x.color || "var(--accent)")}"></span> ${esc(x.name)} ${x.locked ? icon("lock", "sm") : ""}</span>
          <span class="mono small" dir="ltr">${fmt(x.from)}–${fmt(x.to)}</span><span>${bar(x.pct)}</span><span class="small">${esc(t("tr.claimDone", { done: fmt(x.done), total: fmt(x.total), pct: x.pct }))}</span></div>`;
      }).join("") + `</div>`;
    } else if (r.linked) html += `<p class="muted small">${esc(t("tr.noClaims"))}</p>`;
    if (!r.linked) html += `<p class="hint">${esc(t("tr.solo"))}</p>`;
    $("#teamBody").innerHTML = html;
    $("#teamSync").textContent = r.last_sync ? t("tr.lastSync", { at: r.last_sync }) : "";
    this.text = `${App.project?.name || ""}\n` + lines.join("\n");
    $("#dlgTeam").showModal();
  },
};
document.addEventListener("DOMContentLoaded", () => TeamReport.init());

// A word-by-word difference between two versions of a translation: removed words struck, added marked
function wordDiff(a, b) {
  const x = (a || "").split(/(\s+)/), y = (b || "").split(/(\s+)/);
  const n = x.length, m = y.length;
  if (n * m > 40000) return `<del>${esc(a)}</del> <ins>${esc(b)}</ins>`;
  const L = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  let i = 0, j = 0, out = "";
  while (i < n && j < m) {
    if (x[i] === y[j]) { out += esc(x[i]); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) { out += `<del>${esc(x[i])}</del>`; i++; }
    else { out += `<ins>${esc(y[j])}</ins>`; j++; }
  }
  while (i < n) out += `<del>${esc(x[i++])}</del>`;
  while (j < m) out += `<ins>${esc(y[j++])}</ins>`;
  return out || `<span class="muted">${esc(t("ed.histEmpty"))}</span>`;
}
function histBy(by) {
  if ((by || "").startsWith("sheets:")) return by.slice(7);  // a team member, from the shared sheet
  const k = "ed.by." + (by || "other");
  const s = t(k);
  return s === k ? by : s;
}
function histWhen(at) { return at ? new Date(at).toLocaleString(LOCALE(), { dateStyle: "short", timeStyle: "short" }) : ""; }

// ------------------------------------------------------------------ find and replace
const FindReplace = {
  init() {
    $("#frPreview").onclick = () => this.run(false);
    $("#frApply").onclick = () => this.run(true);
    ["#frFind", "#frRepl", "#frRegex", "#frCase", "#frReviewed", "#frSel"].forEach((id) => { $(id).oninput = () => { $("#frApply").disabled = true; }; });
  },
  open() {
    $("#frList").innerHTML = ""; $("#frSum").textContent = ""; $("#frApply").disabled = true;
    $("#frSel").checked = false;
    $("#frSel").disabled = !Pages.translate.sel.size;
    $("#dlgReplace").showModal();
    $("#frFind").focus();
  },
  async run(apply) {
    const ed = Pages.translate;
    const srcs = $("#frSel").checked ? [...ed.sel] : null;
    const r = await call("find_replace", $("#frFind").value, $("#frRepl").value, $("#frRegex").checked, $("#frCase").checked,
      $("#frReviewed").checked, srcs, apply);
    if (!r?.ok) return;
    if (apply) {
      $("#dlgReplace").close();
      toast(t("fr.done", { n: fmt(r.changed) }), "ok");
      ed.afterChange(r, []);
      return;
    }
    $("#frSum").textContent = t("fr.found", { n: fmt(r.count) });
    $("#frApply").disabled = !r.count;
    $("#frList").innerHTML = r.hits.map((h) => `<div style="padding:8px 12px;border-bottom:1px solid var(--border-subtle)">
      <div class="xs muted ltr truncate">${esc(h.src)}</div>
      <div class="small rtl" style="text-decoration:line-through;color:var(--danger)">${esc(h.before)}</div>
      <div class="small rtl" style="color:var(--success)">${esc(h.after)}</div></div>`).join("");
  },
};
