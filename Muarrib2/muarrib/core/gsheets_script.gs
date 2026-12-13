// مُعرّب (Muarrib): the link between this sheet and the translators' Muarrib.
// Paste this whole file in Extensions > Apps Script, then Deploy > New deployment > Web app
// (Execute as: Me, Who has access: Anyone). Only a request carrying this TOKEN is answered:
// share the link Muarrib shows with your team only.
const TOKEN = "__TOKEN__";
const SHEET = "Translations";
const HEADER = ["ID", "Source", "Translation", "Status", "Note", "Updated", "By"];
const VERSION = 2;
const CLAIMS = "Claims";
const CLAIM_HEADER = ["ID", "Name", "From", "To", "Color", "Locked", "Updated"];

// Reserved line ranges: who works on which lines (Muarrib shows their name and color on them)
function claimsSheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(CLAIMS);
  if (!sh) {
    sh = ss.insertSheet(CLAIMS);
    sh.getRange("A:G").setNumberFormat("@");
    sh.getRange(1, 1, 1, CLAIM_HEADER.length).setValues([CLAIM_HEADER]).setFontWeight("bold");
    sh.setFrozenRows(1);
  }
  return sh;
}

function readClaims_() {
  const sh = claimsSheet_();
  const n = sh.getLastRow();
  if (n < 2) return [];
  return sh.getRange(2, 1, n - 1, CLAIM_HEADER.length).getDisplayValues()
    .filter((r) => r[0])
    .map((r) => ({ id: r[0], name: r[1], from: +r[2], to: +r[3], color: r[4], locked: r[5] === "yes", updated: r[6] }));
}

function writeClaims_(list) {
  const sh = claimsSheet_();
  const n = sh.getLastRow();
  if (n > 1) sh.getRange(2, 1, n - 1, CLAIM_HEADER.length).clearContent();
  if (list.length) {
    sh.getRange(2, 1, list.length, CLAIM_HEADER.length).setNumberFormat("@").setValues(
      list.map((c) => [c.id, c.name, String(c.from), String(c.to), c.color || "", c.locked ? "yes" : "", c.updated || ""]));
  }
}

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
      return out_({ ok: true, name: ss.getName(), url: ss.getUrl(), rows: Math.max(0, last - 1), version: VERSION });
    }
    if (req.action === "read") {
      const rows = last > 1 ? sh.getRange(2, 1, last - 1, HEADER.length).getDisplayValues() : [];
      return out_({ ok: true, rows: rows, claims: readClaims_(), version: VERSION });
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
    if (req.action === "claims") {
      return out_({ ok: true, claims: readClaims_() });
    }
    if (req.action === "claim_put") { // add or change one range; refused if it overlaps someone else's
      const c = req.claim;
      const list = readClaims_();
      const clash = list.find((o) => o.id !== c.id && o.from <= c.to && c.from <= o.to); // a line is reserved once
      if (clash) return out_({ ok: false, error: "overlap", claim: clash, claims: list });
      const i = list.findIndex((o) => o.id === c.id);
      if (i >= 0) list[i] = c; else list.push(c);
      list.sort((a, b) => a.from - b.from);
      writeClaims_(list);
      return out_({ ok: true, claims: list });
    }
    if (req.action === "claim_del") {
      const list = readClaims_().filter((o) => o.id !== req.id);
      writeClaims_(list);
      return out_({ ok: true, claims: list });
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
