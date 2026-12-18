"""MSBT: Nintendo's message files (Switch, Wii U, 3DS). Read, and rebuilt with only the text changed.

The header, LBL1 (labels), ATR1, TSY1, NLI1 and any other section are kept byte for byte; TXT2 is
rewritten. Control tags in the text become protected codes that arabic.prepare keeps whole:
  {E:group.type:PARAMS-HEX}   a tag (colour, ruby, a name, a pause...)
  {F:group.type}              the end of a tag (newer games)
"""
from __future__ import annotations

import re
import struct

TAG_RE = re.compile(r"\{E:(\d+)\.(\d+):([0-9a-f]*)\}|\{F:(\d+)\.(\d+)\}")
_ENC = {0: "utf-8", 1: "utf-16", 2: "utf-32"}


class Msbt:
    def __init__(self, data: bytes):
        if data[:8] != b"MsgStdBn":
            raise ValueError("ليس ملف MSBT")
        self.le = data[8:10] == b"\xff\xfe"
        e = self.e = "<" if self.le else ">"
        self.encoding = data[0x0C]
        self.head = bytearray(data[:0x20])
        n = struct.unpack(e + "H", data[0x0E:0x10])[0]
        self.sections: list[tuple[bytes, bytes]] = []   # (magic, body) in file order
        off = 0x20
        for _ in range(n):
            magic = data[off:off + 4]
            size = struct.unpack(e + "I", data[off + 4:off + 8])[0]
            self.sections.append((magic, data[off + 16:off + 16 + size]))
            off += 16 + size
            off += -off % 16
        self.texts: list[str] = self._read_txt2()
        self.labels: dict[int, str] = self._read_lbl1()

    # ------------------------------------------------------------------ reading
    def _section(self, magic: bytes) -> bytes | None:
        return next((b for m, b in self.sections if m == magic), None)

    def _read_lbl1(self) -> dict[int, str]:
        b = self._section(b"LBL1")
        out: dict[int, str] = {}
        if not b:
            return out
        e = self.e
        slots = struct.unpack(e + "I", b[:4])[0]
        for i in range(slots):
            count, off = struct.unpack(e + "II", b[4 + 8 * i:12 + 8 * i])
            for _ in range(count):
                ln = b[off]
                name = b[off + 1:off + 1 + ln].decode("utf-8", "replace")
                idx = struct.unpack(e + "I", b[off + 1 + ln:off + 5 + ln])[0]
                out[idx] = name
                off += 5 + ln
        return out

    def _unit(self) -> int:
        return {0: 1, 1: 2, 2: 4}.get(self.encoding, 2)

    def _read_txt2(self) -> list[str]:
        b = self._section(b"TXT2")
        if b is None:
            return []
        e = self.e
        n = struct.unpack(e + "I", b[:4])[0]
        offs = list(struct.unpack(e + f"{n}I", b[4:4 + 4 * n])) + [len(b)]
        return [self._decode(b[offs[i]:offs[i + 1]]) for i in range(n)]

    def _decode(self, raw: bytes) -> str:
        e, w = self.e, self._unit()
        fmt = {1: "B", 2: "H", 4: "I"}[w]
        out = []
        i = 0
        utf8 = bytearray()

        def flush():
            if utf8:
                out.append(utf8.decode("utf-8", "replace"))
                utf8.clear()
        while i + w <= len(raw):
            c = struct.unpack(e + fmt, raw[i:i + w])[0]
            if c == 0:
                break
            if c == 0x0E:
                flush()
                g, t, size = struct.unpack(e + "HHH", raw[i + w:i + w + 6])
                params = raw[i + w + 6:i + w + 6 + size]
                out.append(f"{{E:{g}.{t}:{params.hex()}}}")
                i += w + 6 + size
                continue
            if c == 0x0F:
                flush()
                g, t = struct.unpack(e + "HH", raw[i + w:i + w + 4])
                out.append(f"{{F:{g}.{t}}}")
                i += w + 4
                continue
            if w == 1:
                utf8.append(c)
            elif w == 2 and 0xD800 <= c < 0xDC00 and i + 4 <= len(raw):  # surrogate pair
                lo = struct.unpack(e + "H", raw[i + 2:i + 4])[0]
                out.append(chr(0x10000 + ((c - 0xD800) << 10) + (lo - 0xDC00)))
                i += 2
            else:
                out.append(chr(c))
            i += w
        flush()
        return "".join(out)

    # ------------------------------------------------------------------ writing
    def _encode(self, text: str) -> bytes:
        e, w = self.e, self._unit()
        out = bytearray()
        codec = {1: "utf-8", 2: "utf-16-le" if self.le else "utf-16-be", 4: "utf-32-le" if self.le else "utf-32-be"}[w]
        fmt = {1: "B", 2: "H", 4: "I"}[w]
        pos = 0
        for m in TAG_RE.finditer(text):
            out += text[pos:m.start()].encode(codec)
            if m.group(1) is not None:
                params = bytes.fromhex(m.group(3))
                out += struct.pack(e + fmt, 0x0E) + struct.pack(e + "HHH", int(m.group(1)), int(m.group(2)), len(params)) + params
            else:
                out += struct.pack(e + fmt, 0x0F) + struct.pack(e + "HH", int(m.group(4)), int(m.group(5)))
            pos = m.end()
        out += text[pos:].encode(codec)
        out += b"\0" * w
        return bytes(out)

    def build(self) -> bytes:
        e = self.e
        n = len(self.texts)
        blobs = [self._encode(t) for t in self.texts]
        txt = bytearray(struct.pack(e + "I", n))
        off = 4 + 4 * n
        for b in blobs:
            txt += struct.pack(e + "I", off)
            off += len(b)
        for b in blobs:
            txt += b
        out = bytearray(self.head)
        for magic, body in self.sections:
            if magic == b"TXT2":
                body = bytes(txt)
            out += magic + struct.pack(e + "I", len(body)) + b"\0" * 8 + body
            out += b"\xab" * (-len(out) % 16)
        struct.pack_into(e + "I", out, 0x12, len(out))
        return bytes(out)

    # ------------------------------------------------------------------ for Muarrib
    def entries(self) -> list[tuple[str, str]]:
        """[(label, text)] in text order."""
        return [(self.labels.get(i, str(i)), t) for i, t in enumerate(self.texts)]


def new_msbt(entries: list[tuple[str, str]], little_endian: bool = True) -> bytes:
    """A small UTF-16 MSBT (LBL1 + TXT2), for tests."""
    e = "<" if little_endian else ">"
    slots = 101
    buckets: dict[int, list] = {}
    for i, (name, _t) in enumerate(entries):
        h = 0
        for c in name.encode():
            h = (h * 0x492 + c) & 0xFFFFFFFF
        buckets.setdefault(h % slots, []).append((name, i))
    lbl = bytearray(struct.pack(e + "I", slots))
    body = bytearray()
    base = 4 + 8 * slots
    for s in range(slots):
        items = buckets.get(s, [])
        lbl += struct.pack(e + "II", len(items), base + len(body))
        for name, i in items:
            nb = name.encode()
            body += bytes([len(nb)]) + nb + struct.pack(e + "I", i)
    lbl += body
    head = bytearray(b"MsgStdBn" + (b"\xff\xfe" if little_endian else b"\xfe\xff") + b"\0\0" + bytes([1, 3])
                     + struct.pack(e + "HH", 2, 0) + b"\0" * 4 + b"\0" * 10)
    m = Msbt.__new__(Msbt)
    m.le, m.e, m.encoding, m.head = little_endian, e, 1, head
    m.sections = [(b"LBL1", bytes(lbl)), (b"TXT2", b"")]
    m.texts = [t for _n, t in entries]
    return m.build()
