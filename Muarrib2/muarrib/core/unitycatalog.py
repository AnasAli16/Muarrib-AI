"""Unity Addressables: after Muarrib changes an asset bundle (fonts, images), the game would refuse
it, because its catalog keeps each bundle's CRC. Like the «Unity Catalog Unlocker», the CRC checks
are turned off: in catalog.json the key «m_Crc» inside the bundles' options is renamed (same length,
so nothing else moves) and Unity reads no CRC (0 = no check); catalog.hash is written again for the
new catalog. The original catalog is kept as .muarrib.bak («remove» puts it back).
catalog.bin (Addressables 1.21+) keeps CRCs as numbers, not names: not handled yet.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

BAK = ".muarrib.bak"
_NAMES = [(b"m_Crc", b"m_Crx"), ("m_Crc".encode("utf-16-le"), "m_Crx".encode("utf-16-le"))]


def catalogs(root: Path) -> list[Path]:
    root = Path(root)
    out = []
    for data in root.glob("*_Data"):
        aa = data / "StreamingAssets" / "aa"
        if aa.is_dir():
            out += sorted(p for p in aa.glob("catalog*.json") if p.is_file())
    return out


def changed_bundles(root: Path) -> bool:
    """Muarrib changed a bundle under StreamingAssets/aa (its backup is beside it)."""
    return any(Path(root).glob("*_Data/StreamingAssets/aa/**/*.bundle" + BAK))


def unlock_json(text: str) -> tuple[str, int]:
    """catalog.json with the CRC names renamed in m_ExtraDataString; (new text, how many)."""
    data = json.loads(text)
    extra = data.get("m_ExtraDataString")
    if not extra:
        return text, 0
    raw = base64.b64decode(extra)
    n = 0
    for old, new in _NAMES:
        n += raw.count(old)
        raw = raw.replace(old, new)
    if not n:
        return text, 0
    data["m_ExtraDataString"] = base64.b64encode(raw).decode("ascii")
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False), n


def unlock(root: Path, log=print) -> int:
    """Turn off the CRC checks of every catalog of the game (from its original each time)."""
    total = 0
    for cat in catalogs(root):
        bak = cat.with_name(cat.name + BAK)
        orig = (bak if bak.is_file() else cat).read_text(encoding="utf-8-sig")
        new, n = unlock_json(orig)
        if not n:
            continue
        if not bak.exists():
            bak.write_text(orig, encoding="utf-8")
        cat.write_text(new, encoding="utf-8")
        h = cat.with_suffix(".hash")
        if h.is_file():
            hb = h.with_name(h.name + BAK)
            if not hb.exists():
                hb.write_bytes(h.read_bytes())
            h.write_text(hashlib.md5(new.encode("utf-8")).hexdigest(), encoding="utf-8")
        total += n
        log(f"أُوقف فحص CRC لـ {n} حزمة في {cat.name} (حتى تقبل اللعبة الحزم المعدّلة)")
    return total
