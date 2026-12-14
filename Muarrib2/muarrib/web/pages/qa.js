// Quality check: lines Muarrib finds suspicious (codes missing, English left, much longer or shorter,
// glossary not followed…), and AI review: automatic (the suspicious lines), with the user's notes
// (selected lines), or every line. The model's fixes come back as proposals the user accepts.
"use strict";
const QA_CODES = ["glossary", "untranslated", "latin", "codes", "long", "short", "punct", "chatter", "wide", "digits"];
Pages.qa = {
  rows: [], offset: 0, props: [],
  init() {
    $("#qaAuto").onclick = () => this.review("auto");
    $("#qaMenu").onclick = (e) => menuFor(e.currentTarget, [
      { label: t("qa.auto"), icon: "sparkles", run: () => this.review("auto") },
      { label: t("qa.notes"), icon: "message-square", run: () => this.sendNotes() },
      { label: t("qa.full"), icon: "list-checks", run: () => this.review("full") },
    ]);
    $("#qaWeb").onchange = async () => {
      const v = $("#qaWeb").value;
      await call("save_settings", { review_web: v });
      App.S.settings.review_web = v;
      this.render();
    };
    let timer = null;
    $("#qaSearch").oninput = () => { clearTimeout(timer); timer = setTimeout(() => this.load(true), 300); };
    $("#qaAll").onchange = () => this.load(true);
    $("#qaMore").onclick = () => this.load(false);
    $("#qaSend").onclick = () => this.sendNotes();
    $("#qaTable").addEventListener("change", (e) => {
      if (e.target.id === "qaChkAll") $$("#qaTable input[data-i]").forEach((c) => (c.checked = e.target.checked));
    });
    $("#qaTable").addEventListener("click", (e) => this.tableClick(e));
    $("#qaPropAll").onclick = () => { const b = $$("#qaProps input"), on = b.some((c) => !c.checked); b.forEach((c) => (c.checked = on)); };
    $("#qaPropSave").onclick = () => this.saveProps();
    on("done:review", (e) => { if (e.ok) this.showProps(e.result?.proposals || []); });
    on("done:review_lookup", (e) => {
      if (!e.ok) return;
      const add = e.result?.proposals || [];
      if (!add.length) return toast(t("qa.noFix"));
      this.showProps(this.props.filter((p) => !add.some((n) => n.src === p.src)).concat(add));
    });
  },
  show() {
    const modes = App.S.review_web_modes || {};
    $("#qaWeb").innerHTML = Object.keys(modes).map((k) => `<option value="${k}">${esc(t("qa.web." + k))}</option>`).join("");
    $("#qaWeb").value = App.S.settings?.review_web || "off";
    Model.paint();
    // one kind of problem, or all
    const keep = $("#qaCode").value;
    $("#qaCode").innerHTML = `<option value="">${esc(t("qa.allProblems"))}</option>` +
      QA_CODES.map((c) => `<option value="${c}">${esc(t("issue." + c))}</option>`).join("");
    $("#qaCode").value = keep || "";
    $("#qaCode").onchange = () => this.load(true);
    this.load(true);
  },
  relabel() { this.show(); },
  async load(reset) {
    if (reset) { this.offset = 0; this.rows = []; }
    const r = await quiet("review_rows", $("#qaSearch").value, !$("#qaAll").checked, this.offset, 200, $("#qaCode").value);
    if (!r) return;
    this.rows = reset ? r.rows : this.rows.concat(r.rows);
    this.offset = this.rows.length;
    $("#qaCount").textContent = t("ed.shown", { n: fmt(this.rows.length), total: fmt(r.matched) });
    $("#qaMore").classList.toggle("hidden", this.rows.length >= r.matched);
    this.render();
  },
  render() {
    const manual = App.S.settings?.review_web === "manual";
    if (!this.rows.length) {
      $("#qaTable").innerHTML = `<div class="empty"><div class="art">${icon("shield-check")}</div><h2>${esc(t("qa.cleanTitle"))}</h2><p>${esc(t("qa.cleanText"))}</p></div>`;
      return;
    }
    $("#qaTable").innerHTML = `<div class="qa-row head"><input type="checkbox" id="qaChkAll"><span>${esc(t("ed.colSrc"))}</span><span>${esc(t("ed.colAr"))}</span><span></span></div>`
      + this.rows.map((r, i) => `<div class="qa-row" data-i="${i}">
        <input type="checkbox" data-i="${i}">
        <div class="ltr small">${esc(r.src)}</div>
        <div class="small" dir="auto">${esc(r.ar)}
          <div class="row wrap gap-1" style="margin-top:4px">${r.kept ? `<span class="badge neutral">${esc(t("qa.kept"))}</span>` : ""}${(r.codes || []).map((c) => `<span class="issue">${icon("triangle-alert", "sm")} ${esc(t("issue." + c))}</span>`).join("")}</div>
          <input class="input sm qa-note" data-i18n-ph="qa.notePh" placeholder="${esc(t("qa.notePh"))}"></div>
        <div class="row gap-1">${manual ? `<button class="btn ghost icon sm" data-act="lookup" data-tip="${esc(t("qa.lookup"))}">${icon("globe", "sm")}</button>` : ""}
          <button class="btn ghost icon sm" data-act="edit" data-tip="${esc(t("qa.openEditor"))}">${icon("pencil", "sm")}</button></div>
      </div>`).join("");
  },
  tableClick(e) {
    const act = e.target.closest("[data-act]")?.dataset.act;
    if (!act) return;
    const row = e.target.closest(".qa-row"), r = this.rows[+row.dataset.i];
    if (act === "lookup") call("review_lookup", r.src, r.ar, row.querySelector(".qa-note").value.trim());
    if (act === "edit") { go("translate"); Pages.translate.jumpTo(r.src); }
  },
  selected() {
    return $$("#qaTable input[data-i]:checked").map((c) => {
      const r = this.rows[+c.dataset.i], row = c.closest(".qa-row");
      return { src: r.src, ar: r.ar, note: row.querySelector(".qa-note").value.trim() };
    });
  },
  async review(mode) {
    if (App.busy) return toast(t("status.busyNow"), "err");
    if (mode === "full" && !(await ask({ title: t("qa.full"), text: t("qa.fullText"), yes: t("qa.start") }))) return;
    call("review_model", mode);
  },
  sendNotes() {
    const sel = this.selected().filter((s) => s.note);
    if (!sel.length) return toast(t("qa.needNotes"), "err");
    call("review_model", "notes", sel);
  },
  showProps(list) {
    this.props = list;
    $("#qaPropCard").classList.toggle("hidden", !list.length);
    $("#qaPropCount").textContent = list.length || "";
    if (!list.length) return toast(t("qa.noFix"));
    $("#qaProps").innerHTML = list.map((p, i) => `<label class="qa-prop"><input type="checkbox" checked data-i="${i}">
      <div class="grow" style="min-width:0"><div class="p-en" dir="ltr">${esc(p.src)}</div><div class="p-old">${esc(p.ar)}</div>
      <div class="p-new" contenteditable="true" dir="auto">${esc(p.fix)}</div>${p.why ? `<div class="xs muted">${esc(p.why)}</div>` : ""}</div></label>`).join("");
    $("#qaPropCard").scrollIntoView({ behavior: "smooth", block: "start" });
  },
  async saveProps() {
    const acc = $$("#qaProps .qa-prop").filter((d) => d.querySelector("input").checked)
      .map((d) => ({ src: this.props[+d.querySelector("input").dataset.i].src, ar: d.querySelector(".p-new").innerText.trim() }));
    if (!acc.length) return toast(t("qa.noneChosen"), "err");
    const r = await call("review_apply", acc);
    if (r?.ok) {
      toast(t("qa.saved", { n: fmt(r.count) }), "ok");
      $("#qaPropCard").classList.add("hidden");
      this.load(true);
      refreshProject();
    }
  },
};
