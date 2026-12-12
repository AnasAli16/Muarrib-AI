"""RPG Maker XP / VX / VX Ace encrypted archives (Game.rgssad, Game.rgss2a: RGSSAD v1;
Game.rgss3a: RGSSAD v3). Read every member, and write the archive again with some replaced.

v1: after "RGSSAD\\0" + version byte, entries follow one by one: name length, name, size (each
    xor'd with a rolling key that starts at 0xDEADCAFE and steps key*7+3), then the data,
    xor'd 4 bytes at a time with its own rolling key (the key at the entry's start).
v3: a u32 base key (stored as key; real key = stored*9+3), then a table of entries
    (offset, size, file key, name length, xor'd with the key; name bytes xor'd with the key's
    bytes), ending with an entry whose offset is 0. Each member's data is xor'd with its file key,
    stepped key*7+3 every 4 bytes.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"RGSSAD\0"


@dataclass
class Member:
    name: str
    offset: int
    size: int
    key: int


def _xor_data(data: bytes, key: int) -> bytes:
    """Data xor'd with the rolling file key, 4 bytes at a time (little endian)."""
    n = len(data)
    pad = (-n) % 4
    words = struct.unpack(f"<{(n + pad) // 4}I", data + b"\0" * pad)
    out = []
    k = key
    for w in words:
        out.append(w ^ k)
        k = (k * 7 + 3) & 0xFFFFFFFF
    return struct.pack(f"<{len(out)}I", *out)[:n]


def build(path: Path, members: dict[str, bytes], version: int = 3, key: int = 0x1234) -> None:
    """A new archive from scratch (tests)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".empty")
    if version == 3:
        tmp.write_bytes(MAGIC + b"\3" + struct.pack("<I", key) + struct.pack("<4I", *([(key * 9 + 3) & 0xFFFFFFFF] * 4)))
    else:
        tmp.write_bytes(MAGIC + bytes([version]))
    a = Archive(tmp)
    k = a.key if version == 3 else 0
    a.members = [Member(n, 0, 0, (k + i * 977) & 0xFFFFFFFF or 1) for i, n in enumerate(members)]
    a.path = tmp
    try:
        a.save(path, dict(members))
    finally:
        tmp.unlink()


class Archive:
    def __init__(self, path: Path):
        self.path = Path(path)
        with open(self.path, "rb") as f:
            head = f.read(8)
            if head[:7] != MAGIC:
                raise ValueError("ليس أرشيف RGSSAD")
            self.version = head[7]
            self.members = self._v3(f) if self.version == 3 else self._v1(f)

    def _v1(self, f) -> list[Member]:
        members, key = [], 0xDEADCAFE

        def step(v):
            nonlocal key
            out = v ^ key
            key = (key * 7 + 3) & 0xFFFFFFFF
            return out
        while True:
            raw = f.read(4)
            if len(raw) < 4:
                break
            nlen = step(struct.unpack("<I", raw)[0])
            name = bytearray(f.read(nlen))
            for i in range(nlen):
                name[i] ^= key & 0xFF
                key = (key * 7 + 3) & 0xFFFFFFFF
            size = step(struct.unpack("<I", f.read(4))[0])
            members.append(Member(name.decode("utf-8", "replace").replace("\\", "/"), f.tell(), size, key))
            f.seek(size, 1)
        return members

    def _v3(self, f) -> list[Member]:
        key = (struct.unpack("<I", f.read(4))[0] * 9 + 3) & 0xFFFFFFFF
        self.key = key
        members = []
        kb = struct.pack("<I", key)
        while True:
            raw = f.read(16)
            if len(raw) < 16:
                break
            off, size, fkey, nlen = (v ^ key for v in struct.unpack("<4I", raw))
            if off == 0:
                break
            name = bytes(b ^ kb[i % 4] for i, b in enumerate(f.read(nlen)))
            members.append(Member(name.decode("utf-8", "replace").replace("\\", "/"), off, size, fkey))
        return members

    def names(self) -> list[str]:
        return [m.name for m in self.members]

    def read(self, name: str) -> bytes:
        m = next(x for x in self.members if x.name == name)
        with open(self.path, "rb") as f:
            f.seek(m.offset)
            return _xor_data(f.read(m.size), m.key)

    def save(self, out: Path, changes: dict[str, bytes]) -> None:
        """Write the archive to out with members replaced (same order, same keys)."""
        if self.version == 3:
            self._save_v3(out, changes)
        else:
            self._save_v1(out, changes)

    def _save_v3(self, out: Path, changes: dict[str, bytes]) -> None:
        key = self.key
        kb = struct.pack("<I", key)
        table_size = sum(16 + len(m.name.replace("/", "\\").encode("utf-8")) for m in self.members) + 16
        pos = 8 + 4 + table_size
        entries, blobs = [], []
        with open(self.path, "rb") as f:
            for m in self.members:
                if m.name in changes:
                    plain = changes[m.name]
                else:
                    f.seek(m.offset)
                    plain = _xor_data(f.read(m.size), m.key)
                enc = _xor_data(plain, m.key)
                name = m.name.replace("/", "\\").encode("utf-8")
                entries.append(struct.pack("<4I", pos ^ key, len(plain) ^ key, m.key ^ key, len(name) ^ key)
                               + bytes(b ^ kb[i % 4] for i, b in enumerate(name)))
                blobs.append(enc)
                pos += len(enc)
        stored = ((self.key - 3) * pow(9, -1, 2 ** 32)) & 0xFFFFFFFF
        tmp = out.with_name(out.name + ".tmp")
        with open(tmp, "wb") as w:
            w.write(MAGIC + b"\3" + struct.pack("<I", stored))
            for e in entries:
                w.write(e)
            w.write(struct.pack("<4I", 0 ^ key, 0 ^ key, 0 ^ key, 0 ^ key))
            for b in blobs:
                w.write(b)
        tmp.replace(out)

    def _save_v1(self, out: Path, changes: dict[str, bytes]) -> None:
        key = 0xDEADCAFE

        def step(v):
            nonlocal key
            o = v ^ key
            key = (key * 7 + 3) & 0xFFFFFFFF
            return o
        tmp = out.with_name(out.name + ".tmp")
        with open(self.path, "rb") as f, open(tmp, "wb") as w:
            w.write(MAGIC + bytes([self.version]))
            for m in self.members:
                if m.name in changes:
                    plain = changes[m.name]
                else:
                    f.seek(m.offset)
                    plain = _xor_data(f.read(m.size), m.key)
                name = m.name.replace("/", "\\").encode("utf-8")
                w.write(struct.pack("<I", step(len(name))))
                nb = bytearray(name)
                for i in range(len(nb)):
                    nb[i] ^= key & 0xFF
                    key = (key * 7 + 3) & 0xFFFFFFFF
                w.write(bytes(nb))
                w.write(struct.pack("<I", step(len(plain))))
                w.write(_xor_data(plain, key))
        tmp.replace(out)
