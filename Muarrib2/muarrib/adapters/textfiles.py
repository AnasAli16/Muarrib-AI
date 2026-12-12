"""General text files: JSON, CSV/TSV, gettext PO, and key=value (ini/txt/lang/properties).

Works for any engine whose text ends up in a readable file (often after extraction with an
engine-specific tool). Output is written next to the original as <name>.ar<ext>, or over the
original with a .bak backup when in_place is set.
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
from pathlib import Path

from ..core import arabic
from ..core.translator import Translator

SUPPORTED = {".json", ".csv", ".tsv", ".po", ".ini", ".txt", ".lang", ".properties", ".cfg", ".xml"}
BAK = ".muarrib.bak"
_KV_RE = re.compile(r"^(\s*[^#;=\s][^=]*?\s*=\s*)(.*?)(\s*)$")


# ---------------------------------------------------------------- per-format extract/apply
def _json_slots(obj, slots, key_filter):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str):
                if not key_filter or re.search(key_filter, str(k)):
                    slots.append((obj, k))
            else:
                _json_slots(v, slots, key_filter)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, str):
                if not key_filter:
                    slots.append((obj, i))
            else:
                _json_slots(v, slots, key_filter)


def _do_json(text, tr_fn, opts):
    data = json.loads(text)
    slots = []
    _json_slots(data, slots, opts.get("key_filter"))
    tr = tr_fn([c[k] for c, k in slots])
    for c, k in slots:
        if c[k] in tr:
            c[k] = tr[c[k]]
    return json.dumps(data, ensure_ascii=False, indent=2)


def _do_csv(text, tr_fn, opts, delim=","):
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        return text
    header = rows[0]
    col = opts.get("column")
    if col is None:
        # Default: the column named like English text, else the last column
        names = [h.strip().lower() for h in header]
        col = next((i for i, n in enumerate(names) if n in ("en", "english", "en-us", "text", "source")),
                   len(header) - 1)
    elif isinstance(col, str):
        col = header.index(col)
    body = rows[1:]
    tr = tr_fn([r[col] for r in body if len(r) > col])
    for r in body:
        if len(r) > col and r[col] in tr:
            r[col] = tr[r[col]]
    out = io.StringIO()
    csv.writer(out, delimiter=delim, lineterminator="\n").writerows([header, *body])
    return out.getvalue()


def _po_unquote(lines):
    return "".join(json.loads(l) for l in lines)


def _do_po(text, tr_fn, opts):
    # Parse simple msgid/msgstr blocks; translate msgid into msgstr
    blocks = re.split(r"\n\s*\n", text)
    parsed = []
    for b in blocks:
        m = re.search(r'msgid\s+((?:".*"\s*)+)msgstr\s+((?:".*"\s*)+)', b)
        parsed.append((b, _po_unquote(re.findall(r'".*"', m.group(1))) if m else None, m))
    tr = tr_fn([mid for _, mid, _ in parsed if mid])
    out = []
    for b, mid, m in parsed:
        if mid and mid in tr:
            new = 'msgstr ' + json.dumps(tr[mid], ensure_ascii=False)
            b = b[:m.start(2) - len("msgstr ")] + new + "\n" + b[m.end(2):]
            b = re.sub(r"\n\n$", "\n", b)
        out.append(b.rstrip("\n"))
    return "\n\n".join(out) + "\n"


def _do_kv(text, tr_fn, opts):
    lines = text.splitlines(keepends=False)
    matches = [(_KV_RE.match(l) if not l.lstrip().startswith(("[", "#", ";", "//")) else None) for l in lines]
    tr = tr_fn([m.group(2) for m in matches if m])
    out = []
    for l, m in zip(lines, matches):
        if m and m.group(2) in tr:
            l = m.group(1) + tr[m.group(2)] + m.group(3)
        out.append(l)
    return "\n".join(out) + "\n"


_XML_TEXT = re.compile(r">([^<>]+)<")


def _do_xml(text, tr_fn, opts):
    """Text between tags only (attributes and markup stay byte for byte)."""
    import html
    items = []
    for m in _XML_TEXT.finditer(text):
        v = m.group(1)
        if v.strip() and not text[:m.start()].rstrip().endswith("<!--"):
            items.append(html.unescape(v.strip()))
    tr = tr_fn(items)

    def sub(m):
        v = m.group(1)
        key = html.unescape(v.strip())
        if not v.strip() or key not in tr:
            return m.group(0)
        lead = v[:len(v) - len(v.lstrip())]
        trail = v[len(v.rstrip()):]
        return ">" + lead + html.escape(tr[key], quote=False) + trail + "<"
    return _XML_TEXT.sub(sub, text)


# ---------------------------------------------------------------- driver
def _read(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"


def _process(text: str, ext: str, tr_fn, opts: dict) -> str:
    if ext == ".json":
        return _do_json(text, tr_fn, opts)
    if ext in (".csv", ".tsv"):
        return _do_csv(text, tr_fn, opts, "\t" if ext == ".tsv" else ",")
    if ext == ".po":
        return _do_po(text, tr_fn, opts)
    if ext == ".xml":
        return _do_xml(text, tr_fn, opts)
    return _do_kv(text, tr_fn, opts)


def extract(path: Path, opts: dict | None = None) -> list[str]:
    """The file's translatable strings, in order, without changing anything."""
    text, _ = _read(Path(path))
    found: list[str] = []

    def rec(items):
        found.extend(items)
        return {}
    _process(text.replace("\r\n", "\n"), Path(path).suffix.lower(), rec, opts or {})
    return [t for t in found if isinstance(t, str) and t.strip()]


def count(path: Path) -> tuple[int, int]:
    """(strings, of which look like player text) for the file list of an unknown game."""
    from ..core.textfilter import classify
    try:
        items = extract(path)
    except Exception:  # noqa: BLE001 - not a file of this format after all
        return 0, 0
    return len(items), sum(1 for t in items if classify(t) != "code")


def apply(path: Path, translations: dict[str, str], mode: str = "none", log=print) -> bool:
    """Write the file's Arabic version over it, keeping the original as <file>.muarrib.bak (once).
    Always reads the original, so applying twice gives the same file."""
    path = Path(path)
    bak = path.with_name(path.name + BAK)
    src = bak if bak.exists() else path
    text, enc = _read(src)
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")

    def tr_fn(items):
        return {k: arabic.prepare(translations[k], mode) for k in items
                if translations.get(k) and translations[k] != k}
    out = _process(text, path.suffix.lower(), tr_fn, {})
    if out == text and not bak.exists():
        return False
    if not bak.exists():
        shutil.copy2(path, bak)
    path.write_text(out, encoding="utf-16" if enc == "utf-16" else "utf-8", newline=newline)
    log(f"كُتب: {path.name}")
    return True


def restore(path: Path) -> bool:
    path = Path(path)
    bak = path.with_name(path.name + BAK)
    if bak.exists():
        shutil.move(str(bak), str(path))
        return True
    return False


def translate_file(path: Path, translator: Translator, mode: str = "none", in_place: bool = False,
                   opts: dict | None = None, log=print, progress=None, should_stop=None) -> Path:
    opts = opts or {}
    text, enc = _read(path)
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")
    ext = path.suffix.lower()

    def tr_fn(items):
        got = translator.translate_all(items, progress, should_stop)
        return {k: arabic.prepare(v, mode) for k, v in got.items()}

    out = _process(text, ext, tr_fn, opts)

    if in_place:
        bak = path.with_suffix(path.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(path, bak)
        dst = path
    else:
        dst = path.with_name(f"{path.stem}.ar{path.suffix}")
    # Arabic needs a Unicode encoding even if the source was a legacy code page
    dst.write_text(out, encoding="utf-16" if enc == "utf-16" else "utf-8", newline=newline)
    log(f"تم: {dst}")
    return dst


def scan(root: Path, limit: int = 500) -> list[Path]:
    """Find candidate text files inside a game folder (skipping huge/engine files)."""
    found = []
    for p in root.rglob("*"):
        if p.suffix.lower() in SUPPORTED and p.is_file() and p.stat().st_size < 50_000_000:
            low = str(p).lower()
            if p.name.endswith(BAK) or any(s in low for s in ("bepinex", "\\mono\\", "steam_", "unins", "crash")):
                continue
            found.append(p)
            if len(found) >= limit:
                break
    return found
