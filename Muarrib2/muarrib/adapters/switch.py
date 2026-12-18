"""Nintendo Switch games from a romfs the user extracted from their own copy (Muarrib decrypts
nothing: no keys, no NSP/XCI reading).

Texts: MSBT files, loose or inside SARC archives (.sarc/.szs/.zs/.pack/.arc, Yaz0 or zstd, nested;
zstd dictionaries from Pack/ZsDic.pack.zs when the game uses them). The Arabic goes in place of the
English texts (the player keeps English), shaped and in visual order (the game's text renderer
knows no Arabic). Fonts: BFFNT files get the Arabic letters from the chosen font.

Output: a LayeredFS mod, nothing in the romfs is touched: `muarrib_mod/romfs/...` (beside the romfs),
copied into the mod folders of the emulators found (Ryujinx, and yuzu and its successors) when the
title ID is known (from the folder names), or copied by the player to atmosphere/contents/<id>/romfs.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from ..core import bffnt, msbt, nintendo

KEY = "switch"
NAME = "Nintendo Switch (romfs)"
METHOD = "مود LayeredFS: نصوص MSBT (حتى داخل أرشيفات SARC) وخطوط BFFNT، والعربية مكان الإنجليزية، بلا لمس ملفات اللعبة"
MODE = "full"
FONT = True
SIZE = True

MOD_DIR = "muarrib_mod"
MOD_NAME = "Muarrib Arabic"
RECORD = "muarrib_switch.json"
ARCHIVES = {".sarc", ".szs", ".zs", ".pack", ".arc", ".blarc", ".bfarc", ".lyarc"}
# where games keep their texts and fonts (scanning every archive of a big game would take minutes)
TEXT_DIRS = re.compile(r"(^|/)(message|messages|msg|mals|text|texts|lang|language|languages|localization|"
                       r"localize|locale|font|fonts|ui|layout|system)(/|$)", re.I)
EN_RE = re.compile(r"(?<![A-Za-z])(USen|EUen|en_US|en-US|en_GB|en-GB|English|en)(?![A-Za-z])")
LANG_RE = re.compile(r"(?<![A-Za-z])(USen|EUen|USfr|EUfr|USes|EUes|EUde|EUit|EUnl|EUru|JPja|KRko|CNzh|TWzh|"
                     r"en|fr|de|es|it|nl|ru|ja|ko|zh|pt|English|French|German|Spanish|Italian|Japanese)(?![A-Za-z])")
TID_RE = re.compile(r"(?<![0-9A-Fa-f])(01[0-9A-Fa-f]{14})(?![0-9A-Fa-f])")


def romfs_dir(root: Path) -> Path | None:
    root = Path(root)
    if root.name.lower() == "romfs" and root.is_dir():
        return root
    for name in ("romfs", "RomFS", "ROMFS"):
        if (root / name).is_dir():
            return root / name
    return None


def mod_dir(root: Path) -> Path:
    rf = romfs_dir(root) or Path(root)
    return (rf.parent if rf == Path(root) else Path(root)) / MOD_DIR


def title_id(root: Path) -> str:
    for part in reversed(Path(root).resolve().parts):
        m = TID_RE.search(part)
        if m:
            return m.group(1).upper()
    return ""


# ------------------------------------------------------------------ reading the romfs
class _Dicts:
    """zstd dictionaries of the game (Tears of the Kingdom and others), by their id."""

    def __init__(self, rf: Path):
        self.rf, self._d = rf, None

    def all(self) -> dict:
        if self._d is None:
            self._d = {}
            try:
                import zstandard
                for f in self.rf.rglob("*ZsDic*"):
                    data, _how = nintendo.unpack_any(f.read_bytes())
                    files = nintendo.Sarc(data).files if data[:4] == b"SARC" else {f.name: data}
                    for name, b in files.items():
                        if name.endswith(".zsdic"):
                            d = zstandard.ZstdCompressionDict(b)
                            self._d[d.dict_id()] = d
            except Exception:  # noqa: BLE001 - games without dictionaries
                pass
        return self._d


def _unpack(data: bytes, dicts: _Dicts) -> tuple[bytes, tuple]:
    """(plain bytes, how to pack it back)."""
    if data[:4] == b"\x28\xb5\x2f\xfd":
        import zstandard
        did = zstandard.get_frame_parameters(data).dict_id
        if did:
            d = dicts.all().get(did)
            if d is None:
                raise ValueError("ملف zstd يحتاج قاموساً غير موجود")
            return zstandard.ZstdDecompressor(dict_data=d).decompress(data, max_output_size=1 << 30), ("zstd", did)
        return nintendo.zstd_decompress(data), ("zstd", 0)
    if data[:4] == b"Yaz0":
        return nintendo.yaz0_decompress(data), ("yaz0", int.from_bytes(data[8:12], "big"))
    return data, ("", 0)


def _pack(data: bytes, how: tuple, dicts: _Dicts) -> bytes:
    kind, extra = how
    if kind == "zstd":
        import zstandard
        d = dicts.all().get(extra) if extra else None
        return zstandard.ZstdCompressor(level=19, dict_data=d).compress(data) if d else nintendo.zstd_compress(data)
    if kind == "yaz0":
        return nintendo.yaz0_compress(data, extra)
    return data


def _candidates(rf: Path) -> list[Path]:
    files = [p for p in rf.rglob("*") if p.is_file()]
    small = len(files) <= 400  # a small game: look everywhere
    out = []
    for p in files:
        rel = p.relative_to(rf).as_posix()
        low = p.name.lower()
        if "zsdic" in low:
            continue
        if low.endswith((".msbt", ".bffnt")) or ".msbt." in low or ".bffnt." in low:
            out.append(p)
        elif Path(low).suffix in ARCHIVES and (small or TEXT_DIRS.search(rel)) and p.stat().st_size < 256 << 20:
            out.append(p)
    return sorted(out)


def _walk(data: bytes, chain: tuple, dicts: _Dicts, out: list):
    """Every MSBT/BFFNT inside data (archives opened, nested)."""
    try:
        plain, _how = _unpack(data, dicts)
    except Exception:  # noqa: BLE001 - not a format Muarrib knows
        return
    if plain[:8] == b"MsgStdBn":
        out.append(("msbt", chain, plain))
    elif plain[:4] == b"FFNT" and plain[4:6] == b"\xff\xfe":
        out.append(("bffnt", chain, plain))
    elif plain[:4] == b"SARC":
        try:
            sarc = nintendo.Sarc(plain)
        except Exception:  # noqa: BLE001
            return
        for name, b in sarc.files.items():
            _walk(b, chain + (name,), dicts, out)


def scan(root: Path, log=None) -> list[tuple[str, tuple, bytes]]:
    """[(kind, (file relative to romfs, names inside archives...), bytes)]."""
    rf = romfs_dir(root)
    if not rf:
        return []
    dicts = _Dicts(rf)
    out: list = []
    files = _candidates(rf)
    for i, p in enumerate(files):
        if log and i and i % 200 == 0:
            log(f"قراءة ملفات اللعبة: {i}/{len(files)}…")
        _walk(p.read_bytes(), (p.relative_to(rf).as_posix(),), dicts, out)
    return out


def _lang_of(chain: tuple) -> str:
    m = LANG_RE.search("/".join(chain))
    return m.group(1) if m else ""


def text_items(items: list) -> list:
    """The MSBT files of the English texts (every MSBT when the game has no language folders)."""
    ms = [it for it in items if it[0] == "msbt"]
    en = [it for it in ms if EN_RE.search("/".join(it[1]))]
    if not en:
        return ms
    return en + [it for it in ms if not _lang_of(it[1])]


def _is_text(s: str) -> bool:
    plain = msbt.TAG_RE.sub("", s)
    return any(c.isalpha() for c in plain)


# ------------------------------------------------------------------ engine interface
def detect(root: Path) -> dict | None:
    rf = romfs_dir(root)
    if not rf:
        return None
    for p in rf.rglob("*"):
        low = p.name.lower()
        if low.endswith(".msbt") or ".msbt." in low or low.endswith(".bffnt") or Path(low).suffix in ARCHIVES:
            ev = [f"romfs: {rf}", f"ملف نينتندو: {p.relative_to(rf).as_posix()}"]
            tid = title_id(root)
            if tid:
                ev.append(f"معرّف اللعبة: {tid}")
            return {"evidence": ev, "title_id": tid}
    return None


def collect(root: Path) -> list[str]:
    out: dict[str, None] = {}
    for _k, _chain, data in text_items(scan(root)):
        for _label, t in msbt.Msbt(data).entries():
            if t and _is_text(t):
                out[t] = None
    return list(out)


def _rewrite(data: bytes, changes: dict, dicts: _Dicts) -> bytes:
    """data with the files inside it replaced: changes {(name, inner...): bytes}, () = data itself."""
    if () in changes:
        plain, how = _unpack(data, dicts)
        return _pack(changes[()], how, dicts)
    plain, how = _unpack(data, dicts)
    sarc = nintendo.Sarc(plain)
    groups: dict[str, dict] = {}
    for chain, b in changes.items():
        groups.setdefault(chain[0], {})[chain[1:]] = b
    for name, sub in groups.items():
        sarc.files[name] = _rewrite(sarc.files[name], sub, dicts)
    return _pack(sarc.build(), how, dicts)


def run(root: Path, ctx) -> int:
    from ..core import arabic
    rf = romfs_dir(root)
    if not rf:
        raise RuntimeError("لم أجد مجلد romfs: استخرج ملفات لعبتك (romfs) واختر مجلدها")
    items = scan(root, ctx.log)
    texts_items = text_items(items)
    if not texts_items:
        raise RuntimeError("لم أجد ملفات نصوص MSBT في romfs")
    texts = list(dict.fromkeys(t for _k, _c, d in texts_items for _l, t in msbt.Msbt(d).entries() if t and _is_text(t)))
    ctx.log(f"ملفات النصوص: {len(texts_items)}، نصوص للترجمة: {len(texts)}")
    tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
    mode = getattr(ctx, "fixed_mode", "") or MODE
    changes: dict[str, dict] = {}
    used: set[int] = set()
    written = 0
    for _k, chain, data in texts_items:
        m = msbt.Msbt(data)
        hit = False
        for i, t in enumerate(m.texts):
            ar = tr.get(t)
            if ar:
                m.texts[i] = arabic.prepare(ar, mode)
                used.update(ord(c) for c in m.texts[i] if ord(c) > 0x7F)
                written += 1
                hit = True
        if hit:
            changes.setdefault(chain[0], {})[chain[1:]] = m.build()
    font = getattr(ctx, "font_file", None)
    if font:
        for _k, chain, data in (it for it in items if it[0] == "bffnt"):
            try:
                new = bffnt.add_arabic(data, font, used, getattr(ctx, "size", 1.0) or 1.0, ctx.log)
            except Exception as e:  # noqa: BLE001 - one font Muarrib can't edit must not stop the rest
                ctx.log(f"تُرك الخط {'/'.join(chain)}: {e}")
                continue
            if new != data:
                changes.setdefault(chain[0], {})[chain[1:]] = new
    out = mod_dir(root)
    if out.exists():
        shutil.rmtree(out)
    dicts = _Dicts(rf)
    for rel, ch in changes.items():
        dst = out / "romfs" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(_rewrite((rf / rel).read_bytes(), ch, dicts))
    tid = title_id(root)
    installed = _install(out, tid, ctx.log)
    (out / RECORD).write_text(json.dumps({"title_id": tid, "installed": installed}, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    ctx.log(f"المود جاهز في {out} ({len(changes)} ملفاً، {written} نصاً بالعربية). "
            + ("نُسخ إلى: " + "، ".join(installed) if installed else
               f"انسخ مجلد romfs منه إلى مجلد مودات اللعبة في المحاكي، أو إلى atmosphere/contents/{tid or '<معرّف اللعبة>'}/romfs"))
    return written


def emulator_dirs(tid: str) -> list[Path]:
    """The mod folders of the emulators on this computer, for this game."""
    base = Path(os.environ.get("APPDATA", ""))
    if not tid or not base.is_dir():
        return []
    out = []
    if (base / "Ryujinx").is_dir():
        out.append(base / "Ryujinx" / "mods" / "contents" / tid.lower() / MOD_NAME)
    for emu in ("yuzu", "suyu", "sudachi", "citron", "eden", "torzu"):
        if (base / emu).is_dir():
            out.append(base / emu / "load" / tid / MOD_NAME)
    return out


def _install(out: Path, tid: str, log) -> list[str]:
    done = []
    for d in emulator_dirs(tid):
        try:
            if d.exists():
                shutil.rmtree(d)
            shutil.copytree(out / "romfs", d / "romfs")
            done.append(str(d))
        except OSError as e:
            log(f"تعذّر النسخ إلى {d}: {e}")
    return done


def remove(root: Path, log=print) -> bool:
    out = mod_dir(root)
    if not out.exists():
        return False
    try:
        rec = json.loads((out / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rec = {}
    for d in rec.get("installed", []):
        if Path(d).name == MOD_NAME and Path(d).is_dir():
            shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(out, ignore_errors=True)
    log("حُذف مود التعريب (ومن مجلدات المحاكيات).")
    return True


def added_paths(root: Path) -> list[Path]:
    out = mod_dir(root)
    return [out] if out.exists() else []
