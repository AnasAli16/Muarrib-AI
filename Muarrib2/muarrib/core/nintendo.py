"""Nintendo archive formats used by Switch (and Wii U / 3DS) games, read and written by Muarrib:

Yaz0   the classic LZ compression (.szs, .yaz0): decompress, and compress (real LZ, so files stay small)
zstd   Switch games' .zs files (the zstandard library)
SARC   the archive (.sarc, and inside .szs / .zs / .pack / .arc): files by name, rebuilt byte-exactly
       for everything not changed (alignment kept per file)

These work on files the user extracted from their own copy of the game: Muarrib decrypts nothing.
"""
from __future__ import annotations

import struct


# ------------------------------------------------------------------ Yaz0
def yaz0_decompress(data: bytes) -> bytes:
    if data[:4] != b"Yaz0":
        raise ValueError("ليس ملف Yaz0")
    size = struct.unpack(">I", data[4:8])[0]
    out = bytearray()
    src = 16
    while len(out) < size:
        code = data[src]
        src += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if code & (0x80 >> bit):
                out.append(data[src])
                src += 1
            else:
                b1, b2 = data[src], data[src + 1]
                src += 2
                dist = ((b1 & 0x0F) << 8 | b2) + 1
                n = b1 >> 4
                if n == 0:
                    n = data[src] + 0x12
                    src += 1
                else:
                    n += 2
                start = len(out) - dist
                for i in range(n):
                    out.append(out[start + i])
    return bytes(out)


def yaz0_compress(data: bytes, alignment: int = 0) -> bytes:
    """Yaz0 with a simple hash-chain LZ search (window 4096, matches 3-273)."""
    out = bytearray(b"Yaz0" + struct.pack(">II", len(data), alignment) + b"\0" * 4)
    n = len(data)
    pos = 0
    heads: dict[bytes, list[int]] = {}
    while pos < n:
        code_at = len(out)
        out.append(0)
        code = 0
        for bit in range(8):
            if pos >= n:
                break
            best_len, best_dist = 0, 0
            if pos + 3 <= n:
                key = data[pos:pos + 3]
                cands = heads.get(key, [])
                for c in reversed(cands[-24:]):
                    if pos - c > 0x1000:
                        break
                    ln = 3
                    mx = min(0x111, n - pos)
                    while ln < mx and data[c + ln] == data[pos + ln]:
                        ln += 1
                    if ln > best_len:
                        best_len, best_dist = ln, pos - c
                        if ln == mx:
                            break
            if best_len >= 3:
                d = best_dist - 1
                if best_len >= 0x12:
                    out += bytes([d >> 8, d & 0xFF, best_len - 0x12])
                else:
                    out += bytes([((best_len - 2) << 4) | (d >> 8), d & 0xFF])
                for i in range(best_len):
                    if pos + i + 3 <= n:
                        heads.setdefault(data[pos + i:pos + i + 3], []).append(pos + i)
                pos += best_len
            else:
                code |= 0x80 >> bit
                out.append(data[pos])
                if pos + 3 <= n:
                    heads.setdefault(data[pos:pos + 3], []).append(pos)
                pos += 1
        out[code_at] = code
    return bytes(out)


# ------------------------------------------------------------------ zstd
def zstd_decompress(data: bytes) -> bytes:
    import zstandard
    return zstandard.ZstdDecompressor().decompress(data, max_output_size=1 << 30)


def zstd_compress(data: bytes) -> bytes:
    import zstandard
    return zstandard.ZstdCompressor(level=19).compress(data)


def unpack_any(data: bytes) -> tuple[bytes, str]:
    """(plain bytes, how it was packed: "yaz0" / "zstd" / "")."""
    if data[:4] == b"Yaz0":
        return yaz0_decompress(data), "yaz0"
    if data[:4] == b"\x28\xb5\x2f\xfd":
        return zstd_decompress(data), "zstd"
    return data, ""


def pack_as(data: bytes, how: str) -> bytes:
    if how == "yaz0":
        return yaz0_compress(data)
    if how == "zstd":
        return zstd_compress(data)
    return data


# ------------------------------------------------------------------ SARC
def _sarc_hash(name: bytes, key: int) -> int:
    h = 0
    for c in name:
        h = (h * key + (c if c < 0x80 else c - 0x100)) & 0xFFFFFFFF
    return h


class Sarc:
    """A SARC archive: .files {name: bytes} in their order, rebuilt with the same byte order, hash
    key and data alignment."""

    def __init__(self, data: bytes):
        if data[:4] != b"SARC":
            raise ValueError("ليس أرشيف SARC")
        bom = data[6:8]
        self.le = bom == b"\xff\xfe"
        e = "<" if self.le else ">"
        self.e = e
        _hlen, _bom, _size, data_off, self.version, _ = struct.unpack(e + "HHIIHH", data[4:20])
        sfat = 20
        if data[sfat:sfat + 4] != b"SFAT":
            raise ValueError("أرشيف SARC تالف (SFAT)")
        _l, count, self.key = struct.unpack(e + "HHI", data[sfat + 4:sfat + 12])
        nodes = []
        for i in range(count):
            h, attr, start, end = struct.unpack(e + "IIII", data[sfat + 12 + 16 * i:sfat + 28 + 16 * i])
            nodes.append((h, attr, start, end))
        sfnt = sfat + 12 + 16 * count
        if data[sfnt:sfnt + 4] != b"SFNT":
            raise ValueError("أرشيف SARC تالف (SFNT)")
        names_at = sfnt + 8
        self.files: dict[str, bytes] = {}
        self.align: dict[str, int] = {}
        for i, (h, attr, start, end) in enumerate(nodes):
            if attr & 0x01000000:
                off = names_at + (attr & 0xFFFF) * 4
                name = data[off:data.index(b"\0", off)].decode("utf-8")
            else:
                name = f"{h:08x}.bin"
            self.files[name] = data[data_off + start:data_off + end]
            # the alignment this file had in the original (the largest power of two dividing its offset)
            a = 4
            while a < 0x2000 and (data_off + start) % (a * 2) == 0:
                a *= 2
            self.align[name] = a

    def build(self) -> bytes:
        e = self.e
        names = sorted(self.files, key=lambda n: _sarc_hash(n.encode("utf-8"), self.key))
        name_tab = bytearray()
        name_off = {}
        for n in names:
            name_off[n] = len(name_tab) // 4
            b = n.encode("utf-8") + b"\0"
            name_tab += b + b"\0" * (-len(b) % 4)
        sfat_len = 12 + 16 * len(names)
        head_len = 20 + sfat_len + 8 + len(name_tab)
        data_align = max(self.align.values(), default=4)
        data_off = head_len + (-head_len % data_align)
        body = bytearray()
        nodes = bytearray()
        for n in names:
            a = self.align.get(n, 4)
            pad = (-(data_off + len(body))) % a
            body += b"\0" * pad
            start = len(body)
            body += self.files[n]
            nodes += struct.pack(e + "IIII", _sarc_hash(n.encode("utf-8"), self.key), 0x01000000 | name_off[n],
                                 start, len(body))
        total = data_off + len(body)
        out = bytearray()
        out += b"SARC" + struct.pack(e + "HH", 0x14, 0xFEFF) + struct.pack(e + "IIHH", total, data_off, self.version, 0)
        out += b"SFAT" + struct.pack(e + "HHI", 0xC, len(names), self.key) + nodes
        out += b"SFNT" + struct.pack(e + "HH", 8, 0) + name_tab
        out += b"\0" * (data_off - len(out))
        out += body
        return bytes(out)


def new_sarc(files: dict[str, bytes], little_endian: bool = True) -> bytes:
    """A SARC from scratch (tests, and archives Muarrib makes)."""
    s = Sarc.__new__(Sarc)
    s.le, s.e, s.version, s.key = little_endian, "<" if little_endian else ">", 0x0100, 0x65
    s.files, s.align = dict(files), {n: 4 for n in files}
    return s.build()
