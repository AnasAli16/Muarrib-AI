// The game's log (core/gamelog.py): where the engine or emulator writes it, read after the user runs
// the game: errors, font and letter problems, Muarrib's plugin lines, the last file loaded before the
// first error, and what is new since the log saved before the Arabization. «Ask the assistant»
// sends the important lines with the problem described.
"use strict";

Pages.gamelog = {
  logs: [], cur: "", data: null, filter: "all",
  init() {
    $("#lgRefresh").onclick = () => this.show();
    $("#lgAdd").onclick = async () => {
      const f = await quiet("pick_file", "Logs (*.log;*.txt)");
      if (!f) return;
      const r = await call("log_add", f);
      if (r?.ok) { this.render(r); this.open(f); }
    };
    $("#lgSources").onclick = async (e) => {
      const del = e.target.closest("[data-del]");
      if (del) { e.stopPropagation(); const r = await call("log_remove", del.dataset.del); if (r?.ok) this.render(r); return; }
      const b = e.target.closest("[data-path]");
      if (b) this.open(b.dataset.path);
    };
    $("#lgEmus").onclick = (e) => { const b = e.target.closest("[data-path]"); if (b) this.open(b.dataset.path); };
    $("#lgFilter").onclick = (e) => { const b = e.target.closest("button"); if (b) { this.filter = b.dataset.v; this.paint(); } };
    $("#lgSearch").oninput = () => { clearTimeout(this.t); this.t = setTimeout(() => this.paint(), 200); };
    $("#lgOpen").onclick = () => call("open_path", this.cur);
    $("#lgBase").onclick = async () => {
      const yes = await ask({ title: t("lg.baseline"), text: t("lg.baselineText"), yes: t("lg.baselineYes"), icon: "bookmark" });
      if (!yes) return;
      const r = await call("log_baseline", this.cur);
      if (r?.ok) { this.render(r); this.open(this.cur); toast(t("lg.baselineSaved"), "ok"); }
    };
    $("#lgChips").onclick = (e) => { const c = e.target.closest("[data-f]"); if (c) { this.filter = c.dataset.f; this.paint(); } };
    $("#lgLast").onclick = (e) => { const a = e.target.closest("[data-line]"); if (a) this.jump(+a.dataset.line); };
    $("#lgCopy").onclick = async () => {
      const r = await call("log_ask_text", this.cur, $("#lgProblem").value.trim());
      if (r?.ok) { navigator.clipboard.writeText(r.text); toast(t("dp.copied"), "ok"); }
    };
    $("#lgSeenScan").onclick = () => this.seen();
    $("#lgSeenAdd").onclick = async () => {
      const texts = $$("#lgSeen input:checked").map((c) => c.value);
      if (!texts.length) return;
      const r = await call("hardcoded_add", texts);
      if (r?.ok) { toast(t("hc.added", { n: fmt(r.count) }), "ok"); this.seen(); }
    };
    $("#lgAskBtn").onclick = async () => {
      const r = await call("log_ask_text", this.cur, $("#lgProblem").value.trim());
      if (!r?.ok) return;
      go("assistant");
      $("#chatIn").value = r.text;
      Pages.assistant.send();
    };
  },
  async show() {
    const r = await quiet("log_sources");
    if (!r?.ok) return;
    this.render(r);
    const first = this.cur || this.logs.find((x) => x.exists)?.path;
    if (first) this.open(first);
    this.seen();
  },
  // texts the game showed that the project lacks (Unity: Muarrib's plugin and XUnity)
  async seen() {
    const r = await quiet("hardcoded_scan");
    $("#lgSeenCard").classList.toggle("hidden", !r?.supported);
    if (!r?.supported) return;
    $("#lgSeenN").textContent = fmt(r.total);
    $("#lgSeen").innerHTML = r.texts.map((x) => `<label><input type="checkbox" value="${esc(x.text)}" checked>
      <span class="grow truncate">${esc(x.text)}</span><span class="badge neutral">${esc(x.from)}</span></label>`).join("")
      || `<p class="muted small" dir="rtl">${esc(t("hc.none"))}</p>`;
    $("#lgSeenAdd").disabled = !r.texts.length;
  },
  relabel() { if (this.data) this.paint(); },
  render(r) {
    this.logs = r.logs || [];
    this.baseline = r;
    const when = (s) => (s ? new Date(s * 1000).toLocaleString(LOCALE()) : "");
    $("#lgSources").innerHTML = this.logs.map((x) => `<button class="lg-src${x.exists ? "" : " off"}${x.path === this.cur ? " active" : ""}" data-path="${esc(x.path)}">
        ${icon(x.exists ? "file-text" : "file", "sm")}<span class="grow" style="min-width:0"><b class="small">${esc(x.label)}</b>
        <div class="path" title="${esc(x.path)}">${esc(x.path)}</div>
        <div class="xs muted">${x.exists ? esc(`${when(x.mtime)} · ${fmt(x.kb)} KB`) : esc(t("lg.notYet"))}</div></span>
        ${x.added ? `<span class="btn ghost sm" data-del="${esc(x.path)}" title="${esc(t("lg.remove"))}">${icon("x", "sm")}</span>` : ""}</button>`).join("")
      || `<p class="muted small">${esc(t("lg.none"))}</p>`;
    $("#lgEmus").innerHTML = (r.emulators || []).map((e) => `<details class="lg-emu"${e.found.length ? " open" : ""}>
        <summary>${esc(e.name)} ${e.found.length ? `<span class="badge ok">${esc(t("lg.found"))}</span>` : ""}</summary>
        <p>${esc(e.how)}</p>
        ${e.found.map((f) => `<button class="lg-src" data-path="${esc(f.path)}">${icon("file-text", "sm")}<span class="path grow">${esc(f.path)}</span></button>`).join("")}
      </details>`).join("");
  },
  async open(path) {
    this.cur = path;
    $$("#lgSources .lg-src").forEach((b) => b.classList.toggle("active", b.dataset.path === path));
    const r = await call("log_read", path);
    ["#lgSummary", "#lgViewCard", "#lgAskCard"].forEach((s) => $(s).classList.toggle("hidden", !r?.ok));
    if (!r?.ok) return;
    this.data = r;
    this.newSet = new Set(r.new || []);
    $("#lgName").textContent = path.split(/[\\/]/).pop();
    $("#lgWhen").textContent = r.modified;
    const c = r.counts;
    const chip = (f, cls, n) => `<button class="badge ${cls}" data-f="${f}">${esc(t("lg.c." + f, { n: fmt(n) }))}</button>`;
    $("#lgChips").innerHTML = chip("error", "err", c.error) + chip("font", "warn", c.font) + chip("muarrib", "accent", c.muarrib)
      + (r.has_baseline ? chip("new", "neutral", (r.new || []).length) : "") + `<span class="badge neutral">${esc(t("lg.c.lines", { n: fmt(r.lines.length) }))}</span>`;
    const lf = r.last_file;
    $("#lgLast").innerHTML = lf ? `${esc(t(r.first_error ? "lg.lastBefore" : "lg.lastEnd"))} <a href="#" data-line="${lf.line}" class="mono ltr">${esc(lf.file)}</a> <span class="muted">(${esc(t("lg.line", { n: lf.line }))})</span>`
      : esc(t("lg.noFile"));
    $("#lgBaseInfo").textContent = r.has_baseline ? t("lg.hasBase", { from: this.baseline?.baseline_from || "" }) : t("lg.noBase");
    this.paint();
  },
  paint() {
    const r = this.data;
    if (!r) return;
    $$("#lgFilter button").forEach((b) => b.classList.toggle("active", b.dataset.v === this.filter));
    const q = $("#lgSearch").value.trim().toLowerCase();
    const out = [];
    let shown = 0;
    for (let i = 0; i < r.lines.length; i++) {
      const k = r.kinds[i], n = i + 1, line = r.lines[i];
      if (this.filter === "new" ? !this.newSet.has(n) : this.filter !== "all" && k !== this.filter) continue;
      if (q && !line.toLowerCase().includes(q)) continue;
      if (++shown > 4000) continue;
      out.push(`<div class="lg-line ${k}${this.newSet.has(n) ? " new" : ""}" data-n="${n}"><span class="n">${n}</span><span>${esc(line)}</span></div>`);
    }
    $("#lgView").innerHTML = out.join("") || `<p class="muted small" style="padding:10px">${esc(t("lg.empty"))}</p>`;
    $("#lgShown").textContent = t("lg.shown", { n: fmt(Math.min(shown, 4000)), all: fmt(shown) });
  },
  jump(n) {
    this.filter = "all";
    $("#lgSearch").value = "";
    this.paint();
    const el = $(`#lgView [data-n="${n}"]`);
    if (el) { el.classList.add("hit"); el.scrollIntoView({ block: "center" }); }
  },
};
