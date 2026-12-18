"""BMG: message files of Wii, GameCube and DS games (MESGbmg1). Read, and rebuilt with only the texts
changed (INF1 offsets and DAT1); MID1, FLW1 and any other section are kept byte for byte.

Control codes (0x1A, a length, then data) become protected codes arabic.prepare keeps whole:
  {B:hex}   the code's bytes after 0x1A (the length byte included)
Arabic can be written only when the file is UTF-16 or UTF-8 (encodings 2 and 4); 1-byte and Shift-JIS
files have no room for it (`writable`).
"""
from __future__ import annotations

import re
import struct

TAG_RE = re.compile(r"\{B:([0-9a-f]+)\}")
CODECS = {0: "cp1252", 1: "cp1252", 2: "utf-16", 3: "shift_jis", 4: "utf-8"}


class Bmg:
    def __init__(self, data: bytes):
        if data[:8] != b"MESGbmg1":
            raise ValueError("ليس ملف BMG")
        # the byte order: the section count is small in the right one
        self.e = ">" if struct.unpack(">I", data[12:16])[0] < 0x100 else "<"
        e = self.e
        self.encoding = data[16]
        self.head = bytearray(data[:0x20])
        n = struct.unpack(e + "I", data[12:16])[0]
        self.sections: list[tuple[bytes, bytes]] = []
        off = 0x20
        for _ in range(n):
            if off + 8 > len(data):
                break
            magic = data[off:off + 4]
            size = struct.unpack(e + "I", data[off + 4:off + 8])[0]
            self.sections.append((magic, data[off + 8:off + size]))
            off += size
        inf = self._section(b"INF1")
        dat = self._section(b"DAT1") or b""
        count, self.entry_size = struct.unpack(e + "HH", inf[:4])
        self.inf_head = inf[4:8]
        self.attrs = []
        self.texts = []
        for i in range(count):
            o = 8 + i * self.entry_size
            off_t = struct.unpack(e + "I", inf[o:o + 4])[0]
            self.attrs.append(inf[o + 4:o + self.entry_size])
            self.texts.append(self._decode(dat, off_t))
        self._first_empty = dat[:self._unit()] == b"\0" * self._unit()

    @property
    def writable(self) -> bool:
        return self.encoding in (2, 4)

    def _section(self, magic: bytes) -> bytes | None:
        return next((b for m, b in self.sections if m == magic), None)

    def _unit(self) -> int:
        return 2 if self.encoding == 2 else 1

    def _codec(self) -> str:
        c = CODECS.get(self.encoding, "cp1252")
        return (c + ("-be" if self.e == ">" else "-le")) if c == "utf-16" else c

    def _decode(self, dat: bytes, off: int) -> str:
        w, e = self._unit(), self.e
        out, buf = [], bytearray()
        i = off

        def flush():
            if buf:
                out.append(bytes(buf).decode(self._codec(), "replace"))
                buf.clear()
        while i + w <= len(dat):
            c = struct.unpack(e + ("H" if w == 2 else "B"), dat[i:i + w])[0]
            if c == 0:
                break
            if c == 0x1A:
                flush()
                ln = dat[i + w]
                rest = dat[i + w:i + max(ln, w + 1)]
                out.append(f"{{B:{rest.hex()}}}")
                i += max(ln, w + 1)
                continue
            buf += dat[i:i + w]
            i += w
        flush()
        return "".join(out)

    def _encode(self, text: str) -> bytes:
        w, e = self._unit(), self.e
        out = bytearray()
        pos = 0
        for m in TAG_RE.finditer(text):
            out += text[pos:m.start()].encode(self._codec(), "replace")
            out += struct.pack(e + ("H" if w == 2 else "B"), 0x1A) + bytes.fromhex(m.group(1))
            pos = m.end()
        out += text[pos:].encode(self._codec(), "replace")
        return bytes(out) + b"\0" * w

    def build(self) -> bytes:
        e = self.e
        dat = bytearray(b"\0" * self._unit() if self._first_empty else b"")
        offs = []
        seen: dict[str, int] = {}
        for t in self.texts:
            if t == "" and self._first_empty:
                offs.append(0)
                continue
            if t in seen:
                offs.append(seen[t])
                continue
            seen[t] = len(dat)
            offs.append(len(dat))
            dat += self._encode(t)
        inf = bytearray(struct.pack(e + "HH", len(self.texts), self.entry_size) + self.inf_head)
        for o, a in zip(offs, self.attrs):
            inf += struct.pack(e + "I", o) + a
        out = bytearray(self.head)
        for magic, body in self.sections:
            if magic == b"INF1":
                body = bytes(inf)
            elif magic == b"DAT1":
                body = bytes(dat)
            blk = bytearray(magic + struct.pack(e + "I", 0) + body)
            blk += b"\0" * (-len(blk) % 32)
            struct.pack_into(e + "I", blk, 4, len(blk))
            out += blk
        struct.pack_into(e + "I", out, 8, len(out))
        return bytes(out)


def new_bmg(texts: list[str], big_endian: bool = True, encoding: int = 2) -> bytes:
    """A small BMG (tests)."""
    e = ">" if big_endian else "<"
    b = Bmg.__new__(Bmg)
    b.e, b.encoding = e, encoding
    b.head = bytearray(b"MESGbmg1" + struct.pack(e + "II", 0, 2) + bytes([encoding]) + b"\0" * 15)
    b.sections = [(b"INF1", b""), (b"DAT1", b"")]
    b.entry_size, b.inf_head = 8, b"\0\0\0\0"
    b.attrs = [b"\0\0\0\0"] * len(texts)
    b.texts = list(texts)
    b._first_empty = True
    return b.build()
