"""Importing and exporting a project's translations as files other tools and people use.

    read(path, fmt=None) -> Table(columns, records)     records: one dict per row, by column name
    guess_mapping(columns) -> {"src": col, "ar": col, "status": col, "note": col, "key": col}
    rows(table, mapping) -> [{"src", "ar", "status", "note", "key"}]
    write(path, rows, fmt=None, columns=("key", "src", "ar", "status", "note"), src_lang="en", tgt_lang="ar")
    plan_import(rows, current, mode) -> (writes, statuses, notes, stats)     (no files, no database)

Formats: xlsx, csv, tsv, json (a list of objects or {source: translation}), po/pot, xliff (1.2) /
xliff2 (2.0), tmx, srt, vtt (the text only; timings kept in "key").
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from . import pofile

FORMATS = ("xlsx", "csv", "tsv", "json", "po", "xliff", "xliff2", "tmx", "srt", "vtt")
EXT = {".xlsx": "xlsx", ".xlsm": "xlsx", ".csv": "csv", ".tsv": "tsv", ".tab": "tsv", ".txt": "tsv",
       ".json": "json", ".po": "po", ".pot": "po", ".xliff": "xliff", ".xlf": "xliff", ".tmx": "tmx",
       ".srt": "srt", ".vtt": "vtt"}
STATUSES = ("untranslated", "translated", "reviewed", "copied", "needs_review")
FIELDS = ("key", "src", "ar", "status", "note")
HEADERS = {"key": "ID", "src": "Source", "ar": "Translation", "status": "Status", "note": "Note"}

# Column names other tools use, lower case (what guess_mapping looks for)
ALIASES = {
    "src": ("source", "src", "original", "original_text", "english", "en", "en-us", "en_us", "text", "msgid",
            "source text", "string", "النص الأصلي", "الأصل", "المصدر"),
    "ar": ("translation", "target", "translated", "translated_text", "arabic", "ar", "ar-sa", "msgstr",
           "target text", "الترجمة", "العربية"),
    "status": ("status", "state", "الحالة"),
    "note": ("note", "notes", "comment", "comments", "context", "ملاحظة", "ملاحظات"),
    "key": ("id", "key", "name", "msgctxt", "string id", "identifier", "المعرف", "المفتاح"),
}
STATUS_ALIASES = {
    "reviewed": "reviewed", "final": "reviewed", "approved": "reviewed", "signed-off": "reviewed", "مدقق": "reviewed",
    "translated": "translated", "مترجم": "translated",
    "needs_review": "needs_review", "needs-review": "needs_review", "fuzzy": "needs_review",
    "needs-review-translation": "needs_review", "needs-translation": "untranslated", "يحتاج مراجعة": "needs_review",
    "untranslated": "untranslated", "new": "untranslated", "initial": "untranslated", "غير مترجم": "untranslated",
    "copied": "copied", "منسوخ": "copied",
}


@dataclass
class Table:
    columns: list[str]
    records: list[dict] = field(default_factory=list)
    fmt: str = ""


def detect_format(path: str | Path) -> str:
    fmt = EXT.get(Path(path).suffix.lower())
    if not fmt:
        raise ValueError(f"صيغة غير معروفة: {Path(path).suffix}")
    if fmt == "xliff":
        head = Path(path).read_bytes()[:600].decode("utf-8", "ignore")
        if 'version="2' in head or "xliff:document:2" in head:
            return "xliff2"
    return fmt


def norm_status(v) -> str:
    s = str(v or "").strip().lower()
    return STATUS_ALIASES.get(s, s if s in STATUSES else "")


def decode(data: bytes) -> str:
    """Text whose encoding is not said: BOMs, UTF-8, then the Arabic Windows code page."""
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(bom):
            return data.decode(enc)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1256")
        except UnicodeDecodeError:
            return data.decode("latin-1")


# ---------------------------------------------------------------------------------------------- reading
def read(path: str | Path, fmt: str | None = None) -> Table:
    path = Path(path)
    fmt = fmt or detect_format(path)
    t = {"xlsx": _read_xlsx, "csv": _read_csv, "tsv": _read_csv, "json": _read_json, "po": _read_po,
         "xliff": _read_xliff, "xliff2": _read_xliff, "tmx": _read_tmx, "srt": _read_subs, "vtt": _read_subs}[fmt](path)
    t.fmt = fmt
    return t


def _table(header: list, body: list[list]) -> Table:
    cols, seen = [], {}
    for i, h in enumerate(header):
        name = str(h).strip() if h not in (None, "") else f"Column {i + 1}"
        if name in seen:  # two columns with one name: number the second
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        cols.append(name)
    recs = []
    for r in body:
        if not any(c not in (None, "") for c in r):
            continue
        recs.append({c: ("" if i >= len(r) or r[i] is None else str(r[i])) for i, c in enumerate(cols)})
    return Table(cols, recs)


def _read_xlsx(path: Path) -> Table:
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()
    if not rows:
        return Table([])
    return _table(rows[0], rows[1:])


def _read_csv(path: Path) -> Table:
    text = decode(path.read_bytes())
    sample = text[:20000]
    if path.suffix.lower() in (".tsv", ".tab"):
        delim = "\t"
    else:
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delim = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    if not rows:
        return Table([])
    return _table(rows[0], rows[1:])


def _read_json(path: Path) -> Table:
    data = json.loads(decode(path.read_bytes()))
    if isinstance(data, dict):
        if all(isinstance(v, str) or v is None for v in data.values()):
            return Table(["Source", "Translation"], [{"Source": k, "Translation": v or ""} for k, v in data.items()])
        for v in data.values():  # {"items": [...]}
            if isinstance(v, list):
                data = v
                break
    if not isinstance(data, list):
        raise ValueError("ملف JSON غير مفهوم: يُقبل قائمة كائنات أو {النص: الترجمة}")
    cols: list[str] = []
    for o in data:
        if isinstance(o, dict):
            cols += [k for k in o if k not in cols]
    recs = [{c: ("" if o.get(c) is None else str(o.get(c))) for c in cols} for o in data if isinstance(o, dict)]
    return Table(cols, recs)


def _read_po(path: Path) -> Table:
    _, entries = pofile.parse_po(decode(path.read_bytes()))
    cols = ["ID", "Source", "Translation", "Status", "Note"]
    recs = []
    for e in entries:
        if e.obsolete or not e.msgid:
            continue
        note = "\n".join(c[2:].strip() for c in e.comments if c.startswith(("# ", "#.")))
        st = "needs_review" if "fuzzy" in e.flags else ("translated" if e.translated else "untranslated")
        recs.append({"ID": e.ctx or "", "Source": e.msgid, "Translation": e.msgstr[0] if e.msgstr else "",
                     "Status": st, "Note": note})
    return Table(cols, recs)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el) -> str:
    return "".join(el.itertext()) if el is not None else ""


def _child(el, name):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


XLIFF12_STATE = {"final": "reviewed", "signed-off": "reviewed", "translated": "translated",
                 "needs-review-translation": "needs_review", "needs-translation": "untranslated", "new": "untranslated"}
XLIFF2_STATE = {"final": "reviewed", "reviewed": "reviewed", "translated": "translated", "initial": "untranslated"}


def _read_xliff(path: Path) -> Table:
    root = ET.fromstring(path.read_bytes())
    cols = ["ID", "Source", "Translation", "Status", "Note"]
    recs = []
    for el in root.iter():
        name = _local(el.tag)
        if name == "trans-unit":  # 1.2
            tgt = _child(el, "target")
            st = XLIFF12_STATE.get((tgt.get("state") if tgt is not None else "") or "", "")
            if el.get("approved") == "yes":
                st = "reviewed"
            note = "\n".join(_text(n) for n in el if _local(n.tag) == "note")
            recs.append({"ID": el.get("id", ""), "Source": _text(_child(el, "source")), "Translation": _text(tgt),
                         "Status": st, "Note": note})
        elif name == "unit":  # 2.0
            notes = _child(el, "notes")
            note = "\n".join(_text(n) for n in notes) if notes is not None else ""
            for seg in el:
                if _local(seg.tag) != "segment":
                    continue
                recs.append({"ID": el.get("id", ""), "Source": _text(_child(seg, "source")),
                             "Translation": _text(_child(seg, "target")),
                             "Status": XLIFF2_STATE.get(seg.get("state", ""), ""), "Note": note})
    return Table(cols, recs)


def _read_tmx(path: Path) -> Table:
    root = ET.fromstring(path.read_bytes())
    header = next((e for e in root.iter() if _local(e.tag) == "header"), None)
    src_lang = (header.get("srclang") if header is not None else "") or ""
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    recs = []
    for tu in root.iter():
        if _local(tu.tag) != "tu":
            continue
        segs = [((tuv.get(xml_lang) or tuv.get("lang") or ""), _text(_child(tuv, "seg")))
                for tuv in tu if _local(tuv.tag) == "tuv"]
        if not segs:
            continue
        pre = src_lang.lower()[:2]
        si = next((i for i, (lg, _) in enumerate(segs) if pre and lg.lower().startswith(pre)), 0)
        src = segs[si][1]
        tgt = next((t for i, (lg, t) in enumerate(segs) if i != si and lg.lower()[:2] != segs[si][0].lower()[:2]), "")
        note = "\n".join(_text(n) for n in tu if _local(n.tag) == "note")
        recs.append({"ID": tu.get("tuid", ""), "Source": src, "Translation": tgt, "Status": "", "Note": note})
    return Table(["ID", "Source", "Translation", "Status", "Note"], recs)


_TIME = re.compile(r"^\s*(\d[\d:.,]*\s*-->\s*\d[\d:.,]*.*)$")


def _read_subs(path: Path) -> Table:
    """Subtitles: each cue's text (lines joined with \\n); its number and timing go into ID."""
    text = decode(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    recs = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.split("\n")
        if lines and lines[0].startswith("WEBVTT"):
            continue
        i = next((k for k, ln in enumerate(lines) if _TIME.match(ln)), None)
        if i is None:
            continue
        key = "\n".join(lines[:i + 1]).strip()
        recs.append({"ID": key, "Source": "\n".join(lines[i + 1:]), "Translation": "", "Status": "", "Note": ""})
    return Table(["ID", "Source", "Translation", "Status", "Note"], recs)


# ---------------------------------------------------------------------------------------------- mapping
def guess_mapping(columns: list[str]) -> dict:
    """Which column is the source, the translation, the status, the note and the ID (by name)."""
    low = {c: c.strip().lower() for c in columns}
    out: dict = {}
    for f in ("src", "ar", "status", "note", "key"):
        for c in columns:
            if c not in out.values() and low[c] in ALIASES[f]:
                out[f] = c
                break
    rest = [c for c in columns if c not in out.values()]
    if "src" not in out and rest:  # no names: the first free column is the source, the next the translation
        out["src"] = rest.pop(0)
    if "ar" not in out and rest:
        out["ar"] = rest.pop(0)
    return out


def rows(table: Table, mapping: dict) -> list[dict]:
    out = []
    for r in table.records:
        row = {f: (r.get(mapping[f], "") if mapping.get(f) else "") for f in FIELDS}
        row["status"] = norm_status(row["status"])
        if row["src"].strip():
            out.append(row)
    return out


# ---------------------------------------------------------------------------------------------- writing
def write(path: str | Path, data: list[dict], fmt: str | None = None, columns=FIELDS,
          src_lang: str = "en", tgt_lang: str = "ar") -> None:
    path = Path(path)
    fmt = fmt or EXT.get(path.suffix.lower()) or "xlsx"
    columns = [c for c in columns if c in FIELDS] or list(FIELDS)
    data = [{f: ("" if r.get(f) is None else str(r.get(f))) for f in FIELDS} for r in data]
    if fmt == "xlsx":
        _write_xlsx(path, data, columns)
    elif fmt in ("csv", "tsv"):
        buf = io.StringIO(newline="")
        w = csv.writer(buf, delimiter="," if fmt == "csv" else "\t", lineterminator="\r\n")
        w.writerow([HEADERS[c] for c in columns])
        w.writerows([[r[c] for c in columns] for r in data])
        path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")  # BOM: Excel opens Arabic right
    elif fmt == "json":
        path.write_text(json.dumps([{HEADERS[c]: r[c] for c in columns} for r in data], ensure_ascii=False, indent=2),
                        encoding="utf-8")
    elif fmt == "po":
        entries = []
        for r in data:
            e = pofile.Entry(msgid=r["src"], msgstr=[r["ar"]], ctx=r["key"] or None)
            if r["status"] == "needs_review":
                e.flags.add("fuzzy")
            if r["note"]:
                e.comments = ["# " + ln for ln in r["note"].splitlines()]
            entries.append(e)
        header = f"Content-Type: text/plain; charset=UTF-8\nLanguage: {tgt_lang}\nX-Generator: Muarrib\n"
        path.write_text(pofile.write_po(header, entries), encoding="utf-8")
    elif fmt == "xliff":
        path.write_text(_xliff12(data, src_lang, tgt_lang), encoding="utf-8")
    elif fmt == "xliff2":
        path.write_text(_xliff20(data, src_lang, tgt_lang), encoding="utf-8")
    elif fmt == "tmx":
        path.write_text(_tmx(data, src_lang, tgt_lang), encoding="utf-8")
    elif fmt in ("srt", "vtt"):
        path.write_text(_subs(data, fmt), encoding="utf-8")
    else:
        raise ValueError(f"صيغة غير معروفة: {fmt}")


def _write_xlsx(path: Path, data: list[dict], columns: list[str]) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Translations"
    ws.append([HEADERS[c] for c in columns])
    for r in data:
        ws.append([r[c] for c in columns])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    widths = {"key": 18, "src": 60, "ar": 60, "status": 14, "note": 30}
    for i, c in enumerate(columns):
        letter = ws.cell(row=1, column=i + 1).column_letter
        ws.column_dimensions[letter].width = widths[c]
        if c in ("src", "ar", "note"):
            rtl = c == "ar"
            for cell in ws[letter][1:]:
                cell.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right" if rtl else "left",
                                           readingOrder=2 if rtl else 1)
    wb.save(path)


_ST12 = {"reviewed": "final", "translated": "translated", "needs_review": "needs-review-translation",
         "copied": "translated", "untranslated": "new"}
_ST20 = {"reviewed": "reviewed", "translated": "translated", "needs_review": "translated", "copied": "translated",
         "untranslated": "initial"}


def _ids(data):
    used, out = set(), []
    for i, r in enumerate(data, 1):
        k = r["key"] or str(i)
        while k in used:
            k += "_"
        used.add(k)
        out.append(k)
    return out


def _xliff12(data, sl, tl) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<xliff version="1.2" xmlns="urn:oasis:names:tc:xliff:document:1.2">',
           f'  <file original="muarrib" source-language={quoteattr(sl)} target-language={quoteattr(tl)} datatype="plaintext">',
           "    <body>"]
    for k, r in zip(_ids(data), data):
        state = _ST12.get(r["status"] or ("translated" if r["ar"] else "untranslated"), "translated")
        out.append(f'      <trans-unit id={quoteattr(k)} xml:space="preserve">')
        out.append(f"        <source>{escape(r['src'])}</source>")
        out.append(f'        <target state="{state}">{escape(r["ar"])}</target>')
        if r["note"]:
            out.append(f"        <note>{escape(r['note'])}</note>")
        out.append("      </trans-unit>")
    out += ["    </body>", "  </file>", "</xliff>", ""]
    return "\n".join(out)


def _xliff20(data, sl, tl) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<xliff version="2.0" xmlns="urn:oasis:names:tc:xliff:document:2.0" srcLang={quoteattr(sl)} trgLang={quoteattr(tl)}>',
           '  <file id="muarrib">']
    for k, r in zip(_ids(data), data):
        state = _ST20.get(r["status"] or ("translated" if r["ar"] else "untranslated"), "translated")
        out.append(f"    <unit id={quoteattr(k)}>")
        if r["note"]:
            out.append(f"      <notes><note>{escape(r['note'])}</note></notes>")
        out.append(f'      <segment state="{state}">')
        out.append(f'        <source xml:space="preserve">{escape(r["src"])}</source>')
        out.append(f'        <target xml:space="preserve">{escape(r["ar"])}</target>')
        out.append("      </segment>")
        out.append("    </unit>")
    out += ["  </file>", "</xliff>", ""]
    return "\n".join(out)


def _tmx(data, sl, tl) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<tmx version="1.4">',
           f'  <header creationtool="Muarrib" creationtoolversion="2" datatype="plaintext" segtype="sentence" '
           f'adminlang="en" srclang={quoteattr(sl)} o-tmf="muarrib"/>', "  <body>"]
    for k, r in zip(_ids(data), data):
        if not r["ar"]:
            continue
        out.append(f"    <tu tuid={quoteattr(k)}>")
        if r["note"]:
            out.append(f"      <note>{escape(r['note'])}</note>")
        out.append(f'      <tuv xml:lang={quoteattr(sl)}><seg>{escape(r["src"])}</seg></tuv>')
        out.append(f'      <tuv xml:lang={quoteattr(tl)}><seg>{escape(r["ar"])}</seg></tuv>')
        out.append("    </tu>")
    out += ["  </body>", "</tmx>", ""]
    return "\n".join(out)


def _subs(data, fmt) -> str:
    out = ["WEBVTT", ""] if fmt == "vtt" else []
    n = 0
    for r in data:
        n += 1
        key = r["key"].strip()
        if not _TIME.search(key.splitlines()[-1] if key else ""):  # a line that didn't come from subtitles
            s = (n - 1) * 3
            sep = "," if fmt == "srt" else "."
            key = f"{n}\n{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}{sep}000 --> " \
                  f"{(s + 3) // 3600:02}:{(s + 3) // 60 % 60:02}:{(s + 3) % 60:02}{sep}000"
        out += [key, r["ar"] or r["src"], ""]
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------- merging
MODES = ("replace_all", "empty_only", "keep_reviewed")


def plan_import(data: list[dict], current: dict, mode: str = "keep_reviewed", add_new: bool = False):
    """What an import would change. current: {source: (translation, status)} of the project.
    Modes: replace_all (every translation, reviewed too), empty_only (only lines without one),
    keep_reviewed (all but reviewed lines). Returns (writes {src: ar}, statuses {src: status},
    notes {src: note}, new [src], stats)."""
    if mode not in MODES:
        raise ValueError(mode)
    writes, statuses, notes, new = {}, {}, {}, []
    stats = {"rows": len(data), "matched": 0, "new": 0, "same": 0, "different": 0, "reviewed_hit": 0,
             "empty": 0, "write": 0, "kept": 0}
    seen = set()
    for r in data:
        src = r["src"]
        if src in seen:
            continue
        seen.add(src)
        ar = r.get("ar") or ""
        # a status the file gives that its own translation contradicts (often the file was exported
        # before it was translated): the status follows the text instead
        st_in = r.get("status") or ""
        if st_in in ("untranslated", "copied"):
            st_in = ""
        if src not in current:
            stats["new"] += 1
            if not add_new:
                continue
            new.append(src)
            cur_ar, cur_st = "", "untranslated"
        else:
            stats["matched"] += 1
            cur_ar, cur_st = current[src]
            cur_ar = cur_ar or ""
        if r.get("note"):
            notes[src] = r["note"]
        if not ar.strip():
            stats["empty"] += 1
            continue
        if ar == cur_ar:
            stats["same"] += 1
            if st_in and st_in != cur_st:
                statuses[src] = st_in
            continue
        if cur_ar.strip():
            stats["different"] += 1
            if cur_st == "reviewed":
                stats["reviewed_hit"] += 1
        skip = (mode == "empty_only" and cur_ar.strip()) or (mode == "keep_reviewed" and cur_st == "reviewed")
        if skip:
            stats["kept"] += 1
            continue
        writes[src] = ar
        if st_in:
            statuses[src] = st_in
        stats["write"] += 1
    return writes, statuses, notes, new, stats


def write_table(path: str | Path, rows: list[dict], fmt: str | None = None) -> None:
    """Any table (column names from the first row) as xlsx, csv/tsv or json: for lists that aren't
    translations, like the project's terms."""
    path = Path(path)
    fmt = fmt or EXT.get(path.suffix.lower()) or "xlsx"
    cols = list(rows[0].keys()) if rows else []
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        ws = wb.active
        ws.append(cols)
        for r in rows:
            ws.append([r.get(c, "") for c in cols])
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "A2"
        wb.save(path)
    elif fmt in ("csv", "tsv"):
        buf = io.StringIO(newline="")
        w = csv.writer(buf, delimiter="," if fmt == "csv" else "\t", lineterminator="\r\n")
        w.writerow(cols)
        w.writerows([[r.get(c, "") for c in cols] for r in rows])
        path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
    elif fmt == "json":
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        raise ValueError(f"صيغة غير مدعومة للجدول: {fmt}")
