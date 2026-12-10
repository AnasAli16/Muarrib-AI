"""Godot packs (.pck): read the files inside, and write changed files into a copy of the pack.

A pack is a standalone `<game>.pck` or appended to the game's exe (a 12-byte trailer at the end:
pack size + "GDPC"; Godot 4 Windows exports also keep it in a PE section named "pck").
Formats: 1 (Godot 3), 2 (Godot 4.0-4.3), 3 (Godot 4.4+, directory after the data).
Encrypted directories or files are not supported (they need the game's key).

Writing keeps every original byte: the new contents of changed files are appended after the
pack's data, their directory entries point there, and the trailer / PE section grow to match.
The original file must be the one read (`patch` copies it and edits the copy).
"""
from __future__ import annotations

import hashlib
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"GDPC"
FLAG_ENCRYPTED = 1
FLAG_REL_FILEBASE = 2
FLAG_SPARSE = 4
FILE_ENCRYPTED = 1
ALIGN = 32


class PckError(Exception):
    pass


@dataclass
class Entry:
    path: str           # without "res://"
    offset: int         # absolute position of the data in the file
    size: int
    md5: bytes
    flags: int
    entry_pos: int      # where the entry's offset field is stored


@dataclass
class Pack:
    file: Path
    start: int          # where "GDPC" is
    end: int            # end of the pack (the trailer starts here when embedded)
    embedded: bool
    version: int
    engine: tuple[int, int, int]
    flags: int
    file_base: int      # absolute
    dir_offset: int     # absolute (format 3), else where the directory starts
    entries: dict[str, Entry]

    @property
    def godot4(self) -> bool:
        return self.engine[0] >= 4

    def read(self, path: str) -> bytes:
        e = self.entries[path]
        if e.flags & FILE_ENCRYPTED:
            raise PckError(f"ملف مشفّر داخل الحزمة: {path}")
        with open(self.file, "rb") as f:
            f.seek(e.offset)
            return f.read(e.size)


def _find(f) -> tuple[int, int, bool]:
    """(pack start, pack end, embedded)."""
    f.seek(0)
    if f.read(4) == MAGIC:
        f.seek(0, 2)
        return 0, f.tell(), False
    f.seek(0, 2)
    n = f.tell()
    if n < 16:
        raise PckError("ليست حزمة Godot")
    f.seek(n - 12)
    size, magic = struct.unpack("<Q4s", f.read(12))
    start = n - 12 - size
    if magic != MAGIC or start < 0:
        raise PckError("ليست حزمة Godot")
    f.seek(start)
    if f.read(4) != MAGIC:
        raise PckError("ليست حزمة Godot")
    return start, n - 12, True


def is_pack(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            _find(f)
        return True
    except (OSError, PckError, struct.error):
        return False


def open_pack(p: Path) -> Pack:
    p = Path(p)
    with open(p, "rb") as f:
        start, end, embedded = _find(f)
        f.seek(start + 4)
        version, major, minor, patch = struct.unpack("<4I", f.read(16))
        flags, file_base, dir_offset = 0, start, 0
        if version >= 2:
            flags = struct.unpack("<I", f.read(4))[0]
            file_base = struct.unpack("<Q", f.read(8))[0]
            if version >= 3:
                dir_offset = struct.unpack("<Q", f.read(8))[0] + start
            if flags & FLAG_REL_FILEBASE or (embedded and file_base < start):
                file_base += start
        if version > 3:
            raise PckError(f"صيغة حزمة غير معروفة: {version}")
        if flags & FLAG_ENCRYPTED:
            raise PckError("فهرس الحزمة مشفّر (يحتاج مفتاح اللعبة)")
        if flags & FLAG_SPARSE:
            raise PckError("حزمة مجزّأة غير مدعومة")
        f.read(16 * 4)  # reserved
        if version >= 3:
            f.seek(dir_offset)
        else:
            dir_offset = f.tell()
        count = struct.unpack("<I", f.read(4))[0]
        entries = {}
        for _ in range(count):
            n = struct.unpack("<I", f.read(4))[0]
            path = f.read(n).rstrip(b"\0").decode("utf-8", "replace")
            pos = f.tell()
            off, size = struct.unpack("<QQ", f.read(16))
            md5 = f.read(16)
            eflags = struct.unpack("<I", f.read(4))[0] if version >= 2 else 0
            if version >= 2:
                off += file_base  # Godot 3 offsets are already positions in the file
            path = path[6:] if path.startswith("res://") else path
            entries[path] = Entry(path, off, size, md5, eflags, pos)
    return Pack(p, start, end, embedded, version, (major, minor, patch), flags, file_base, dir_offset,
                entries)


def _pe_pck_section(f) -> int | None:
    """Position of the "pck" PE section header's SizeOfRawData field, if the exe has one."""
    f.seek(0)
    head = f.read(4096)
    if head[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", head, 0x3C)[0]
    if head[pe:pe + 4] != b"PE\0\0":
        return None
    count = struct.unpack_from("<H", head, pe + 6)[0]
    opt = struct.unpack_from("<H", head, pe + 20)[0]
    table = pe + 24 + opt
    for i in range(count):
        s = table + 40 * i
        if head[s:s + 8].rstrip(b"\0") == b"pck":
            return s + 16
    return None


def patch(original: Path, out: Path, changes: dict[str, bytes]) -> int:
    """Write `original` with the files in `changes` ({path: new bytes}) replaced, to `out`.
    Returns how many files changed. Paths not in the pack are an error (Muarrib only replaces)."""
    pk = open_pack(original)
    missing = [k for k in changes if k not in pk.entries]
    if missing:
        raise PckError("ملفات ليست في الحزمة: " + ", ".join(missing[:3]))
    out = Path(out)
    if Path(original).resolve() != out.resolve():
        shutil.copyfile(original, out)
    with open(out, "r+b") as f:
        f.seek(pk.end)
        tail = f.read() if not pk.embedded else b""  # a standalone pack ends at its last file
        if tail:
            raise PckError("بيانات غير متوقعة بعد الحزمة")
        f.seek(pk.end)
        f.truncate()
        pos = pk.end
        new_pos = {}
        for path, data in changes.items():
            pad = (-(pos - pk.file_base)) % ALIGN
            f.write(b"\0" * pad)
            pos += pad
            new_pos[path] = pos
            f.write(data)
            pos += len(data)
        if pk.version >= 3:
            # the directory sits after the data: write it again after the new data
            pad = (-(pos - pk.start)) % 4
            f.write(b"\0" * pad)
            pos += pad
            d = bytearray(struct.pack("<I", len(pk.entries)))
            for e in pk.entries.values():
                name = ("res://" + e.path).encode("utf-8")
                name += b"\0" * ((-len(name)) % 4)
                off = new_pos.get(e.path, e.offset)
                size = len(changes[e.path]) if e.path in changes else e.size
                md5 = hashlib.md5(changes[e.path]).digest() if e.path in changes else e.md5
                d += struct.pack("<I", len(name)) + name
                d += struct.pack("<QQ", off - pk.file_base, size) + md5 + struct.pack("<I", e.flags)
            f.write(d)
            new_dir = pos
            pos += len(d)
            f.seek(pk.start + 4 + 16 + 4 + 8)
            f.write(struct.pack("<Q", new_dir - pk.start))
        else:
            for path, data in changes.items():
                e = pk.entries[path]
                base = 0 if pk.version == 1 else pk.file_base
                f.seek(e.entry_pos)
                f.write(struct.pack("<QQ", new_pos[path] - base, len(data)))
                f.write(hashlib.md5(data).digest())
        if pk.embedded:
            f.seek(pos)
            size = pos - pk.start
            f.write(struct.pack("<Q", size) + MAGIC)
            sec = _pe_pck_section(f)
            if sec is not None:
                f.seek(sec)
                f.write(struct.pack("<I", size + 12))
    return len(changes)


def build(files: dict[str, bytes], out: Path, version: int = 2, engine=(4, 1, 1)) -> None:
    """A standalone pack with these files (tests, and packs Muarrib adds)."""
    names = [("res://" + p).encode("utf-8") for p in files]
    names = [n + b"\0" * ((-len(n)) % 4) for n in names]
    head = MAGIC + struct.pack("<4I", version, *engine)
    if version >= 2:
        head += struct.pack("<IQ", 0, 0)
        if version >= 3:
            head += struct.pack("<Q", 0)
    head += b"\0" * 64
    dir_size = 4 + sum(4 + len(n) + 16 + 16 + (4 if version >= 2 else 0) for n in names)
    base = len(head) + (dir_size if version < 3 else 0)
    base += (-base) % ALIGN
    data = bytearray()
    offs = []
    for b in files.values():
        data += b"\0" * ((-len(data)) % ALIGN)
        offs.append(len(data))
        data += b
    d = bytearray(struct.pack("<I", len(files)))
    for n, off, b in zip(names, offs, files.values()):
        rel = off + (base if version == 1 else 0)
        d += struct.pack("<I", len(n)) + n + struct.pack("<QQ", rel, len(b)) + hashlib.md5(b).digest()
        if version >= 2:
            d += struct.pack("<I", 0)
    if version >= 3:
        dir_at = base + len(data)
        dir_at += (-dir_at) % 4
        head = head[:24] + struct.pack("<Q", base) + struct.pack("<Q", dir_at) + head[40:]
        blob = head + b"\0" * (base - len(head)) + data
        blob += b"\0" * (dir_at - len(blob)) + d
    else:
        if version == 2:
            head = head[:24] + struct.pack("<Q", base) + head[32:]
        blob = head + d
        blob += b"\0" * (base - len(blob)) + data
    Path(out).write_bytes(bytes(blob))
