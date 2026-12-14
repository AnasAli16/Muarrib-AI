"""Read and write gettext catalogs: .po/.pot text files and compiled .mo files.

An entry is identified by (context, msgid); a plural entry has msgid_plural and several msgstr.
Only what a translator needs is kept: comments and references of a .po are carried through when
writing it back from a template.
"""
from __future__ import annotations

import ast
import re
import struct
from dataclasses import dataclass, field


@dataclass
class Entry:
    msgid: str
    msgstr: list[str] = field(default_factory=lambda: [""])
    ctx: str | None = None
    plural: str | None = None
    flags: set[str] = field(default_factory=set)
    comments: list[str] = field(default_factory=list)  # "#." "#:" "# " lines, kept as they are
    obsolete: bool = False

    @property
    def key(self) -> tuple[str | None, str]:
        return self.ctx, self.msgid

    @property
    def translated(self) -> bool:
        return any(s for s in self.msgstr) and "fuzzy" not in self.flags


def _unq(s: str) -> str:
    s = s.strip()
    if not (s.startswith('"') and s.endswith('"')):
        return ""
    body = s[1:-1]
    try:
        return ast.literal_eval('"' + body.replace("\n", "\\n") + '"') if "\\" in body else body
    except (ValueError, SyntaxError):
        return body.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")


def parse_po(text: str) -> tuple[str, list[Entry]]:
    """(header msgstr, entries). The header is the entry with an empty msgid."""
    text = text.lstrip("\ufeff")
    header, entries = "", []
    cur: dict | None = None
    field_name = None

    def flush():
        nonlocal cur, header
        if cur is None or "msgid" not in cur:
            cur = None
            return
        strs = cur.get("msgstr_n") or {}
        msgstr = [strs[i] for i in sorted(strs)] if strs else [cur.get("msgstr", "")]
        e = Entry(cur["msgid"], msgstr, cur.get("msgctxt"), cur.get("msgid_plural"), cur.get("flags", set()),
                  cur.get("comments", []), cur.get("obsolete", False))
        if e.msgid == "" and e.ctx is None:
            header = e.msgstr[0]
        else:
            entries.append(e)
        cur = None

    for raw in text.splitlines():
        line = raw.strip()
        obsolete = line.startswith("#~")
        if obsolete:
            line = line[2:].strip()
        if not line:
            flush()
            field_name = None
            continue
        if line.startswith("#"):
            if cur is not None and "msgid" in cur and field_name not in (None,):
                flush()
            cur = cur or {}
            if line.startswith("#,"):
                cur.setdefault("flags", set()).update(f.strip() for f in line[2:].split(",") if f.strip())
            elif not line.startswith("#|"):
                cur.setdefault("comments", []).append(raw.rstrip())
            field_name = None
            continue
        m = re.match(r"(msgctxt|msgid_plural|msgid|msgstr\[(\d+)\]|msgstr)\s+(\".*\")$", line)
        if m:
            name = m.group(1)
            if name in ("msgctxt", "msgid") and cur is not None and "msgid" in cur:
                flush()
            cur = cur or {}
            if obsolete:
                cur["obsolete"] = True
            value = _unq(m.group(3))
            if m.group(2) is not None:
                cur.setdefault("msgstr_n", {})[int(m.group(2))] = value
                field_name = ("msgstr_n", int(m.group(2)))
            else:
                cur[name] = value
                field_name = name
            continue
        if line.startswith('"') and cur is not None and field_name:
            value = _unq(line)
            if isinstance(field_name, tuple):
                cur["msgstr_n"][field_name[1]] += value
            else:
                cur[field_name] = cur.get(field_name, "") + value
    flush()
    return header, entries


def _q(s: str) -> str:
    """One quoted line (gettext tools wrap long ones, but a single line reads the same)."""
    s = s.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")
    return f'"{s}"'


def write_po(header: str, entries: list[Entry]) -> str:
    out = ['msgid ""', "msgstr " + _q(header), ""]
    for e in entries:
        if e.obsolete:
            continue
        out += e.comments
        flags = sorted(e.flags - {"fuzzy"}) if e.translated else sorted(e.flags)
        if flags:
            out.append("#, " + ", ".join(flags))
        if e.ctx is not None:
            out.append("msgctxt " + _q(e.ctx))
        out.append("msgid " + _q(e.msgid))
        if e.plural is not None:
            out.append("msgid_plural " + _q(e.plural))
            for i, s in enumerate(e.msgstr):
                out.append(f"msgstr[{i}] " + _q(s))
        else:
            out.append("msgstr " + _q(e.msgstr[0] if e.msgstr else ""))
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------ .mo
def read_mo(data: bytes) -> tuple[str, list[Entry]]:
    """(header, entries) of a compiled catalog (either byte order)."""
    magic = struct.unpack("<I", data[:4])[0]
    end = "<" if magic == 0x950412DE else ">" if struct.unpack(">I", data[:4])[0] == 0x950412DE else None
    if end is None:
        raise ValueError("ليس ملف .mo صالحاً")
    _rev, n, o_ids, o_strs = struct.unpack(end + "4I", data[4:20])
    header, entries = "", []
    for i in range(n):
        ln, off = struct.unpack(end + "2I", data[o_ids + 8 * i: o_ids + 8 * i + 8])
        sln, soff = struct.unpack(end + "2I", data[o_strs + 8 * i: o_strs + 8 * i + 8])
        key = data[off:off + ln].decode("utf-8", "replace")
        val = data[soff:soff + sln].decode("utf-8", "replace")
        ctx = None
        if "\x04" in key:
            ctx, key = key.split("\x04", 1)
        ids = key.split("\x00")
        if ids[0] == "" and ctx is None:
            header = val
            continue
        entries.append(Entry(ids[0], val.split("\x00"), ctx, ids[1] if len(ids) > 1 else None))
    return header, entries


def write_mo(header: str, entries: list[Entry]) -> bytes:
    """A little-endian .mo with the translated entries (as msgfmt writes: sorted, no hash table)."""
    pairs = [("", header)]
    for e in entries:
        if not e.translated:
            continue
        key = (e.ctx + "\x04" if e.ctx is not None else "") + e.msgid + ("\x00" + e.plural if e.plural is not None else "")
        pairs.append((key, "\x00".join(e.msgstr)))
    pairs.sort(key=lambda kv: kv[0].encode("utf-8"))
    ids = b"".join(k.encode("utf-8") + b"\0" for k, _ in pairs)
    strs = b"".join(v.encode("utf-8") + b"\0" for _, v in pairs)
    n = len(pairs)
    o_ids = 28
    o_strs = o_ids + 8 * n
    base = o_strs + 8 * n
    id_tab, pos = b"", 0
    for k, _ in pairs:
        b = k.encode("utf-8")
        id_tab += struct.pack("<2I", len(b), base + pos)
        pos += len(b) + 1
    str_base = base + len(ids)
    str_tab, pos = b"", 0
    for _, v in pairs:
        b = v.encode("utf-8")
        str_tab += struct.pack("<2I", len(b), str_base + pos)
        pos += len(b) + 1
    head = struct.pack("<7I", 0x950412DE, 0, n, o_ids, o_strs, 0, 0)
    return head + id_tab + str_tab + ids + strs


ARABIC_PLURALS = ("nplurals=6; plural=n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : n%100>=3 && n%100<=10 ? 3 : "
                  "n%100>=11 && n%100<=99 ? 4 : 5;")


_ONE = "nplurals=1; plural=0;"
_GT1 = "nplurals=2; plural=(n > 1);"
_SLAVIC = ("nplurals=3; plural=(n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) "
           "? 1 : 2);")
PLURALS = {"ar": ARABIC_PLURALS, **{k: _ONE for k in ("ja", "zh", "ko", "th", "vi", "id", "ms", "lo", "km", "my")},
           **{k: _GT1 for k in ("fr", "pt", "tr", "fa", "am", "tl")},
           **{k: _SLAVIC for k in ("ru", "uk", "be", "sr", "hr")},
           "pl": "nplurals=3; plural=(n==1 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);",
           "cs": "nplurals=3; plural=(n==1) ? 0 : (n>=2 && n<=4) ? 1 : 2;",
           "sk": "nplurals=3; plural=(n==1) ? 0 : (n>=2 && n<=4) ? 1 : 2;"}
OTHER_PLURALS = "nplurals=2; plural=(n != 1);"


def plural_forms(code: str = "ar") -> str:
    return PLURALS.get((code or "ar").split("-")[0], OTHER_PLURALS)


def nplurals(code: str = "ar") -> int:
    return int(re.search(r"nplurals\s*=\s*(\d+)", plural_forms(code)).group(1))


def arabic_header(old: str = "", code: str = "ar") -> str:
    """A header for the target language's catalog (Arabic by default): the template's or old one,
    with language, charset and plurals set."""
    lines = [ln for ln in (old or "").split("\n") if ln and not ln.startswith(("Language:", "Plural-Forms:",
                                                                               "Content-Type:"))]
    lines += ["Content-Type: text/plain; charset=UTF-8", f"Language: {code}", "Plural-Forms: " + plural_forms(code)]
    return "\n".join(lines) + "\n"
