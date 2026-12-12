// Images: text drawn inside the game's pictures, in stages the user approves:
// ① find where the text is (fast from the pixels, or by the model) ② approve or fix the boxes
// ③ read and translate each box ④ approve or fix the text ⑤ place each line (auto, inside its box,
// or a box the user draws). Only approved images are drawn into the game.
"use strict";
const IMG_STAGES = ["", "boxes", "boxes_ok", "read", "text_ok"];
const IMG_KINDS = ["speech", "caption", "ui", "sign", "sfx", "none"];
const IMG_ALIGNS = ["auto", "right", "center", "left"];
const IMG_PLACES = ["auto", "fit", "custom"];

Pages.images = {
  items: [], cur: null, lines: [], size: { w: 1, h: 1 }, sel: -1, placeFor: -1,
  init() {
    $("#imgFilter").onchange = () => this.renderList();
    $("#imgAll").onchange = async () => { await this.saveCur(); this.load(); };
    $("#imgList").onclick = (e) => { const b = e.target.closest("[data-name]"); if (b) this.open(b.dataset.name); };
    $("#imgPreview").onclick = () => this.view(this.state());
    $("#imgSave").onclick = async () => { if (await this.saveCur()) { toast(t("img.saved"), "ok"); this.load(); } };
    $("#imgDetectFast").onclick = () => this.detect("fast");
    $("#imgDetectAi").onclick = () => this.detect("ai");
    $("#imgApproveBoxes").onclick = () => this.approve("boxes", "boxes_ok", "img.boxesOk");
    $("#imgRead").onclick = () => this.read();
    $("#imgApproveText").onclick = () => this.approve("read", "text_ok", "img.textOk");
    $("#imgApply").onclick = async () => {
      const yes = await ask({ title: t("apply.confirmTitle"), text: t("apply.confirmText"), yes: t("apply.apply"), icon: "gamepad-2" });
      if (yes) call("arabize", true, false);
    };
    $("#imgEdit").onclick = () => this.photocraft("result", "img.pcResult");
    $("#imgEditOrig").onclick = () => this.photocraft("original", "img.pcOriginal");
    $("#imgDiscard").onclick = async () => {
      const yes = await ask({ title: t("img.discardTitle"), text: t("img.discardText"), yes: t("img.discard"), danger: true });
      if (yes) { await call("image_discard_edit", this.cur); this.load(); }
    };
    $("#imgLines").addEventListener("input", (e) => this.onInput(e));
    $("#imgLines").addEventListener("change", (e) => this.onInput(e));
    $("#imgLines").addEventListener("click", (e) => this.onLineClick(e));
    this.mouse();
    const reload = (e) => { if (e.ok) { toast(t(e.job === "images_detect" ? "img.detected" : "img.readDone"), "ok"); this.load(); } };
    on("done:images_detect", reload);
    on("done:images_read", reload);
  },
  show() { this.load(); },
  relabel() { this.renderList(); this.renderLines(); this.badge(); },
  // ---- the list
  async load() {
    const r = await quiet("images_list", $("#imgAll").checked);
    if (!r?.ok) { this.items = []; $("#imgList").innerHTML = ""; $("#imgCount").textContent = r?.error || ""; this.stepper(); return; }
    this.items = r.items;
    this.counts = r;
    const by = (s) => r.items.filter((it) => it.stage === s).length;
    $("#imgCount").textContent = r.checked
      ? t("img.count", { total: fmt(r.total), checked: fmt(r.checked), boxes: fmt(by("boxes")), boxes_ok: fmt(by("boxes_ok")),
          read: fmt(by("read")), text_ok: fmt(by("text_ok")), missing: fmt(r.items.reduce((n, it) => n + it.missing, 0)) })
      : t("img.countNew", { total: fmt(r.total) });
    this.renderList();
    this.stepper();
    // reload the open image from what was saved: a job changes its boxes and text
    if (this.cur && this.items.some((it) => it.name === this.cur)) this.open(this.cur);
  },
  shown() {
    const f = $("#imgFilter").value;
    return this.items.filter((it) => !f || (f === "missing" ? it.missing > 0 : it.stage === f));
  },
  renderList() {
    const items = this.shown();
    $("#imgList").innerHTML = items.length ? items.map((it) => `<button class="img-item${it.name === this.cur ? " active" : ""}" data-name="${esc(it.name)}" title="${esc(it.name)}">
      <span class="img-dot st-${esc(it.stage || "none")}"></span>
      <span class="grow" style="min-width:0"><span class="truncate bold small ltr" style="display:block">${esc(it.name.split("/").pop())}</span>
      <span class="xs muted">${esc(t("img.stage." + (it.stage || "none")))}${it.lines.length ? " · " + esc(t("img.boxesN", { n: fmt(it.lines.length) })) : ""}${it.missing ? ` · <span class="warn-text">${esc(t("img.missingN", { n: fmt(it.missing) }))}</span>` : ""}${it.edited ? " · PhotoCraft" : ""}</span></span>
    </button>`).join("") : `<p class="xs muted" style="padding:12px">${esc(t("img.none"))}</p>`;
  },
  // ① – ⑤ as steps: done steps, the step most images wait at, and how many wait there
  stepper() {
    const by = (s) => this.items.filter((it) => it.stage === s).length;
    const steps = [
      { n: 1, key: "img.step1", wait: this.counts?.checked ? 0 : this.counts?.total || 0 },
      { n: 2, key: "img.step2", wait: by("boxes") },
      { n: 3, key: "img.step3", wait: by("boxes_ok") },
      { n: 4, key: "img.step4", wait: by("read") },
      { n: 5, key: "img.step5", wait: by("text_ok") },
    ];
    $("#imgSteps").innerHTML = steps.map((s) => `<div class="step${s.wait ? " waiting" : ""}"><span class="step-n">${s.n}</span>
      <span class="small">${esc(t(s.key))}</span>${s.wait ? `<span class="badge accent">${fmt(s.wait)}</span>` : ""}</div>`).join(`<span class="step-line"></span>`);
  },
  // ---- one image
  async open(name) {
    const it = this.items.find((x) => x.name === name);
    if (!it) return;
    if (this.cur !== name || !this.lines.length) { this.lines = JSON.parse(JSON.stringify(it.lines)); this.sel = -1; this.placeFor = -1; }
    else this.lines = JSON.parse(JSON.stringify(it.lines));
    this.cur = name;
    this.renderList();
    $("#imgEditor").classList.remove("hidden");
    $("#imgEmpty").classList.add("hidden");
    $("#imgName").textContent = name.split("/").pop();
    $("#imgName").title = name;
    this.badge();
    this.renderLines();
    await this.view(null);
  },
  badge() {
    const it = this.items.find((x) => x.name === this.cur);
    $("#imgStageBadge").textContent = it ? t("img.stage." + (it.stage || "none")) : "";
  },
  state() {
    return this.lines.map((l) => ({ box: l.box, text: l.text || "", ar: l.ar || "", kind: l.kind || "",
      use: l.use === undefined ? true : !!l.use, style: l.style || {} }));
  },
  async view(lines) {
    const r = await call("image_view", this.cur, lines);
    if (!r?.ok) return;
    $("#imgOrig").src = r.original;
    $("#imgResult").src = r.result;
    this.size = { w: r.width, h: r.height };
    $("#imgDiscard").classList.toggle("hidden", !r.edited);
    $("#imgEditedNote").classList.toggle("hidden", !r.edited);
    this.drawBoxes();
  },
  boxStyle(el, [x0, y0, x1, y1]) {
    const p = (v, total) => (100 * v) / total + "%";
    Object.assign(el.style, { left: p(x0, this.size.w), top: p(y0, this.size.h), width: p(x1 - x0, this.size.w), height: p(y1 - y0, this.size.h) });
  },
  drawBoxes() {
    const wrap = $("#imgBoxes"), places = $("#imgPlaces");
    wrap.innerHTML = ""; places.innerHTML = "";
    this.lines.forEach((l, i) => {
      const d = document.createElement("div");
      d.className = "img-box edit" + (l.use === false ? " off" : "") + (i === this.sel ? " sel" : "");
      this.boxStyle(d, l.box);
      d.dataset.i = i;
      d.innerHTML = `<span>${i + 1}</span><i class="grip" data-grip="1"></i>`;
      wrap.append(d);
      const pl = (l.style || {}).place;
      if (pl) { const p = document.createElement("div"); p.className = "img-box place"; this.boxStyle(p, pl); p.innerHTML = `<span>${i + 1}</span>`; places.append(p); }
    });
    $("#imgPlaceHint").textContent = this.placeFor >= 0 ? t("img.placeHint", { n: this.placeFor + 1 }) : "";
  },
  renderLines() {
    if (!this.cur) return;
    const opt = (vals, cur, prefix) => vals.map((k) => `<option value="${k}"${cur === k ? " selected" : ""}>${esc(t(prefix + k))}</option>`).join("");
    const head = `<div class="il-row head"><span>#</span><span title="${esc(t("img.useTip"))}">${icon("check", "sm")}</span><span>${esc(t("img.kind"))}</span>
      <span>${esc(t("img.text"))}</span><span>${esc(t("img.ar"))}</span><span>${esc(t("img.place"))}</span><span>${esc(t("img.size"))}</span>
      <span>${esc(t("img.align"))}</span><span title="${esc(t("img.dxTip"))}">↔</span><span title="${esc(t("img.dyTip"))}">↕</span><span>${esc(t("img.color"))}</span><span></span></div>`;
    const rows = this.lines.map((l, i) => {
      const st = l.style || (l.style = {});
      const place = st.place ? "custom" : st.fit ? "fit" : "auto";
      return `<div class="il-row${i === this.sel ? " sel" : ""}" data-i="${i}"><span class="xs muted">${i + 1}</span>
        <input type="checkbox" data-k="use" ${l.use === false ? "" : "checked"}>
        <select class="input sm" data-k="kind"><option value=""></option>${opt(IMG_KINDS, l.kind, "img.k.")}</select>
        <input class="input sm ltr" data-k="text" value="${esc(l.text || "")}" placeholder="${esc(t("img.notRead"))}">
        <div class="row gap-1"><input class="input sm grow" dir="rtl" data-k="ar" value="${esc(l.ar || l.tr || "")}" placeholder="${esc(t(l.text ? "img.noTr" : "img.writeAr"))}">
          <button class="btn ghost icon sm" data-k="copy" data-tip="${esc(t("img.copy"))}">${icon("copy", "sm")}</button></div>
        <select class="input sm" data-k="place">${opt(IMG_PLACES, place, "img.p.")}</select>
        <input class="input sm" type="number" min="6" max="400" data-k="size" value="${st.size || ""}" placeholder="${esc(t("img.auto"))}">
        <select class="input sm" data-k="align">${opt(IMG_ALIGNS, st.align || "auto", "img.a.")}</select>
        <input class="input sm" type="number" data-k="dx" value="${st.dx || ""}" placeholder="0">
        <input class="input sm" type="number" data-k="dy" value="${st.dy || ""}" placeholder="0">
        <input class="input sm ltr" data-k="color" value="${esc(st.color || "")}" placeholder="#rrggbb">
        <button class="btn ghost icon sm danger" data-k="del" data-tip="${esc(t("img.delBox"))}">${icon("x", "sm")}</button></div>`;
    }).join("");
    $("#imgLines").innerHTML = head + (rows || `<p class="xs muted" style="padding:12px">${esc(t("img.noBoxes"))}</p>`);
  },
  onInput(e) {
    const el = e.target.closest("[data-k]"), row = e.target.closest(".il-row[data-i]");
    if (!el || !row || el.tagName === "BUTTON") return;
    const l = this.lines[+row.dataset.i], st = l.style || (l.style = {}), k = el.dataset.k;
    if (k === "use") { l.use = el.checked; this.drawBoxes(); }
    else if (k === "kind") l.kind = el.value;
    else if (k === "text") l.text = el.value;
    else if (k === "ar") l.ar = el.value;
    else if (k === "align") st.align = el.value;
    else if (k === "color") st.color = el.value.trim();
    else if (k === "place") {
      if (e.type !== "change") return;
      delete st.fit; delete st.place;
      if (el.value === "fit") st.fit = true;
      if (el.value === "custom") { this.placeFor = +row.dataset.i; toast(t("img.drawPlace")); }
      this.drawBoxes();
    } else st[k] = el.value === "" ? "" : Number(el.value);
  },
  onLineClick(e) {
    const row = e.target.closest(".il-row[data-i]");
    if (!row) return;
    const i = +row.dataset.i, k = e.target.closest("[data-k]")?.dataset.k;
    if (k === "del") return this.delLine(i);
    if (k === "copy") { navigator.clipboard.writeText(this.lines[i].ar || this.lines[i].tr || ""); return toast(t("common.copied"), "ok"); }
    if (!k) { this.sel = i; this.drawBoxes(); this.markSel(); }
  },
  markSel() { $$("#imgLines .il-row[data-i]").forEach((r) => r.classList.toggle("sel", +r.dataset.i === this.sel)); },
  delLine(i) { this.lines.splice(i, 1); this.sel = -1; this.renderLines(); this.drawBoxes(); },
  // on the original: drag on empty space = a new box, drag a box = move it, its corner = resize.
  // on the Arabic result (after «a box I draw»): drag = where that line's Arabic goes
  mouse() {
    let op = null;
    const pos = (img, e) => {
      const r = img.getBoundingClientRect();
      return [Math.max(0, Math.min(this.size.w, Math.round(((e.clientX - r.left) * this.size.w) / r.width))),
              Math.max(0, Math.min(this.size.h, Math.round(((e.clientY - r.top) * this.size.h) / r.height)))];
    };
    const norm = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
    $("#imgStage").onmousedown = (e) => {
      if (!this.cur) return;
      e.preventDefault();
      const p = pos($("#imgOrig"), e), boxEl = e.target.closest(".img-box.edit");
      if (boxEl) {
        const i = Number(boxEl.dataset.i);
        this.sel = i; this.markSel();
        op = { kind: e.target.dataset.grip ? "resize" : "move", i, start: p, box: this.lines[i].box.slice() };
      } else {
        op = { kind: "new", start: p };
        $("#imgDrag").classList.remove("hidden");
        this.boxStyle($("#imgDrag"), [p[0], p[1], p[0], p[1]]);
      }
      this.drawBoxes();
    };
    $("#imgStageResult").onmousedown = (e) => {
      if (!this.cur || this.placeFor < 0) return;
      e.preventDefault();
      const p = pos($("#imgResult"), e);
      op = { kind: "place", start: p };
      $("#imgPlaceDrag").classList.remove("hidden");
      this.boxStyle($("#imgPlaceDrag"), [p[0], p[1], p[0], p[1]]);
    };
    window.addEventListener("mousemove", (e) => {
      if (!op) return;
      if (op.kind === "new") this.boxStyle($("#imgDrag"), norm(op.start, pos($("#imgOrig"), e)));
      else if (op.kind === "place") this.boxStyle($("#imgPlaceDrag"), norm(op.start, pos($("#imgResult"), e)));
      else {
        const p = pos($("#imgOrig"), e), dx = p[0] - op.start[0], dy = p[1] - op.start[1], b = op.box;
        this.lines[op.i].box = op.kind === "move" ? [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]
          : [b[0], b[1], Math.max(b[0] + 4, b[2] + dx), Math.max(b[1] + 4, b[3] + dy)];
        this.drawBoxes();
      }
    });
    window.addEventListener("mouseup", (e) => {
      if (!op) return;
      const o = op; op = null;
      if (o.kind === "new") {
        $("#imgDrag").classList.add("hidden");
        const box = norm(o.start, pos($("#imgOrig"), e));
        if (box[2] - box[0] >= 4 && box[3] - box[1] >= 4) { this.lines.push({ box, text: "", ar: "", use: true, style: {} }); this.sel = this.lines.length - 1; }
      } else if (o.kind === "place") {
        $("#imgPlaceDrag").classList.add("hidden");
        const box = norm(o.start, pos($("#imgResult"), e));
        if (box[2] - box[0] >= 4 && box[3] - box[1] >= 4) (this.lines[this.placeFor].style ||= {}).place = box;
        this.placeFor = -1;
      }
      this.renderLines(); this.drawBoxes();
    });
    window.addEventListener("keydown", (e) => {
      if (e.key !== "Delete" || this.sel < 0 || App.page !== "images") return;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      this.delLine(this.sel);
    });
  },
  // ---- stages
  one() { return $("#imgScope").value === "one"; },
  async saveCur(stage) {
    if (!this.cur) return true;
    const r = await call("image_save", this.cur, this.state(), stage === undefined ? null : stage);
    return !!r?.ok;
  },
  async detect(how) {
    if (App.busy) return toast(t("status.busyNow"), "err");
    const one = this.one();
    if (one && !this.cur) return toast(t("img.pick"), "err");
    if (one && this.lines.length && !(await ask({ title: t("img.replaceBoxes"), yes: t("img.detect") }))) return;
    if (!one && how === "ai" && !(await ask({ title: t("img.aiAll"), text: t("img.aiAllText"), yes: t("img.detect") }))) return;
    call("images_detect", one ? [this.cur] : null, how);
  },
  async approve(from, to, done) {
    if (this.one()) {
      if (!this.cur) return toast(t("img.pick"), "err");
      if (await this.saveCur(to)) { toast(t(done), "ok"); this.load(); }
      return;
    }
    const names = this.shown().filter((it) => it.stage === from).map((it) => it.name);
    if (!names.length) return toast(t("img.nothingAt", { stage: t("img.stage." + from) }), "err");
    if (!(await ask({ title: t("img.approveN", { n: fmt(names.length) }), yes: t("nm.approveOne") }))) return;
    await call("images_stage", names, to);
    this.load();
  },
  async read() {
    if (App.busy) return toast(t("status.busyNow"), "err");
    if (this.one()) {
      if (!this.cur) return toast(t("img.pick"), "err");
      await this.saveCur("boxes_ok");
      return call("images_read", [this.cur]);
    }
    const names = this.shown().filter((it) => ["boxes_ok", "read"].includes(it.stage)).map((it) => it.name);
    if (!names.length) return toast(t("img.nothingAt", { stage: t("img.stage.boxes_ok") }), "err");
    const again = this.shown().filter((it) => it.stage === "read").length;
    if (again && !(await ask({ title: t("img.readAgain", { n: fmt(names.length), again: fmt(again) }), yes: t("img.read") }))) return;
    call("images_read", names);
  },
  async photocraft(which, msg) {
    await this.saveCur();
    const r = await call("image_open_editor", this.cur, which);
    if (r?.ok) { toast(t(msg), "ok"); this.load(); }
  },
};
