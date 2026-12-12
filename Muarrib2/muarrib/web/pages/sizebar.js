// Resize part of a translation: select words in a translation field (textarea[data-size]) and a small
// bar offers sizes. The markup depends on the engine (game.size_tag): TMP/UI.Text "<size=120%>" or
// Ren'Py "{size=*1.2}". Engines without size tags show no bar.
"use strict";
const SizeBar = {
  STEPS: [80, 120, 150, 200],
  ANY: /<size=[^<>\n]{1,20}>|<\/size>|\{size=[^{}\n]{1,20}\}|\{\/size\}/g,
  ta: null,
  tags(pct) {
    if (App.game?.size_tag === "renpy") return [`{size=*${+(pct / 100).toFixed(2)}}`, "{/size}"];
    return [`<size=${pct}%>`, "</size>"];
  },
  // Wrap text[start:end] in a size tag. Size tags inside the selection, or wrapping exactly that
  // selection, are replaced instead of nested; pct = 0 only removes them. Returns [text, start, end].
  apply(text, start, end, pct) {
    let before = text.slice(0, start), mid = text.slice(start, end), after = text.slice(end);
    const open = before.match(/(<size=[^<>\n]{1,20}>|\{size=[^{}\n]{1,20}\})$/);
    const close = after.match(/^(<\/size>|\{\/size\})/);
    if (open && close) { before = before.slice(0, -open[0].length); after = after.slice(close[0].length); }
    const lead = mid.match(/^\s*/)[0], trail = mid.slice(lead.length).match(/\s*$/)[0];
    mid = mid.slice(lead.length, mid.length - trail.length).replace(this.ANY, "");
    if (!mid) return [text, start, end];
    const [o, c] = pct ? this.tags(pct) : ["", ""];
    const s = before.length + lead.length + o.length;
    return [before + lead + o + mid + c + trail + after, s, s + mid.length];
  },
  bar() {
    let bar = $("#sizeBar");
    if (bar) return bar;
    bar = document.createElement("div");
    bar.id = "sizeBar";
    bar.className = "size-bar hidden";
    document.body.appendChild(bar);
    bar.onmousedown = (e) => e.preventDefault();  // keep the field's focus and selection
    bar.onclick = (e) => {
      const b = e.target.closest("button"), ta = this.ta;
      if (!b || !ta) return;
      const [out, s, en] = this.apply(ta.value, ta.selectionStart, ta.selectionEnd, +b.dataset.p);
      if (out === ta.value) return;
      ta.value = out;
      ta.setSelectionRange(s, en);
      ta.dispatchEvent(new Event("input", { bubbles: true }));
      this.place();
    };
    return bar;
  },
  label() {
    this.bar().innerHTML = this.STEPS.map((p) =>
      `<button class="btn sm ghost" data-p="${p}" title="${esc(t("size.tip", { p }))}">${icon(p < 100 ? "a-arrow-down" : "a-arrow-up", "sm")}<bdi dir="ltr">${p}%</bdi></button>`).join("")
      + `<span class="sep"></span><button class="btn sm ghost" data-p="0">${esc(t("size.normal"))}</button>`;
  },
  hide() { $("#sizeBar")?.classList.add("hidden"); this.ta = null; },
  place() {
    const ta = this.ta;
    if (!ta || !App.game?.size_tag || document.activeElement !== ta || ta.selectionStart === ta.selectionEnd) return this.hide();
    const bar = this.bar();
    if (!bar.childElementCount) this.label();
    bar.classList.remove("hidden");
    const r = ta.getBoundingClientRect();
    bar.style.top = Math.max(8, r.top - bar.offsetHeight - 6) + "px";
    bar.style.left = Math.max(8, Math.min(innerWidth - bar.offsetWidth - 8, r.left + r.width / 2 - bar.offsetWidth / 2)) + "px";
  },
  init() {
    const check = (e) => {
      if (e.target.closest?.("#sizeBar")) return;  // its own click comes after this mouseup
      const ta = e.target.closest?.("textarea[data-size]");
      if (ta) { this.ta = ta; this.place(); } else if (e.type !== "keyup") this.hide();
    };
    document.addEventListener("mouseup", check);
    document.addEventListener("keyup", check);
    document.addEventListener("select", check, true);
    document.addEventListener("focusout", (e) => { if (e.target === this.ta) setTimeout(() => this.place(), 0); });
    document.addEventListener("scroll", () => this.place(), true);
  },
  relabel() { if ($("#sizeBar")) this.label(); },
};
document.addEventListener("DOMContentLoaded", () => SizeBar.init());
