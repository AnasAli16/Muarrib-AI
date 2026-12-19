"""ISO 9660 disc images of PlayStation games: PS1 (.bin raw 2352-byte sectors, Mode 2 Form 1, or
Mode 1), PS2 and PSP (.iso, 2048-byte sectors). Files are read by path; changed files are written
back into a copy of the image: in place when they still fit their sectors (games often read files by
their sector number, so they stay where they were), otherwise after the image's end with the
directory entry and the volume size updated. Raw sectors get their headers, EDC and ECC computed.
"""
from __future__ import annotations

import struct
from pathlib import Path

SYNC = b"\x00" + b"\xff" * 10 + b"\x00"

# ---------------------------------------------------------------------------- EDC / ECC
_EDC = []
for _i in range(256):
    _e = _i
    for _ in range(8):
        _e = (_e >> 1) ^ (0xD8018001 if _e & 1 else 0)
    _EDC.append(_e)
_ECC_F, _ECC_B = [0] * 256, [0] * 256
for _i in range(256):
    _j = ((_i << 1) ^ (0x11D if _i & 0x80 else 0)) & 0xFF
    _ECC_F[_i] = _j
    _ECC_B[_i ^ _j] = _i


def edc(data: bytes) -> int:
    e = 0
    for b in data:
        e = (e >> 8) ^ _EDC[(e ^ b) & 0xFF]
    return e


def _ecc_block(sec: bytearray, major_count: int, minor_count: int, major_mult: int, minor_inc: int, dest: int) -> None:
    src = sec[0x0C:]
    size = major_count * minor_count
    f, bl = _ECC_F, _ECC_B
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        a = b = 0
        for _ in range(minor_count):
            t = src[index]
            index += minor_inc
            if index >= size:
                index -= size
            a ^= t
            b ^= t
            a = f[a]
        a = bl[f[a] ^ b]
        sec[dest + major] = a
        sec[dest + major + major_count] = a ^ b


def fix_sector(sec: bytearray) -> None:
    """EDC and ECC of a raw Mode 1 or Mode 2 Form 1 sector, from its data."""
    mode = sec[15]
    if mode == 1:
        struct.pack_into("<I", sec, 0x810, edc(sec[0:0x810]))
        sec[0x814:0x81C] = b"\0" * 8
        _ecc_block(sec, 86, 24, 2, 86, 0x81C)
        _ecc_block(sec, 52, 43, 86, 88, 0x8C8)
    elif mode == 2 and not sec[0x12] & 0x20:  # Form 1
        struct.pack_into("<I", sec, 0x818, edc(sec[0x10:0x818]))
        head = bytes(sec[12:16])
        sec[12:16] = b"\0\0\0\0"  # Mode 2: the ECC is computed with the address zeroed
        _ecc_block(sec, 86, 24, 2, 86, 0x81C)
        _ecc_block(sec, 52, 43, 86, 88, 0x8C8)
        sec[12:16] = head


def _bcd(n: int) -> int:
    return (n // 10) << 4 | n % 10


def new_raw_header(lba: int, mode: int, eof: bool = False) -> bytearray:
    sec = bytearray(2352)
    sec[0:12] = SYNC
    a = lba + 150
    sec[12:16] = bytes([_bcd(a // 4500), _bcd(a // 75 % 60), _bcd(a % 75), mode])
    if mode == 2:
        sub = 0x08 | (0x81 if eof else 0)  # data; end of record and of file on a file's last sector
        sec[16:24] = bytes([0, 0, sub, 0]) * 2
    return sec


# ---------------------------------------------------------------------------- the image
class Entry:
    def __init__(self, path: str, lba: int, size: int, rec_at: int, is_dir: bool):
        self.path, self.lba, self.size, self.rec_at, self.is_dir = path, lba, size, rec_at, is_dir


class Image:
    """Reads an image through a file handle (images are gigabytes); `entries` by path, upper case."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.f = open(self.path, "rb")
        self.raw, self.data_off, self.mode = self._layout()
        pvd = self.sector(16)
        if pvd[1:6] != b"CD001":
            raise ValueError("ليست صورة قرص ISO 9660")
        self.volume_size = struct.unpack("<I", pvd[80:84])[0]
        self.entries: dict[str, Entry] = {}
        root = pvd[156:190]
        self._walk(struct.unpack("<I", root[2:6])[0], struct.unpack("<I", root[10:14])[0], "")

    def close(self):
        self.f.close()

    def _layout(self) -> tuple[bool, int, int]:
        self.f.seek(16 * 2352)
        head = self.f.read(24)
        if head[:12] == SYNC:
            mode = head[15]
            return True, 16 if mode == 1 else 24, mode
        return False, 0, 0

    @property
    def sector_size(self) -> int:
        return 2352 if self.raw else 2048

    def sector(self, lba: int) -> bytes:
        self.f.seek(lba * self.sector_size + self.data_off)
        return self.f.read(2048)

    def read_extent(self, lba: int, size: int) -> bytes:
        if not self.raw:
            self.f.seek(lba * 2048)
            return self.f.read(size)
        out = bytearray()
        n = (size + 2047) // 2048
        self.f.seek(lba * 2352)
        blob = self.f.read(n * 2352)
        for i in range(n):
            out += blob[i * 2352 + self.data_off:i * 2352 + self.data_off + 2048]
        return bytes(out[:size])

    def _walk(self, lba: int, size: int, prefix: str, depth: int = 0) -> None:
        if depth > 32:
            return
        data = self.read_extent(lba, size)
        o = 0
        while o < len(data):
            ln = data[o]
            if ln == 0:  # records don't cross sectors: the rest of this one is padding
                o = (o // 2048 + 1) * 2048
                continue
            rec = data[o:o + ln]
            ext = struct.unpack("<I", rec[2:6])[0]
            sz = struct.unpack("<I", rec[10:14])[0]
            flags = rec[25]
            nl = rec[32]
            name = rec[33:33 + nl]
            rec_at = lba * 2048 + o  # in data bytes: sector lba, offset o within the directory's data
            if name not in (b"\0", b"\1"):
                n = name.decode("latin-1").split(";")[0].rstrip(".")
                path = prefix + n
                is_dir = bool(flags & 2)
                self.entries[path.upper()] = Entry(path, ext, sz, rec_at, is_dir)
                if is_dir:
                    self._walk(ext, sz, path + "/", depth + 1)
            o += ln

    def files(self) -> list[Entry]:
        return [e for e in self.entries.values() if not e.is_dir]

    def read(self, path: str) -> bytes:
        e = self.entries[path.upper()]
        return self.read_extent(e.lba, e.size)

    def read_range(self, path: str, off: int, n: int) -> bytes:
        """Part of a file (archives of gigabytes are never read whole)."""
        e = self.entries[path.upper()]
        off = max(0, min(off, e.size))
        n = max(0, min(n, e.size - off))
        if not self.raw:
            self.f.seek(e.lba * 2048 + off)
            return self.f.read(n)
        first = off // 2048
        data = self.read_extent(e.lba + first, off - first * 2048 + n)
        return data[off - first * 2048:]


# ---------------------------------------------------------------------------- writing
def _sector_pos(raw: bool, lba: int) -> int:
    return lba * (2352 if raw else 2048)


def write_changes(image: Image, out: Path, changes: dict[str, bytes], log=print) -> list[tuple[int, int]]:
    """Writes the changed files into `out` (a copy of the image made by the caller); returns the byte
    ranges of out that changed (for the patch)."""
    raw, mode = image.raw, image.mode
    changed: list[tuple[int, int]] = []
    end_lba = max(image.volume_size, (out.stat().st_size + image.sector_size - 1) // image.sector_size)
    moved = 0
    with open(out, "r+b") as f:
        def put_sectors(lba: int, data: bytes):
            n = (len(data) + 2047) // 2048
            data = data + b"\0" * (n * 2048 - len(data))
            if not raw:
                f.seek(lba * 2048)
                f.write(data)
                changed.append((lba * 2048, n * 2048))
                return
            for i in range(n):
                pos = (lba + i) * 2352
                f.seek(pos)
                old = f.read(2352)
                sec = bytearray(old) if len(old) == 2352 and old[:12] == SYNC else new_raw_header(lba + i, mode, i == n - 1)
                sec[image.data_off:image.data_off + 2048] = data[i * 2048:(i + 1) * 2048]
                fix_sector(sec)
                f.seek(pos)
                f.write(sec)
            changed.append((lba * 2352, n * 2352))

        def put_record(e: Entry, lba: int, size: int):
            # the directory entry: extent and size in both byte orders
            sec_lba, off = divmod(e.rec_at, 2048)
            cur = image.sector(sec_lba) if not raw else image.sector(sec_lba)
            data = bytearray(_read_data_sector(f, raw, image.data_off, sec_lba) or cur)
            struct.pack_into("<I", data, off + 2, lba)
            struct.pack_into(">I", data, off + 6, lba)
            struct.pack_into("<I", data, off + 10, size)
            struct.pack_into(">I", data, off + 14, size)
            put_sectors(sec_lba, bytes(data))

        for path, blob in changes.items():
            e = image.entries[path.upper()]
            room = (e.size + 2047) // 2048
            if (len(blob) + 2047) // 2048 <= room:
                put_sectors(e.lba, blob)
                put_record(e, e.lba, len(blob))
            else:
                lba = end_lba
                put_sectors(lba, blob)
                put_record(e, lba, len(blob))
                end_lba += (len(blob) + 2047) // 2048
                moved += 1
        if end_lba > image.volume_size:
            pvd = bytearray(_read_data_sector(f, raw, image.data_off, 16))
            struct.pack_into("<I", pvd, 80, end_lba)
            struct.pack_into(">I", pvd, 84, end_lba)
            put_sectors(16, bytes(pvd))
    if moved:
        log(f"نُقل {moved} ملفاً كبر عن مكانه إلى آخر القرص: بعض الألعاب تقرأ ملفاتها برقم القطاع فلا تجدها في مكانها الجديد")
    return changed


def write_patches(image: Image, out: Path, patches: dict[str, list[tuple[int, bytes]]]) -> list[tuple[int, int]]:
    """Bytes changed in place inside files of `out` (a copy of the image): {path: [(offset in the file,
    bytes)]}, the files keep their size. Raw sectors get their EDC/ECC again. Returns the changed ranges."""
    changed: list[tuple[int, int]] = []
    ss = image.sector_size
    with open(out, "r+b") as f:
        for path, items in patches.items():
            e = image.entries[path.upper()]
            for off, blob in items:
                if off < 0 or off + len(blob) > e.size:
                    raise ValueError(f"تعديل خارج حدود {path}")
                if not image.raw:
                    f.seek(e.lba * 2048 + off)
                    f.write(blob)
                    changed.append((e.lba * 2048 + off, len(blob)))
                    continue
                pos = 0
                while pos < len(blob):
                    lba = e.lba + (off + pos) // 2048
                    inner = (off + pos) % 2048
                    take = min(2048 - inner, len(blob) - pos)
                    f.seek(lba * ss)
                    sec = bytearray(f.read(ss))
                    sec[image.data_off + inner:image.data_off + inner + take] = blob[pos:pos + take]
                    fix_sector(sec)
                    f.seek(lba * ss)
                    f.write(sec)
                    changed.append((lba * ss, ss))
                    pos += take
    return changed


def _read_data_sector(f, raw: bool, data_off: int, lba: int) -> bytes:
    f.seek(lba * (2352 if raw else 2048) + data_off)
    return f.read(2048)


def new_image(files: dict[str, bytes], raw: bool = False) -> bytes:
    """A small ISO 9660 image with the files in the root (tests); raw: Mode 2 Form 1 2352-byte sectors."""
    names = sorted(files)
    lba = 20
    recs = bytearray()

    def record(name: bytes, ext: int, size: int, flags: int) -> bytes:
        ln = 33 + len(name) + (1 - len(name) % 2)
        r = bytearray(ln)
        r[0] = ln
        struct.pack_into("<I", r, 2, ext)
        struct.pack_into(">I", r, 6, ext)
        struct.pack_into("<I", r, 10, size)
        struct.pack_into(">I", r, 14, size)
        r[25] = flags
        r[32] = len(name)
        r[33:33 + len(name)] = name
        return bytes(r)
    layout = {}
    for n in names:
        layout[n] = lba
        lba += max(1, (len(files[n]) + 2047) // 2048)
    root_lba = 18
    recs += record(b"\0", root_lba, 2048, 2) + record(b"\1", root_lba, 2048, 2)
    for n in names:
        recs += record((n.upper() + ";1").encode(), layout[n], len(files[n]), 0)
    total = lba
    sectors = [b"\0" * 2048] * total
    pvd = bytearray(2048)
    pvd[0], pvd[1:6], pvd[6] = 1, b"CD001", 1
    struct.pack_into("<I", pvd, 80, total)
    struct.pack_into(">I", pvd, 84, total)
    struct.pack_into("<H", pvd, 128, 2048)
    pvd[156:190] = record(b"\0", root_lba, 2048, 2)
    sectors[16] = bytes(pvd)
    term = bytearray(2048)
    term[0], term[1:6], term[6] = 255, b"CD001", 1
    sectors[17] = bytes(term)
    sectors[root_lba] = bytes(recs.ljust(2048, b"\0"))
    for n in names:
        blob = files[n]
        for i in range(max(1, (len(blob) + 2047) // 2048)):
            sectors[layout[n] + i] = blob[i * 2048:(i + 1) * 2048].ljust(2048, b"\0")
    if not raw:
        return b"".join(sectors)
    out = bytearray()
    for i, s in enumerate(sectors):
        sec = new_raw_header(i, 2)
        sec[24:24 + 2048] = s
        fix_sector(sec)
        out += sec
    return bytes(out)
