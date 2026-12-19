"""PlayStation 1, PlayStation 2 and PSP games: a folder with the player's disc image (.bin + .cue,
.iso, or .cso for PSP). Muarrib never touches the image: it writes an Arabic copy beside it and a BPS
patch to share.

Texts: the files inside the disc that hold readable text (JSON, CSV, XML, INI, TXT…, through the
text-files tool), and the blocks the user defines with a character table (core/tbl.py, the «tables»
page) in any file of the disc. Most PS1/PS2 games pack their texts in archives of their own (Silent
Hill's SILENT/HILL, Shadow of the Colossus' NICO.DAT): without a table the reader says so instead of
finding nothing silently.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from ..core import arabic, bitfont, bps, cso, iso9660, tbl
from . import textfiles

KEY = "disc"
NAME = "PlayStation / PSP (صورة قرص)"
METHOD = "نسخة معرّبة من صورة القرص بجانبها وباتش BPS للمشاركة: ملفات النصوص المقروءة داخل القرص بالعربية؛ الصورة الأصلية لا تُمس"
MODE = "full"
FONT = True
SIZE = False
SUFFIX = " (Arabic)"
IMAGE_EXTS = (".bin", ".iso", ".img", ".cso")


def image_file(root: Path) -> Path | None:
    root = Path(root)
    if root.is_file() and root.suffix.lower() in IMAGE_EXTS:
        return root
    if not root.is_dir():
        return None
    imgs = [p for p in root.iterdir() if p.suffix.lower() in IMAGE_EXTS and SUFFIX not in p.stem and p.stat().st_size > 16 * 2048]
    return max(imgs, key=lambda p: p.stat().st_size) if imgs else None


def outputs(root: Path) -> tuple[Path, Path] | None:
    img = image_file(root)
    if not img:
        return None
    ext = ".iso" if img.suffix.lower() == ".cso" else img.suffix
    return img.with_name(img.stem + SUFFIX + ext), img.with_name(img.stem + SUFFIX + ".bps")


def codes_file(root: Path) -> Path:
    img = image_file(root)
    return img.with_name(img.stem + " (Arabic codes).tbl")


def _plain_image(img: Path, work: Path | None) -> Path:
    """The image itself, or a CSO turned into an ISO in the work folder."""
    if img.suffix.lower() != ".cso" and not cso.is_cso(img):
        return img
    dst = Path(work or tempfile.gettempdir()) / (img.stem + ".iso")
    if not dst.is_file() or dst.stat().st_mtime < img.stat().st_mtime:
        cso.to_iso(img, dst)
    return dst


def platform(im: iso9660.Image) -> str:
    if "PSP_GAME" in im.entries:
        return "PSP"
    cnf = im.entries.get("SYSTEM.CNF")
    if cnf:
        text = im.read("SYSTEM.CNF").decode("latin-1", "replace").upper()
        return "PS2" if "BOOT2" in text else "PS1"
    return ""


def detect(root: Path) -> dict | None:
    img = image_file(root)
    if not img:
        return None
    try:
        if img.suffix.lower() == ".cso" or cso.is_cso(img):
            return {"evidence": [f"صورة قرص PSP مضغوطة: {img.name}"], "platform": "PSP"}
        im = iso9660.Image(img)
    except (OSError, ValueError):
        return None
    try:
        plat = platform(im)
        if not plat:
            return None
        return {"evidence": [f"صورة قرص {plat}: {img.name}", f"ملفات القرص: {len(im.files())}"], "platform": plat}
    finally:
        im.close()


def _text_entries(im: iso9660.Image) -> list[iso9660.Entry]:
    return [e for e in im.files() if Path(e.path).suffix.lower() in textfiles.SUPPORTED and 0 < e.size < 16 << 20]


def _extract_texts(im: iso9660.Image, d: Path) -> dict[str, Path]:
    out = {}
    for e in _text_entries(im):
        p = d / e.path.replace("/", "__")
        p.write_bytes(im.read(e.path))
        out[e.path] = p
    return out


def _archives_note(im: iso9660.Image) -> str:
    big = sorted(im.files(), key=lambda e: -e.size)[:3]
    return ("لم أجد ملفات نصوص مقروءة في القرص. نصوص أغلب ألعاب PS1 و PS2 داخل أرشيفات بصيغة اللعبة نفسها ("
            + "، ".join(f"{e.path} {e.size // (1 << 20)}MB" for e in big)
            + "): حدّد مكانها بجدول حروف من صفحة «الجداول»، أو تحتاج قارئاً لصيغة هذه اللعبة.")


def _blocks(im: iso9660.Image) -> dict[tuple[str, int | None], list[dict]]:
    """The project's table blocks, by the disc file they are in (and the compressed part, if any)."""
    out: dict[tuple[str, int | None], list[dict]] = {}
    if not tbl.active():
        return out
    for b in tbl.current().get("blocks", []):
        path = b["file"].upper().lstrip("/")
        if path not in im.entries:
            raise RuntimeError(f"الملف {b['file']} في جدول الكتل غير موجود في القرص")
        out.setdefault((path, (b.get("stream") or {}).get("offset")), []).append(b)
    return out


def open_image(root: Path, work: Path | None = None) -> iso9660.Image:
    img = image_file(root)
    if not img:
        raise RuntimeError("لم أجد صورة القرص في المجلد")
    return iso9660.Image(_plain_image(img, work))


def read_file(root: Path, path: str, work: Path | None = None) -> bytes:
    """One file of the disc (for the tables page)."""
    im = open_image(root, work)
    try:
        return im.read(path.upper().lstrip("/"))
    finally:
        im.close()


def list_files(root: Path, work: Path | None = None) -> list[dict]:
    if not image_file(root):
        return []
    im = open_image(root, work)
    try:
        return [{"path": e.path, "size": e.size} for e in sorted(im.files(), key=lambda e: e.path)]
    finally:
        im.close()


def _part_len(st: dict) -> int:
    return int(st["size"]) if st.get("kind") == "xor32" else tbl.STREAM_MAX + 4096


def _parts(im: iso9660.Image, path: str, soff, bs: list[dict]):
    """(block, bytes, where they go) for each block: a window of the file, or the unpacked stream."""
    if soff is not None:
        data, csize, kind = tbl.unpack_stream(im.read_range(path, soff, _part_len(bs[0]["stream"])), bs[0]["stream"])
        return [("stream", data, (soff, csize, kind), bs)]
    out = []
    for b in bs:
        lo, hi = tbl.block_window(b)
        out.append(("window", im.read_range(path, lo, hi - lo), lo, [tbl.shift_block(b, lo)]))
    return out


def _table_texts(im: iso9660.Image) -> list[str]:
    t = tbl.table()
    texts = []
    for (path, soff), bs in _blocks(im).items():
        for _kind, data, _where, blocks in _parts(im, path, soff, bs):
            for b in blocks:
                texts += tbl.block_texts(data, t, b)
    return texts


def _diff_runs(old: bytes, new: bytes, at: int) -> list[tuple[int, bytes]]:
    """Only the bytes that changed (blocks sharing a window never write each other's old bytes)."""
    import numpy as np
    a, b = np.frombuffer(old, np.uint8), np.frombuffer(new, np.uint8)
    d = np.flatnonzero(a != b)
    if not len(d):
        return []
    # exact runs only: unchanged bytes between two changes may belong to another block (pointer tables
    # mix blocks), and writing them back from this block's copy would undo that block's change
    cuts = np.flatnonzero(np.diff(d) > 1) + 1
    return [(at + int(g[0]), bytes(new[int(g[0]):int(g[-1]) + 1])) for g in np.split(d, cuts)]


def _draw_fonts(im: iso9660.Image, table: tbl.Table, patches: dict, font, log) -> dict:
    """The Arabic shapes drawn in the game's font images, at the codes they took. Returns the first
    font's advances {code: pixels}."""
    first_widths: dict | None = None
    if not font:
        log("لا خط عربي لرسم الأشكال (اختر خطاً للمشروع)")
        return {}
    for g in tbl.fonts():
        path = g["file"].upper().lstrip("/")
        if path not in im.entries:
            raise RuntimeError(f"ملف الخط {g['file']} غير موجود في القرص")
        st = g.get("stream")
        widths: dict = {}
        if st:
            buf = im.read_range(path, st["offset"], _part_len(st))
            data, csize, kind = tbl.unpack_stream(buf, st)
            new = bitfont.draw(data, g, table.assigned, font, 0, log, widths)
            # a font in a part that texts also changed: drawn on the texts' result
            prev = [x for x in patches.get(path, []) if x[0] == st["offset"]]
            if prev:
                data = tbl.unpack_stream(prev[0][1], kind)[0]
                new = bitfont.draw(data, g, table.assigned, font, 0, log, widths)
                patches[path].remove(prev[0])
            patches.setdefault(path, []).append((st["offset"], tbl.pack_stream(new, kind, csize)))
        else:
            lo, hi = bitfont.span(g)
            data = im.read_range(path, lo, hi - lo)
            patches.setdefault(path, []).extend(_diff_runs(data, bitfont.draw(data, g, table.assigned, font, lo, log, widths), lo))
        if g.get("widths"):
            _write_width_table(im, g["widths"], widths, patches, log)
        if first_widths is None:
            first_widths = widths
    log(f"رُسمت {len(table.assigned)} شكلاً عربياً في {len(tbl.fonts())} صورة خط.")
    return first_widths or {}


def _write_width_table(im: iso9660.Image, wt: dict, widths: dict, patches: dict, log) -> None:
    """The Arabic shapes' advances into the game's width table (in place: the table keeps its size)."""
    path = wt["file"].upper().lstrip("/")
    if path not in im.entries:
        raise RuntimeError(f"ملف جدول الأعراض {wt['file']} غير موجود في القرص")
    stride, count = int(wt.get("stride", 1)), int(wt.get("count", 256))
    if wt.get("stream"):
        st = wt["stream"]
        prev = [x for x in patches.get(path, []) if x[0] == st["offset"]]
        buf = prev[0][1] if prev else im.read_range(path, st["offset"], _part_len(st))
        data, csize, kind = tbl.unpack_stream(buf, st)
        new = bytearray(data)
        outside = bitfont.write_widths(new, wt, widths)
        if prev:
            patches[path].remove(prev[0])
        patches.setdefault(path, []).append((st["offset"], tbl.pack_stream(bytes(new), kind, csize)))
    else:
        lo = int(wt["offset"])
        data = im.read_range(path, lo, count * stride)
        new = bytearray(data)
        outside = bitfont.write_widths(new, wt, widths, lo)
        patches.setdefault(path, []).extend(_diff_runs(data, bytes(new), lo))
    if outside:
        log(f"{outside} شكلاً رموزها خارج جدول الأعراض ({count} رمزاً من {int(wt['first']):X}): اختر «رموزاً للعربية» داخله")


def _game_widths(im: iso9660.Image, g: dict) -> dict[int, int]:
    """The game's advance for each code, from the font's width table (value - add)."""
    wt = g.get("widths")
    if not wt:
        return {}
    path = wt["file"].upper().lstrip("/")
    count, stride, add, first = int(wt.get("count", 256)), int(wt.get("stride", 1)), int(wt.get("add", 0)), int(wt.get("first", 0))
    if wt.get("stream"):
        data = tbl.unpack_stream(im.read_range(path, wt["stream"]["offset"], _part_len(wt["stream"])), wt["stream"])[0]
        raw = data[int(wt["offset"]):int(wt["offset"]) + count * stride]
    else:
        raw = im.read_range(path, int(wt["offset"]), count * stride)
    return {first + k: raw[k * stride] - add for k in range(len(raw) // stride)}


def _fit_texts(im: iso9660.Image, table: tbl.Table, ready: dict[str, str], font, log) -> tuple[dict[str, str], dict]:
    """The Arabic made to fit the game's font before it is written: fewer shapes when the free codes are
    too few, the shapes' codes taken, drawn (their widths known), then every message right-aligned
    when the project asks («align»). Returns the texts and the fonts' patches."""
    from ..core import glyphfit
    cfg = tbl.current()
    align = cfg.get("align") or {}
    fonts = tbl.fonts()
    slots = len(table.free) - (1 if align.get("right") else 0)
    if fonts and slots > 0:
        mapping, need = glyphfit.reduce_forms(list(ready.values()), slots)
        if mapping:
            log(f"الأشكال العربية أكثر من الرموز الفارغة ({slots}): {len(mapping)} شكلاً يُرسم بشكل قريب منه "
                f"(المنفصل كالنهائي ثم الأول كالوسطي)؛ صارت {need}")
            ready = {k: glyphfit.apply(v, mapping) for k, v in ready.items()}
    if align.get("right"):
        table.encode(glyphfit.HAIR)  # the 1 px empty glyph takes the first free code
    for v in ready.values():  # every shape takes its code before drawing (the same order as writing)
        table.encode(v)
    patches: dict = {}
    widths: dict = {}
    if table.assigned and fonts:
        widths = _draw_fonts(im, table, patches, font, log) or {}
    elif table.assigned:
        log("لم تُحدَّد صورة خط اللعبة في صفحة «الجداول»: الأشكال العربية أخذت رموزاً لكنها لن تُرسم")
    if align.get("right") and fonts:
        game = _game_widths(im, fonts[0])
        cell = int(fonts[0]["cell_w"])
        space, space_w = align.get("space", "_"), int(align.get("space_w", 6))

        def code_of(ch: str) -> bytes:
            enc = table.encode(ch, set())
            return enc[:-len(table.ends[0])] if table.ends and enc.endswith(table.ends[0]) else enc
        space_code = code_of(space)

        def width_of(ch: str) -> int:
            code = table.assigned.get(ch)
            if code is not None:
                return widths.get(code, cell)
            enc = code_of(ch)
            if enc == space_code:  # the game's own space (Silent Hill: "_" 6 px)
                return space_w
            return game.get(int.from_bytes(enc, "big"), cell) if enc else 0
        kw = {k: align[k] for k in ("newline", "zero") if align.get(k)}
        if "zero" not in kw and cfg.get("codes"):
            kw["zero"] = f"{cfg['codes']}|[\\t\\n]"
        plain = ready
        ready = {k: glyphfit.align_right(v, width_of, space=space, space_w=space_w, **kw) for k, v in ready.items()}
        return ready, patches, plain
    return ready, patches, ready


def _prepare(text: str, mode: str) -> str:
    """The Arabic shaped for the game, its control codes (the project's «codes») kept in place."""
    from ..core import glyphfit
    cfg = tbl.current()
    if cfg.get("codes"):
        return glyphfit.prepare_lines(text, mode, cfg["codes"], (cfg.get("align") or {}).get("newline", ""))
    return arabic.prepare(text, mode)


def _write_tables(im: iso9660.Image, tr: dict, mode: str, log, font=None) -> tuple[dict, tbl.Table]:
    table = tbl.table()
    missing: set[str] = set()
    groups = list(_blocks(im).items())
    parts = {(path, soff): _parts(im, path, soff, bs) for (path, soff), bs in groups}
    ready = {}
    for key, ps in parts.items():
        for _kind, data, _where, blocks in ps:
            for b in blocks:
                for s_ in tbl.block_texts(data, table, b):
                    if tr.get(s_) and s_ not in ready:
                        ready[s_] = _prepare(tr[s_], mode)
    ready, patches, plain = _fit_texts(im, table, ready, font, log)
    for (path, soff), ps in parts.items():
        for kind, data, where, blocks in ps:
            new = data
            for b in blocks:
                texts_b = tbl.block_texts(new, table, b)
                mine = {s_: ready[s_] for s_ in texts_b if s_ in ready}
                place = f"{path}، تبدأ عند {b['start'] + (where if kind == 'window' else 0):X}"
                try:
                    new, rep = tbl.write_block(new, table, b, mine, log)
                except RuntimeError as e:
                    if plain is ready:  # this block stays in the original language; the others go on
                        log(f"كتلة لم تُكتب ({place}): {e}")
                        continue
                    try:  # the padding of the right alignment made it too long: written left-aligned
                        new, rep = tbl.write_block(new, table, b, {s_: plain[s_] for s_ in mine}, log)
                        log(f"كتلة بلا محاذاة لليمين ({place}): لا مكان لمسافات الحشو")
                    except RuntimeError as e2:
                        log(f"كتلة لم تُكتب ({place}): {e2}")
                        continue
                missing |= rep["missing"]
                if rep["too_long"]:
                    log(f"{path} @{b['start']:X}: {rep['too_long']} ترجمة أطول من مكانها تُركت بالأصل "
                        "(الكتلة بلا مؤشرات: كل نص يبقى بطوله)")
            if new == data:
                continue
            if kind == "stream":
                at, csize, ck = where
                prev = [x for x in patches.get(path, []) if x[0] == at]  # a font in the same part: drawn on top
                if prev:
                    drawn = tbl.unpack_stream(prev[0][1], ck)[0]
                    if len(drawn) == len(new):
                        import numpy as np
                        a_new, a_old = np.frombuffer(new, np.uint8), np.frombuffer(data, np.uint8)
                        new = np.where(a_new != a_old, a_new, np.frombuffer(drawn, np.uint8)).tobytes()
                    patches[path].remove(prev[0])
                patches.setdefault(path, []).append((at, tbl.pack_stream(new, ck, csize)))
            else:
                patches.setdefault(path, []).extend(_diff_runs(data, new, where))
    if missing:
        log("حروف ليست في الجدول ولا مكان لها (أضف رموزاً فارغة في «رموز للعربية»): " + " ".join(sorted(missing)[:60]))
    return patches, table


def collect(root: Path) -> list[str]:
    img = image_file(root)
    if not img:
        raise RuntimeError("لم أجد صورة القرص في المجلد")
    im = iso9660.Image(_plain_image(img, None))
    try:
        with tempfile.TemporaryDirectory() as d:
            files = _extract_texts(im, Path(d))
            table_texts = _table_texts(im)
            if not files and not table_texts:
                raise RuntimeError(_archives_note(im))
            texts: dict[str, None] = {}
            for p in files.values():
                for t in textfiles.extract(p):
                    texts[t] = None
            for t in table_texts:
                texts[t] = None
            return list(texts)
    finally:
        im.close()


def run(root: Path, ctx) -> int:
    img = image_file(root)
    if not img:
        raise RuntimeError("لم أجد صورة القرص في المجلد")
    src = _plain_image(img, getattr(ctx, "work", None))
    im = iso9660.Image(src)
    out_img, out_bps = outputs(root)
    try:
        with tempfile.TemporaryDirectory() as d:
            files = _extract_texts(im, Path(d))
            blocks = _blocks(im)
            table_texts = _table_texts(im)
            if not files and not table_texts:
                raise RuntimeError(_archives_note(im))
            texts = list(dict.fromkeys([t for p in files.values() for t in textfiles.extract(p)] + table_texts))
            ctx.log(f"{platform(im)}: ملفات النصوص في القرص: {len(files)}، كتل الجداول: "
                    f"{sum(map(len, blocks.values()))}، نصوص للترجمة: {len(texts)}")
            tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
            mode = getattr(ctx, "fixed_mode", "") or MODE
            changes = {}
            for path, p in files.items():
                before = p.read_bytes()
                if textfiles.apply(p, tr, mode, ctx.log):
                    after = p.read_bytes()
                    if after != before:
                        changes[path] = after
            patches, table = _write_tables(im, tr, mode, ctx.log, ctx.font_file)
            codes = codes_file(root)
            if table.assigned:
                drawn = bool(tbl.fonts())
                codes.write_text(("; أشكال الحروف العربية ورموزها (رُسمت في خط اللعبة)\n" if drawn else
                                  "; أشكال الحروف العربية ورموزها: ارسم كل شكل في خط اللعبة عند رمزه\n") + table.assigned_tbl(),
                                 encoding="utf-8")
                ctx.log(f"أخذت {len(table.assigned)} شكلاً عربياً رموزاً فارغة؛ القائمة في {codes.name}"
                        + ("." if drawn else " (ارسمها في خط اللعبة)."))
            else:
                codes.unlink(missing_ok=True)
            ctx.log(f"نسخ صورة القرص ({src.stat().st_size // (1 << 20)}MB)…")
            shutil.copyfile(src, out_img)
            changed = iso9660.write_changes(im, out_img, changes, ctx.log)
            changed += iso9660.write_patches(im, out_img, patches)
    finally:
        im.close()
    out_bps.write_bytes(bps.make_from_ranges(src, out_img, changed))
    cue = img.with_suffix(".cue")
    if cue.is_file():  # a .cue for the Arabic copy: emulators open the game by it
        text = cue.read_text(encoding="utf-8", errors="replace").replace(img.name, out_img.name)
        out_img.with_suffix(".cue").write_text(text, encoding="utf-8")
    written = len(changes) + len(patches)
    ctx.log(f"كُتبت {out_img.name} ({written} ملفاً بالعربية) والباتش {out_bps.name}. الأصل {img.name} لم يُمس."
            + (f" شغّلها في المحاكي من {out_img.with_suffix('.cue').name}." if cue.is_file() else ""))
    return written


def remove(root: Path, log=print) -> bool:
    outs = outputs(root)
    if not outs:
        return False
    for f in outs:
        f.unlink(missing_ok=True)
    cue = outs[0].with_suffix(".cue")
    cue.unlink(missing_ok=True)
    codes_file(root).unlink(missing_ok=True)
    log("حُذفت النسخة المعرّبة والباتش؛ صورة القرص الأصلية كما هي.")
    return True


def added_paths(root: Path) -> list[Path]:
    """Only the patch: the Arabic image is a whole copy of the game and is never shipped."""
    outs = outputs(root)
    return [outs[1]] if outs and outs[1].is_file() else []
