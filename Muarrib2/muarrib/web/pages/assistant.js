// The assistant: a conversation about the project's translation (text and screenshots). The model
// searches the lines and proposes changes; nothing changes until the user accepts a proposal.
// Beside it: the proposals, and the project's notes, sent with every message.
"use strict";
const PROP_ICONS = { fix: "pencil", glossary: "book-a", replace: "replace-all", reapply: "wand-sparkles", batch: "list-checks", note: "sticky-note", tables: "table" };

// About how many tokens a text costs the model (the same estimate as the service's)
function estimateTokens(s) {
  const ar = (s.match(/[؀-ۿﭐ-﷿ﹰ-﻿]/g) || []).length;
  const other = s.replace(/\s/g, "").length - ar;
  return Math.ceil(ar / 2.5 + other / 4 + (s.match(/\n/g) || []).length);
}

Pages.assistant = {
  image: null, thumb: null, chatId: null, notesLimit: 0, notesCtx: 0,
  init() {
    $("#chatSend").onclick = () => this.send();
    $("#chatIn").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); this.send(); } });
    $("#chatIn").addEventListener("paste", (e) => {
      const f = [...(e.clipboardData?.files || [])].find((x) => x.type.startsWith("image/"));
      if (f) { e.preventDefault(); this.attach(f); }
    });
    $("#chatFile").onchange = (e) => { this.attach(e.target.files[0]); e.target.value = ""; };
    $("#chatImgDel").onclick = () => this.clearImage();
    $("#chatWeb").onchange = async () => {
      const v = $("#chatWeb").checked;
      await call("save_settings", { assistant_web: v });
      App.S.settings.assistant_web = v;
    };
    $("#chatNew").onclick = async () => { await call("assistant_reset"); this.blank(); };
    $("#chatHistory").onclick = () => { $("#histSearch").value = ""; this.history(); $("#dlgHistory").showModal(); };
    let timer = null;
    $("#histSearch").oninput = () => { clearTimeout(timer); timer = setTimeout(() => this.history(), 250); };
    $("#histList").onclick = (e) => this.historyClick(e);
    $("#chatRename").onclick = () => this.rename(this.chatId, $("#chatTitle").textContent);
    $("#chatDelete").onclick = () => this.remove(this.chatId, $("#chatTitle").textContent);
    $("#notesText").oninput = () => this.notesCount();
    $("#notesSave").onclick = async () => {
      const r = await call("save_game_notes", $("#notesText").value);
      if (r?.ok) { this.notesLimit = r.limit; this.notesCtx = r.context; this.notesCount(); toast(t("as.notesSaved"), "ok"); }
    };
    $("#asProps").onclick = (e) => this.propClick(e);
    on("assistant_step", (e) => { $("#chatStep").textContent = e.text; });
    on("done:assistant", (e) => {
      $("#chatStep").textContent = "";
      if (!e.ok) return this.msg(t("as.error", { e: e.error || "" }), "bot");
      const r = e.result || {};
      this.msg(r.answer || "", "bot");
      this.props(r.proposals || []);
      if (r.chat) this.header(r.chat.id, r.chat.title);
    });
    on("model:assistant", () => this.loadNotes());  // the notes' limit follows the assistant's context
    this.blank();
  },
  show() {
    $("#chatWeb").checked = !!App.S.settings?.assistant_web;
    Model.paint();
    this.loadNotes();
    this.refreshProps();
  },
  // ---- messages
  reply(text) {  // **bold**, `code`, and "> " quote marks removed
    return esc(text).replace(/^&gt; ?/gm, "").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`\n]+)`/g, "<code>$1</code>");
  },
  msg(text, who, img) {
    const d = document.createElement("div");
    d.className = "msg " + who;
    d.dir = "auto";
    d.innerHTML = who === "bot" ? this.reply(text) : esc(text);
    if (img) d.insertAdjacentHTML("beforeend", `<img src="${img}" alt="">`);
    const log = $("#chatLog");
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
  },
  blank() {
    $("#chatLog").innerHTML = "";
    this.msg(t("as.hello"), "bot");
    this.props([]);
    this.header(null, "");
  },
  header(id, title) {
    this.chatId = id || null;
    $("#chatTitle").textContent = title || t("as.newChat");
    $("#chatRename").classList.toggle("hidden", !this.chatId);
    $("#chatDelete").classList.toggle("hidden", !this.chatId);
  },
  async send() {
    const text = $("#chatIn").value.trim();
    if ((!text && !this.image) || App.busy) return;
    this.msg(text || t("as.whatsWrong"), "user", this.image);
    const r = await call("assistant_send", text, this.image, this.thumb, $("#chatWeb").checked);
    if (r?.ok) { $("#chatIn").value = ""; this.clearImage(); $("#chatStep").textContent = t("as.thinking"); }
  },
  // screenshots go to a model with a small context: 1280 px wide at most, and a small copy for the history
  attach(file) {
    if (!file || !file.type.startsWith("image/")) return;
    const fr = new FileReader();
    fr.onload = () => {
      const im = new Image();
      im.onload = () => {
        const shrink = (w, q) => {
          const k = Math.min(1, w / im.width), c = document.createElement("canvas");
          c.width = Math.round(im.width * k); c.height = Math.round(im.height * k);
          c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
          return c.toDataURL("image/jpeg", q);
        };
        this.image = shrink(1280, 0.9);
        this.thumb = shrink(360, 0.75);
        $("#chatImgBox").innerHTML = `<img src="${this.image}" alt="">`;
        $("#chatImg").classList.remove("hidden");
      };
      im.src = fr.result;
    };
    fr.readAsDataURL(file);
  },
  clearImage() { this.image = this.thumb = null; $("#chatImg").classList.add("hidden"); $("#chatImgBox").innerHTML = ""; },
  // ---- history
  async history() {
    const q = $("#histSearch").value.trim();
    const rows = q ? (await quiet("assistant_search", q))?.results || [] : (await quiet("assistant_list"))?.chats || [];
    const when = (iso) => iso ? new Date(iso).toLocaleString(LOCALE(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
    $("#histList").innerHTML = rows.length ? rows.map((c) => {
      const meta = [when(c.updated), c.count ? t("as.msgs", { n: fmt(c.count) }) : "", c.pending ? t("as.pending", { n: fmt(c.pending) }) : ""].filter(Boolean).join(" · ");
      return `<div class="hist-row${c.id === this.chatId ? " current" : ""}" data-id="${esc(c.id)}" data-title="${esc(c.title || "")}">
        <div class="grow" style="min-width:0"><div class="bold truncate">${esc(c.title || t("as.untitled"))}</div><div class="xs muted">${esc(meta)}</div>
        ${c.snippet ? `<div class="small text-2 truncate">${esc(c.snippet)}</div>` : ""}</div>
        <button class="btn ghost icon sm" data-act="rename" data-tip="${esc(t("as.rename"))}">${icon("pencil", "sm")}</button>
        <button class="btn ghost icon sm danger" data-act="delete" data-tip="${esc(t("as.delete"))}">${icon("trash-2", "sm")}</button></div>`;
    }).join("") : `<p class="small muted" style="padding:12px">${esc(t(q ? "as.noResults" : "as.noChats"))}</p>`;
  },
  async historyClick(e) {
    const row = e.target.closest(".hist-row");
    if (!row) return;
    const act = e.target.closest("[data-act]")?.dataset.act;
    if (act === "rename") { if (await this.rename(row.dataset.id, row.dataset.title)) this.history(); return; }
    if (act === "delete") { if (await this.remove(row.dataset.id, row.dataset.title)) this.history(); return; }
    const r = await call("assistant_open", row.dataset.id);
    if (!r?.ok) return;
    $("#chatLog").innerHTML = "";
    for (const m of r.display) this.msg(m.text || "", m.who, m.img || null);
    this.props(r.proposals || []);
    this.header(r.id, r.title);
    $("#dlgHistory").close();
  },
  async rename(id, current) {
    const v = await ask({ title: t("as.rename"), input: current || "", yes: t("common.save"), icon: "pencil" });
    if (!v || !v.trim()) return false;
    const r = await call("assistant_rename", id, v.trim());
    if (r?.ok && id === this.chatId) $("#chatTitle").textContent = v.trim();
    return !!r?.ok;
  },
  async remove(id, title) {
    const yes = await ask({ title: t("as.deleteTitle", { name: title || t("as.untitled") }), text: t("as.deleteText"), yes: t("as.delete"), danger: true });
    if (!yes) return false;
    const r = await call("assistant_delete", id);
    if (!r?.ok) return false;
    if (id === this.chatId) this.blank();
    toast(t("as.deleted"), "ok");
    return true;
  },
  // ---- proposals
  list: [],
  async refreshProps() {
    const r = await quiet("assistant_proposals");
    if (r) this.props(r.proposals || []);
  },
  props(list) {
    this.list = list;
    $("#asPropCount").textContent = list.filter((p) => p.status === "pending").length || "";
    if (!list.length) { $("#asProps").innerHTML = `<p class="small muted">${esc(t("as.noProps"))}</p>`; return; }
    $("#asProps").innerHTML = [...list].reverse().map((p) => this.card(p)).join("");
  },
  card(p) {
    const pending = p.status === "pending";
    const ed = pending ? ' contenteditable="true"' : "";
    let body = "";
    if (p.kind === "fix" || p.kind === "glossary") {
      body = `<div class="p-en" dir="ltr">${esc(p.english)}</div>${p.old ? `<div class="p-old">${esc(p.old)}</div>` : ""}<div class="p-new"${ed}>${esc(p.arabic)}</div>${p.reason ? `<div class="xs muted">${esc(p.reason)}</div>` : ""}`;
    } else if (p.kind === "replace") {
      body = `<div class="p-old">${esc(p.old_arabic)}</div><div class="p-new"${ed}>${esc(p.new_arabic)}</div><div class="xs muted">${esc(t("as.lines", { n: fmt(p.lines) }))}</div>`;
    } else if (p.kind === "note") {
      body = `<div class="p-new"${ed}>${esc(p.text)}</div><div class="xs muted">${esc(t("as.noteHint"))}</div>`;
    } else if (p.kind === "reapply") {
      body = `<div class="small">${esc(t("as.reapply"))}</div>`;
    } else if (p.kind === "tables") {
      const h = (n) => Number(n || 0).toString(16).toUpperCase();
      body = `${p.reason ? `<div class="small">${esc(p.reason)}</div>` : ""}
        ${p.table ? `<pre class="p-en mono" dir="ltr" style="max-height:120px;overflow:auto;margin:4px 0">${esc(p.table.slice(0, 600))}</pre>` : ""}
        ${p.free ? `<div class="xs" dir="ltr">${esc(t("tb.free"))}: <span class="mono">${esc(p.free)}</span></div>` : ""}
        ${(p.blocks || []).map((b) => `<div class="xs mono" dir="ltr">${esc(b.file)}${b.stream ? " · " + esc(b.stream.kind) + " @" + h(b.stream.offset) : ""} · ${h(b.start)}-${h(b.end)}${b.ptr ? ` · ${b.ptr.count} ptr` : ""}</div>`).join("")}
        ${(p.fonts || []).map((g) => `<div class="xs mono" dir="ltr">${esc(t("tb.font"))}: ${esc(g.file)} @${h(g.pix)} ${g.width}×${g.height} · ${g.cell_w}×${g.cell_h} · ${h(g.first)}</div>`).join("")}
        <div class="xs muted">${esc(t("as.tablesHint"))}</div>`;
    } else if (p.kind === "batch") {
      const who = [p.speaker && t("as.speaker", { s: p.speaker }), p.search && t("as.search", { s: p.search })].filter(Boolean).join(" · ");
      body = `<div class="small bold">${esc(p.instruction)}</div><div class="xs muted">${esc(t("as.lines", { n: fmt(p.lines) }))}${who ? " · " + esc(who) : ""}</div>
        <div class="p-batch">${p.items.map((it, i) => `<div class="p-brow${!pending && !it.accepted ? " off" : ""}" data-i="${i}">
          ${pending ? `<input type="checkbox" checked>` : icon(it.accepted ? "check" : "x", "sm")}
          <div class="grow" style="min-width:0"><div class="p-en" dir="ltr">${esc(it.english)}</div><div class="p-old">${esc(it.old)}</div><div class="p-new"${ed}>${esc(it.arabic)}</div></div></div>`).join("")}</div>`;
    }
    const foot = pending
      ? `<div class="row gap-2" style="margin-top:8px">${p.kind === "batch"
          ? `<button class="btn sm success" data-act="ok-batch">${icon("check", "sm")}<span>${esc(t("as.acceptSel"))}</span></button><button class="btn sm ghost" data-act="toggle">${esc(t("as.toggleAll"))}</button>`
          : `<button class="btn sm success" data-act="ok">${icon("check", "sm")}<span>${esc(t("as.accept"))}</span></button>`}
          <button class="btn sm ghost" data-act="no">${esc(t("as.reject"))}</button></div>`
      : `<div class="xs ${p.status === "accepted" ? "ok-text" : "muted"}" style="margin-top:6px">${esc(t(p.status === "accepted" ? "as.accepted" : "as.rejected"))}</div>`;
    return `<div class="p-card${pending ? "" : " done"}" data-id="${p.id}"><div class="p-kind">${icon(PROP_ICONS[p.kind] || "circle", "sm")}<span>#${p.id} · ${esc(t("as.kind." + p.kind))}</span></div>${body}${foot}</div>`;
  },
  async propClick(e) {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const card = btn.closest(".p-card");
    const p = this.list.find((x) => String(x.id) === card.dataset.id);
    const act = btn.dataset.act;
    if (act === "toggle") {
      const boxes = $$(".p-brow input", card), turnOn = boxes.some((b) => !b.checked);
      boxes.forEach((b) => (b.checked = turnOn));
      return;
    }
    let r;
    if (act === "no") r = await call("assistant_decide", p.id, false, null);
    else if (act === "ok") {
      const nw = card.querySelector(".p-new");
      r = await call("assistant_decide", p.id, true, nw ? nw.textContent : null);
      if (r?.ok) toast(t("as.applied"), "ok");
    } else if (act === "ok-batch") {
      const kept = $$(".p-brow", card).filter((row) => row.querySelector("input").checked)
        .map((row) => ({ english: p.items[+row.dataset.i].english, arabic: row.querySelector(".p-new").textContent.trim() }));
      if (!kept.length) return toast(t("as.pickOne"), "err");
      r = await call("assistant_decide", p.id, true, kept);
      if (r?.ok) toast(t("as.savedN", { n: fmt(kept.length) }), "ok");
    }
    this.refreshProps();
    this.loadNotes();  // an accepted note shows in the notes card
  },
  // ---- the project's notes
  async loadNotes() {
    const r = await quiet("game_notes");
    if (!r?.ok) return;
    this.notesLimit = r.limit; this.notesCtx = r.context;
    $("#notesText").value = r.text || "";
    this.notesCount();
  },
  notesCount() {
    const n = estimateTokens($("#notesText").value.trim());
    const b = $("#notesCount");
    b.textContent = t("as.tokens", { n: fmt(n), max: fmt(this.notesLimit) });
    b.className = "badge " + (n > this.notesLimit ? "err" : "neutral");
  },
};
