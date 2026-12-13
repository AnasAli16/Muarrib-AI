// Select words in the source text of the translation table: a small button adds them to the terms base.
"use strict";
const TermAdd = {
  btn: null,
  init() {
    const b = this.btn = document.createElement("button");
    b.className = "btn sm primary term-add hidden";
    b.innerHTML = `${icon("book-a", "sm")}<span>${esc(t("ed.addTerm"))}</span>`;
    document.body.appendChild(b);
    b.onmousedown = (e) => e.preventDefault();  // keep the selection
    b.onclick = () => {
      const s = this.text;
      this.hide();
      if (s) Pages.names.openForm(null, s);
    };
    document.addEventListener("mouseup", (e) => { if (e.target !== b && !b.contains(e.target)) setTimeout(() => this.check(), 0); });
    document.addEventListener("scroll", () => this.hide(), true);
  },
  check() {
    const sel = window.getSelection();
    const text = sel && !sel.isCollapsed ? sel.toString().replace(/\s+/g, " ").trim() : "";
    const node = sel?.rangeCount ? sel.getRangeAt(0).commonAncestorContainer : null;
    const cell = node && (node.nodeType === 1 ? node : node.parentElement)?.closest("#gridBody td.src, #sdSrc");
    if (!text || !cell || text.length > 80) return this.hide();
    this.text = text;
    this.btn.querySelector("span").textContent = t("ed.addTerm");
    const r = sel.getRangeAt(0).getBoundingClientRect();
    this.btn.classList.remove("hidden");
    this.btn.style.top = Math.max(8, r.top - this.btn.offsetHeight - 8) + "px";
    this.btn.style.left = Math.max(8, Math.min(innerWidth - this.btn.offsetWidth - 8, r.left + r.width / 2 - this.btn.offsetWidth / 2)) + "px";
  },
  hide() { this.btn?.classList.add("hidden"); this.text = ""; },
};
