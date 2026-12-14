"""Games translated with gettext catalogs (.po / .mo): SuperTux, Battle for Wesnoth, pygame games.

Two layouts:
  flat   a folder with a template (messages.pot) and one <lang>.po per language (SuperTux,
         tinygettext): Arabic goes to <folder>/ar.po
  lc     <base>/<lang>/LC_MESSAGES/<domain>.mo|.po (GNU gettext, Wesnoth): Arabic goes to
         <base>/ar/LC_MESSAGES/<domain>.<same extension>
Source texts are the msgids (the game's own language, usually English): the template's, or (no
template shipped) every msgid any language has. An official Arabic catalog already in the game
is kept: its translations are used as they are and only the missing texts go to the model.
The player picks Arabic in the game's language menu. Arabic is written as plain text, like an
official translation: these games shape and order it themselves (Pango, SuperTux's fonts).
A replaced catalog keeps <name>.muarrib.bak; catalogs Muarrib adds are listed in muarrib_gettext.json.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ..core import integrity, pofile

KEY = "gettext"
NAME = "Gettext (.po / .mo)"
METHOD = "كتالوج عربي (ar.po أو ar/LC_MESSAGES/*.mo) بجانب لغات اللعبة، يُختار من قائمة اللغات في اللعبة"
MODE = "none"
FONT = True  # games that draw Arabic with their own font file (SuperTux) get the chosen font
SIZE = True  # the per-game Arabic text size scales the merged letters

AR = "ar"  # Arabic; the catalog written is the project's target language (target())


def target() -> str:
    from ..core import langs
    return langs.current()
BAK = integrity.BAK
ADDED = "muarrib_gettext.json"
MAX_DEPTH = 6
_LANG_RE = re.compile(r"^[a-z]{2,3}(?:[_-][A-Za-z0-9]{2,8})?(?:@[A-Za-z]+)?$")
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "BepInEx"}


@dataclass
class Catalog:
    kind: str                    # "flat" or "lc"
    domain: str
    target: Path                 # where the Arabic catalog goes
    template: Path | None = None
    langs: dict[str, Path] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f"{self.target.parent.name}/{self.domain}" if self.kind == "flat" else self.domain


def _walk(root: Path):
    root = Path(root)
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            items = list(d.iterdir())
        except OSError:
            continue
        for p in items:
            if p.is_dir():
                if depth < MAX_DEPTH and p.name not in SKIP_DIRS:
                    stack.append((p, depth + 1))
            elif p.suffix in (".po", ".pot", ".mo"):
                yield p


def _orig(p: Path) -> Path:
    """A catalog's original (its backup once Muarrib replaced it)."""
    bak = p.with_name(p.name + BAK)
    return bak if bak.is_file() else p


def catalogs(root: Path) -> list[Catalog]:
    flat: dict[Path, Catalog] = {}
    lc: dict[tuple[Path, str], Catalog] = {}
    for p in _walk(root):
        if p.parent.name == "LC_MESSAGES" and p.suffix in (".mo", ".po"):
            lang, base = p.parent.parent.name, p.parent.parent.parent
            c = lc.setdefault((base, p.stem), Catalog("lc", p.stem, base / target() / "LC_MESSAGES" / (p.stem + p.suffix)))
            if lang != target() or not c.langs.get(lang):
                c.langs[lang] = p
        elif p.suffix == ".pot":
            c = flat.setdefault(p.parent, Catalog("flat", p.stem, p.parent / f"{target()}.po"))
            c.template = c.template or p
        elif p.suffix == ".po" and _LANG_RE.match(p.stem):
            c = flat.setdefault(p.parent, Catalog("flat", "messages", p.parent / f"{target()}.po"))
            c.langs[p.stem] = p
    out = [c for c in flat.values() if c.template or len(c.langs) >= 2]
    out += [c for c in lc.values() if c.langs]
    return sorted(out, key=lambda c: str(c.target))


def _read(p: Path) -> tuple[str, list[pofile.Entry]]:
    data = _orig(p).read_bytes()
    if p.suffix == ".mo":
        return pofile.read_mo(data)
    return pofile.parse_po(data.decode("utf-8", "replace"))


def sources(c: Catalog) -> tuple[str, list[pofile.Entry]]:
    """(header, entries to translate) of one catalog, in the template's order."""
    if c.template:
        return _read(c.template)
    seen: dict = {}
    header = ""
    # English first: its entries keep their plural forms and order
    for lang in sorted(c.langs, key=lambda k: (not k.startswith("en"), k)):
        if lang == target():
            continue
        try:
            h, entries = _read(c.langs[lang])
        except Exception:  # noqa: BLE001 - a broken catalog of one language is skipped
            continue
        header = header or h
        for e in entries:
            seen.setdefault(e.key, pofile.Entry(e.msgid, [""], e.ctx, e.plural, set(), list(e.comments)))
    return header, list(seen.values())


def official(c: Catalog) -> tuple[str, dict]:
    """(header, {key: msgstr list}) of the Arabic catalog the game already has."""
    p = c.langs.get(target()) or (c.target if c.target.is_file() or _orig(c.target).is_file() else None)
    if not p or not _orig(p).is_file():
        return "", {}
    try:
        h, entries = _read(p)
    except Exception:  # noqa: BLE001
        return "", {}
    return h, {e.key: e.msgstr for e in entries if e.translated}


# ------------------------------------------------------------------ engine interface
def detect(root: Path) -> dict | None:
    cats = catalogs(root)
    if not cats:
        return None
    kinds = sorted({c.kind for c in cats})
    return {"evidence": [f"Gettext: {len(cats)} كتالوج ({', '.join(kinds)})"]}


def collect(root: Path) -> list[str]:
    out: list[str] = []
    for c in catalogs(root):
        _h, entries = sources(c)
        have = official(c)[1]
        for e in entries:
            if e.key not in have:
                out.append(e.msgid)
                if e.plural:
                    out.append(e.plural)
    return out


BIDI_LIBS = ("fribidi", "pango", "raqm", "icuuc", "icuin")


def display_mode(root: Path) -> str:
    """How the game draws text: a game that ships a bidi library (Pango/FriBidi/Raqm/ICU, like
    Wesnoth) orders Arabic itself, so it gets plain text ("none"); one with only FreeType
    (SuperTux) draws left to right, so Arabic goes shaped and in visual order ("full")."""
    root = Path(root)
    for p in list(root.glob("*.dll")) + list(root.glob("*/*.dll")) + list(root.glob("*.so*")) + \
            list(root.glob("*/*.so*")):
        if any(lib in p.name.lower() for lib in BIDI_LIBS):
            return "none"
    # SuperTux (fonts marked "(rtl #t)"): draws text as written, left to right; its Arabic font has
    # every joined letter form except the isolated ones, which are written as base letters
    for stf in list(root.glob("data/fonts/*.stf"))[:40]:
        try:
            if "(rtl #t)" in stf.read_text(encoding="utf-8", errors="ignore"):
                return "full_base"
        except OSError:
            continue
    return "full"


FONT_EXTS = (".ttf", ".otf")


def _game_fonts(root: Path) -> list[Path]:
    """The game's own font files that draw Arabic (their original, before Muarrib changed them)."""
    from ..core import fontmerge
    out = []
    for p in Path(root).rglob("*"):
        if p.suffix.lower() in FONT_EXTS and p.is_file() and len(p.relative_to(root).parts) <= 5:
            try:
                if fontmerge.has_arabic(_orig(p)):
                    out.append(p)
            except Exception:  # noqa: BLE001 - not a font fontTools can read
                continue
    return out


def merge_fonts(root: Path, font_file: Path | None, size: float, log) -> int:
    """The Arabic letters of the game's own Arabic fonts replaced by the chosen font's (Changa Bold
    unless another was picked for this game), each merged from its untouched original."""
    from ..core import fontmerge
    from . import unity_fonts
    arabic_ttf = unity_fonts.arabic_ttf(font_file)
    n = 0
    for f in _game_fonts(root):
        integrity.refresh_backup(f)
        try:
            fontmerge.merge_arabic(f.with_name(f.name + BAK), arabic_ttf, f, scale=size, replace=True, name=f.name)
            integrity.record(f)
            n += 1
        except Exception as e:  # noqa: BLE001
            log(f"تعذّر وضع الخط العربي في {f.name}: {e}")
    if n:
        log(f"حروف اللعبة العربية صارت من خطك ({arabic_ttf.stem}) في {n} خط")
    return n


def restore_fonts(root: Path) -> int:
    n = 0
    for bak in Path(root).rglob("*" + BAK):
        f = bak.with_name(bak.name[:-len(BAK)])
        if f.suffix.lower() in FONT_EXTS:
            shutil.copy2(bak, f)
            bak.unlink()
            integrity.forget(f)
            n += 1
    return n


def _prepare(forms: list[str], mode: str) -> list[str]:
    from ..core import arabic
    return [arabic.prepare(f, mode) if f else f for f in forms]


def _forms(e: pofile.Entry, tr: dict) -> list[str] | None:
    sg = tr.get(e.msgid)
    if not sg:
        return None
    if e.plural is None:
        return [sg]
    pl = tr.get(e.plural) or sg
    return [pl, sg, pl, pl, pl, pl]  # Arabic: zero, one, two, few, many, other


def run(root: Path, ctx) -> int:
    cats = catalogs(root)
    if not cats:
        raise RuntimeError("لم أجد كتالوجات gettext في مجلد اللعبة")
    plan = []
    texts: list[str] = []
    kept = 0
    for c in cats:
        header, entries = sources(c)
        oh, have = official(c)
        kept += sum(1 for e in entries if e.key in have)
        plan.append((c, header, oh, entries, have))
        for e in entries:
            if e.key not in have and e.msgid.strip():
                texts.append(e.msgid)
                if e.plural:
                    texts.append(e.plural)
    ctx.log(f"كتالوجات: {len(cats)}، نصوص: {sum(len(p[3]) for p in plan)}، "
            f"مترجمة رسمياً: {kept}، للترجمة: {len(set(texts))}")
    tr = ctx.translator.translate_all(texts, ctx.progress, ctx.should_stop, ctx.cache_only) if texts else {}
    added = _added(root)
    written = 0
    mode = getattr(ctx, "fixed_mode", "") or display_mode(root)
    if mode != "none":
        ctx.log("اللعبة ترسم النص من اليسار بلا دعم للعربية: تُكتب العربية مشكّلة ومرتبة للعرض (والترجمة الرسمية كذلك)")
    for c, header, oh, entries, have in plan:
        out = []
        for e in entries:
            forms = have.get(e.key) or _forms(e, tr)
            if forms:
                forms = _prepare(forms, mode)
            out.append(pofile.Entry(e.msgid, forms or [""] * (pofile.nplurals(target()) if e.plural else 1), e.ctx, e.plural,
                                    set(e.flags) - {"fuzzy"}, list(e.comments)))
            written += bool(forms)
        head = pofile.arabic_header(oh or header, target())
        data = (pofile.write_mo(head, out) if c.target.suffix == ".mo"
                else pofile.write_po(head, out).encode("utf-8"))
        t = c.target
        if t.is_file() and str(t) not in added:
            integrity.refresh_backup(t)
        elif not t.is_file():
            added.add(str(t))
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_bytes(data)
        if t.with_name(t.name + BAK).is_file():
            integrity.record(t)
    _save_added(root, added)
    if mode != "none":  # the game draws Arabic with its own font file: the user's font goes in it
        merge_fonts(root, getattr(ctx, "font_file", None), getattr(ctx, "size", 1.0) or 1.0, ctx.log)
    ctx.log(f"كُتب الكتالوج العربي: {written} نصاً بالعربية. اختر العربية من قائمة اللغات في اللعبة.")
    return written


def _added(root: Path) -> set[str]:
    f = Path(root) / ADDED
    try:
        return set(json.loads(f.read_text(encoding="utf-8"))) if f.is_file() else set()
    except ValueError:
        return set()


def _save_added(root: Path, added: set[str]) -> None:
    f = Path(root) / ADDED
    if added:
        f.write_text(json.dumps(sorted(added), ensure_ascii=False, indent=1), encoding="utf-8")


def remove(root: Path, log=print) -> bool:
    n = restore_fonts(root)
    for c in catalogs(root):
        bak = c.target.with_name(c.target.name + BAK)
        if bak.is_file():
            shutil.copy2(bak, c.target)
            bak.unlink()
            integrity.forget(c.target)
            n += 1
    for p in _added(root):
        p = Path(p)
        if p.is_file():
            p.unlink()
            n += 1
    f = Path(root) / ADDED
    if f.is_file():
        f.unlink()
    log(f"أُعيدت كتالوجات اللغة الأصلية ({n})")
    return True


def added_paths(root: Path) -> list[Path]:
    return [Path(p) for p in _added(root)] + ([Path(root) / ADDED] if (Path(root) / ADDED).is_file() else [])
