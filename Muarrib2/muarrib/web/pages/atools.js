// «ضبط عربي»: tidy the Arabic of the translations with one tool at a time (core/arabtools.py), on free
// text, the lines chosen in the translation table, or the whole project; before/after first, then
// «تطبيق», and one «تراجع» step. Reviewed lines are never changed.
"use strict";
const AT_TOOLS = [["tashkeel", "strip_tashkeel"], ["kashida", "strip_kashida"], ["digits_ar", "digits_en"],
  ["end_dot", "punct_ar", "punct_space", "quotes"], ["hamza", "spaces", "affix", "tag"]];
const AT_TAGS = [["<b>", "</b>"], ["<i>", "</i>"], ["<u>", "</u>"], ["<color=#ffcc00>", "</color>"], ["<size=120%>", "</size>"],
  ["[b]", "[/b]"], ["{i}", "{/i}"], ["{b}", "{/b}"]];

Pages.atools = {
  tool: "punct_ar", src: "free", timer: null,
  init() {
    $("#atTools").onclick = (e) => { const b = e.target.closest("[data-tool]"); if (b) { this.tool = b.dataset.tool; this.render(); this.run(); } };
    $("#atSrc").onclick = (e) => { const b = e.target.closest("button"); if (b) { this.src = b.dataset.v; this.render(); this.run(); } };
    $("#atPick").onclick = () => go("translate");
    $("#atIn").oninput = () => { clearTimeout(this.timer); this.timer = setTimeout(() => this.run(), 250); };
    $("#atTagPick").onclick = (e) => {
      const b = e.target.closest("[data-k]");
      if (!b) return;
      [$("#atOpen").value, $("#atClose").value] = AT_TAGS[+b.dataset.k];
      this.run();
    };
    $("#atOpen").oninput = $("#atClose").oninput = $("#atMatch").oninput = () => { clearTimeout(this.timer); this.timer = setTimeout(() => this.run(), 250); };
    $("#atPrefix").oninput = $("#atSuffix").oninput = () => { clearTimeout(this.timer); this.timer = setTimeout(() => this.run(), 250); };
    $("#atUse").onclick = () => { $("#atIn").value = $("#atOut").textContent; this.run(); };
    $("#atApply").onclick = () => this.apply();
    $("#atUndo").onclick = async () => {
      const r = await call("atools_undo");
      if (r?.ok) { toast(t("at.undone", { n: fmt(r.count) }), "ok"); this.run(); }
    };
    on("done:atools", (e) => { if (e.ok) { toast(t("at.done", { n: fmt(e.result?.count || 0) }), "ok"); this.run(); } });
  },
  show() {
    if (!$("#atIn").value) $("#atIn").value = t("at.sample");
    if ((Pages.translate?.sel?.size || 0) && !this.shown) this.src = "lines";
    this.shown = true;
    this.render();
    this.run();
  },
  relabel() { this.render(); },
  srcs() { return [...(Pages.translate?.sel || [])]; },
  opts() {
    return { prefix: $("#atPrefix").value, suffix: $("#atSuffix").value,
      open: $("#atOpen").value, close: $("#atClose").value, match: $("#atMatch").value };
  },
  render() {
    $("#atTools").innerHTML = AT_TOOLS.map((g) => g.map((k) => `<button class="btn sm${k === this.tool ? " active" : ""}" data-tool="${k}">${esc(t("at." + k))}</button>`).join(""))
      .join('<span class="sep"></span>');
    $$("#atSrc button").forEach((b) => b.classList.toggle("active", b.dataset.v === this.src));
    $("#atSrcLines").textContent = t("dp.srcLines", { n: fmt(this.srcs().length) });
    $("#atSrcProject").textContent = t("dp.srcProject", { n: fmt(App.project?.stats?.translated ?? App.game?.cached ?? 0) });
    $("#atDesc").textContent = t("at.desc." + this.tool);
    $("#atAffix").classList.toggle("hidden", this.tool !== "affix");
    $("#atTag").classList.toggle("hidden", this.tool !== "tag");
    if (!$("#atTagPick").childElementCount) {
      $("#atTagPick").innerHTML = AT_TAGS.map(([o, c], k) => `<button class="btn sm ghost mono" data-k="${k}">${esc(o)}…${esc(c)}</button>`).join("");
    }
    const free = this.src === "free";
    $("#atFree").classList.toggle("hidden", !free);
    $("#atLines").classList.toggle("hidden", free);
    $("#atBar").classList.toggle("hidden", free);
  },
  async run() {
    const free = this.src === "free";
    const r = await quiet("atools_preview", this.tool, this.opts(), this.src, free ? null : this.srcs(), free ? $("#atIn").value : "");
    if (!r?.ok) return;
    if (free) { $("#atOut").textContent = r.note || r.text; return; }
    $("#atCount").textContent = r.model ? t("at.modelCount", { n: fmt(r.total) }) : t("at.count", { n: fmt(r.changed), all: fmt(r.total) });
    $("#atApplyTitle").textContent = t("at.applyOn", { n: fmt(r.model ? r.total : r.changed) });
    $("#atApply").disabled = !(r.model ? r.total : r.changed);
    $("#atList").innerHTML = (r.items || []).map((x, k) => `<div class="dp-ba-row"><span class="muted small">${k + 1}</span>
      <span dir="rtl">${esc(x.before)}</span><span dir="rtl">${esc(x.after)}</span></div>`).join("")
      || `<p class="muted small" style="padding:10px">${esc(t(this.src === "lines" && !this.srcs().length ? "dp.noLines" : "at.nothing"))}</p>`;
  },
  async apply() {
    if (App.busy) return toast(t("status.busyNow"), "err");
    const r = await call("atools_apply", this.tool, this.opts(), this.src, this.src === "lines" ? this.srcs() : null);
    if (r?.ok && r.count !== undefined) { toast(t("at.done", { n: fmt(r.count) }), "ok"); this.run(); }
  },
};
