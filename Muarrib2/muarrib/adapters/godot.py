"""Godot 3 / 4: the game's own translation files, inside its pack (.pck, or appended to the exe).

A Godot game that ships several languages has them as Translation resources (`*.translation`,
imported from csv or po), loaded by the project settings. Muarrib translates the English one and
writes the Arabic into that same resource, so the player picks English in the game and reads
Arabic (as with I2 and Ren'Py). An OptimizedTranslation keeps only hashes of its keys, which is
why the English slot is filled rather than a new "ar" one added: its keys can't be listed.

Godot 4 draws Arabic itself (TextServerAdvanced: HarfBuzz shaping, ICU bidi), so the text goes
in as it is (mode "none"); it only needs letters, and games turn off the system-font fallback,
so the Arabic letters of the chosen font (Changa Bold) are merged into the game's fonts
(`.fontdata` FontFile resources; GDRE Tools turns compressed ones into plain ones first).
Godot 3 draws left to right with no shaping: mode "full", and its font files are merged directly.

The pack is written again from its untouched backup (<exe or pck>.muarrib.bak): changed files are
appended after the pack's data and the directory points at them (godot_pck.patch).
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ..core import integrity
from . import godot_pck as gp
from . import godot_res as gr

KEY = "godot"
NAME = "Godot"
METHOD = "ترجمة ملف لغة اللعبة الإنجليزي داخل حزمة .pck (العربية تظهر باختيار English)، ودمج الحروف العربية في خطوط اللعبة"
MODE = "none"
FONT = True
SIZE = True

BAK = integrity.BAK
APP_DIR = Path(__file__).resolve().parents[2]
GDRE = APP_DIR / "tools" / "gdre" / "gdre_tools.exe"
GDRE_URL = "https://github.com/GDRETools/gdsdecomp/releases/download/v2.7.4/GDRE_tools-v2.7.4-windows.zip"
FONT_EXTS = (".ttf", ".otf")
MAX_FONT = 4 << 20  # fonts bigger than this are CJK fonts: they are left alone
MAX_DEPTH = 2


# ------------------------------------------------------------------ finding the pack
def _candidates(root: Path):
    root = Path(root)
    dirs = [root] + [d for d in root.iterdir() if d.is_dir()] if root.is_dir() else []
    for d in dirs:
        for p in sorted(d.glob("*.pck")) + sorted(d.glob("*.exe")):
            if p.is_file() and not p.name.endswith(BAK):
                yield p


def find_pack(root: Path) -> Path | None:
    """The game's main pack: a .pck, or the exe that carries one. The biggest wins."""
    found = [p for p in _candidates(root) if gp.is_pack(p.with_name(p.name + BAK)
                                                         if p.with_name(p.name + BAK).is_file() else p)]
    return max(found, key=lambda p: p.stat().st_size) if found else None


def _original(pack: Path) -> Path:
    bak = pack.with_name(pack.name + BAK)
    return bak if bak.is_file() else pack


def detect(root: Path) -> dict | None:
    p = find_pack(root)
    if not p:
        return None
    pk = gp.open_pack(_original(p))
    v = ".".join(map(str, pk.engine))
    return {"evidence": [f"Godot {v}", f"pack: {p.name}" + (" (inside the exe)" if pk.embedded else "")]}


def display_mode(pk: gp.Pack) -> str:
    return "none" if pk.godot4 else "full"


# ------------------------------------------------------------------ translations
def _is_english(loc: str) -> bool:
    loc = loc.lower().replace("-", "_")
    return loc == "en" or loc.startswith("en_")


def _sheets(pk: gp.Pack):
    """[(English path, English resource, [other locales' resources])], one per translation sheet.
    Files of one sheet (one csv) share their hash table, which is how they are grouped."""
    res = {}
    for path in pk.entries:
        if path.endswith(".translation"):
            try:
                r = gr.parse(pk.read(path))
            except (gr.ResError, gp.PckError):
                continue
            if gr.is_translation(r):
                res[path] = r
    groups: dict = {}
    for path, r in res.items():
        key = tuple(r.get("hash_table") or ()) if r.main_type != "Translation" else \
            tuple(sorted((r.get("messages") or {}).keys()))
        groups.setdefault(key, []).append((path, r))
    out = []
    for files in groups.values():
        en = [(p, r) for p, r in files if _is_english(gr.locale(r))]
        if en:
            p, r = en[0]
            out.append((p, r, [x for q, x in files if q != p]))
    return out


def _slot(r: gr.Resource, m: gr.Message):
    """A message's identity across the locales of one sheet."""
    if r.main_type == "Translation":
        return m.key
    p, e = m.key
    return p, (r.get("bucket_table") or [])[e]


def _plan(pk: gp.Pack):
    """[(path, resource, [(message, source text)])] of the English messages to translate.
    A message that reads the same in every language (language names, numbers) is left."""
    plan = []
    for path, en, others in _sheets(pk):
        other = [{_slot(o, m): m.text for m in gr.messages(o)} for o in others]
        todo = []
        for m in gr.messages(en):
            t = m.text
            if not t.strip():
                continue
            if other and all(o.get(_slot(en, m)) == t for o in other):
                continue
            todo.append((m, t))
        plan.append((path, en, todo))
    return plan


def collect(root: Path) -> list[str]:
    p = find_pack(root)
    if not p:
        return []
    pk = gp.open_pack(_original(p))
    seen, out = set(), []
    for _path, _r, todo in _plan(pk):
        for _m, t in todo:
            if t not in seen:
                seen.add(t)
                out.append(t)
    return out


# ------------------------------------------------------------------ fonts
def gdre(log=print) -> Path | None:
    """GDRE Tools (turns a compressed Godot resource into a plain one); downloaded once."""
    if GDRE.is_file():
        return GDRE
    try:
        import zipfile
        from . import unity_setup
        z = unity_setup.download("GDRE_tools-windows.zip", GDRE_URL, APP_DIR / "tools" / "dl_gdre", log)
        with zipfile.ZipFile(z) as zf:
            zf.extractall(GDRE.parent)
        return GDRE if GDRE.is_file() else None
    except Exception as e:  # noqa: BLE001
        log(f"تعذّر تنزيل GDRE Tools: {e}")
        return None


def _plain(blobs: dict[str, bytes], work: Path, log) -> dict[str, bytes]:
    """Compressed (RSCC) resources made plain (RSRC) through GDRE Tools: binary -> text -> binary."""
    need = {k: b for k, b in blobs.items() if b[:4] == gr.MAGIC_COMPRESSED}
    out = {k: b for k, b in blobs.items() if b[:4] == gr.MAGIC}
    if not need:
        return out
    tool = gdre(log)
    if not tool:
        return out
    src, txt, binr = work / "src", work / "txt", work / "bin"
    for d in (src, txt, binr):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    names = {}
    for i, (k, b) in enumerate(need.items()):
        (src / f"{i}.res").write_bytes(b)
        names[i] = k
    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    subprocess.run([str(tool), "--headless", *[f"--bin-to-txt={src / f'{i}.res'}" for i in names],
                    f"--output={txt}"], capture_output=True, timeout=600, creationflags=flags)
    for i in names:
        t = txt / f"{i}.res"
        if t.is_file():
            t.replace(txt / f"{i}.tres")
    subprocess.run([str(tool), "--headless", *[f"--txt-to-bin={txt / f'{i}.tres'}" for i in names
                                               if (txt / f"{i}.tres").is_file()],
                    f"--output={binr}"], capture_output=True, timeout=600, creationflags=flags)
    for i, k in names.items():
        f = binr / f"{i}.res"
        if f.is_file() and f.read_bytes()[:4] == gr.MAGIC:
            out[k] = f.read_bytes()
        else:
            log(f"تعذّر فك الخط {Path(k).name}")
    return out


def _merge_ttf(data: bytes, arabic_ttf: Path, size: float, tmp: Path, godot4: bool, name: str = "") -> bytes | None:
    from ..core import fontmerge
    from fontTools.ttLib import TTFont
    import io
    try:
        font = TTFont(io.BytesIO(data), fontNumber=0, lazy=True)
        if fontmerge.arabic_coverage(font) > 20:
            return None
    except Exception:  # noqa: BLE001 - not a font fontTools reads (a bitmap font)
        return None
    a, b = tmp / "in.ttf", tmp / "out.ttf"
    a.write_bytes(data)
    fontmerge.merge_arabic(a, arabic_ttf, b, scale=size, grow=not godot4, name=name)
    return b.read_bytes()


def merge_fonts(pk: gp.Pack, font_file: Path | None, size: float, work: Path, log) -> dict[str, bytes]:
    """{pack path: new bytes} for every game font that gets the Arabic letters."""
    from . import unity_fonts
    arabic_ttf = unity_fonts.arabic_ttf(font_file)
    out = {}
    tmp = work / "fonts"
    tmp.mkdir(parents=True, exist_ok=True)
    if pk.godot4:
        blobs = {p: pk.read(p) for p, e in pk.entries.items()
                 if p.endswith(".fontdata") and e.size < 3 * MAX_FONT}
        for path, b in _plain(blobs, tmp, log).items():
            try:
                r = gr.parse(b)
                data = r.get("data")
                if r.main_type != "FontFile" or not data or len(data) > MAX_FONT:
                    continue
                new = _merge_ttf(data, arabic_ttf, size, tmp, True, Path(path).name)
                if new is None:
                    continue
                r.set("data", gr.P_BYTE, new)
                r.drop("cache/")
                out[path] = r.to_bytes()
            except Exception as e:  # noqa: BLE001
                log(f"تعذّر وضع الخط العربي في {Path(path).name}: {e}")
    else:
        for path, e in pk.entries.items():
            if path.lower().endswith(FONT_EXTS) and e.size <= MAX_FONT:
                try:
                    new = _merge_ttf(pk.read(path), arabic_ttf, size, tmp, False, Path(path).name)
                    if new is not None:
                        out[path] = new
                except Exception as ex:  # noqa: BLE001
                    log(f"تعذّر وضع الخط العربي في {Path(path).name}: {ex}")
    if out:
        log(f"الحروف العربية ({arabic_ttf.stem}) دُمجت في {len(out)} من خطوط اللعبة")
    return out


def list_fonts(root: Path) -> list[dict]:
    """The fonts inside the game's pack, for the «font and display» page."""
    p = find_pack(root)
    if not p:
        return []
    pk = gp.open_pack(_original(p))
    return [{"name": Path(path).name, "path": path, "kb": round(e.size / 1024), "where": "pck"}
            for path, e in sorted(pk.entries.items())
            if path.lower().endswith(FONT_EXTS) or (pk.godot4 and path.endswith(".fontdata"))]


# ------------------------------------------------------------------ run / remove
def run(root: Path, ctx) -> int:
    from ..core import arabic
    pack = find_pack(root)
    if not pack:
        raise RuntimeError("لم أجد حزمة Godot (.pck) في مجلد اللعبة")
    integrity.refresh_backup(pack)
    orig = _original(pack)
    pk = gp.open_pack(orig)
    plan = _plan(pk)
    if not plan:
        raise RuntimeError("لم أجد ملف لغة إنجليزياً (.translation) داخل حزمة اللعبة. "
                           "ألعاب Godot التي نصوصها داخل المشاهد غير مدعومة بعد")
    texts = list(dict.fromkeys(t for _p, _r, todo in plan for _m, t in todo))
    ctx.log(f"Godot {'.'.join(map(str, pk.engine))}: ملفات لغة إنجليزية {len(plan)}، نصوص للترجمة {len(texts)}")
    tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
    mode = display_mode(pk)
    changes: dict[str, bytes] = {}
    written = 0
    for path, res, todo in plan:
        new = {m.key: arabic.prepare(tr[t], mode) for m, t in todo if tr.get(t)}
        if new:
            written += gr.set_messages(res, new)
            changes[path] = res.to_bytes()
    if not changes:
        ctx.log("لا ترجمات لكتابتها بعد")
        return 0
    work = Path(ctx.work) if getattr(ctx, "work", None) else Path(tempfile.mkdtemp(prefix="muarrib_godot_"))
    work.mkdir(parents=True, exist_ok=True)
    changes.update(merge_fonts(pk, getattr(ctx, "font_file", None), getattr(ctx, "size", 1.0) or 1.0,
                               work / "godot", ctx.log))
    changes.update(_images(root, pk, ctx, work))
    tmp = pack.with_name(pack.name + ".muarrib.tmp")
    gp.patch(orig, tmp, changes)
    tmp.replace(pack)
    integrity.record(pack)
    ctx.log(f"كُتبت العربية مكان الإنجليزية: {written} نصاً. اختر English في اللعبة.")
    return written


def _images(root: Path, pk, ctx, work: Path) -> dict[str, bytes]:
    """The textures whose text the user approved on the images page, drawn in Arabic (the pack is
    rebuilt once, with the texts and fonts)."""
    import json
    from ..core import gameimages
    from . import unity_fonts
    f = work / "images.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        data = {}
    if not data:
        return {}
    src = gameimages.GodotSource(root, pk)
    texts = gameimages.image_texts(data)
    tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
    drawn = gameimages.changes(src, data, tr, unity_fonts.arabic_ttf(getattr(ctx, "font_file", None)), ctx.log, work)
    out = {}
    for name, png in drawn.items():
        try:
            out[name] = src.encode(name, png)
        except Exception as e:  # noqa: BLE001
            ctx.log(f"تعذّر كتابة الصورة {name}: {e}")
    if out:
        ctx.log(f"رُسمت العربية في {len(out)} صورة")
    return out


def remove(root: Path, log=print) -> bool:
    n = 0
    for p in _candidates(root):
        bak = p.with_name(p.name + BAK)
        if bak.is_file():
            shutil.copy2(bak, p)
            bak.unlink()
            integrity.forget(p)
            n += 1
    log("أُعيدت حزمة اللعبة الأصلية" if n else "لا شيء لإعادته")
    return True


def added_paths(root: Path) -> list[Path]:
    return []
