"""Reader/writer for Unreal Engine .locres localization files (versions 0-3).

Layout (version >= 1):
    16-byte magic GUID, uint8 version, int64 offset of the string table,
    [v>=2] uint32 total entry count, uint32 namespace count, then namespaces:
        [v>=2] uint32 hash, FString name, uint32 key count, then keys:
            [v>=2] uint32 hash, FString key, uint32 source-string hash,
            int32 index into the string table
    String table at offset: int32 count, then FString [+ int32 refcount if v>=2]
Legacy (no magic): namespaces hold the localized FString inline.

Hashes are copied through unchanged: we never change keys or source text, only translations.
"""
from __future__ import annotations

import io
import struct
from dataclasses import dataclass, field
from pathlib import Path

MAGIC = bytes.fromhex("0E147475674A03FC4A15909DC3377F1B")


@dataclass
class Entry:
    key: str
    key_hash: int
    source_hash: int
    text: str


@dataclass
class Namespace:
    name: str
    hash: int
    entries: list[Entry] = field(default_factory=list)


@dataclass
class LocRes:
    version: int
    namespaces: list[Namespace]

    def entries(self):
        for ns in self.namespaces:
            for e in ns.entries:
                yield ns, e


# --------------------------------------------------------------------------- FString
def _read_fstring(f: io.BufferedIOBase) -> str:
    (n,) = struct.unpack("<i", f.read(4))
    if n == 0:
        return ""
    if n > 0:
        return f.read(n)[:-1].decode("latin-1")
    return f.read(-n * 2)[:-2].decode("utf-16-le", errors="surrogatepass")


def _write_fstring(f: io.BufferedIOBase, s: str) -> None:
    if s == "":
        f.write(struct.pack("<i", 0))
        return
    try:
        if all(ord(c) < 128 for c in s):
            b = s.encode("ascii") + b"\0"
            f.write(struct.pack("<i", len(b)) + b)
            return
    except UnicodeEncodeError:
        pass
    b = s.encode("utf-16-le", errors="surrogatepass") + b"\0\0"
    f.write(struct.pack("<i", -(len(b) // 2)) + b)


def _u32(f) -> int:
    return struct.unpack("<I", f.read(4))[0]


def _i32(f) -> int:
    return struct.unpack("<i", f.read(4))[0]


# --------------------------------------------------------------------------- read
def merge(locs: list[LocRes]) -> LocRes:
    """Several .locres files of the same path (the base game's and a DLC or patch pak's) as one:
    every namespace and key of all of them; for a key in more than one, the later file wins (the
    pak Unreal mounts last). Its version is the newest of them."""
    out = LocRes(max(l.version for l in locs), [])
    by_ns: dict[str, Namespace] = {}
    for loc in locs:
        for ns in loc.namespaces:
            mine = by_ns.get(ns.name)
            if mine is None:
                mine = by_ns[ns.name] = Namespace(ns.name, ns.hash, [])
                out.namespaces.append(mine)
            keys = {e.key: i for i, e in enumerate(mine.entries)}
            for e in ns.entries:
                if e.key in keys:
                    mine.entries[keys[e.key]] = e
                else:
                    keys[e.key] = len(mine.entries)
                    mine.entries.append(e)
    return out


def read(path: str | Path) -> LocRes:
    data = Path(path).read_bytes()
    f = io.BytesIO(data)
    if data[:16] == MAGIC:
        f.seek(16)
        version = f.read(1)[0]
    else:
        version = 0

    strings: list[str] = []
    if version >= 1:
        (offset,) = struct.unpack("<q", f.read(8))
        here = f.tell()
        f.seek(offset)
        count = _i32(f)
        for _ in range(count):
            strings.append(_read_fstring(f))
            if version >= 2:
                f.read(4)  # refcount
        f.seek(here)
        if version >= 2:
            _u32(f)  # total entry count

    namespaces = []
    for _ in range(_u32(f)):
        ns_hash = _u32(f) if version >= 2 else 0
        ns = Namespace(_read_fstring(f), ns_hash)
        for _ in range(_u32(f)):
            key_hash = _u32(f) if version >= 2 else 0
            key = _read_fstring(f)
            src_hash = _u32(f)
            if version >= 1:
                idx = _i32(f)
                text = strings[idx] if 0 <= idx < len(strings) else ""
            else:
                text = _read_fstring(f)
            ns.entries.append(Entry(key, key_hash, src_hash, text))
        namespaces.append(ns)
    return LocRes(version, namespaces)


# --------------------------------------------------------------------------- write
def write(loc: LocRes, path: str | Path) -> None:
    f = io.BytesIO()
    v = loc.version
    if v == 0:
        f.write(struct.pack("<I", len(loc.namespaces)))
        for ns in loc.namespaces:
            _write_fstring(f, ns.name)
            f.write(struct.pack("<I", len(ns.entries)))
            for e in ns.entries:
                _write_fstring(f, e.key)
                f.write(struct.pack("<I", e.source_hash))
                _write_fstring(f, e.text)
        Path(path).write_bytes(f.getvalue())
        return

    # Build a de-duplicated string table
    table: list[str] = []
    index: dict[str, int] = {}
    refs: list[int] = []
    for _, e in loc.entries():
        if e.text not in index:
            index[e.text] = len(table)
            table.append(e.text)
            refs.append(0)
        refs[index[e.text]] += 1

    f.write(MAGIC)
    f.write(bytes([v]))
    offset_pos = f.tell()
    f.write(struct.pack("<q", 0))
    if v >= 2:
        f.write(struct.pack("<I", sum(len(ns.entries) for ns in loc.namespaces)))
    f.write(struct.pack("<I", len(loc.namespaces)))
    for ns in loc.namespaces:
        if v >= 2:
            f.write(struct.pack("<I", ns.hash))
        _write_fstring(f, ns.name)
        f.write(struct.pack("<I", len(ns.entries)))
        for e in ns.entries:
            if v >= 2:
                f.write(struct.pack("<I", e.key_hash))
            _write_fstring(f, e.key)
            f.write(struct.pack("<I", e.source_hash))
            f.write(struct.pack("<i", index[e.text]))

    table_pos = f.tell()
    f.write(struct.pack("<i", len(table)))
    for s, r in zip(table, refs):
        _write_fstring(f, s)
        if v >= 2:
            f.write(struct.pack("<i", r))
    buf = bytearray(f.getvalue())
    buf[offset_pos:offset_pos + 8] = struct.pack("<q", table_pos)
    Path(path).write_bytes(bytes(buf))
