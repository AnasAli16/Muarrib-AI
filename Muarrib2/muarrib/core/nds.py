"""Nintendo DS ROMs (.nds): the NitroFS file system, read, and written back with some files changed.

A changed file that still fits its place is written there; a bigger one goes after the ROM's end
(aligned), and the FAT, the used size, the chip capacity and the header CRC follow. Everything else
(code, overlays, banner, the other files) keeps its bytes.
"""
from __future__ import annotations

import struct


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


class Rom:
    def __init__(self, data: bytes):
        if len(data) < 0x200:
            raise ValueError("ليس ملف NDS")
        self.data = bytearray(data)
        self.fnt, self.fnt_size, self.fat, self.fat_size = struct.unpack("<IIII", data[0x40:0x50])
        if not (0x200 <= self.fat < len(data) and 0x200 <= self.fnt < len(data)):
            raise ValueError("ليس ملف NDS")
        self.files: dict[str, int] = {}  # path -> file id
        self._read_dir(0xF000, "")

    def _read_dir(self, did: int, prefix: str) -> None:
        d = self.data
        e = self.fnt + (did & 0xFFF) * 8
        sub, fid, _ = struct.unpack("<IHH", d[e:e + 8])
        o = self.fnt + sub
        while True:
            b = d[o]
            o += 1
            if b == 0:
                break
            name = d[o:o + (b & 0x7F)].decode("latin-1")
            o += b & 0x7F
            if b & 0x80:
                child = struct.unpack("<H", d[o:o + 2])[0]
                o += 2
                self._read_dir(child, prefix + name + "/")
            else:
                self.files[prefix + name] = fid
                fid += 1

    def span(self, fid: int) -> tuple[int, int]:
        return struct.unpack("<II", self.data[self.fat + 8 * fid:self.fat + 8 * fid + 8])

    def read(self, path: str) -> bytes:
        s, e = self.span(self.files[path])
        return bytes(self.data[s:e])

    def build(self, changes: dict[str, bytes]) -> bytes:
        d = self.data[:]
        # where the next thing in the ROM starts: another file, the code, the banner, the tables
        heads = {struct.unpack("<I", d[o:o + 4])[0] for o in (0x20, 0x30, 0x40, 0x48, 0x50, 0x58, 0x68, 0x80)}
        ends = sorted({self.span(i)[0] for i in range(self.fat_size // 8)} | {x for x in heads if x} | {len(d)})
        for path, blob in changes.items():
            fid = self.files[path]
            s, e = self.span(fid)
            room = next(x for x in ends if x > s) - s if s < len(d) else 0  # up to the next file
            if len(blob) <= room:
                d[s:s + len(blob)] = blob
                d[s + len(blob):s + room] = b"\xff" * (room - len(blob))
                new_s = s
            else:
                d += b"\xff" * (-len(d) % 0x200)
                new_s = len(d)
                d += blob
            struct.pack_into("<II", d, self.fat + 8 * fid, new_s, new_s + len(blob))
        used = max(len(d), struct.unpack("<I", d[0x80:0x84])[0])
        struct.pack_into("<I", d, 0x80, used)
        cap = d[0x14]
        while (0x20000 << cap) < len(d):
            cap += 1
        d[0x14] = cap
        struct.pack_into("<H", d, 0x15E, crc16(bytes(d[:0x15E])))
        return bytes(d)


def new_rom(files: dict[str, bytes]) -> bytes:
    """A tiny ROM with the files in one folder level (tests)."""
    head = bytearray(0x200)
    head[:12] = b"MUARRIBTEST\0"
    dirs: dict[str, list] = {}
    for p, b in files.items():
        dname, _, name = p.rpartition("/")
        dirs.setdefault(dname, []).append((name, b))
    names = list(dirs)
    if "" not in dirs:
        names.insert(0, "")
        dirs[""] = []
    subdirs = [n for n in names if n]
    # file ids: root files first, then each folder's
    order = [("", n, b) for n, b in dirs[""]] + [(dn, n, b) for dn in subdirs for n, b in dirs[dn]]
    n_dirs = 1 + len(subdirs)
    main = bytearray()
    subs = []
    fid = 0
    sub_root = bytearray()
    for n, _b in dirs[""]:
        sub_root += bytes([len(n)]) + n.encode()
    for i, dn in enumerate(subdirs):
        sub_root += bytes([0x80 | len(dn)]) + dn.encode() + struct.pack("<H", 0xF001 + i)
    sub_root += b"\0"
    subs.append((sub_root, 0, n_dirs))
    fid = len(dirs[""])
    for dn in subdirs:
        s = bytearray()
        for n, _b in dirs[dn]:
            s += bytes([len(n)]) + n.encode()
        s += b"\0"
        subs.append((s, fid, 0xF000))
        fid += len(dirs[dn])
    off = 8 * n_dirs
    tables = bytearray()
    for s, first, third in subs:
        main += struct.pack("<IHH", off + len(tables), first, third)
        tables += s
    fnt = main + tables
    fnt_off = 0x200
    fat_off = fnt_off + len(fnt) + (-(fnt_off + len(fnt)) % 4)
    data_off = fat_off + 8 * len(order)
    data_off += -data_off % 0x200
    fat = bytearray()
    body = bytearray()
    for _dn, _n, b in order:
        body += b"\xff" * (-len(body) % 0x200)
        fat += struct.pack("<II", data_off + len(body), data_off + len(body) + len(b))
        body += b
    rom = bytearray(head)
    struct.pack_into("<IIII", rom, 0x40, fnt_off, len(fnt), fat_off, len(fat))
    rom += fnt + b"\0" * (fat_off - fnt_off - len(fnt)) + fat
    rom += b"\0" * (data_off - len(rom)) + body
    struct.pack_into("<I", rom, 0x80, len(rom))
    struct.pack_into("<H", rom, 0x15E, crc16(bytes(rom[:0x15E])))
    return bytes(rom)
