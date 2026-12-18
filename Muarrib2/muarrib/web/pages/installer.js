// Installer: one .exe players share. It finds the game, installs the translation, and uninstalls it,
// putting every original file back. It carries only Muarrib's files and, for game files Muarrib
// changed, the difference rather than the whole file.
"use strict";
Pages.installer = {
  init() {
    $("#inOutPick").onclick = async () => {
      const p = await quiet("pick_save", $("#inOut").value.split(/[\\/]/).pop());
      if (p) $("#inOut").value = p;
    };
    $("#btnBuild").onclick = () => {
      if (App.busy) return toast(t("status.busyNow"), "err");
      $("#inResult").classList.add("hidden");
      call("build_installer", $("#inTitle").value.trim(), $("#inAuthor").value.trim(), $("#inNotes").value.trim(), $("#inOut").value.trim(),
        $("#inVersion").value.trim(), $("#inCredits").value);
    };
    $("#inReveal").onclick = () => this.path && call("reveal", this.path);
    on("done:installer", (e) => {
      if (!e.ok) return;
      this.path = e.result?.path || "";
      $("#inPath").textContent = this.path;
      $("#inResult").classList.remove("hidden");
      toast(t("in.built"), "ok");
    });
  },
  async show() {
    const r = await quiet("installer_info");
    const box = $("#inInfo");
    const ready = r?.ok && (r.added || r.patched.length);
    $("#btnBuild").disabled = !ready;
    if (!r?.ok) { box.innerHTML = `<div class="alert err">${icon("circle-x")}<div>${esc(r?.error || "")}</div></div>`; return; }
    if (!ready) {
      box.innerHTML = `<div class="alert warn">${icon("triangle-alert")}<div class="grow">${esc(t("in.notApplied"))}</div>
        <button class="btn sm" onclick="go('apply')">${esc(t("page.apply.nav"))}</button></div>`;
      return;
    }
    const mb = Math.round((r.size_kb / 1024) * 10) / 10;
    box.innerHTML = `<div class="stats">
        <div class="stat"><div class="stat-n">${fmt(r.added)}</div><div class="xs muted">${esc(t("in.added"))}</div></div>
        <div class="stat"><div class="stat-n">${fmt(r.patched.length)}</div><div class="xs muted">${esc(t("in.patched"))}</div></div>
        <div class="stat"><div class="stat-n">${mb} MB</div><div class="xs muted">${esc(t("in.size"))}</div></div>
      </div>${r.patched.length ? `<div class="row wrap gap-2" style="margin-top:10px">${r.patched.map((n) => `<span class="badge neutral mono">${esc(n)}</span>`).join("")}</div>` : ""}
      ${r.template ? "" : `<div class="alert warn" style="margin-top:10px">${icon("triangle-alert")}<div>${esc(t("in.noTemplate"))}</div></div>`}`;
    if (!r.template) $("#btnBuild").disabled = true;
    if (!$("#inTitle").value) $("#inTitle").value = r.default_title;
    const sv = r.saved || {};
    if (!$("#inVersion").value && sv.version) $("#inVersion").value = sv.version;
    if (!$("#inCredits").value && sv.credits) $("#inCredits").value = sv.credits;
    if (!$("#inAuthor").value && sv.author) $("#inAuthor").value = sv.author;
    if (!$("#inOut").value) $("#inOut").value = r.default_out;
  },
};
