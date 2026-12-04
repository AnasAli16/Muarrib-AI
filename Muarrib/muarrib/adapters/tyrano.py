"""TyranoBuilder / TyranoScript visual novels (HTML5 games run by a browser: Electron or NW.js).

Where the game lives (Box):
  resources/app.asar        Electron build (TyranoBuilder 2+)
  resources/app/            Electron build, unpacked
  <game>.exe with a zip     NW.js build (the app zip appended to nw.exe)
  package.nw (folder/zip)   NW.js build
  the game folder itself    HTML5 / browser build (index.html, tyrano/, data/)
Text: data/scenario/**/*.ks (KAG script: text lines, "#speaker" lines, tag attributes such as
[glink text=...] and [chara_new jname=...]) and tyrano/lang.js (system messages).

Arabic: the page is laid out by Chromium, which orders right-to-left text itself, but Tyrano's
typewriter effect puts each letter in its own <span>, so letters can't join: the text is written
pre-shaped in logical order (arabic mode "shape"), and muarrib.css (linked from index.html) sets
the message window right-to-left and maps the game's own font names to the Arabic font for
Arabic letters only (unicode-range), so Latin text keeps its look.
Originals: changed files keep <name>.muarrib.bak; archives are rebuilt from their backup.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

from ..core import arabic, integrity, textfilter
from . import asar as asarlib

KEY = "tyrano"
NAME = "TyranoBuilder / TyranoScript"
METHOD = "ترجمة ملفات السيناريو (.ks) داخل اللعبة نفسها مع خط عربي واتجاه من اليمين لليسار عبر CSS"
MODE = "shape"
FONT = True

OUR_DIR = "data/others/muarrib"
CSS_NAME = f"{OUR_DIR}/muarrib.css"
FONT_NAME = f"{OUR_DIR}/arabic.ttf"
LINK = f'<link rel="stylesheet" href="./{CSS_NAME}">'
BAK = integrity.BAK


# ------------------------------------------------------------------ where the game files are
class DirBox:
    """Files in a folder; each changed file keeps its original as <name>.muarrib.bak."""
    kind = "folder"

    def __init__(self, base: Path):
        self.base = Path(base)
        self.path = self.base

    def names(self) -> list[str]:
        return [p.relative_to(self.base).as_posix() for p in self.base.rglob("*")
                if p.is_file() and not p.name.endswith((BAK, integrity.SHA))]

    def read(self, name: str) -> bytes:
        f = self.base / name
        bak = f.with_name(f.name + BAK)
        return (bak if bak.is_file() else f).read_bytes()

    def write(self, changes: dict[str, bytes], adds: dict[str, bytes]) -> None:
        for name, data in changes.items():
            f = self.base / name
            integrity.refresh_backup(f)
            f.write_bytes(data)
            integrity.record(f)
        for name, data in adds.items():
            f = self.base / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)

    def restore(self) -> int:
        n = 0
        for bak in list(self.base.rglob("*" + BAK)):
            cur = bak.with_name(bak.name[:-len(BAK)])
            shutil.copy2(bak, cur)
            bak.unlink()
            integrity.forget(cur)
            n += 1
        ours = self.base / OUR_DIR
        if ours.is_dir():
            shutil.rmtree(ours)
            n += 1
        return n

    def added(self) -> list[Path]:
        return [self.base / OUR_DIR]


class _FileBox:
    """A single archive file (asar or exe+zip), rebuilt from its untouched backup each time."""

    def __init__(self, path: Path):
        self.path = Path(path)

    @property
    def bak(self) -> Path:
        return self.path.with_name(self.path.name + BAK)

    @property
    def src(self) -> Path:
        return self.bak if self.bak.is_file() else self.path

    def restore(self) -> int:
        if not self.bak.is_file():
            return 0
        shutil.copy2(self.bak, self.path)
        self.bak.unlink()
        integrity.forget(self.path)
        return 1

    def added(self) -> list[Path]:
        return []


class AsarBox(_FileBox):
    kind = "asar"

    def __init__(self, path: Path):
        super().__init__(path)
        self._a = asarlib.Asar(self.src)

    def names(self) -> list[str]:
        return self._a.names()

    def read(self, name: str) -> bytes:
        return self._a.read(name)

    def write(self, changes: dict[str, bytes], adds: dict[str, bytes]) -> None:
        integrity.refresh_backup(self.path)
        a = asarlib.Asar(self.bak)
        a.save(self.path, changes, {k: v for k, v in adds.items() if k not in a.files})
        integrity.record(self.path)


class ZipBox(_FileBox):
    """NW.js: a zip (package.nw) or a zip appended to the game's exe."""
    kind = "zip"

    def names(self) -> list[str]:
        with zipfile.ZipFile(self.src) as z:
            return [i.filename for i in z.infolist() if not i.is_dir()]

    def read(self, name: str) -> bytes:
        with zipfile.ZipFile(self.src) as z:
            return z.read(name)

    def write(self, changes: dict[str, bytes], adds: dict[str, bytes]) -> None:
        integrity.refresh_backup(self.path)
        tmp = self.path.with_name(self.path.name + ".tmp")
        with zipfile.ZipFile(self.bak) as z:
            infos = z.infolist()
            stub = min((i.header_offset for i in infos), default=0)
            with open(self.bak, "rb") as f, open(tmp, "wb") as out:
                out.write(f.read(stub))  # nw.exe itself, when the zip is appended to it
            with zipfile.ZipFile(tmp, "a") as zo:
                for i in infos:
                    data = changes[i.filename] if i.filename in changes else z.read(i)
                    zo.writestr(i, data, compress_type=i.compress_type)
                for name, data in adds.items():
                    if name not in z.NameToInfo:
                        zo.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
        tmp.replace(self.path)
        integrity.record(self.path)


def _is_tyrano(names) -> bool:
    s = set(names)
    return any(n.startswith("data/scenario/") and n.endswith(".ks") for n in s) and \
        any(n.startswith("tyrano/") for n in s)


def find_box(root: Path):
    """The game's Tyrano app, wherever its build put it (None: not a Tyrano game). The game may
    also sit one folder down (Electron builds ship as "<Game>-win32-x64" inside the Steam folder)."""
    root = Path(root)
    box = _find_box(root)
    if box or not root.is_dir():
        return box
    for d in sorted(root.iterdir()):
        if d.is_dir() and any(d.glob("*.exe")):
            box = _find_box(d)
            if box:
                return box
    return None


def _find_box(root: Path):
    for d in (root / "resources" / "app", root, root / "package.nw", root / "www"):
        if (d / "tyrano").is_dir() and (d / "data" / "scenario").is_dir():
            return DirBox(d)
    a = root / "resources" / "app.asar"
    if a.is_file():
        try:
            box = AsarBox(a)
            if _is_tyrano(box.names()):
                return box
        except Exception:
            pass
    cands = [root / "package.nw"] + sorted(root.glob("*.exe"), key=lambda p: -p.stat().st_size)
    for c in cands:
        if not c.is_file():
            continue
        box = ZipBox(c)
        if zipfile.is_zipfile(box.src):
            try:
                if _is_tyrano(box.names()):
                    return box
            except zipfile.BadZipFile:
                continue
    return None


# ------------------------------------------------------------------ KAG script
TAG_RE = re.compile(r'\[(?:[^\]"\']|"[^"]*"|\'[^\']*\')*\]')
ATTR_RE = re.compile(r'([A-Za-z_][\w-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s\]"\']+))')
TAG_NAME_RE = re.compile(r"^[\[@]\s*([A-Za-z_][\w-]*)")
# attributes that hold text the player reads
TEXT_ATTRS = {"glink": ("text",), "ptext": ("text",), "mtext": ("text",), "chara_new": ("jname",),
              "dialog": ("text", "label_ok", "label_cancel"), "title": ("name",), "button": ("hint",),
              "glink_config": (), "chara_ptext": (), "showlog": (), "notice": ("text",),
              "tooltip": ("text",), "skipstart": ()}
BLOCKS = {"iscript": "endscript", "html": "endhtml"}
_LETTERS = re.compile(r"[^\W\d_]")


class Slot:
    """One translatable piece of a .ks file: text between [start, end) of line `line`."""
    __slots__ = ("line", "start", "end", "text", "kind", "quoted")

    def __init__(self, line, start, end, text, kind, quoted=True):
        self.line, self.start, self.end, self.text, self.kind, self.quoted = line, start, end, text, kind, quoted


def chara_ids(text: str) -> set[str]:
    """Character ids from [chara_new name=...]: "#id" shows the jname, not the id."""
    ids = set()
    for m in re.finditer(r"[\[@]\s*chara_new\b[^\n\]]*", text):
        for a in ATTR_RE.finditer(m.group(0)):
            if a.group(1) == "name":
                ids.add(a.group(2) or a.group(3) or a.group(4) or "")
    return ids


def _attr_slots(i: int, seg: str, offset: int, out: list[Slot]) -> None:
    m = TAG_NAME_RE.match(seg)
    if not m:
        return
    wanted = TEXT_ATTRS.get(m.group(1).lower(), ())
    for a in ATTR_RE.finditer(seg, m.end()):
        if a.group(1).lower() not in wanted:
            continue
        g = 2 if a.group(2) is not None else 3 if a.group(3) is not None else 4
        val = a.group(g)
        if val and not val.startswith(("&", "%")) and _LETTERS.search(val):  # JS, macro parameters
            out.append(Slot(i, offset + a.start(g), offset + a.end(g), val, "attr", g != 4))


def parse_ks(text: str, ids: set[str] | None = None) -> list[Slot]:
    ids = ids or set()
    slots: list[Slot] = []
    block_end = None
    for i, line in enumerate(text.split("\n")):
        s = line.strip()
        if block_end:
            if re.match(rf"^[\[@]\s*{block_end}\b", s):
                block_end = None
            continue
        if not s or s.startswith((";", "*")):
            continue
        m = TAG_NAME_RE.match(s)
        if m and m.group(1).lower() in BLOCKS and not re.search(rf"[\[@]\s*{BLOCKS[m.group(1).lower()]}\b", s):
            block_end = BLOCKS[m.group(1).lower()]
            continue
        lead = len(line) - len(line.lstrip())
        if s.startswith("@"):
            _attr_slots(i, line[lead:].rstrip("\r"), lead, slots)
            continue
        if s.startswith("#"):
            body = line[lead + 1:].rstrip("\r")
            name = body.split(":", 1)[0]
            if name.strip() and name.strip() not in ids and _LETTERS.search(name):
                slots.append(Slot(i, lead + 1, lead + 1 + len(name), name, "name", False))
            continue
        # a text line, maybe with tags: the text runs from the first to the last letter outside tags
        tags = list(TAG_RE.finditer(line))
        for t in tags:
            _attr_slots(i, t.group(0), t.start(), slots)
        first = last = None
        pos = 0
        for t in tags + [None]:
            end = t.start() if t else len(line.rstrip("\r"))
            piece = line[pos:end]
            if _LETTERS.search(piece):
                a = pos + (len(piece) - len(piece.lstrip()))
                b = pos + len(piece.rstrip())
                first = a if first is None else first
                last = b
            pos = t.end() if t else pos
        if first is not None:
            slots.append(Slot(i, first, last, line[first:last], "text", False))
    return slots


def _escape_attr(s: str) -> str:
    return s.replace('"', "”").replace("]", "］").replace("\n", " ")


def apply_ks(text: str, slots: list[Slot], tr: dict[str, str], mode: str) -> tuple[str, int]:
    lines = text.split("\n")
    n = 0
    by_line: dict[int, list[Slot]] = {}
    for sl in slots:
        if tr.get(sl.text) and tr[sl.text] != sl.text:
            by_line.setdefault(sl.line, []).append(sl)
    for i, sls in by_line.items():
        line = lines[i]
        for sl in sorted(sls, key=lambda x: -x.start):
            ar = arabic.prepare(tr[sl.text], mode)
            if sl.kind == "attr":
                ar = _escape_attr(ar)
                rep = ar if sl.quoted else f'"{ar}"'
            elif sl.kind == "name":
                rep = ar.replace(":", "：").replace("\n", " ")
            else:
                rep = ar.replace("\n", "[r]")
            line = line[:sl.start] + rep + line[sl.end:]
            n += 1
        lines[i] = line
    return "\n".join(lines), n


# ------------------------------------------------------------------ tyrano/lang.js
LANG_JS = "tyrano/lang.js"
# keys quoted ("go_title": "...") or not (TyranoScript 5+: go_title: "...")
_JS_PAIR = re.compile(r'((?:"[\w.-]+"|\b[A-Za-z_]\w*)\s*:\s*)"((?:[^"\\\n]|\\.)*)"')


def _js_unescape(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def _js_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def lang_texts(js: str) -> list[str]:
    out = []
    for m in _JS_PAIR.finditer(js):
        v = _js_unescape(m.group(2))
        if textfilter.is_text(v) or re.search(r"[\u3040-\u9fff]", v):
            out.append(v)
    return out


def apply_lang(js: str, tr: dict[str, str], mode: str) -> tuple[str, int]:
    n = 0

    def rep(m):
        nonlocal n
        v = _js_unescape(m.group(2))
        if tr.get(v) and tr[v] != v:
            n += 1
            return f'{m.group(1)}"{_js_escape(arabic.prepare(tr[v], mode))}"'
        return m.group(0)
    return _JS_PAIR.sub(rep, js), n


# ------------------------------------------------------------------ fonts and layout
ARABIC_RANGE = "U+0600-06FF, U+0750-077F, U+08A0-08FF, U+FB50-FDFF, U+FE70-FEFF"
_FAMILY_RE = re.compile(r"font-family\s*:\s*([^;}\n]+)", re.I)
_FACE_RE = re.compile(r"userFace\s*=\s*([^;\n]+)")
GENERIC = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "inherit", "initial", "unset"}


def font_families(box, names: list[str]) -> list[str]:
    """Font family names the game's CSS and Config.tjs use."""
    fams: list[str] = []
    for n in names:
        low = n.lower()
        if not (low.endswith(".css") or low.endswith("config.tjs")) or low.startswith(OUR_DIR):
            continue
        try:
            t = box.read(n).decode("utf-8", "replace")
        except Exception:
            continue
        t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)  # comments (jQuery UI: sans-serif/*{ffDefault}*/)
        for m in list(_FAMILY_RE.finditer(t)) + list(_FACE_RE.finditer(t)):
            for f in m.group(1).split(","):
                f = f.strip().strip("'\"").strip()
                if f and f.lower() not in GENERIC and len(f) < 60 and f not in fams \
                        and not re.search(r"[!/*{}()<>;:=@]", f):
                    fams.append(f)
    return fams


def build_css(families: list[str]) -> str:
    """Arabic letters in the game's own font names come from our font; other letters stay."""
    rules = ['@font-face { font-family: "MuarribArabic"; src: url("arabic.ttf"); }']
    for f in families:
        rules.append(f'@font-face {{ font-family: "{f}"; src: local("{f}"); }}')
        rules.append(f'@font-face {{ font-family: "{f}"; src: url("arabic.ttf"); unicode-range: {ARABIC_RANGE}; }}')
    rules.append(".message_inner, .chara_name_area, .glink_button, .log_body, .tyrano_dialog_text "
                 "{ direction: rtl; unicode-bidi: plaintext; }")
    rules.append(".message_inner { text-align: right; }")
    return "\n".join(rules) + "\n"


def _link_css(html: str) -> str:
    if LINK in html:
        return html
    m = re.search(r"</head\s*>", html, re.I)
    return html[:m.start()] + LINK + "\n" + html[m.start():] if m else html + "\n" + LINK + "\n"


# ------------------------------------------------------------------ engine interface
def detect(root: Path) -> dict | None:
    box = find_box(root)
    if not box:
        return None
    return {"evidence": [f"TyranoScript ({box.kind}): {box.path.name}"], "box": box.kind}


def _scenarios(box) -> list[str]:
    return sorted(n for n in box.names() if n.startswith("data/scenario/") and n.endswith(".ks"))


def _read_text(box, name: str) -> str:
    raw = box.read(name)
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _gather(box):
    names = _scenarios(box)
    texts = {n: _read_text(box, n) for n in names}
    ids = set()
    for t in texts.values():
        ids |= chara_ids(t)
    slots = {n: parse_ks(t, ids) for n, t in texts.items()}
    return texts, slots


def collect(root: Path) -> list[str]:
    box = find_box(root)
    if not box:
        return []
    texts, slots = _gather(box)
    out = [sl.text for n in texts for sl in slots[n]]
    if LANG_JS in box.names():
        out += lang_texts(_read_text(box, LANG_JS))
    return out


# ------------------------------------------------------------------ text drawn in images
IMAGE_DIRS = ("data/bgimage/", "data/image/", "data/fgimage/", "tyrano/images/")
IMAGES_FILE = "images.json"  # in Muarrib's work folder: what the model read in each image


def image_names(box) -> list[str]:
    from ..core import imagetr
    return sorted(n for n in box.names() if n.startswith(IMAGE_DIRS) and n.lower().endswith(imagetr.EXTS)
                  and not n.startswith(OUR_DIR))


def _images_file(ctx) -> Path | None:
    return Path(ctx.work) / IMAGES_FILE if getattr(ctx, "work", None) else None


def load_images(ctx) -> dict:
    import json
    f = _images_file(ctx)
    if f and f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def read_images(root: Path, ctx, reader) -> dict:
    """Find the text in the game's plain images and have the model read it (once per image: an
    image already read keeps its reading while the file is unchanged)."""
    import hashlib
    import json
    from ..core import imagetr
    from ..core.translator import should_translate
    box = find_box(root)
    if not box:
        raise RuntimeError("لم أجد ملفات TyranoScript في مجلد اللعبة")
    data = load_images(ctx)
    f = _images_file(ctx)
    names = image_names(box)
    ctx.log(f"صور اللعبة: {len(names)}")
    read = found = 0
    for i, n in enumerate(names):
        if ctx.should_stop and ctx.should_stop():
            break
        if ctx.progress:
            ctx.progress(i, len(names))
        raw = box.read(n)
        sha = hashlib.sha1(raw).hexdigest()
        if data.get(n, {}).get("sha") == sha:
            continue
        try:
            lay = imagetr.analyze(raw)
        except Exception as e:  # noqa: BLE001 - a broken image is skipped, not fatal
            data[n] = {"sha": sha, "lines": [], "skip": f"error: {e}"}
            continue
        rec = {"sha": sha, "lines": [], "skip": "" if lay.plain else lay.reason}
        for b in lay.boxes if lay.plain else []:
            text = reader.read(imagetr.crop(raw, b))
            if text and should_translate(text):
                rec["lines"].append({"box": b.list(), "text": text})
        data[n] = rec
        read += 1
        found += bool(rec["lines"])
        if f and read % 10 == 0:
            f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    if f:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(1 for r in data.values() if r.get("lines"))
    ctx.log(f"قُرئت {read} صورة جديدة، فيها نص: {found}. مجموع الصور التي فيها نص: {total}")
    return data


def image_bytes(root: Path, name: str) -> bytes:
    """A game image as the game shipped it (its backup, once Muarrib changed it)."""
    box = find_box(root)
    if not box:
        raise RuntimeError("لم أجد ملفات TyranoScript في مجلد اللعبة")
    return box.read(name)


EDITS_DIR = "images_edit"  # in the work folder: images the user finished by hand (PhotoCraft)


def edit_path(work: Path, name: str) -> Path:
    """Where the hand-edited version of a game image is kept (same extension as the image)."""
    return Path(work) / EDITS_DIR / name.replace("/", "__")


def image_lines(rec: dict, tr: dict) -> list:
    """(box, Arabic, style) for the lines of one image record: the user's own Arabic for the line
    if they typed one, else the translation; lines without Arabic are left as drawn."""
    from ..core import imagetr
    out = []
    for l in rec.get("lines", []):
        ar = l.get("ar") or tr.get(l.get("text", ""), "")
        style = l.get("style") or {}
        if (ar and ar != l.get("text")) or style.get("hide"):
            out.append((imagetr.Box(*l["box"]), ar or "", style))
    return out


def render_image(raw: bytes, rec: dict, tr: dict, ttf: Path) -> bytes | None:
    from ..core import imagetr
    lines = image_lines(rec, tr)
    if not lines:
        return None
    return imagetr.render(raw, imagetr.analyze(raw), lines, ttf)


def _image_changes(box, images: dict, tr: dict, ttf: Path, log, work: Path | None = None) -> dict[str, bytes]:
    import hashlib
    names = set(box.names())
    out = {}
    for n, rec in images.items():
        if n not in names:
            continue
        edited = edit_path(work, n) if work else None
        if edited and edited.is_file():
            out[n] = edited.read_bytes()  # finished by hand: used as it is
            continue
        if not rec.get("lines"):
            continue
        raw = box.read(n)
        if hashlib.sha1(raw).hexdigest() != rec.get("sha"):
            log(f"تغيّرت الصورة منذ قراءتها، تُترك: {n}")
            continue
        try:
            img = render_image(raw, rec, tr, ttf)
            if img:
                out[n] = img
        except Exception as e:  # noqa: BLE001
            log(f"تعذّر رسم {n}: {e}")
    return out


def run(root: Path, ctx) -> int:
    box = find_box(root)
    if not box:
        raise RuntimeError("لم أجد ملفات TyranoScript في مجلد اللعبة")
    ctx.log(f"مكان ملفات اللعبة: {box.kind} ({box.path})")
    texts, slots = _gather(box)
    names = box.names()
    has_lang = LANG_JS in names
    lang = _read_text(box, LANG_JS) if has_lang else ""
    images = load_images(ctx)
    image_src = [l["text"] for rec in images.values() for l in rec.get("lines", [])
                 if l.get("text") and not l.get("ar")]  # lines the user wrote Arabic for need no model
    src = [sl.text for n in texts for sl in slots[n]] + (lang_texts(lang) if has_lang else []) + image_src
    ctx.log(f"عدد ملفات السيناريو: {len(texts)}، النصوص: {len(src)}")
    tr = ctx.translator.translate_all(src, ctx.progress, ctx.should_stop, ctx.cache_only)
    changes: dict[str, bytes] = {}
    total = 0
    for n, t in texts.items():
        new, k = apply_ks(t, slots[n], tr, ctx.mode)
        if k:
            changes[n] = new.encode("utf-8")
            total += k
    if has_lang:
        new, k = apply_lang(lang, tr, ctx.mode)
        if k:
            changes[LANG_JS] = new.encode("utf-8")
            total += k
    if "index.html" in names:
        changes["index.html"] = _link_css(_read_text(box, "index.html")).encode("utf-8")
    from . import unity_fonts  # the chosen font with every presentation form mapped
    ttf = unity_fonts.arabic_ttf(ctx.font_file)
    adds = {CSS_NAME: build_css(font_families(box, names)).encode("utf-8"), FONT_NAME: ttf.read_bytes()}
    if images:
        drawn = _image_changes(box, images, tr, ttf, ctx.log, getattr(ctx, "work", None))
        changes.update(drawn)
        if drawn:
            ctx.log(f"رُسمت العربية في {len(drawn)} صورة")
    box.write(changes, adds)
    ctx.log(f"كُتبت {total} ترجمة داخل ملفات اللعبة")
    return total


def remove(root: Path, log=print) -> bool:
    box = find_box(root)
    if not box:
        return False
    n = box.restore()
    log(f"أُعيدت ملفات اللعبة الأصلية ({n})")
    return True


def added_paths(root: Path) -> list[Path]:
    box = find_box(root)
    return box.added() if box else []
