"""The images of any game, for the «images» page (text drawn in pictures): where they are, how to read
the original and how to write the Arabic version, per engine.

Tyrano has its own (inside its archive). Every other engine gets one of these sources:
  LooseSource   image files in the game folder (any engine): changed in place, original kept as .muarrib.bak
  RpgMakerMV    img/ of RPG Maker MV/MZ, encrypted (.rpgmvp / .png_) or not, with the key in System.json
  RenpySource   images in game/ and inside .rpa archives: a changed archived image is written loose
                next to the archives (Ren'Py prefers loose files), and listed to be removed later
Images added (not replaced) are listed in <game>/muarrib_images.json, so «put the game back» and the
installer know them.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

EXTS = (".png", ".jpg", ".jpeg", ".webp")
BAK = ".muarrib.bak"
ADDED = "muarrib_images.json"
SKIP_DIRS = {"BepInEx", ".git", "MonoBleedingEdge", "__pycache__", "saves", "save", "cache", "logs", "Logs"}
MAX_IMAGES = 6000


def _added(root: Path) -> list[str]:
    f = Path(root) / ADDED
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    except ValueError:
        return []


def _note_added(root: Path, rel: list[str]) -> None:
    have = _added(root)
    new = have + [r for r in rel if r not in have]
    if new != have:
        (Path(root) / ADDED).write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")


def remove_added(root: Path, log=print) -> int:
    """Delete the images Muarrib added (originals that were replaced come back from their backups)."""
    root = Path(root)
    n = 0
    for rel in _added(root):
        p = root / rel
        if p.is_file():
            p.unlink()
            n += 1
    if (root / ADDED).is_file():
        (root / ADDED).unlink()
    if n:
        log(f"حُذفت {n} صورة أضافها مُعرّب")
    return n


def added_paths(root: Path) -> list[Path]:
    root = Path(root)
    lst = _added(root)
    return [root / r for r in lst] + ([root / ADDED] if lst else [])


def _write_replace(path: Path, data: bytes) -> None:
    bak = path.with_name(path.name + BAK)
    if path.is_file() and not bak.exists():
        bak.write_bytes(path.read_bytes())
    path.write_bytes(data)


# ------------------------------------------------------------------ sources
class LooseSource:
    """Image files anywhere in the game folder."""
    kind = "loose"

    def __init__(self, root: Path, base: Path | None = None):
        self.root = Path(root)
        self.base = Path(base or root)

    def list(self) -> list[str]:
        out = []
        for p in sorted(self.base.rglob("*")):
            if p.suffix.lower() in EXTS and p.is_file() and not (SKIP_DIRS & set(p.relative_to(self.base).parts[:-1])):
                out.append(p.relative_to(self.root).as_posix())
                if len(out) >= MAX_IMAGES:
                    break
        return out

    def read(self, name: str) -> bytes:
        p = self.root / name
        bak = p.with_name(p.name + BAK)
        return bak.read_bytes() if bak.is_file() else p.read_bytes()

    def write(self, changes: dict[str, bytes]) -> int:
        for name, data in changes.items():
            _write_replace(self.root / name, data)
        return len(changes)


class RpgMakerMV(LooseSource):
    """RPG Maker MV/MZ img/: plain .png, or encrypted .rpgmvp (MV) / .png_ (MZ): a 16-byte header,
    then the PNG with its first 16 bytes XORed with the key from data/System.json."""
    kind = "rpgmaker"
    ENC = (".rpgmvp", ".png_")

    def __init__(self, root: Path, data_dir: Path):
        super().__init__(root, Path(data_dir).parent / "img")
        self.key = b""
        try:
            k = json.loads((Path(data_dir) / "System.json").read_text(encoding="utf-8-sig")).get("encryptionKey") or ""
            self.key = bytes.fromhex(k)
        except (OSError, ValueError):
            pass

    def list(self) -> list[str]:
        if not self.base.is_dir():
            return []
        return [p.relative_to(self.root).as_posix() for p in sorted(self.base.rglob("*"))
                if p.is_file() and (p.suffix.lower() in EXTS or p.suffix.lower() in self.ENC)][:MAX_IMAGES]

    def _xor(self, b: bytes) -> bytes:
        head = bytes(x ^ self.key[i % len(self.key)] for i, x in enumerate(b[:16])) if self.key else b[:16]
        return head + b[16:]

    def read(self, name: str) -> bytes:
        raw = super().read(name)
        if Path(name).suffix.lower() in self.ENC:
            return self._xor(raw[16:])
        return raw

    def write(self, changes: dict[str, bytes]) -> int:
        for name, png in changes.items():
            p = self.root / name
            if p.suffix.lower() in self.ENC:
                orig = p.with_name(p.name + BAK)
                header = (orig if orig.is_file() else p).read_bytes()[:16]
                png = header + self._xor(png)
            _write_replace(p, png)
        return len(changes)


class RenpySource:
    """Ren'Py game/: loose images and images inside .rpa archives."""
    kind = "renpy"

    def __init__(self, root: Path):
        from ..adapters.renpy_files import GameFiles
        self.root = Path(root)
        self.game = self.root / "game"
        self.files = GameFiles(self.game)
        self.mine = set(_added(self.root))

    def list(self) -> list[str]:
        return sorted(n for n in self.files.names() if n.lower().endswith(EXTS) and not n.startswith("tl/"))[:MAX_IMAGES]

    def read(self, name: str) -> bytes:
        p = self.game / name
        bak = p.with_name(p.name + BAK)
        if bak.is_file():
            return bak.read_bytes()
        rel = (Path("game") / name).as_posix()
        if rel in self.mine:  # one Muarrib wrote: the original is in the archive
            for a in self.files.archives:
                if name in a.index:
                    return a.read(name)
        return self.files.read(name)

    def write(self, changes: dict[str, bytes]) -> int:
        added = []
        for name, data in changes.items():
            p = self.game / name
            rel = (Path("game") / name).as_posix()
            if p.is_file() and rel not in self.mine:
                _write_replace(p, data)  # a loose original: replaced, kept as a backup
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)  # from an archive: a loose copy over it
                added.append(rel)
        _note_added(self.root, added)
        return len(changes)


class GodotSource:
    """Godot 4 textures (.ctex, «GST2») inside the game's pack: those stored as WebP or as plain
    RGB8/RGBA8/L8 pixels (GPU-compressed ones are left out). Written by the Godot engine step itself
    (godot.run), which rebuilds the pack once with the texts, the fonts and these images."""
    kind = "godot"
    PLAIN = {0: ("L", 1), 4: ("RGB", 3), 5: ("RGBA", 4)}

    def __init__(self, root: Path, pk=None):
        from ..adapters import godot, godot_pck as gp
        self.root = Path(root)
        if pk is None:
            p = godot.find_pack(self.root)
            pk = gp.open_pack(godot._original(p)) if p else None
        self.pk = pk
        self._ok: list[str] | None = None

    @staticmethod
    def _head(b: bytes):
        import struct
        if b[:4] != b"GST2" or len(b) < 56:
            return None
        df, w, h, mips, fmt = struct.unpack("<IHHII", b[36:52])
        return df, w, h, mips, fmt

    def list(self) -> list[str]:
        if self._ok is None:
            self._ok = []
            for p in sorted(self.pk.entries if self.pk else []):
                if not p.endswith(".ctex"):
                    continue
                try:
                    h = self._head(self.pk.read(p)[:56])
                except Exception:  # noqa: BLE001
                    continue
                if h and (h[0] == 2 or (h[0] == 0 and h[4] in self.PLAIN)):
                    self._ok.append(p)
                if len(self._ok) >= MAX_IMAGES:
                    break
        return self._ok

    def read(self, name: str) -> bytes:
        import io
        import struct
        from PIL import Image
        b = self.pk.read(name)
        df, w, h, mips, fmt = self._head(b)
        if df == 2:  # each mip: size + WebP
            size = struct.unpack("<I", b[52:56])[0]
            im = Image.open(io.BytesIO(b[56:56 + size]))
        else:
            mode, bpp = self.PLAIN[fmt]
            im = Image.frombytes(mode, (w, h), b[52:52 + w * h * bpp])
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()

    def encode(self, name: str, png: bytes) -> bytes:
        """The drawn image back as the same kind of .ctex (one level, no mipmaps)."""
        import io
        import struct
        from PIL import Image
        b = self.pk.read(name)
        df, w, h, mips, fmt = self._head(b)
        im = Image.open(io.BytesIO(png))
        if im.size != (w, h):
            im = im.resize((w, h))
        head = bytearray(b[:52])
        struct.pack_into("<I", head, 44, 0)  # mipmaps: none
        if df == 2:
            buf = io.BytesIO()
            im.convert("RGBA" if fmt == 5 else "RGB").save(buf, "WEBP", lossless=True)
            data = buf.getvalue()
            return bytes(head) + struct.pack("<I", len(data)) + data
        mode, _bpp = self.PLAIN[fmt]
        return bytes(head) + im.convert(mode).tobytes()

    def write(self, changes: dict[str, bytes]) -> int:
        raise RuntimeError("صور Godot تُكتب مع النصوص في خطوة Godot نفسها")


_UNITY_LIST: dict = {}  # listing Unity textures reads every asset file: kept while the files don't change


class UnitySource:
    """Unity Texture2D objects in the game's .assets files and StreamingAssets bundles (UnityPy).
    Names: «<file>~<path id>~<texture>.png». Read from the file's backup when Muarrib changed it;
    written into the current file (after its fonts were patched), the original kept as .muarrib.bak."""
    kind = "unity"
    MIN = 64  # smaller textures are icons and pixels, not text

    def __init__(self, root: Path):
        from ..adapters import unity_fonts
        self.root = Path(root)
        data = unity_fonts._data_dir(self.root)
        self.files = unity_fonts._asset_files(data) if data else []

    @staticmethod
    def _orig(f: Path) -> Path:
        bak = f.with_name(f.name + BAK)
        return bak if bak.is_file() else f

    def list(self) -> list[str]:
        import UnityPy
        key = (str(self.root), tuple((str(f), self._orig(f).stat().st_mtime) for f in self.files))
        if _UNITY_LIST.get("key") == key:
            return _UNITY_LIST["names"]
        out = []
        for f in self.files:
            try:
                env = UnityPy.load(str(self._orig(f)))
            except Exception:  # noqa: BLE001
                continue
            rel = f.relative_to(self.root).as_posix().replace("/", "__")
            for o in env.objects:
                if o.type.name != "Texture2D":
                    continue
                try:
                    d = o.read()
                    if min(getattr(d, "m_Width", 0), getattr(d, "m_Height", 0)) < self.MIN:
                        continue
                    name = (getattr(d, "m_Name", "") or "texture").replace("/", "_").replace("~", "_")
                except Exception:  # noqa: BLE001
                    continue
                out.append(f"{rel}~{o.path_id}~{name}.png")
                if len(out) >= MAX_IMAGES:
                    break
        _UNITY_LIST.update(key=key, names=out)
        return out

    def _split(self, name: str) -> tuple[Path, int]:
        rel, pid, _rest = name.split("~", 2)
        return self.root / rel.replace("__", "/"), int(pid)

    def read(self, name: str) -> bytes:
        import io
        import UnityPy
        f, pid = self._split(name)
        env = UnityPy.load(str(self._orig(f)))
        for o in env.objects:
            if o.path_id == pid:
                buf = io.BytesIO()
                o.read().image.save(buf, "PNG")
                return buf.getvalue()
        raise KeyError(name)

    def write(self, changes: dict[str, bytes]) -> int:
        import io
        import UnityPy
        from PIL import Image
        from . import integrity
        by_file: dict[Path, dict[int, bytes]] = {}
        for name, png in changes.items():
            f, pid = self._split(name)
            by_file.setdefault(f, {})[pid] = png
        n = 0
        for f, items in by_file.items():
            env = UnityPy.load(str(f))
            for o in env.objects:
                if o.path_id in items:
                    d = o.read()
                    d.image = Image.open(io.BytesIO(items[o.path_id]))
                    d.save()
                    n += 1
            integrity.refresh_backup(f)
            is_bundle = getattr(env.file, "signature", "") == "UnityFS"
            f.write_bytes(env.file.save(packer="lz4") if is_bundle else env.file.save())
            integrity.record(f)
        return n


def source_for(engine: str, root: Path, extra: dict | None = None):
    """The image source of a game (None when the engine keeps its own, like Tyrano)."""
    root = Path(root)
    if engine == "renpy" and (root / "game").is_dir():
        return RenpySource(root)
    if engine == "godot":
        return GodotSource(root)
    if engine.startswith("unity"):
        return UnitySource(root)
    if engine == "rpgmaker_mvmz" and (extra or {}).get("data_dir"):
        return RpgMakerMV(root, Path(extra["data_dir"]))
    return LooseSource(root)


# ------------------------------------------------------------------ drawing the approved images
def changes(source, images: dict, tr: dict, ttf: Path, log=print, work: Path | None = None) -> dict[str, bytes]:
    """{image: new bytes} for the images whose text the user approved (or finished by hand)."""
    from ..adapters import tyrano
    names = set(source.list())
    out = {}
    for n, rec in images.items():
        if n not in names:
            continue
        edited = tyrano.edit_path(work, n) if work else None
        if edited and edited.is_file():
            out[n] = edited.read_bytes()
            continue
        if not rec.get("lines") or rec.get("stage") != tyrano.DRAW_STAGE:
            continue
        raw = source.read(n)
        if hashlib.sha1(raw).hexdigest() != rec.get("sha"):
            log(f"تغيّرت الصورة منذ قراءتها، تُترك: {n}")
            continue
        try:
            img = tyrano.render_image(raw, rec, tr, ttf)
            if img:
                out[n] = _as_format(img, n)
        except Exception as e:  # noqa: BLE001
            log(f"تعذّر رسم {n}: {e}")
    return out


def _as_format(png: bytes, name: str) -> bytes:
    """The drawn image in the file's own format (a .jpg stays JPEG, a .webp WebP)."""
    ext = Path(name).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".webp"):
        return png
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(png))
    buf = io.BytesIO()
    if ext == ".webp":
        im.save(buf, "WEBP", lossless=True)
    else:
        im.convert("RGB").save(buf, "JPEG", quality=95)
    return buf.getvalue()


def image_texts(images: dict) -> list[str]:
    """The texts of approved images that still need a translation."""
    from ..adapters import tyrano
    return [l["text"] for rec in images.values() if rec.get("stage") == tyrano.DRAW_STAGE
            for l in rec.get("lines", []) if l.get("text") and not l.get("ar") and l.get("use", True)]
