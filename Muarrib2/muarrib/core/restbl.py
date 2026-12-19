"""Resource size tables of Zelda games and others on Nintendo's engine (Tears of the Kingdom: RESTBL;
Breath of the Wild: RSTB): the memory the game sets aside for each file, by the CRC32 of its path
(without .zs). A file that grows past its entry crashes the game when it loads, so every file
Muarrib makes bigger gets its entry grown by as much, and the table goes into the mod too.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

TABLE_GLOBS = ("System/Resource/ResourceSizeTable*.rsizetable*", "System/Resource/ResourceSizeTable*.srsizetable*")


def find(base: Path) -> Path | None:
    for g in TABLE_GLOBS:
        hit = sorted(Path(base).glob(g))
        if hit:
            return hit[-1]
    return None


class Table:
    def __init__(self, data: bytes):
        if data[:6] == b"RESTBL":
            self.kind, self.e = "restbl", "<"
            _ver, self.slen, ncrc, nname = struct.unpack("<IIII", data[6:22])
            self.head = data[:22]
            o = 22
        elif data[:4] == b"RSTB":
            self.kind, self.slen = "rstb", 128
            # Wii U big endian, Switch little: the counts are small in the right byte order
            self.e = ">" if struct.unpack(">I", data[4:8])[0] < 1 << 24 else "<"
            ncrc, nname = struct.unpack(self.e + "II", data[4:12])
            self.head = data[:12]
            o = 12
        else:
            raise ValueError("ليس جدول أحجام موارد")
        e = self.e
        self.crcs: dict[int, int] = {}
        for _ in range(ncrc):
            c, s = struct.unpack(e + "II", data[o:o + 8])
            self.crcs[c] = s
            o += 8
        self.names: dict[str, int] = {}
        for _ in range(nname):
            n = data[o:o + self.slen].split(b"\0")[0].decode("utf-8", "replace")
            self.names[n] = struct.unpack(e + "I", data[o + self.slen:o + self.slen + 4])[0]
            o += self.slen + 4

    @staticmethod
    def key(rel: str) -> str:
        rel = rel.replace("\\", "/")
        return rel[:-3] if rel.endswith(".zs") else rel

    def get(self, rel: str) -> int | None:
        k = self.key(rel)
        return self.names.get(k, self.crcs.get(zlib.crc32(k.encode())))

    def grow(self, rel: str, by: int) -> bool:
        """The entry of rel larger by `by` bytes (rounded up); False when rel has no entry."""
        k = self.key(rel)
        add = (max(0, by) + 0x1FF) & ~0x1FF
        if k in self.names:
            self.names[k] += add
            return True
        c = zlib.crc32(k.encode())
        if c in self.crcs:
            self.crcs[c] += add
            return True
        return False

    def build(self) -> bytes:
        e = self.e
        out = bytearray(self.head)
        if self.kind == "restbl":
            struct.pack_into("<II", out, 14, len(self.crcs), len(self.names))
        else:
            struct.pack_into(e + "II", out, 4, len(self.crcs), len(self.names))
        for c in sorted(self.crcs):
            out += struct.pack(e + "II", c, self.crcs[c])
        for n in sorted(self.names):
            out += n.encode().ljust(self.slen, b"\0")[:self.slen] + struct.pack(e + "I", self.names[n])
        return bytes(out)


def new_table(entries: dict[str, int]) -> bytes:
    """A small RESTBL (tests)."""
    t = Table.__new__(Table)
    t.kind, t.e, t.slen = "restbl", "<", 160
    t.head = b"RESTBL" + struct.pack("<IIII", 1, 160, 0, 0)
    t.crcs = {zlib.crc32(Table.key(k).encode()): v for k, v in entries.items()}
    t.names = {}
    return t.build()
