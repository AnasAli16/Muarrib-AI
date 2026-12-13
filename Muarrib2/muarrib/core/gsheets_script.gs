// مُعرّب (Muarrib): the link between this sheet and the translators' Muarrib.
// Paste this whole file in Extensions > Apps Script, then Deploy > New deployment > Web app
// (Execute as: Me, Who has access: Anyone). Only a request carrying this TOKEN is answered:
// share the link Muarrib shows with your team only.
const TOKEN = "__TOKEN__";
const SHEET = "Translations";
const HEADER = ["ID", "Source", "Translation", "Status", "Note", "Updated", "By"];

function sheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(SHEET);
  if (!sh) {
    sh = ss.getSheets().length === 1 && ss.getSheets()[0].getLastRow() === 0 ? ss.getSheets()[0] : ss.insertSheet(SHEET);
    sh.setName(SHEET);
    sh.getRange("A:G").setNumberFormat("@"); // text: dates and numbers stay as Muarrib wrote them
    sh.getRange(1, 1, 1, HEADER.length).setValues([HEADER]).setFontWeight("bold");
    sh.setFrozenRows(1);
    sh.setColumnWidths(2, 2, 380);
  }
  return sh;
}

function ensureRows_(sh, last) {
  const have = sh.getMaxRows();
  if (have < last) sh.insertRowsAfter(have, last - have);
}

function doPost(e) {
  let req;
  try { req = JSON.parse(e.postData.contents); } catch (err) { return out_({ ok: false, error: "bad request" }); }
  if (req.token !== TOKEN) return out_({ ok: false, error: "token" });
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sh = sheet_();
    const last = sh.getLastRow();
    if (req.action === "info") {
      return out_({ ok: true, name: ss.getName(), url: ss.getUrl(), rows: Math.max(0, last - 1), version: 1 });
    }
    if (req.action === "read") {
      const rows = last > 1 ? sh.getRange(2, 1, last - 1, HEADER.length).getDisplayValues() : [];
      return out_({ ok: true, rows: rows });
    }
    if (req.action === "update") { // [[row number, [7 values]], ...]
      const ups = req.rows || [];
      if (ups.length > 40 && last > 1) { // many: read once, change, write once
        const n = Math.max(last, ...ups.map((u) => u[0]));
        ensureRows_(sh, n);
        const range = sh.getRange(2, 1, n - 1, HEADER.length);
        const vals = range.getDisplayValues();
        ups.forEach((u) => { vals[u[0] - 2] = u[1]; });
        range.setValues(vals);
      } else {
        ups.forEach((u) => { ensureRows_(sh, u[0]); sh.getRange(u[0], 1, 1, HEADER.length).setValues([u[1]]); });
      }
      return out_({ ok: true });
    }
    if (req.action === "append") {
      const rows = req.rows || [];
      if (rows.length) {
        const start = Math.max(last, 1) + 1;
        ensureRows_(sh, start + rows.length - 1);
        sh.getRange(start, 1, rows.length, HEADER.length).setNumberFormat("@").setValues(rows);
      }
      return out_({ ok: true });
    }
    return out_({ ok: false, error: "unknown action" });
  } finally {
    lock.releaseLock();
  }
}

function doGet() {
  return out_({ ok: true, muarrib: 1 });
}

function out_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
