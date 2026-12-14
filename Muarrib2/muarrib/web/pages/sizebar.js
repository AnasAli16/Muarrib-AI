// Resize part of a translation: select words in a translation field (textarea[data-size]) and a small
// bar changes their size: −20% / +20% from their current size (each click another 20), or a number
// typed in, or back to normal. The markup is the project's (game.size_open/close): TMP/UI.Text
// "<size=120%>", Ren'Py "{size=*1.2}" or one the user wrote. Projects without size tags show no bar.
"use strict";
const SizeBar = {
  STEP: 20, MIN: 10, MAX: 500,
  ta: null, range: null,
  NUM: "(\\d+(?:\\.\\d+)?)",
  // The project's markup (game.size_open/size_close, from «font and display»): {pct} = 120, {scale} = 1.2
  fmt() {
    const g = App.game || {};
    const open = g.size_open || "<size={pct}%>", close = g.size_close ?? "</size>";
    const esc = (x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const rx = open.split(/(\{pct\}|\{scale\})/).map((p) => (p === "{pct}" || p === "{scale}" ? this.NUM : esc(p))).join("");
    return { open, close, rx, closeRx: close ? esc(close) : "(?!)", scale: open.includes("{scale}") };
  },
  tags(pct) {
    const f = this.fmt();
    return [f.open.replace("{pct}", pct).replace("{scale}", +(pct / 100).toFixed(2)), f.close];
  },
  // The size of the selected words now: the tag wrapping them exactly, or 100.
  current(text, start, end) {
    const f = this.fmt();
    const open = text.slice(0, start).match(new RegExp(`${f.rx}$`));
    const close = text.slice(end).match(new RegExp(`^${f.closeRx}`));
    if (!open || !close) return 100;
    return Math.round(f.scale ? +open[1] * 100 : +open[1]);
  },
  // Wrap text[start:end] in a size tag. Size tags inside the selection, or wrapping exactly that
  // selection, are replaced instead of nested; pct = 0 only removes them. Returns [text, start, end].
  apply(text, start, end, pct) {
    const f = this.fmt();
    let before = text.slice(0, start), mid = text.slice(start, end), after = text.slice(end);
    const open = before.match(new RegExp(`${f.rx}$`));
    const close = after.match(new RegExp(`^${f.closeRx}`));
    if (open && close) { before = before.slice(0, -open[0].length); after = after.slice(close[0].length); }
    const lead = mid.match(/^\s*/)[0], trail = mid.slice(lead.length).match(/\s*$/)[0];
    mid = mid.slice(lead.length, mid.length - trail.length).replace(new RegExp(`${f.rx}|${f.closeRx}`, "g"), "");
    if (!mid) return [text, start, end];
    const [o, c] = pct && pct !== 100 ? this.tags(pct) : ["", ""];
    const s = before.length + lead.length + o.length;
    return [before + lead + o + mid + c + trail + after, s, s + mid.length];
  },
  set(pct) {
    const ta = this.ta, r = this.range;
    if (!ta || !r) return;
    pct = pct ? Math.max(this.MIN, Math.min(this.MAX, Math.round(pct))) : 0;
    const [out, s, en] = this.apply(ta.value, r[0], r[1], pct);
    ta.focus();
    if (out !== ta.value) {
      ta.value = out;
      ta.dispatchEvent(new Event("input", { bubbles: true }));
    }
    ta.setSelectionRange(s, en);
    this.range = [s, en];
    this.show();
  },
  bar() {
    let bar = $("#sizeBar");
    if (bar) return bar;
    bar = document.createElement("div");
    bar.id = "sizeBar";
    bar.className = "size-bar hidden";
    document.body.appendChild(bar);
    // keep the field's focus and selection (the number box takes focus: the field stays open, see translate.js)
    bar.onmousedown = (e) => { if (!e.target.closest("input")) e.preventDefault(); };
    bar.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b || !this.ta || !this.range) return;
      if (b.dataset.d) this.set(this.current(this.ta.value, ...this.range) + +b.dataset.d);
      else if (b.dataset.p === "0") this.set(0);
      else if (b.dataset.p === "go") this.set(+$("#sbVal").value || 100);
    };
    bar.onkeydown = (e) => {
      if (e.target.id !== "sbVal") return;
      if (e.key === "Enter") { e.preventDefault(); this.set(+e.target.value || 100); }
      if (e.key === "Escape") { e.preventDefault(); this.ta?.focus(); }
    };
    return bar;
  },
  label() {
    this.bar().innerHTML =
      `<button class="btn sm ghost" data-d="-${this.STEP}" title="${esc(t("size.smaller"))}">${icon("a-arrow-down", "sm")}<bdi dir="ltr">−${this.STEP}%</bdi></button>`
      + `<span class="sb-val"><input class="input sm num" type="number" id="sbVal" min="${this.MIN}" max="${this.MAX}" step="10" title="${esc(t("size.typeTip"))}"><b>%</b></span>`
      + `<button class="btn sm ghost" data-p="go" title="${esc(t("size.apply"))}">${icon("check", "sm")}</button>`
      + `<button class="btn sm ghost" data-d="${this.STEP}" title="${esc(t("size.bigger"))}">${icon("a-arrow-up", "sm")}<bdi dir="ltr">+${this.STEP}%</bdi></button>`
      + `<span class="sep"></span><button class="btn sm ghost" data-p="0">${esc(t("size.normal"))}</button>`;
  },
  hide() { $("#sizeBar")?.classList.add("hidden"); this.ta = null; this.range = null; },
  inBar(el) { return !!el && !!$("#sizeBar")?.contains(el); },
  show() {
    const ta = this.ta;
    if (!ta || !this.range || !App.game?.size_tag) return this.hide();
    const bar = this.bar();
    if (!bar.childElementCount) this.label();
    bar.classList.remove("hidden");
    if (document.activeElement?.id !== "sbVal") $("#sbVal").value = this.current(ta.value, ...this.range);
    const r = ta.getBoundingClientRect();
    bar.style.top = Math.max(8, r.top - bar.offsetHeight - 6) + "px";
    bar.style.left = Math.max(8, Math.min(innerWidth - bar.offsetWidth - 8, r.left + r.width / 2 - bar.offsetWidth / 2)) + "px";
  },
  place() {
    const ta = this.ta;
    if (!ta || !document.contains(ta)) return this.hide();
    if (document.activeElement === ta) {
      if (ta.selectionStart === ta.selectionEnd) return this.hide();
      this.range = [ta.selectionStart, ta.selectionEnd];
    } else if (!this.inBar(document.activeElement)) return this.hide();
    this.show();
  },
  init() {
    const check = (e) => {
      if (this.inBar(e.target)) return;  // its own click comes after this mouseup
      const ta = e.target.closest?.("textarea[data-size]");
      if (ta) { this.ta = ta; this.place(); } else if (e.type !== "keyup") this.hide();
    };
    document.addEventListener("mouseup", check);
    document.addEventListener("keyup", check);
    document.addEventListener("select", check, true);
    document.addEventListener("focusout", (e) => {
      if (e.target === this.ta && !this.inBar(e.relatedTarget)) setTimeout(() => this.place(), 0);
    });
    document.addEventListener("scroll", () => this.ta && this.show(), true);
  },
  relabel() { if ($("#sizeBar")) this.label(); },
};
document.addEventListener("DOMContentLoaded", () => SizeBar.init());
