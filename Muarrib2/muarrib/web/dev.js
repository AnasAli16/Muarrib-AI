// Development only (index.html?dev, served by `python -m muarrib.devserver`): the page talks to the
// real Service over HTTP instead of pywebview. Never active in the app.
"use strict";
(function () {
  if (!/[?&]dev\b/.test(location.search)) return;
  const api = new Proxy({}, {
    get: (_, name) => async (...args) => {
      const r = await fetch("/api/" + String(name), { method: "POST", body: JSON.stringify(args) });
      return r.json();
    },
  });
  window.pywebview = { api };
  async function pump() {
    for (;;) {
      try {
        const batch = await (await fetch("/events")).json();
        if (batch.length && window.muarribEvents) window.muarribEvents(batch);
      } catch { await new Promise((r) => setTimeout(r, 2000)); }
    }
  }
  window.addEventListener("load", () => {
    window.dispatchEvent(new Event("pywebviewready"));
    pump();
  });
})();
