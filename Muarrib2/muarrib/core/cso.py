"""CSO (compressed ISO, PSP): blocks of raw deflate with an index. Muarrib turns it into a plain ISO
(PPSSPP and the console's plugins read both)."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path


def is_cso(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(4) == b"CISO"


def to_iso(src: Path, dst: Path, progress=None) -> None:
    with open(src, "rb") as f, open(dst, "wb") as out:
        head = f.read(24)
        if head[:4] != b"CISO":
            raise ValueError("ليس ملف CSO")
        _hs, total, block, _ver, align = struct.unpack("<IQIBB", head[4:22])
        n = (total + block - 1) // block
        index = struct.unpack(f"<{n + 1}I", f.read(4 * (n + 1)))
        for i in range(n):
            a, b = index[i], index[i + 1]
            plain = not a & 0x80000000
            pa, pb = (a & 0x7FFFFFFF) << align, (b & 0x7FFFFFFF) << align
            f.seek(pa)
            data = f.read(pb - pa)
            out.write(zlib.decompress(data, -15)[:block] if plain else data[:block])
            if progress and i % 2048 == 0:
                progress(i, n)
        out.truncate(total)


def from_iso(src: bytes, block: int = 2048) -> bytes:
    """A CSO of an image (tests)."""
    n = (len(src) + block - 1) // block
    head = b"CISO" + struct.pack("<IQIBB", 24, len(src), block, 1, 0) + b"\0\0"
    body = bytearray()
    index = []
    base = 24 + 4 * (n + 1)
    for i in range(n):
        chunk = src[i * block:(i + 1) * block]
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        z = c.compress(chunk) + c.flush()
        index.append(base + len(body) if len(z) < len(chunk) else (base + len(body)) | 0x80000000)
        body += z if len(z) < len(chunk) else chunk
    index.append(base + len(body))
    return head + struct.pack(f"<{n + 1}I", *index) + bytes(body)
