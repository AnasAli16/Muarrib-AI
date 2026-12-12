"""Electron's app.asar archive: read members, and write a copy with some members replaced.

Layout: an 8-byte pickle holding the header size, then a pickle with the JSON header, then the
member bytes. Each file entry has "size" and "offset" (a string, relative to the data start);
"unpacked" members live in app.asar.unpacked/ instead. Newer Electron keeps per-file SHA256
"integrity"; it is recomputed for members we change.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
from pathlib import Path

BLOCK = 4 * 1024 * 1024


class Asar:
    def __init__(self, path: Path):
        self.path = Path(path)
        with open(self.path, "rb") as f:
            head = f.read(16)
            if len(head) < 16:
                raise ValueError("ملف asar غير صالح")
            _, header_size, _, json_len = struct.unpack("<4I", head)
            self.header = json.loads(f.read(json_len).decode("utf-8"))
        self.data_start = 8 + header_size
        self.files: dict[str, dict] = {}
        self._walk(self.header, "")

    def _walk(self, node: dict, prefix: str) -> None:
        for name, e in node.get("files", {}).items():
            p = f"{prefix}{name}"
            if "files" in e:
                self._walk(e, p + "/")
            elif "size" in e:
                self.files[p] = e

    def names(self) -> list[str]:
        return [n for n, e in self.files.items() if not e.get("unpacked")]

    def read(self, name: str) -> bytes:
        e = self.files[name]
        if e.get("unpacked"):
            return (self.path.with_name(self.path.name + ".unpacked") / name).read_bytes()
        with open(self.path, "rb") as f:
            f.seek(self.data_start + int(e["offset"]))
            return f.read(int(e["size"]))

    def save(self, out: Path, changes: dict[str, bytes], adds: dict[str, bytes] | None = None) -> None:
        """Write the archive to out with members replaced (changes) and new members (adds)."""
        adds = dict(adds or {})
        header = json.loads(json.dumps(self.header))  # deep copy
        for name in adds:
            node = header
            *dirs, leaf = name.split("/")
            for d in dirs:
                node = node.setdefault("files", {}).setdefault(d, {"files": {}})
            node.setdefault("files", {})[leaf] = {"size": 0, "offset": "0"}
        order: list[tuple[str, dict]] = []

        def walk(node, prefix):
            for nm, e in node.get("files", {}).items():
                p = f"{prefix}{nm}"
                if "files" in e:
                    walk(e, p + "/")
                elif "size" in e and not e.get("unpacked"):
                    order.append((p, e))
        walk(header, "")
        new = {**changes, **adds}
        pos = 0
        for name, e in order:
            size = len(new[name]) if name in new else int(self.files[name]["size"])
            if name in new and ("integrity" in e or name in adds):
                e["integrity"] = _integrity(new[name])
            e["size"], e["offset"] = size, str(pos)
            pos += size
        js = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        pad = -len(js) % 4
        pickle = struct.pack("<2I", 4 + len(js) + pad, len(js)) + js + b"\0" * pad
        tmp = out.with_name(out.name + ".tmp")
        with open(self.path, "rb") as src, open(tmp, "wb") as dst:
            dst.write(struct.pack("<2I", 4, len(pickle)) + pickle)
            for name, _e in order:
                if name in new:
                    dst.write(new[name])
                    continue
                old = self.files[name]
                src.seek(self.data_start + int(old["offset"]))
                left = int(old["size"])
                while left:
                    chunk = src.read(min(left, 1 << 20))
                    if not chunk:
                        raise IOError(f"ملف asar مقطوع عند {name}")
                    dst.write(chunk)
                    left -= len(chunk)
        tmp.replace(out)


def _integrity(data: bytes) -> dict:
    return {"algorithm": "SHA256", "hash": hashlib.sha256(data).hexdigest(), "blockSize": BLOCK,
            "blocks": [hashlib.sha256(data[i:i + BLOCK]).hexdigest() for i in range(0, max(len(data), 1), BLOCK)]}


def build(path: Path, members: dict[str, bytes]) -> None:
    """A new archive from scratch (tests, and games shipped as a plain folder are never packed)."""
    tmp_empty = Path(str(path) + ".empty")
    header = {"files": {}}
    js = json.dumps(header).encode()
    pad = -len(js) % 4
    pickle = struct.pack("<2I", 4 + len(js) + pad, len(js)) + js + b"\0" * pad
    tmp_empty.write_bytes(struct.pack("<2I", 4, len(pickle)) + pickle)
    try:
        Asar(tmp_empty).save(path, {}, members)
    finally:
        tmp_empty.unlink()


def copy_backup(path: Path, bak: Path) -> None:
    if not bak.exists():
        shutil.copy2(path, bak)
