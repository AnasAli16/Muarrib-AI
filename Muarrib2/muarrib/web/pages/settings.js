// Settings: interface language and theme, the welcome again, translation options, this project's options.
"use strict";
Pages.settings = {
  init() {
    $("#setTabs").onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      $$("#setTabs button").forEach((x) => x.classList.toggle("active", x === b));
      $$("[data-tabpage]").forEach((p) => p.classList.toggle("hidden", p.dataset.tabpage !== b.dataset.tab));
    };
    $("#setLang").onclick = (e) => { const b = e.target.closest("button"); if (b) setLang(b.dataset.v); };
    $("#setTheme").onclick = (e) => { const b = e.target.closest("button"); if (b) setTheme(b.dataset.v); };
    $("#setWelcome").onclick = () => welcomeShow(1);
    $("#setDialect").onchange = (e) => call("save_settings", { dialect: e.target.value });
    $("#setTashkeel").onchange = (e) => call("save_settings", { tashkeel: e.target.value });
    $("#setContext").onclick = (e) => {
      const on = !e.currentTarget.classList.contains("on");
      e.currentTarget.classList.toggle("on", on);
      call("save_settings", { context: on });
    };
    $("#setGender").onchange = (e) => call("set_player_gender", e.target.value);
  },
  async show() {
    $$("#setLang button").forEach((b) => b.classList.toggle("active", b.dataset.v === lang()));
    $$("#setTheme button").forEach((b) => b.classList.toggle("active", b.dataset.v === (UI.theme || "system")));
    const s = (await quiet("state")) || {};
    App.S = s;
    const st = s.settings || {};
    const opts = (sel, map, val) => {
      sel.innerHTML = Object.entries(map || {}).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
      sel.value = val ?? "";
    };
    opts($("#setDialect"), s.dialects, st.dialect || "msa");
    opts($("#setTashkeel"), s.tashkeel, st.tashkeel || "keep");
    $("#setContext").classList.toggle("on", st.context !== false);
    opts($("#setGender"), { "": t("settings.genderNone"), ...(s.player_genders || {}) }, s.game?.player_gender || "");
    $("#setGender").disabled = !s.game;
  },
};
