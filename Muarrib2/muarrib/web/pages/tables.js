// Character tables (core/tbl.py): texts inside any file of a disc image (executables, archives such as
// .DAT/.BIN) in the game's own alphabet. Find the alphabet with a word the player sees (relative search),
// write or fix the table, find the strings and their pointer table, and save them as blocks: the
// disc engine translates them and writes them back in the Arabic copy.
"use strict";

Pages.tables = {
  files: [], blocks: [], fonts: [], file: "", strings: [], ptrs: [], pal: null,
  init() {
    const hex = (id) => { const v = $(id).value.trim().replace(/^0x/i, ""); return v ? parseInt(v, 16) || 0 : 0; };
    this.hex = hex;
    $("#tbFile").onchange = () => { this.file = $("#tbFile").value; $("#tbOffset").value = "0"; this.paintPart(); this.view(); };
    $("#tbStreamBtn").onclick = () => this.streams();
    $("#tbStreams").onclick = (e) => {
      const b = e.target.closest("[data-spec]");
      if (!b) return;
      this.file = b.dataset.spec;
      $("#tbOffset").value = "0";
      this.paintPart();
      this.view();
    };
    $("#tbPartOff").onclick = () => { this.file = $("#tbFile").value; this.paintPart(); this.view(); };
    $("#tbXorUse").onclick = () => {
      const hx = (id) => parseInt($(id).value.trim().replace(/^0x/i, ""), 16) || 0;
      const off = hx("#tbXorOff"), size = hx("#tbXorSize"), add = hx("#tbXorAdd"), mul = hx("#tbXorMul");
      if (!size || !mul) return toast(t("tb.xorNeeds"), "err");
      this.file = `${$("#tbFile").value}#xor32@${off}:${size}:${add.toString(16)}:${mul.toString(16)}`;
      $("#tbOffset").value = "0";
      this.paintPart();
      this.view();
    };
    $("#tbView").onclick = () => this.view();
    $("#tbPrev").onclick = () => { $("#tbOffset").value = Math.max(0, hex("#tbOffset") - 512).toString(16).toUpperCase(); this.view(); };
    $("#tbNext").onclick = () => { $("#tbOffset").value = (hex("#tbOffset") + 512).toString(16).toUpperCase(); this.view(); };
    $("#tbPreset").onchange = () => {
      const v = $("#tbPreset").value;
      if (v) $("#tbText").value = v;
      $("#tbPreset").value = "";
    };
    $("#tbRelBtn").onclick = () => this.relative();
    $("#tbRelWord").onkeydown = (e) => { if (e.key === "Enter") this.relative(); };
    $("#tbRel").onclick = (e) => {
      const b = e.target.closest("[data-i]");
      if (!b) return;
      const r = this.rel[+b.dataset.i];
      const cur = $("#tbText").value.trim();
      $("#tbText").value = (cur && !/^(ascii|shift_jis|latin-1|utf-8)$/i.test(cur) ? cur + "\n" : "") + r.table + "/00=<end>\n";
      $("#tbOffset").value = Math.max(0, r.offset - 64).toString(16).toUpperCase();
      this.view();
      toast(t("tb.relUsed"), "ok");
    };
    $("#tbScan").onclick = () => this.scan();
    $("#tbFindPtr").onclick = () => this.pointers();
    $("#tbAddFixed").onclick = () => {
      const s = this.picked();
      if (!s.length) return toast(t("tb.pickSome"), "err");
      const last = s[s.length - 1];
      this.addBlock({ file: this.file, start: s[0].offset, end: last.offset + last.length });
    };
    $("#tbPtrs").onclick = (e) => {
      const b = e.target.closest("[data-i]");
      if (!b) return;
      const p = this.ptrs[+b.dataset.i];
      const first = this.picked()[0] || this.strings[0];
      const last = this.strings[this.strings.length - 1];
      this.addBlock({ file: this.file, start: first.offset, end: last.offset + last.length, ptr: p });
    };
    $("#tbBlocks").onclick = async (e) => {
      const del = e.target.closest("[data-del]");
      if (del) { this.blocks.splice(+del.dataset.del, 1); this.paintBlocks(); return; }
      const test = e.target.closest("[data-test]");
      if (test) this.test(+test.dataset.test);
    };
    $("#tbBlocks").onchange = (e) => {
      const f = e.target.closest("[data-k]");
      if (!f) return;
      const b = this.blocks[+f.dataset.b];
      const v = parseInt(f.value.replace(/^0x/i, ""), 16) || 0;
      if (f.dataset.k === "start" || f.dataset.k === "end") b[f.dataset.k] = v;
      else if (b.ptr) b.ptr[f.dataset.k] = f.dataset.k === "count" ? parseInt(f.value, 10) || 1 : v;
    };
    $("#tbSave").onclick = () => this.save();
    $("#tbImgBtn").onclick = () => this.images();
    $("#tbImages").onclick = (e) => {
      const b = e.target.closest("[data-i]");
      if (!b) return;
      const x = this.imgs[+b.dataset.i];
      $("#tbFPix").value = x.pix.toString(16).toUpperCase();
      $("#tbFW").value = x.width; $("#tbFH").value = x.height; $("#tbFBpp").value = String(x.bpp);
      this.pal = x.pal || null;
      this.fontFile = x.stream ? `${x.file}#${x.stream.kind}@${x.stream.offset}` : x.file;
      this.widths = null;
      $("#tbWidths").innerHTML = ""; $("#tbWInfo").textContent = "";
      this.fontPreview();
    };
    $("#tbFPrev").onclick = () => this.fontPreview();
    $("#tbWBtn").onclick = () => this.widthFind();
    $("#tbWidths").onclick = (e) => {
      const b = e.target.closest("[data-i]");
      if (!b) return;
      this.widths = this.wfound[+b.dataset.i];
      $("#tbFLayout").value = "compact";
      $$("#tbWidths [data-i]").forEach((x) => x.classList.toggle("active", x === b));
      toast(t("tb.widthsUsed"), "ok");
    };
    $("#tbFAdd").onclick = () => {
      const g = this.fontDef();
      if (!g) return;
      this.fonts.push(g);
      this.paintFonts();
      toast(t("tb.fontAdded"), "ok");
    };
    $("#tbFonts").onclick = (e) => {
      const del = e.target.closest("[data-fdel]");
      if (del) { this.fonts.splice(+del.dataset.fdel, 1); this.paintFonts(); }
    };
  },
  async show() {
    const r = await call("tables_get");
    if (!r?.ok) return;
    this.files = r.files || [];
    this.blocks = r.blocks || [];
    this.fonts = r.fonts || [];
    this.paintFonts();
    $("#tbText").value = r.tbl || "ascii";
    $("#tbFree").value = r.free || "";
    $("#tbCodes").value = r.codes || "";
    const al = r.align || {};
    $("#tbAlign").checked = !!al.right;
    $("#tbAlSpace").value = al.space || "_"; $("#tbAlSpaceW").value = al.space_w || 6; $("#tbAlNl").value = al.newline || "";
    $("#tbFile").innerHTML = this.files.map((f) => `<option value="${esc(f.path)}">${esc(f.path)} · ${fmt(Math.ceil(f.size / 1024))} KB</option>`).join("");
    const big = [...this.files].sort((a, b) => b.size - a.size)[0];
    this.file = this.file && this.files.some((f) => f.path === this.file) ? this.file : big?.path || "";
    $("#tbFile").value = this.file;
    this.paintBlocks();
    if (this.file) this.view();
  },
  table() { return [$("#tbText").value, $("#tbFree").value.trim()]; },
  async view() {
    if (!this.file) return;
    const [tb, free] = this.table();
    const r = await call("tables_read", this.file, this.hex("#tbOffset"), 512, tb, free);
    if (!r?.ok) return;
    $("#tbSize").textContent = t("tb.size", { n: fmt(r.size), h: r.size.toString(16).toUpperCase() });
    $("#tbHex").innerHTML = r.rows.map((x) => `<div><span class="muted">${x.offset.toString(16).toUpperCase().padStart(8, "0")}</span>  ${esc(x.hex.padEnd(47, " "))}  <span dir="ltr">${esc(x.text)}</span></div>`).join("");
  },
  async relative() {
    const w = $("#tbRelWord").value.trim();
    if (!w || !this.file) return;
    $("#tbRel").innerHTML = `<p class="muted small">${esc(t("tb.searching"))}</p>`;
    const r = await call("tables_relative", this.file, w);
    this.rel = r?.ok ? r.found : [];
    $("#tbRel").innerHTML = this.rel.map((x, i) => `<div class="tb-row"><span class="mono grow">@${x.offset.toString(16).toUpperCase()}</span>
        <span class="badge neutral mono">A=${(65 + x.shift).toString(16).toUpperCase()} a=${(97 + x.shift).toString(16).toUpperCase()}</span>
        <button class="btn sm" data-i="${i}">${esc(t("tb.use"))}</button></div>`).join("")
      || `<p class="muted small">${esc(t("tb.relNone"))}</p>`;
  },
  async scan() {
    if (!this.file) return;
    const [tb, free] = this.table();
    const r = await call("tables_scan", this.file, tb, free, this.hex("#tbStart"), this.hex("#tbEnd"), +$("#tbMin").value || 4);
    if (!r?.ok) return;
    this.strings = r.strings;
    if (r.end < r.size && !this.hex("#tbEnd")) toast(t("tb.scanPart", { end: r.end.toString(16).toUpperCase() }), "info");
    this.ptrs = [];
    $("#tbPtrs").innerHTML = "";
    $("#tbStrN").textContent = fmt(r.strings.length);
    $("#tbStrings").innerHTML = r.strings.map((s, i) => `<label class="tb-row"><input type="checkbox" data-s="${i}">
        <span class="mono muted">@${s.offset.toString(16).toUpperCase()}</span><span class="grow truncate" dir="auto">${esc(s.text)}</span></label>`).join("")
      || `<p class="muted small">${esc(t("tb.noStrings"))}</p>`;
  },
  picked() {
    const idx = $$("#tbStrings input:checked").map((c) => +c.dataset.s);
    return idx.map((i) => this.strings[i]);
  },
  async pointers() {
    let s = this.picked();
    if (s.length < 3) s = this.strings.slice(0, 4);
    if (s.length < 3) return toast(t("tb.pickSome"), "err");
    const r = await call("tables_pointers", this.file, s.map((x) => x.offset), +$("#tbPtrSize").value, $("#tbEndian").value);
    this.ptrs = r?.ok ? r.found : [];
    $("#tbPtrs").innerHTML = this.ptrs.map((p, i) => `<div class="tb-row"><span class="mono grow">@${p.start.toString(16).toUpperCase()} · ${fmt(p.count)} ${esc(t(p.at ? "tb.scattered" : "tb.pointers"))} · base ${(p.base >>> 0).toString(16).toUpperCase()}</span>
        <span class="badge ${p.hits === p.of ? "ok" : "neutral"}">${esc(t("tb.hits", { n: p.hits, of: p.of }))}</span>
        <button class="btn sm primary" data-i="${i}">${esc(t("tb.addBlock"))}</button></div>`).join("")
      || `<p class="muted small">${esc(t("tb.noPtrs"))}</p>`;
  },
  // "NAME#zlib@offset" -> the block's file and its compressed part
  split(spec) {
    const [file, part] = spec.split("#");
    if (!part) return { file };
    const [kind, rest] = part.split("@");
    if (kind === "xor32") {
      const [off, size, add, mul] = rest.split(":");
      return { file, stream: { kind, offset: +off, size: +size, add: parseInt(add, 16), mul: parseInt(mul, 16) } };
    }
    return { file, stream: { kind, offset: +rest } };
  },
  paintPart() {
    const part = this.file.includes("#") ? this.file.split("#")[1] : "";
    $("#tbPart").classList.toggle("hidden", !part);
    const [kind, rest] = part.split("@");
    const off = (rest || "").split(":")[0];
    $("#tbPartName").textContent = part ? t("tb.inPart", { p: `${kind} @${(+off).toString(16).toUpperCase()}` }) : "";
  },
  async streams() {
    const name = this.file.split("#")[0];
    $("#tbStreams").innerHTML = `<p class="muted small">${esc(t("tb.searching"))}</p>`;
    const r = await call("tables_streams", name, this.hex("#tbOffset"), 0);
    const list = r?.ok ? r.streams : [];
    $("#tbStreams").innerHTML = list.map((x) => `<button class="tb-row tb-pick" data-spec="${esc(x.spec)}"><span class="mono">${x.kind} @${x.offset.toString(16).toUpperCase()}</span>
        <span class="badge neutral">${fmt(x.size)} B</span><span class="grow truncate muted" dir="ltr">${esc(x.taste)}</span></button>`).join("")
      || `<p class="muted small">${esc(t("tb.noStreams", { end: (r?.end || 0).toString(16).toUpperCase() }))}</p>`;
  },
  addBlock(b) {
    Object.assign(b, this.split(b.file));
    this.blocks.push(b);
    this.paintBlocks();
    toast(t("tb.added"), "ok");
  },
  paintBlocks() {
    const h = (n) => Number(n || 0).toString(16).toUpperCase();
    $("#tbBlocks").innerHTML = this.blocks.map((b, i) => `<div class="tb-block">
        <div class="row gap-2 wrap"><b class="mono">${esc(b.file)}${b.stream ? ` · ${esc(b.stream.kind)} @${h(b.stream.offset)}` : ""}</b><span class="grow"></span>
          <button class="btn ghost sm" data-test="${i}">${icon("scan-search", "sm")}<span>${esc(t("tb.test"))}</span></button>
          <button class="btn ghost sm" data-del="${i}" title="${esc(t("tb.del"))}">${icon("trash-2", "sm")}</button></div>
        <div class="row gap-2 wrap small">${esc(t("tb.from"))} <input class="input sm mono tb-num" data-b="${i}" data-k="start" value="${h(b.start)}">
          ${esc(t("tb.to"))} <input class="input sm mono tb-num" data-b="${i}" data-k="end" value="${h(b.end)}">
          ${b.ptr && b.ptr.at ? `${esc(t("tb.ptrAt"))} ${h(b.ptr.start)} · ${fmt(b.ptr.at.length)} ${esc(t("tb.scattered"))} · ${b.ptr.size}B ${b.ptr.endian} · base ${h(b.ptr.base >>> 0)}`
            : b.ptr ? `${esc(t("tb.ptrAt"))} <input class="input sm mono tb-num" data-b="${i}" data-k="start_p" value="${h(b.ptr.start)}" disabled>
            × <input class="input sm mono tb-num" data-b="${i}" data-k="count" value="${b.ptr.count}"> · ${b.ptr.size}B ${b.ptr.endian} · base ${h(b.ptr.base >>> 0)}`
            : `<span class="badge neutral">${esc(t("tb.fixed"))}</span>`}</div>
        <div class="small muted" id="tbTest${i}"></div></div>`).join("")
      || `<p class="muted small">${esc(t("tb.noBlocks"))}</p>`;
  },
  async test(i) {
    const [tb, free] = this.table();
    const r = await call("tables_test", this.blocks[i], tb, free);
    if (!r?.ok) return;
    $("#tbTest" + i).innerHTML = esc(t("tb.testResult", { n: fmt(r.count), used: fmt(r.used), room: fmt(r.room) }))
      + r.strings.slice(0, 8).map((s) => `<div class="truncate" dir="auto">· ${esc(s.text)}</div>`).join("");
  },
  async images() {
    const name = this.file;
    $("#tbImages").innerHTML = `<p class="muted small">${esc(t("tb.searching"))}</p>`;
    const r = await call("tables_images", name, this.hex("#tbOffset"));
    this.imgs = r?.ok ? r.images : [];
    $("#tbImages").innerHTML = this.imgs.map((x, i) => `<button class="tb-row tb-pick" data-i="${i}"><span class="mono">${x.kind} @${x.offset.toString(16).toUpperCase()}</span>
        <span class="badge neutral">${x.width}×${x.height} · ${x.bpp}bpp</span><span class="grow"></span><span class="small">${esc(t("tb.use"))}</span></button>`).join("")
      || `<p class="muted small">${esc(t("tb.noImages", { end: (r?.end || 0).toString(16).toUpperCase() }))}</p>`;
  },
  fontDef() {
    const spec = this.fontFile || this.file;
    const g = { ...this.split(spec), pix: parseInt($("#tbFPix").value, 16) || 0, width: +$("#tbFW").value, height: +$("#tbFH").value,
      bpp: +$("#tbFBpp").value, cell_w: +$("#tbFCW").value, cell_h: +$("#tbFCH").value,
      first: parseInt($("#tbFFirst").value, 16) || 0, cols: +$("#tbFCols").value || 0, page_w: +$("#tbFPage").value || 0,
      layout: $("#tbFLayout").value };
    if (this.pal) g.pal = this.pal;
    if (this.widths) g.widths = this.widths;
    if (!g.width || !g.height || !g.cell_w || !g.cell_h) { toast(t("tb.fontNeeds"), "err"); return null; }
    return g;
  },
  async widthFind() {
    const g = this.fontDef();
    if (!g) return;
    delete g.widths;
    $("#tbWInfo").textContent = t("tb.searching");
    const r = await call("tables_width_find", g);
    if (!r?.ok) { $("#tbWInfo").textContent = ""; return; }
    this.wfound = r.found || [];
    $("#tbWInfo").textContent = r.note || t("tb.widthsMeasured", { n: r.measured, sure: r.sure });
    $("#tbWidths").innerHTML = this.wfound.map((w, i) => `<button class="tb-row tb-pick" data-i="${i}"><span class="mono">${esc(w.file)} @${w.offset.toString(16).toUpperCase()}</span>
        <span class="badge neutral">${w.stride}B · +${w.add}</span><span class="badge ${w.matches === w.of ? "ok" : "neutral"}">${esc(t("tb.hits", { n: w.matches, of: w.of }))}</span>
        <span class="grow"></span><span class="small">${esc(t("tb.use"))}</span></button>`).join("")
      || `<p class="muted small">${esc(t("tb.noWidths"))}</p>`;
  },
  async fontPreview() {
    const g = this.fontDef();
    if (!g) return;
    const [tb, free] = this.table();
    const r = await call("tables_font_preview", g, tb, free, $("#tbFSample").value.trim());
    if (!r?.ok) return;
    $("#tbFInfo").textContent = t("tb.fontInfo", { n: r.assigned, out: r.outside }) + (r.missing ? " · " + t("tb.fontMissing", { m: r.missing }) : "");
    $("#tbFView").innerHTML = `<span class="small muted">${esc(t("tb.before"))}</span><img src="${r.before}"><span class="small muted">${esc(t("tb.after"))}</span><img src="${r.after}">`;
  },
  paintFonts() {
    const h = (n) => Number(n || 0).toString(16).toUpperCase();
    $("#tbFonts").innerHTML = this.fonts.map((g, i) => `<div class="tb-block"><div class="row gap-2"><b class="mono">${esc(g.file)}${g.stream ? ` · ${esc(g.stream.kind)} @${h(g.stream.offset)}` : ""}</b>
        <span class="badge neutral">@${h(g.pix)} · ${g.width}×${g.height} · ${g.bpp}bpp · ${g.cell_w}×${g.cell_h} · ${esc(t("tb.first"))} ${h(g.first)} · ${esc(t(g.layout === "compact" ? "tb.layoutCompact" : "tb.layoutFixed"))}${g.widths ? ` · ${esc(t("tb.widthsAt"))} ${esc(g.widths.file)} @${h(g.widths.offset)}` : ""}</span><span class="grow"></span>
        <button class="btn ghost sm" data-fdel="${i}" title="${esc(t("tb.del"))}">${icon("trash-2", "sm")}</button></div></div>`).join("")
      || `<p class="muted small">${esc(t("tb.noFonts"))}</p>`;
  },
  async save() {
    const [tb, free] = this.table();
    const align = $("#tbAlign").checked ? { right: true, space: $("#tbAlSpace").value || "_", space_w: +$("#tbAlSpaceW").value || 6,
      newline: $("#tbAlNl").value.trim() } : {};
    const r = await call("tables_save", { tbl: tb, free, blocks: this.blocks, fonts: this.fonts, codes: $("#tbCodes").value.trim(), align });
    if (r?.ok) toast(t("tb.saved"), "ok");
  },
};
