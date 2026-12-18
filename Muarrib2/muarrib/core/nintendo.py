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


# ------------------------------------------------------------------ LZ10 / LZ11 (Nintendo DS, GBA)
def lz_decompress(data: bytes) -> bytes:
    kind = data[0]
    size = int.from_bytes(data[1:4], "little")
    src = 4
    if size == 0:
        size = int.from_bytes(data[4:8], "little")
        src = 8
    out = bytearray()
    while len(out) < size:
        flags = data[src]
        src += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if not flags & (0x80 >> bit):
                out.append(data[src])
                src += 1
                continue
            if kind == 0x10:
                b1, b2 = data[src], data[src + 1]
                src += 2
                n = (b1 >> 4) + 3
                disp = ((b1 & 0xF) << 8 | b2) + 1
            else:  # 0x11
                b1 = data[src]
                ind = b1 >> 4
                if ind == 0:
                    n = (((b1 & 0xF) << 4) | (data[src + 1] >> 4)) + 0x11
                    disp = (((data[src + 1] & 0xF) << 8) | data[src + 2]) + 1
                    src += 3
                elif ind == 1:
                    n = (((b1 & 0xF) << 12) | (data[src + 1] << 4) | (data[src + 2] >> 4)) + 0x111
                    disp = (((data[src + 2] & 0xF) << 8) | data[src + 3]) + 1
                    src += 4
                else:
                    n = ind + 1
                    disp = (((b1 & 0xF) << 8) | data[src + 1]) + 1
                    src += 2
            start = len(out) - disp
            for i in range(n):
                out.append(out[start + i])
    return bytes(out[:size])


def lz10_compress(data: bytes) -> bytes:
    """LZ10 with a simple search (window 4096, matches 3-18)."""
    n = len(data)
    out = bytearray(bytes([0x10]) + n.to_bytes(3, "little")) if n < 1 << 24 else bytearray(b"\x10\0\0\0" + n.to_bytes(4, "little"))
    pos = 0
    heads: dict[bytes, list[int]] = {}
    while pos < n:
        flag_at = len(out)
        out.append(0)
        flags = 0
        for bit in range(8):
            if pos >= n:
                break
            best, dist = 0, 0
            if pos + 3 <= n:
                for c in reversed(heads.get(data[pos:pos + 3], [])[-16:]):
                    if pos - c > 0x1000:
                        break
                    ln = 3
                    mx = min(18, n - pos)
                    while ln < mx and data[c + ln] == data[pos + ln]:
                        ln += 1
                    if ln > best and pos - c >= 2:  # some decoders dislike distance 1
                        best, dist = ln, pos - c
            if best >= 3:
                flags |= 0x80 >> bit
                d = dist - 1
                out += bytes([((best - 3) << 4) | (d >> 8), d & 0xFF])
                step = best
            else:
                out.append(data[pos])
                step = 1
            for i in range(step):
                if pos + i + 3 <= n:
                    heads.setdefault(data[pos + i:pos + i + 3], []).append(pos + i)
            pos += step
        out[flag_at] = flags
    out += b"\0" * (-len(out) % 4)
    return bytes(out)


def _is_lz(data: bytes) -> bool:
    if len(data) < 8 or data[0] not in (0x10, 0x11):
        return False
    size = int.from_bytes(data[1:4], "little")
    return 0 < size < 64 << 20 and size >= len(data) // 2  # plausible only: the caller checks the result


# ------------------------------------------------------------------ U8 (Wii)
class U8:
    def __init__(self, data: bytes):
        if data[:4] != b"\x55\xaa\x38\x2d":
            raise ValueError("ليس أرشيف U8")
        root_off, self.head_size, self.data_off = struct.unpack(">III", data[4:16])
        total = struct.unpack(">I", data[root_off + 8:root_off + 12])[0]
        # node: type (1 = folder), name offset (24 bits), data offset / parent, size / end of folder
        nodes = [struct.unpack(">BBHII", data[root_off + 12 * i:root_off + 12 * i + 12]) for i in range(total)]
        strings = root_off + 12 * total
        self.nodes = []  # (is_dir, name, a, b) with a/b = parent/next for folders
        self.files: dict[str, bytes] = {}
        path_stack: list[tuple[int, str]] = []
        for i, (typ, nhi, nlo, a, b) in enumerate(nodes):
            noff = (nhi << 16) | nlo
            name = data[strings + noff:data.index(b"\0", strings + noff)].decode("latin-1")
            while path_stack and path_stack[-1][0] <= i:
                path_stack.pop()
            if typ == 1:
                self.nodes.append((True, name, a, b))
                if i:
                    path_stack.append((b, name))
            else:
                full = "/".join([p for _e, p in path_stack] + [name])
                self.nodes.append((False, full, a, b))
                self.files[full] = data[a:a + b]
        self.order = [n[1] for n in self.nodes if not n[0]]
        self._raw_nodes = nodes
        self._strings = data[strings:root_off + self.head_size]
        self._root_off = root_off

    def build(self) -> bytes:
        head = bytearray(b"\x55\xaa\x38\x2d" + struct.pack(">III", self._root_off, self.head_size, 0) + b"\xcc" * 16)
        head += b"\0" * (self._root_off - len(head))
        table = bytearray()
        body = bytearray()
        data_off = self._root_off + self.head_size
        data_off += -data_off % 0x40
        it = iter(self.order)
        for (typ, nhi, nlo, a, b), node in zip(self._raw_nodes, self.nodes):
            if typ == 1:
                table += struct.pack(">BBHII", typ, nhi, nlo, a, b)
            else:
                blob = self.files[next(it)]
                body += b"\0" * (-(data_off + len(body)) % 0x20)
                table += struct.pack(">BBHII", typ, nhi, nlo, data_off + len(body), len(blob))
                body += blob
        out = head + table + self._strings
        out += b"\0" * (data_off - len(out))
        struct.pack_into(">I", out, 12, data_off)
        return bytes(out + body)


# ------------------------------------------------------------------ RARC (GameCube, Wii)
class Rarc:
    def __init__(self, data: bytes):
        if data[:4] != b"RARC":
            raise ValueError("ليس أرشيف RARC")
        self.raw = bytearray(data)
        _size, _hl, data_off, _dl = struct.unpack(">IIII", data[4:20])
        self.data_off = data_off + 0x20
        info = 0x20
        _nn, _no, n_ent, ent_off, _ss, str_off = struct.unpack(">IIIIII", data[info:info + 24])
        self.ent_off, self.n_ent = ent_off + info, n_ent
        strs = str_off + info
        self.entries = []  # index, name, data offset, size (files only)
        self.files: dict[str, bytes] = {}
        for i in range(n_ent):
            o = self.ent_off + 20 * i
            fid, _h, flags, noff, doff, size = struct.unpack(">HHHHII", data[o:o + 16])
            if flags >> 8 & 0x02 or fid == 0xFFFF:  # folder
                continue
            name = data[strs + noff:data.index(b"\0", strs + noff)].decode("latin-1")
            key = f"{i}:{name}"
            self.entries.append((i, key, doff, size))
            self.files[key] = data[self.data_off + doff:self.data_off + doff + size]

    def build(self) -> bytes:
        out = bytearray(self.raw[:self.data_off])
        body = bytearray()
        for i, key, _doff, _size in sorted(self.entries, key=lambda e: e[2]):
            blob = self.files[key]
            o = self.ent_off + 20 * i
            struct.pack_into(">II", out, o + 8, len(body), len(blob))
            body += blob + b"\0" * (-len(blob) % 0x20)
        struct.pack_into(">I", out, 4, len(out) + len(body))
        struct.pack_into(">II", out, 0x10, len(body), len(body))  # data length (and in-memory length)
        return bytes(out + body)


# ------------------------------------------------------------------ NARC (Nintendo DS)
class Narc:
    def __init__(self, data: bytes):
        if data[:4] != b"NARC":
            raise ValueError("ليس أرشيف NARC")
        hs = struct.unpack("<H", data[12:14])[0]
        o = hs
        btaf_size, n = struct.unpack("<IH", data[o + 4:o + 10])
        spans = [struct.unpack("<II", data[o + 12 + 8 * i:o + 20 + 8 * i]) for i in range(n)]
        o += btaf_size
        btnf_size = struct.unpack("<I", data[o + 4:o + 8])[0]
        self.btnf = data[o:o + btnf_size]
        o += btnf_size
        self.gmif_at = o
        base = o + 8
        self.head = data[:hs]
        self.files = {str(i): data[base + s:base + e] for i, (s, e) in enumerate(spans)}

    def build(self) -> bytes:
        n = len(self.files)
        body = bytearray()
        spans = []
        for i in range(n):
            blob = self.files[str(i)]
            spans.append((len(body), len(body) + len(blob)))
            body += blob + b"\xff" * (-len(blob) % 4)
        btaf = b"BTAF" + struct.pack("<IHH", 12 + 8 * n, n, 0) + b"".join(struct.pack("<II", *s) for s in spans)
        gmif = b"GMIF" + struct.pack("<I", 8 + len(body)) + bytes(body)
        head = bytearray(self.head)
        total = len(head) + len(btaf) + len(self.btnf) + len(gmif)
        struct.pack_into("<I", head, 8, total)
        return bytes(head) + btaf + self.btnf + gmif


ARCHIVE_TYPES = {b"SARC": Sarc, b"\x55\xaa\x38\x2d": U8, b"RARC": Rarc, b"NARC": Narc}


def open_archive(plain: bytes):
    cls = ARCHIVE_TYPES.get(plain[:4])
    return cls(plain) if cls else None


# ------------------------------------------------------------------ small archives for tests
def new_u8(files: dict[str, bytes]) -> bytes:
    """U8 with the files under their folders (one level is enough for tests)."""
    groups: dict[str, list] = {}
    for path, blob in files.items():
        d, _, name = path.rpartition("/")
        groups.setdefault(d, []).append((name, blob))
    nodes, names, blobs = [], bytearray(b"\0"), []

    def name_off(n):
        off = len(names)
        names.extend(n.encode("latin-1") + b"\0")
        return off
    nodes.append([1, 0, 0, 0])  # root, end filled below
    for d, items in groups.items():
        if d:
            nodes.append([1, name_off(d), 0, len(nodes) + 1 + len(items)])
        for name, blob in items:
            nodes.append([0, name_off(name), len(blobs), len(blob)])
            blobs.append(blob)
    nodes[0][3] = len(nodes)
    head_size = 12 * len(nodes) + len(names)
    data_off = 0x20 + head_size
    data_off += -data_off % 0x40
    body = bytearray()
    table = bytearray()
    fi = 0
    for typ, noff, a, b in nodes:
        if typ == 0:
            body += b"\0" * (-len(body) % 0x20)
            a = data_off + len(body)
            body += blobs[fi]
            fi += 1
        table += struct.pack(">BBHII", typ, noff >> 16, noff & 0xFFFF, a, b)
    out = bytearray(b"\x55\xaa\x38\x2d" + struct.pack(">III", 0x20, head_size, data_off) + b"\xcc" * 16)
    out += table + names
    out += b"\0" * (data_off - len(out))
    return bytes(out + body)


def new_narc(files: list[bytes]) -> bytes:
    n = Narc.__new__(Narc)
    n.head = bytearray(b"NARC\xfe\xff\x00\x01" + struct.pack("<IHH", 0, 16, 3))
    n.btnf = b"BTNF" + struct.pack("<IIHH", 16, 4, 0, 1)
    n.files = {str(i): b for i, b in enumerate(files)}
    return n.build()


def new_rarc(files: dict[str, bytes]) -> bytes:
    """RARC with one root folder holding the files."""
    names = bytearray(b".\0..\0")
    ents = bytearray()
    body = bytearray()
    root_name = len(names)
    names += b"root\0"
    for i, (name, blob) in enumerate(files.items()):
        off = len(names)
        names += name.encode("latin-1") + b"\0"
        ents += struct.pack(">HHHHIII", i, 0, 0x1100, off, len(body), len(blob), 0)
        body += blob + b"\0" * (-len(blob) % 0x20)
    n = len(files)
    ents += struct.pack(">HHHHIII", 0xFFFF, 0, 0x0200, 0, 0, 0x10, 0)        # "."
    ents += struct.pack(">HHHHIII", 0xFFFF, 0, 0x0200, 2, 0xFFFFFFFF, 0x10, 0)  # ".."
    names += b"\0" * (-len(names) % 0x20)
    info = bytearray(0x20)
    node = b"ROOT" + struct.pack(">IHHI", root_name, 0, n + 2, 0)
    nodes_off = 0x20
    ent_off = nodes_off + 0x20
    str_off = ent_off + len(ents) + (-(ent_off + len(ents)) % 0x20)
    struct.pack_into(">IIIIII", info, 0, 1, nodes_off, n + 2, ent_off, len(names), str_off)
    block = bytearray(info) + node + b"\0" * (0x20 - len(node)) + ents
    block += b"\0" * (str_off - len(block)) + names
    data_rel = len(block)
    out = bytearray(b"RARC" + struct.pack(">IIIIIII", 0, 0x20, data_rel, len(body), len(body), 0, 0)) + block + body
    struct.pack_into(">I", out, 4, len(out))
    return bytes(out)
