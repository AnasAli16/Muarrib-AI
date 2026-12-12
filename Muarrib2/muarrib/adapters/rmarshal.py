"""Ruby Marshal 4.8 (RPG Maker XP/VX/VX Ace .rxdata/.rvdata/.rvdata2): read the object tree and
note where every String's bytes are, so strings can be replaced in place.

Marshal refers to earlier objects and symbols by their index, never by byte offset, so
replacing a string's bytes (and its length) changes nothing else: every other byte is copied
as it was. User-defined binary data (Table, Color, Tone) is kept as raw bytes.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field


@dataclass
class RStr:
    """A Ruby String: its text and where its length+bytes sit in the stream."""
    raw: bytes
    start: int   # first byte of the length field
    end: int     # one past its last byte

    @property
    def text(self) -> str:
        return self.raw.decode("utf-8", "replace")


@dataclass
class RObj:
    cls: str
    ivars: dict = field(default_factory=dict)

    def get(self, name: str, default=None):
        return self.ivars.get("@" + name, default)


@dataclass
class RUser:
    cls: str
    data: bytes


class Loader:
    def __init__(self, data: bytes):
        self.b, self.p = data, 0
        self.syms: list[str] = []
        self.objs: list = []
        if data[:2] != b"\x04\x08":
            raise ValueError("ليس ملف Ruby Marshal 4.8")
        self.p = 2

    def byte(self) -> int:
        v = self.b[self.p]
        self.p += 1
        return v

    def long(self) -> int:
        c = struct.unpack_from("b", self.b, self.p)[0]
        self.p += 1
        if c == 0:
            return 0
        if 4 < c < 128:
            return c - 5
        if -129 < c < -4:
            return c + 5
        if c > 0:
            v = int.from_bytes(self.b[self.p:self.p + c], "little")
            self.p += c
            return v
        n = -c
        v = int.from_bytes(self.b[self.p:self.p + n], "little")
        self.p += n
        return v - (1 << (8 * n))

    def raw(self) -> bytes:
        n = self.long()
        v = self.b[self.p:self.p + n]
        self.p += n
        return v

    def symbol(self) -> str:
        t = self.byte()
        if t == ord(":"):
            s = self.raw().decode("utf-8", "replace")
            self.syms.append(s)
            return s
        if t == ord(";"):
            return self.syms[self.long()]
        if t == ord("I"):  # symbol with encoding
            s = self.symbol()
            for _ in range(self.long()):
                self.symbol()
                self.load()
            return s
        raise ValueError(f"symbol expected at {self.p - 1}")

    def _add(self, obj):
        self.objs.append(obj)
        return obj

    def load(self):
        t = chr(self.byte())
        if t == "0":
            return None
        if t == "T":
            return True
        if t == "F":
            return False
        if t == "i":
            return self.long()
        if t in (":", ";"):
            self.p -= 1
            return self.symbol()
        if t == "@":
            return self.objs[self.long()]
        if t == "I":  # an object with instance variables (a String with its encoding)
            obj = self.load()
            for _ in range(self.long()):
                self.symbol()
                self.load()
            return obj
        if t == '"':
            start = self.p
            data = self.raw()
            return self._add(RStr(data, start, self.p))
        if t == "f":
            v = self.raw()
            return self._add(float(v.split(b"\0")[0]) if v not in (b"inf", b"-inf", b"nan") else 0.0)
        if t == "l":
            sign = self.byte()
            n = self.long() * 2
            v = int.from_bytes(self.b[self.p:self.p + n], "little")
            self.p += n
            return self._add(v if sign == ord("+") else -v)
        if t == "[":
            arr = self._add([])
            for _ in range(self.long()):
                arr.append(self.load())
            return arr
        if t in ("{", "}"):
            h = self._add({})
            pairs = []
            for _ in range(self.long()):
                k = self.load()
                pairs.append((k, self.load()))
            for k, v in pairs:
                try:
                    h[k] = v
                except TypeError:
                    h[id(k)] = v
            if t == "}":
                self.load()  # default value
            return h
        if t == "o":
            obj = self._add(RObj(self.symbol()))
            for _ in range(self.long()):
                k = self.symbol()
                obj.ivars[k] = self.load()
            return obj
        if t == "u":
            cls = self.symbol()
            return self._add(RUser(cls, self.raw()))
        if t == "U":
            cls = self.symbol()
            obj = self._add(RObj(cls))
            obj.ivars["@__data__"] = self.load()
            return obj
        if t == "S":
            obj = self._add(RObj(self.symbol()))
            for _ in range(self.long()):
                k = self.symbol()
                obj.ivars["@" + k] = self.load()
            return obj
        if t in ("e", "C"):
            self.symbol()
            return self.load()
        if t == "/":
            self._add(self.raw())
            self.byte()
            return None
        if t in ("c", "m", "M"):
            return self._add(self.raw().decode("utf-8", "replace"))
        if t == "d":
            self.symbol()
            return self.load()
        raise ValueError(f"نوع Marshal غير معروف {t!r} عند {self.p - 1}")


def load(data: bytes):
    return Loader(data).load()


def _long(n: int) -> bytes:
    if n == 0:
        return b"\0"
    if 0 < n < 123:
        return struct.pack("b", n + 5)
    out = b""
    v = n
    while v:
        out += bytes([v & 0xFF])
        v >>= 8
    return bytes([len(out)]) + out


def array_items(data: bytes) -> tuple[int, list[int], int]:
    """For a file holding one top-level Array: (byte offset of its length field, start offset of
    each item, end of the data)."""
    loader = Loader(data)
    if data[2:3] != b"[":
        raise ValueError("الملف ليس مصفوفة Marshal")
    loader.p = 3
    count_at = loader.p
    n = loader.long()
    starts = []
    for _ in range(n):
        starts.append(loader.p)
        loader.load()
    return count_at, starts, loader.p


def script_entry(script_id: int, title: str, code: str) -> bytes:
    """One RPG Maker script entry [id, title, zlib(code)] as Marshal bytes. Plain Strings, no
    symbols: a new symbol here would shift the numbers of the symbols defined after it."""
    import zlib
    t = title.encode("utf-8")
    z = zlib.compress(code.encode("utf-8"))
    return (b"[" + _long(3) + b"i" + _long(script_id) + b'"' + _long(len(t)) + t
            + b'"' + _long(len(z)) + z)


def insert_item(data: bytes, index: int, item: bytes) -> bytes:
    """data (one top-level Array) with item inserted before item number index."""
    count_at, starts, end = array_items(data)
    at = starts[index] if index < len(starts) else end
    head = data[:3] + _long(len(starts) + 1)
    old_count_end = starts[0] if starts else end
    return head + data[old_count_end:at] + item + data[at:]


def replace(data: bytes, changes: list[tuple[RStr, str]]) -> bytes:
    """data with each string's text replaced (its length field rewritten)."""
    out, pos = bytearray(), 0
    # one string object can be reached from two places (a Marshal link "@"): replaced once
    unique = {}
    for s, text in changes:
        unique.setdefault(s.start, (s, text))
    for s, text in sorted(unique.values(), key=lambda c: c[0].start):
        b = text.encode("utf-8")
        out += data[pos:s.start] + _long(len(b)) + b
        pos = s.end
    out += data[pos:]
    return bytes(out)
