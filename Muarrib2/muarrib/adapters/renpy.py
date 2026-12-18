"""Ren'Py: a new language written as Ren'Py's own translation files.

Ren'Py translates by identifier: every dialogue block of the game has an id, and a language
gives each id its own text (`translate <lang> <id>:`), plus `translate <lang> strings:` for menus
and interface text (old -> new). Muarrib reads the game's compiled scripts (inside the .rpa
archives) without running them, writes `game/tl/muarrib/*.rpy` as loose files (Ren'Py loads them
next to the archives and compiles them at start), and `game/muarrib_arabic.rpy`, which turns on
right-to-left layout and gives every game font Changa's Arabic letters. Ren'Py 8 shapes Arabic
itself (HarfBuzz), so the text stays as written (mode "none").

Which language shows the Arabic: many games have their own language menu (Tiny Bunny asks on the
first start) and code that checks the language's name (fonts, pictures, dictionaries per
language). A language name the game doesn't know is overridden by that menu and breaks that code.
So once the scripts are loaded, our translation takes the place of the language it was made from
(English): the player picks "English" in the game's own menu and reads Arabic, and the game's
English-only code keeps working. Ren'Py chains both versions of a line to the same next statement,
so swapping them in its table is safe.

A game written in English with no translations at all has no language to take the place of:
its own lines are "translate None <id>" blocks (Ren'Py computes the ids when it compiles the
script and keeps them in slot 2 of each .rpyc). There our blocks replace the default ones in
Ren'Py's table, and our strings fill the default language's string table, so the game shows
Arabic with nothing to choose.

Where the dialogue comes from:
- a game written in English: its own script (dialogue, menu choices, and _("...") strings);
- a game written in another language (Russian, Chinese...) that ships an English translation:
  that English translation, because the local model translates English best;
- an official Arabic translation already in the game (often unfinished) is kept: its lines go
  into the memory first, so only the missing ones go to the model, and its character names
  become the glossary.
"""
from __future__ import annotations

import io
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ..core.names import character_names, character_vars
from .renpy_files import GameFiles, Node, compute_translates, load_rpyc, walk

LANG = "muarrib"                 # our language's name inside Ren'Py
SETUP_FILE = "muarrib_arabic.rpy"
FONT_FILE = "muarrib_changa.ttf"
# Ren'Py 6 has no config.ftfont_scale: a copy with the letter size and line height built in
OLD_FONT_FILE = "muarrib_changa_old.ttf"
# Changa Bold: ascent 1.227 + descent 0.613 em = 1.84 em per line, against ~1.1 em in most game
# fonts, so Arabic overflowed dialogue boxes. Letters at 0.85 (as for Unity UI fonts) and the
# line extent at 0.7 give 1.84 * 0.85 * 0.7 = 1.1 em.
FONT_SCALE = 0.85
LINE_SCALE = 0.7
LINE_TARGET = 1.1  # em: a usual game font's line height; other fonts get their own line extent
FONTS = Path(__file__).resolve().parents[2] / "fonts"
_NON_LATIN = re.compile(r"[\u0400-\u04FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]")
_ARABIC = re.compile(r"[\u0600-\u06FF]")
_FONT_EXT = (".ttf", ".otf", ".ttc")


@dataclass
class Block:
    """One `translate <lang> <id>:` block: its statements, with the dialogue to translate."""
    file: str                      # tl-relative path, e.g. scripts/scene/day_1.rpy
    identifier: str
    stmts: list = field(default_factory=list)   # Node (Say / other) in order
    texts: list[str] = field(default_factory=list)  # source text of each Say, in order


@dataclass
class Source:
    blocks: list[Block]
    strings: dict[str, str]        # original old string -> source text to translate
    strings_file: dict[str, str]   # old string -> tl-relative file it belongs to
    base: str | None               # "english" when the English translation is the source
    official: dict[str, str]       # source text -> official Arabic already in the game
    names: dict[str, str]          # short names (characters, places): source -> official Arabic


def game_dir(root: Path) -> Path:
    return Path(root) / "game"


def _rpyc_names(gf: GameFiles, prefix: str) -> list[str]:
    """Compiled scripts under a folder of game/ (loose .rpy without .rpyc are compiled by the game
    itself, so they're read from their .rpyc once the game has run)."""
    return sorted(n for n in gf.names() if n.endswith(".rpyc") and n.startswith(prefix))


def languages(gf: GameFiles) -> set[str]:
    return {n.split("/")[1] for n in gf.names() if n.startswith("tl/") and n.count("/") >= 2} - {"None", LANG}


def _original_is_english(gf: GameFiles, log) -> bool:
    """Look at the dialogue of the game's own script: Cyrillic/CJK letters mean it isn't English."""
    seen = foreign = 0
    for n in _rpyc_names(gf, ""):
        if n.startswith(("tl/", "renpy/")) or seen > 400:
            continue
        try:
            stmts = load_rpyc(gf.read(n))
        except Exception:  # noqa: BLE001 - an unreadable file only means one sample fewer
            continue
        for s in walk(stmts):
            if s._cls.endswith(".Say") and s.get("what"):
                seen += 1
                foreign += bool(_NON_LATIN.search(s.get("what")))
    log(f"عينة من نص اللعبة الأصلي: {seen} سطراً، منها {foreign} بغير الحروف اللاتينية")
    return seen == 0 or foreign < seen * 0.3


def _read_language(gf: GameFiles, lang: str):
    """Every dialogue block and string of one translation language in the game."""
    blocks: dict[str, Block] = {}
    strings: dict[str, str] = {}
    files: dict[str, str] = {}
    prefix = f"tl/{lang}/"
    for n in _rpyc_names(gf, prefix):
        rel = n[len(prefix):-1]  # .rpyc -> .rpy
        for s in walk(load_rpyc(gf.read(n))):
            if s._cls.endswith(".Translate") and s.get("language") == lang:
                b = Block(rel, s.get("identifier"))
                for st in s.get("block") or []:
                    b.stmts.append(st)
                    if st._cls.endswith(".Say"):
                        b.texts.append(st.get("what") or "")
                blocks[b.identifier] = b
            elif s._cls.endswith(".TranslateString") and s.get("language") == lang:
                strings[s.get("old")] = s.get("new") or ""
                files[s.get("old")] = rel
    return blocks, strings, files


# _("..."), __("...") in a script (Ren'Py's scanstrings.STRING_RE, without _p which reflows text)
_STRING_RE = re.compile(r"""\b__?\s*\(\s*[uU]?("(?:\\.|[^\\"\n])*"|'(?:\\.|[^\\'\n])*')\s*\)""")


def _read_default(gf: GameFiles):
    """A game's own script (no translation): its dialogue blocks, menu choices and _() strings."""
    import ast as _pyast
    blocks: dict[str, Block] = {}
    strings: dict[str, str] = {}
    files: dict[str, str] = {}
    label_file: dict[str, str] = {}   # label -> script it is in
    goes: dict[str, list[str]] = {}   # script -> labels it jumps to or calls, in order
    taken: set[str] = set()  # ids computed so far (Ren'Py 6/7: computed at load, in load order)
    for n in _rpyc_names(gf, ""):
        if n.startswith(("tl/", "renpy/")) or n.startswith("muarrib"):
            continue
        rel = n[:-1]
        stmts = load_rpyc(gf.read(n))
        if not any(s._cls.endswith(".Translate") for s in walk(stmts)):
            # compiled by Ren'Py 6/7: no ids kept in the file, so they are computed the same way
            for ident, group in compute_translates(stmts, taken):
                b = Block(rel, ident)
                for st in group:
                    b.stmts.append(st)
                    if st._cls.endswith(".Say"):
                        b.texts.append(st.get("what") or "")
                blocks.setdefault(ident, b)
        for s in walk(stmts):
            if s._cls.endswith(".Label") and isinstance(s.get("name"), str):
                label_file.setdefault(s.get("name"), rel)
            elif s._cls.endswith((".Jump", ".Call")) and not s.get("expression"):
                target = s.get("target") if s._cls.endswith(".Jump") else s.get("label")
                if isinstance(target, str):
                    goes.setdefault(rel, []).append(target)
            if s._cls.endswith(".Translate") and s.get("language") is None:
                b = Block(rel, s.get("identifier"))
                for st in s.get("block") or []:
                    b.stmts.append(st)
                    if st._cls.endswith(".Say"):
                        b.texts.append(st.get("what") or "")
                blocks.setdefault(b.identifier, b)
            elif s._cls.endswith(".Menu"):
                for item in s.get("items") or []:
                    label = item[0] if isinstance(item, (tuple, list)) and item else None
                    if isinstance(label, str) and label.strip():
                        strings.setdefault(str(label), str(label))
                        files.setdefault(str(label), rel)
    for n in sorted(x for x in gf.names() if x.endswith(".rpy") and not x.startswith(("tl/", "renpy/"))):
        if n == SETUP_FILE:
            continue
        try:
            text = gf.read(n).decode("utf-8-sig", "replace")
        except Exception:  # noqa: BLE001 - one unreadable script means a few strings fewer
            continue
        for m in _STRING_RE.finditer(text):
            try:
                val = _pyast.literal_eval(m.group(1))  # a string literal only, never code
            except (ValueError, SyntaxError):
                continue
            if isinstance(val, str) and val.strip():
                strings.setdefault(val, val)
                files.setdefault(val, n)
        # speakers' names: Ren'Py looks the name box's text up in the strings too (translate_string)
        for name in character_names(text):
            strings.setdefault(name, name)
            files.setdefault(name, n)
    return dict(play_order(blocks, label_file, goes)), strings, files


def play_order(blocks: dict[str, Block], label_file: dict[str, str], goes: dict[str, list[str]]):
    """The dialogue in about the order a player meets it: the script with `label start` first,
    then the scripts its jumps and calls lead to (breadth first), then the rest. A stopped or
    partial translation then covers the game's beginning, not whatever sorts first by name."""
    order: list[str] = []
    queue = [label_file["start"]] if "start" in label_file else []
    while queue:
        f = queue.pop(0)
        if f in order:
            continue
        order.append(f)
        queue += [label_file[t] for t in goes.get(f, []) if t in label_file and label_file[t] not in order]
    rank = {f: i for i, f in enumerate(order)}
    pos = {ident: i for i, ident in enumerate(blocks)}
    return sorted(blocks.items(), key=lambda kv: (rank.get(kv[1].file, len(rank)), pos[kv[0]]))


def _official_arabic(gf: GameFiles) -> str | None:
    langs = languages(gf)
    for lang in sorted(langs):
        if "arab" in lang.lower() or lang.lower() in ("ar", "arabic"):
            return lang
    return None


_PUNCT = r"[.!?…,:;\-—~\"'“”«»*]"
_EDGES = re.compile(rf"^(\s*{_PUNCT}*\s*)(.*?)(\s*{_PUNCT}*\s*)$", re.S)


def unflip_punctuation(text: str) -> str:
    """Arabic written for a game without right-to-left layout often has its end punctuation moved
    to the start (".مرحبا" so it shows at the left end). With right-to-left on, swap the edge
    punctuation back: ".و تجادل..." -> "...و تجادل." """
    m = _EDGES.match(text)
    if not m or not _ARABIC.search(m.group(2)):
        return text
    lead, core, trail = m.groups()
    return trail.strip()[::-1] + core + lead.strip()[::-1] if (lead.strip() or trail.strip()) else text


def _punctuation_flipped(pairs: list[tuple[str, str]]) -> bool:
    """Does this translation put end punctuation at the start? Compared with its source lines."""
    starts = ends = 0
    for en, ar in pairs:
        if re.search(rf"{_PUNCT}\s*$", en):
            ends += 1
            starts += bool(re.match(rf"\s*{_PUNCT}", ar)) and not re.match(rf"\s*{_PUNCT}", en)
    return ends >= 20 and starts > ends * 0.5


def read_source(root: Path, log=print) -> Source:
    gf = GameFiles(game_dir(root))
    langs = languages(gf)
    log(f"لغات الترجمة الموجودة في اللعبة: {', '.join(sorted(langs)) or 'لا شيء'}")
    if _original_is_english(gf, log):
        base = None
        log("المصدر: نص اللعبة الأصلي (إنجليزي)")
        blocks, strings, sfiles = _read_default(gf)
        if not blocks:
            raise RuntimeError("لم أجد أسطر الحوار بمعرّفاتها في ملفات اللعبة (.rpyc). "
                               "شغّل اللعبة مرة واحدة ثم أعد المحاولة.")
    else:
        base = next((lang for lang in langs if lang.lower() in ("english", "en", "eng")), None)
        if not base:
            raise RuntimeError("نص اللعبة الأصلي ليس بالإنجليزية ولا توجد فيها ترجمة إنجليزية نترجم منها.")
        log(f"المصدر: الترجمة الإنجليزية الموجودة في اللعبة ({base})")
        blocks, strings, sfiles = _read_language(gf, base)
    src = Source(list(blocks.values()), {o: n for o, n in strings.items() if n}, sfiles, base, {}, {})

    ar = _official_arabic(gf)
    if ar:
        ab, astr, _ = _read_language(gf, ar)
        lines = 0
        for b in src.blocks:
            o = ab.get(b.identifier)
            if not o or len(o.texts) != len(b.texts):
                continue
            for en, a in zip(b.texts, o.texts):
                if en and a and _ARABIC.search(a):
                    src.official[en] = a
                    lines += 1
        dialogue = "\n".join(t for b in src.blocks for t in b.texts)
        for old, en in src.strings.items():
            a = astr.get(old, "")
            if en and a and a != old and _ARABIC.search(a):
                src.official[en] = a
                # names: one or two capitalized words (Anton, Old Forest; not menu words like SAVE)
                # that the dialogue itself uses, so the model writes them the official way
                name = en.strip()
                if (re.fullmatch(r"[A-Z][a-z'’-]+( [A-Z][a-z'’-]+)?", name)
                        and len(re.findall(rf"\b{re.escape(name)}\b", dialogue)) >= 2):
                    src.names[name] = a.strip()
        if _punctuation_flipped(list(src.official.items())):
            src.official = {en: unflip_punctuation(a) for en, a in src.official.items()}
            log("الترجمة الرسمية تضع علامات الترقيم في أول السطر (لأن اللعبة بلا اتجاه يمين-يسار): أُعيدت لمكانها")
        log(f"ترجمة عربية رسمية ({ar}): {lines} سطر حوار و{len(src.official) - lines} نصاً للواجهة، "
            f"تُحفظ ويُترجم الناقص فقط")
    log(f"للترجمة: {len(src.blocks)} مقطع حوار و{len(src.strings)} نصاً للواجهة والقوائم")
    return src


# ---------------------------------------------------------------------------------------- writing
def quote(s: str) -> str:
    """A Ren'Py string literal (the parser collapses runs of spaces and reads \\n as a new line)."""
    # ("\ " for a kept space would be an invalid escape where Ren'Py reads strings as Python)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def _say_code(st: Node, text: str) -> str:
    parts = []
    if st.get("who"):
        parts.append(str(st.get("who")))
    parts += [str(a) for a in (st.get("attributes") or ())]
    if st.get("temporary_attributes"):
        parts.append("@ " + " ".join(str(a) for a in st.get("temporary_attributes")))
    parts.append(quote(text))
    if st.get("interact") is False:
        parts.append("nointeract")
    if st.get("with_"):
        parts.append(f"with {st.get('with_')}")
    return " ".join(parts)


def _stmt_code(st: Node) -> str | None:
    line = st.get("line")
    return str(line) if line else None


def write_language(gdir: Path, src: Source, tr: dict[str, str], log=print) -> tuple[int, int]:
    """game/tl/muarrib/*.rpy: every block and string, Arabic where there is one, else the source."""
    out_dir = gdir / "tl" / LANG
    if out_dir.exists():
        shutil.rmtree(out_dir)
    files: dict[str, list[str]] = {}
    done = 0
    for b in src.blocks:
        lines = files.setdefault(b.file, [])
        lines.append(f"translate {LANG} {b.identifier}:")
        body = []
        texts = iter(b.texts)
        for st in b.stmts:
            if st._cls.endswith(".Say"):
                en = next(texts)
                ar = tr.get(en) or src.official.get(en)
                done += bool(ar)
                body.append(_say_code(st, ar or en))
            else:
                code = _stmt_code(st)
                if code:
                    body.append(code)
        lines += [f"    {c}" for c in body or ["pass"]]
        lines.append("")
    by_file: dict[str, list[tuple[str, str]]] = {}
    sdone = 0
    for old, en in src.strings.items():
        ar = tr.get(en) or src.official.get(en)
        sdone += bool(ar)
        by_file.setdefault(src.strings_file.get(old, "common.rpy"), []).append((old, ar or en))
    for f, pairs in by_file.items():
        lines = files.setdefault(f, [])
        lines.append(f"translate {LANG} strings:")
        for old, new in pairs:
            lines += [f"    old {quote(old)}", f"    new {quote(new)}", ""]
    for f, lines in files.items():
        p = out_dir / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Muarrib: Arabic translation (generated)\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    log(f"كُتبت اللغة العربية في {out_dir}: {done} سطر حوار و{sdone} نصاً بالعربية")
    return done, sdone


def install_font(src: Path, dst: Path) -> None:
    """Copy the Arabic font into the game, ready for every Ren'Py version:
    - every Arabic presentation form mapped: Ren'Py before 8.1 has no HarfBuzz and shapes Arabic
      itself into presentation forms (U+FExx), which modern fonts like Changa leave empty, so
      ا د ذ ر ز و and some final letters vanished (Scarlet Hollow, 8.0.3). Newer Ren'Py shapes
      with the font's own features and never uses these code points;
    - Changa's final yeh fixed: its two dots are stacked and read as one (ب) at game sizes."""
    try:
        from ..core.fontmerge import add_presentation_forms
        add_presentation_forms(src, dst)  # also fixes the final yeh
    except Exception:  # noqa: BLE001 - not a font fontTools reads (or no fontTools): copy as is
        shutil.copy2(src, dst)


def old_font(src: Path, dst: Path, scale: float, line_scale: float) -> None:
    """For Ren'Py 6 (no config.ftfont_scale): letters `scale` times their size and lines
    scale * line_scale as tall, written into the font file itself."""
    try:
        from fontTools.ttLib import TTFont
        from ..core.fontmerge import scale_glyphs
        scale_glyphs(src, dst, scale)
        f = TTFont(str(dst))
        k = scale * line_scale
        hh, os2 = f["hhea"], f["OS/2"]
        hh.ascent, hh.descent = round(hh.ascent * k), round(hh.descent * k)
        os2.sTypoAscender, os2.sTypoDescender = round(os2.sTypoAscender * k), round(os2.sTypoDescender * k)
        os2.usWinAscent, os2.usWinDescent = round(os2.usWinAscent * k), round(os2.usWinDescent * k)
        f.save(str(dst))
    except Exception:  # noqa: BLE001 - not a font fontTools reads: the plain copy
        shutil.copy2(src, dst)


def write_setup(gdir: Path, gf_names: list[str], font: Path, base: str | None, log=print,
                text_scale: float = 1.0) -> None:
    """Our translation takes the place of `base` (the language it was made from), text is laid
    out right to left, and every game font shows as Changa. text_scale: the user's text size for
    this game (1.0 = Muarrib's default); lines grow with the letters."""
    scale = round(FONT_SCALE * text_scale, 3)
    em = line_em(font)
    # the line extent that makes this font's lines ~1.1 em, as Changa's are with LINE_SCALE
    line_scale = round(LINE_TARGET / (FONT_SCALE * em), 3) if em else LINE_SCALE
    base_py = "None" if base is None else quote(base)
    install_font(font, gdir / FONT_FILE)
    old_font(gdir / FONT_FILE, gdir / OLD_FONT_FILE, scale, line_scale)
    fonts = sorted({n for n in gf_names if n.lower().endswith(_FONT_EXT)} | {"DejaVuSans.ttf", "DejaVuSans-Bold.ttf"})
    maps = "\n".join(f"                ({quote(f)}, b, i): (_muarrib_font, False, False),"
                     for f in fonts if f not in (FONT_FILE, OLD_FONT_FILE))
    text = f'''# Muarrib: the Arabic translation in game/tl/{LANG} shows when the game's language is "{base}".
# Delete this file, {FONT_FILE} and game/tl/{LANG} to go back to the original.

init -1 python:
    config.rtl = True

init 1500 python:
    def _muarrib_take_over(base={base_py}, ours={quote(LANG)}):
        tl = renpy.game.script.translator
        for (ident, lang), node in list(tl.language_translates.items()):
            if lang == ours:
                if base is None:  # the game's own lines: ours replace them in the default table
                    if ident in tl.default_translates:
                        tl.default_translates[ident] = node
                else:
                    tl.language_translates[ident, base] = node
        tl.strings[base].translations.update(tl.strings[ours].translations)

    _muarrib_take_over()

    # Right-to-left only reverses the words of each line: paragraphs laid out to the left stay
    # there, so their second line started at the left edge. Text the game aligns left (the
    # gui.*_xalign of Ren'Py's template, 0.0) is aligned right; centered text is left alone.
    # A one-line text is only as wide as itself, so aligning it does nothing: min_width makes
    # every line as wide as the text box (its gui.*_width), padded on the left.
    _muarrib_gui = globals().get("gui")  # Ren'Py 6 games have no gui module

    def _muarrib_align_right():
        for gui_name, style_name, prop, width_name in (
                ("dialogue_text_xalign", "say_dialogue", "text_align", "dialogue_width"),
                ("nvl_text_xalign", "nvl_dialogue", "text_align", "nvl_text_width"),
                ("history_text_xalign", "history_text", "text_align", "history_text_width"),
                ("choice_button_text_xalign", "choice_button_text", "xalign", None),
                ("choice_button_text_xalign", "choice_button_text", "text_align", None)):
            if getattr(_muarrib_gui, gui_name, 0.0) != 0.0:
                continue
            try:
                s = getattr(style, style_name)
                setattr(s, prop, 1.0)
                width = getattr(_muarrib_gui, width_name, None) if width_name else None
                if isinstance(width, int) and width > 0:
                    s.min_width = width
                elif _muarrib_gui is None and style_name == "say_dialogue":
                    s.xfill = True  # Ren'Py 6 (no gui): the line spans the text box
            except Exception:
                pass

    _muarrib_align_right()
    # Games made from Ren'Py's template defer their style statements to each language change
    # (game start included), after this code: align again once they have run.
    _muarrib_cbs = getattr(config, "change_language_callbacks", None)
    if _muarrib_cbs is not None and _muarrib_align_right not in _muarrib_cbs:
        _muarrib_cbs.append(_muarrib_align_right)

    # Ren'Py before 8.1 lays the pieces of a right-to-left paragraph (text split by tags such as
    # {{color}} or {{b}}) out left to right, so a colored name at the end of a sentence showed at
    # its start. Reverse their order in RTL paragraphs; typing ({{w}}, slow text) keeps reading order.
    def _muarrib_rtl_segments():
        import __future__, inspect, textwrap
        mod = renpy.text.text
        L = mod.Layout
        if getattr(L, "_muarrib_rtl", False) or not hasattr(L, "rtl_paragraph"):
            return
        loop = "for ts, glyphs in seg_glyphs:"
        src = textwrap.dedent(inspect.getsource(L.__init__))
        if src.count(loop) != 2 or "self.rtl_paragraph(p)" not in src or "self.__" in src:
            return
        src = src.replace(loop, "for ts, glyphs in (seg_glyphs[::-1] if rtl else seg_glyphs):")
        flags = 0
        for v in vars(mod).values():
            if isinstance(v, __future__._Feature):
                flags |= v.compiler_flag
        ns = {{}}
        exec(compile(src, mod.__file__, "exec", flags, True), vars(mod), ns)
        old = L.rtl_paragraph

        def rtl_paragraph(self, p):
            l, rtl = old(self, p)
            return (l[::-1] if rtl else l), rtl

        L.__init__ = ns["__init__"]
        L.rtl_paragraph = rtl_paragraph
        L._muarrib_rtl = True

    try:
        _muarrib_rtl_segments()
    except Exception:
        pass

    # {font.stem}'s lines are {em} em tall (games' fonts ~1.1): smaller letters, normal line height.
    # Text size chosen in Muarrib: {round(text_scale * 100)}%
    if hasattr(config, "ftfont_scale"):
        config.ftfont_scale[{quote(FONT_FILE)}] = {scale}
        config.ftfont_vertical_extent_scale[{quote(FONT_FILE)}] = {line_scale}
        _muarrib_font = {quote(FONT_FILE)}
    else:  # Ren'Py 6: {OLD_FONT_FILE} has this size in it
        _muarrib_font = {quote(OLD_FONT_FILE)}

    # an earlier Muarrib version switched to "{LANG}" itself: go back to the game's own language
    if _preferences.language == {quote(LANG)}:
        config.language = {base_py}

    for b in (False, True):
        for i in (False, True):
            config.font_replacement_map.update({{
{maps}
            }})
'''
    (gdir / SETUP_FILE).write_text(setup_for_language(text), encoding="utf-8")
    log((f"العربية تحل محل «{base}»: اختر {base} من قائمة لغات اللعبة. " if base else
         "العربية تحل محل نص اللعبة الأصلي: تظهر مباشرة بلا اختيار لغة. ") + f"الخط {font.name} لكل خطوط اللعبة "
        f"({len(fonts)}) بحجم {round(text_scale * 100)}%، واتجاه النص من اليمين لليسار")


def setup_for_language(text: str, code: str | None = None) -> str:
    """The setup file for the project's target language: right-to-left layout (config.rtl, right
    alignment, the RTL segment fix) only for a right-to-left language, our font for every game font
    only for one in Arabic letters (other languages keep the game's own fonts)."""
    from ..core import langs
    code = code or langs.current()
    if not langs.rtl(code):
        text = text.replace("init -1 python:\n    config.rtl = True\n\n", "")
        a, b = text.find("    # Right-to-left only reverses"), text.find("    # an earlier Muarrib version")
        if 0 <= a < b:
            text = text[:a] + text[b:]
    if not langs.arabic_script(code):
        a, b = text.find("'s lines are "), text.find("    # an earlier Muarrib version")
        if 0 <= a < b:
            a = text.rfind("\n", 0, a) + 1
            text = text[:a] + text[b:]
        a = text.find("    for b in (False, True):\n        for i in (False, True):\n            config.font_replacement_map")
        if a >= 0:
            text = text[:a].rstrip() + "\n"
    return text


# ---------------------------------------------------------------------------------------- run
def _font(font_dir: Path | None) -> Path:
    """The font chosen for this game (a file), else Changa Bold from the fonts folder."""
    if font_dir and Path(font_dir).is_file():
        return Path(font_dir)
    for d in (font_dir, FONTS):
        if d and (Path(d) / "Changa_Bold.ttf").is_file():
            return Path(d) / "Changa_Bold.ttf"
    raise RuntimeError("لم أجد خط Changa_Bold.ttf في مجلد الخطوط")


def line_em(font: Path) -> float | None:
    """A font's line height in em (ascender + descender, as FreeType lays out lines)."""
    try:
        from fontTools.ttLib import TTFont
        with TTFont(io.BytesIO(Path(font).read_bytes()), lazy=True) as f:  # no file left open on errors
            h = f["hhea"]
            return round((h.ascent - h.descent) / f["head"].unitsPerEm, 3)
    except Exception:  # noqa: BLE001 - not a font fontTools reads: use Changa's numbers
        return None


def seed_official(cache, glossary_file: Path, src: Source, log=print) -> None:
    """Put the game's official Arabic into the memory (without overwriting the user's own edits),
    and its character names into the game's glossary."""
    have = cache.get_many(list(src.official))
    new = {k: v for k, v in src.official.items() if k not in have}
    cache.put_many(new)
    if new:
        log(f"أُضيف {len(new)} نصاً من الترجمة الرسمية إلى الذاكرة")
    if src.names:
        import json
        g = json.loads(glossary_file.read_text(encoding="utf-8")) if glossary_file.exists() else {}
        added = {k: v for k, v in src.names.items() if k not in g}
        if added:
            g.update(added)
            glossary_file.parent.mkdir(parents=True, exist_ok=True)
            glossary_file.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
            log(f"أُضيف {len(added)} اسماً من الترجمة الرسمية إلى قاموس اللعبة")
            return
    return


def ordered_texts(src: Source) -> list[str]:
    """Everything to translate, script by script in the blocks' order (play order where it is
    known): each script's dialogue, then its menu choices and interface strings."""
    rank: dict[str, int] = {}
    for b in src.blocks:
        rank.setdefault(b.file, len(rank))
    items = [(rank[b.file], 0, t) for b in src.blocks for t in b.texts]
    items += [(rank.get(src.strings_file.get(old, ""), len(rank)), 1, t) for old, t in src.strings.items()]
    items.sort(key=lambda x: (x[0], x[1]))  # stable: the order inside each script is kept
    return [t for _, _, t in items]


def speaker_notes(src: Source, speakers: dict[str, str] | None = None,
                  genders: dict[str, str] | None = None) -> dict[str, str]:
    """Who says each dialogue line, so the model gets gender and who is addressed right.
    speakers: {variable: shown name} from the scripts ("@player" for the player); genders:
    {shown name: male/female} from the names page. Without them, the variable ("mom").
    Narration (no speaker) gets no note."""
    speakers, genders = speakers or {}, genders or {}
    notes = {}
    for b in src.blocks:
        says = [st for st in b.stmts if st._cls.endswith(".Say")]
        for st, text in zip(says, b.texts):
            who = str(st.get("who") or "")
            if (not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,30}", who) or who in ("extend", "narrator")
                    or text in notes):
                continue
            name = speakers.get(who)
            if name == "@player":
                notes[text] = "spoken by the player"
            elif name:
                g = genders.get(name)
                notes[text] = f"spoken by {name}" + (f" ({g})" if g else "")
            elif len(who) > 1:
                notes[text] = f"spoken by the character '{who}'"
    return notes


def speakers_of(gf: GameFiles) -> dict[str, str]:
    """{variable: shown name} of the game's characters, from its .rpy scripts."""
    out = {}
    for n in gf.names():
        if n.endswith(".rpy") and not n.startswith(("tl/", "renpy/")) and n != SETUP_FILE:
            try:
                out.update(character_vars(gf.read(n).decode("utf-8-sig", "replace")))
            except Exception:  # noqa: BLE001 - one unreadable script: fewer speakers known
                continue
    return out


def name_genders(glossary_file: Path | None) -> dict[str, str]:
    """{name: gender} the user (or the model) set on the names page, kept next to the glossary."""
    if glossary_file is None:
        return {}
    from ..core import names
    found, _ignored = names.load(Path(glossary_file).parent)
    return {n.src: n.gender for n in found if n.gender}


def run(root: Path, tr, mode: str, log, progress, stop, cache_only: bool = False,
        font_dir: Path | None = None, glossary_file: Path | None = None, text_scale: float = 1.0) -> None:
    root = Path(root)
    gdir = game_dir(root)
    src = read_source(root, log)
    if glossary_file is not None:
        seed_official(tr.cache, glossary_file, src, log)
        if src.names:  # the glossary the translator already holds was read before the names were added
            for k, v in src.names.items():
                tr.s.glossary.setdefault(k, v)
    texts = ordered_texts(src)
    notes = speaker_notes(src, speakers_of(GameFiles(gdir)), name_genders(glossary_file))
    result = tr.translate_all(texts, progress, stop, cache_only=cache_only, notes=notes)
    if stop():
        log("أُوقفت الترجمة قبل الكتابة في اللعبة. ما تُرجم محفوظ في الذاكرة.")
        return
    write_language(gdir, src, result, log)
    write_setup(gdir, GameFiles(gdir).names(), _font(font_dir), src.base, log, text_scale)
    log((f"شغّل اللعبة واختر «{src.base}» من قائمة لغاتها: سيظهر النص بالعربية. " if src.base else
         "شغّل اللعبة: سيظهر النص بالعربية مباشرة. ")
        + "أول تشغيل أبطأ قليلاً لأن Ren'Py يجهّز ملفات الترجمة.")


def added_paths(root: Path) -> list[Path]:
    g = game_dir(root)
    return [g / "tl" / LANG, g / SETUP_FILE, g / (SETUP_FILE + "c"), g / FONT_FILE, g / OLD_FONT_FILE]


LIVE_FILE = "muarrib_live.rpy"  # live editing: developer mode, so Shift+R reloads the translation


def set_live(root: Path, on: bool) -> None:
    """Live editing on: Ren'Py's developer mode (Shift+R reloads the scripts and translations while
    playing). Never shipped to players: not among added_paths, and removed when live editing ends."""
    g = game_dir(Path(root))
    f = g / LIVE_FILE
    if on:
        f.write_text("# Muarrib: live editing. Shift+R reloads the translation. Muarrib removes this file when\n"
                     "# live editing is turned off or the Arabization is removed.\n"
                     "init 1600 python:\n    config.developer = True\n", encoding="utf-8")
    else:
        for p in (f, g / (LIVE_FILE + "c")):
            if p.is_file():
                p.unlink()


def remove(root: Path, log=print) -> None:
    set_live(root, False)
    for p in added_paths(root):
        if p.is_dir():
            shutil.rmtree(p)
        elif p.is_file():
            p.unlink()
    log("حُذفت لغة مُعرّب من اللعبة. إن ظهر النص بلغة اللعبة الأصلية، اختر لغتك من إعدادات اللعبة.")
