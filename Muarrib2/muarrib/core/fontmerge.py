"""Add Arabic glyphs to a game font that lacks them.

Engines with a modern text shaper (Unreal 4.2x+/5 use HarfBuzz) join and order Arabic by
themselves, but only if the font has Arabic glyphs and the GSUB/GPOS rules for them. Many
game UI fonts are Latin-only, so Arabic renders as nothing. We merge an Arabic font into the
game's font, keeping the original Latin glyphs and line metrics so the UI layout doesn't move.
"""
from __future__ import annotations

import io
from pathlib import Path

from fontTools.merge import Merger
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem

ARABIC_RANGES = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


def arabic_coverage(font: TTFont) -> int:
    cmap = font.getBestCmap() or {}
    return sum(1 for c in cmap if 0x0600 <= c <= 0x06FF)


def has_arabic(path: Path) -> bool:
    try:
        with TTFont(io.BytesIO(Path(path).read_bytes()), fontNumber=0, lazy=True) as f:  # no file left locked
            return arabic_coverage(f) > 50
    except Exception:
        return False


def arabic_fonts(src: Path | None) -> list[Path]:
    """The Arabic fonts to choose from: one font file (the one picked for this game), or every
    .ttf/.otf with Arabic letters in a folder."""
    if not src:
        return []
    src = Path(src)
    if src.is_file():
        return [src] if has_arabic(src) else []
    if not src.is_dir():
        return []
    return [p for p in sorted(src.glob("*.ttf")) + sorted(src.glob("*.otf")) if has_arabic(p)]


def _subset_arabic(font: TTFont) -> TTFont:
    """Keep only Arabic (plus shaping helpers) so the merge doesn't override base glyphs."""
    from fontTools import subset
    from . import display
    need = display.needed_chars()  # the project merges only what its translations use
    keep = [c for c in (font.getBestCmap() or {}) if any(a <= c <= b for a, b in ARABIC_RANGES)
            and (need is None or c in need)]
    keep += [0x200C, 0x200D, 0x25CC, 0x061F, 0x060C, 0x061B]  # ZWNJ, ZWJ, dotted circle, ؟ ، ؛
    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    opts.glyph_names = True
    opts.drop_tables += ["DSIG"]
    s = subset.Subsetter(opts)
    s.populate(unicodes=keep)
    s.subset(font)
    return font


def _strip(font: TTFont) -> None:
    # Tables the merger can't combine, or that would be wrong after merging
    for tag in ("DSIG", "kern", "STAT", "meta", "vhea", "vmtx", "VORG", "BASE", "JSTF", "MATH",
                "hdmx", "LTSH", "VDMX", "gasp", "fpgm", "prep", "cvt "):
        if tag in font:
            del font[tag]


def _cff_to_glyf(font: TTFont) -> None:
    """Convert CFF (cubic) outlines to TrueType quadratic 'glyf', so the font can be merged with
    a TrueType Arabic font."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import newTable
    gs = font.getGlyphSet()
    glyf = newTable("glyf")
    glyf.glyphOrder = font.getGlyphOrder()
    glyf.glyphs = {}
    for name in glyf.glyphOrder:
        pen = TTGlyphPen(gs)
        gs[name].draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=True))
        glyf.glyphs[name] = pen.glyph()
    font["loca"] = newTable("loca")
    font["glyf"] = glyf
    del font["CFF "]
    if "VORG" in font:
        del font["VORG"]
    font["maxp"] = maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    for attr in ("maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
                 "maxStackElements", "maxSizeOfInstructions", "maxComponentElements"):
        setattr(maxp, attr, 0)
    maxp.maxZones = 1
    maxp.numGlyphs = len(glyf.glyphOrder)
    post = font["post"]
    post.formatType, post.extraNames, post.mapping = 2.0, [], {}
    post.glyphOrder = glyf.glyphOrder
    font.sfntVersion = "\x00\x01\x00\x00"
    buf = io.BytesIO()
    font.save(buf)  # recompile so loca/maxp get filled in
    buf.seek(0)
    font.__init__(buf)


def _drop_arabic_cmap(font: TTFont) -> None:
    """Unmap the font's own Arabic letters, so merged ones take their place (glyphs stay, unused)."""
    for table in font["cmap"].tables:
        if not hasattr(table, "cmap"):
            continue
        for cp in [c for c in table.cmap if any(a <= c <= b for a, b in ARABIC_RANGES)]:
            del table.cmap[cp]


def merge_arabic(base_path: Path, arabic_path: Path, out_path: Path, scale: float = 1.15,
                 replace: bool = False, grow: bool = False, name: str = "", lift: int = 0) -> None:
    """Write base font + Arabic glyphs to out_path, the Arabic glyphs `scale` times their own size
    against the base font's em (1.2: 20% bigger, 0.85: 15% smaller). replace: the base font has
    Arabic letters of its own (SuperTux-Medium), which give way to these.
    (Before 2026-12-04 this divided by scale, so 0.85 drew them bigger; games tuned then were
    re-tuned with the text size setting.)
    The project's «font and display» options (display.current()) choose per game font: add (this),
    replace (as replace=True), whole (our font as it is, at this scale), skip (unchanged); and lift
    our letters ("raise", % of the em) and set the line height ("line_height", %). name: the game
    font's own name, when base_path is a temporary copy (Unity, Godot).
    A project whose target language isn't written in Arabic letters gets the base font unchanged."""
    from . import display, langs
    action = display.font_action(name or Path(base_path).name)
    if not langs.arabic_script(langs.current()) or action == "skip":
        if Path(base_path).resolve() != Path(out_path).resolve():
            Path(out_path).write_bytes(Path(base_path).read_bytes())
        return
    if action == "whole":
        scale_glyphs(arabic_path, out_path, scale)
        return
    replace = replace or action == "replace"
    opts = display.current()
    base = TTFont(base_path, fontNumber=0)
    if "CFF " in base:
        _cff_to_glyf(base)
    if replace:
        _drop_arabic_cmap(base)
    arab = TTFont(arabic_path, fontNumber=0)
    keep_metrics = {
        "hhea": (base["hhea"].ascent, base["hhea"].descent, base["hhea"].lineGap),
        "os2": (base["OS/2"].sTypoAscender, base["OS/2"].sTypoDescender, base["OS/2"].sTypoLineGap,
                base["OS/2"].usWinAscent, base["OS/2"].usWinDescent),
    }
    upm = base["head"].unitsPerEm
    _subset_arabic(arab)
    # scale_upem multiplies coordinates by new/old em: to upm*scale, then given base's em (upm),
    # the Arabic glyphs are `scale` times their size against base's em
    scale_upem(arab, round(upm * scale))
    arab["head"].unitsPerEm = upm
    _shift(arab, round(upm * float(opts.get("raise") or 0) / 100) + int(lift))  # lift: base font units
    _tweak_glyphs(arab, upm)
    _strip(base)
    _strip(arab)

    tmp = []
    for f in (base, arab):
        buf = io.BytesIO()
        f.save(buf)
        buf.seek(0)
        tmp.append(buf)
    merged = Merger().merge(tmp)

    hh = merged["hhea"]
    hh.ascent, hh.descent, hh.lineGap = keep_metrics["hhea"]
    os2 = merged["OS/2"]
    (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap,
     os2.usWinAscent, os2.usWinDescent) = keep_metrics["os2"]
    # Let Arabic draw below the Latin descender without being clipped on Windows renderers
    os2.usWinDescent = max(os2.usWinDescent, int(abs(arab["hhea"].descent) * 1.0))
    if grow:
        # Engines that draw each line only inside the height the font declares (RPG Maker's RGSS):
        # a pixel font like Coder's Crux declares 448/-128 while Arabic reaches 742/-572, so the
        # declared height grows to hold the Arabic letters (Latin letters are unchanged)
        top = max(hh.ascent, arab["head"].yMax)
        bottom = min(hh.descent, arab["head"].yMin)
        hh.ascent, hh.descent = top, bottom
        os2.sTypoAscender, os2.sTypoDescender = top, bottom
        os2.usWinAscent, os2.usWinDescent = max(os2.usWinAscent, top), max(os2.usWinDescent, -bottom)
    _line_height(merged, float(opts.get("line_height") or 100) / 100)
    merged.save(out_path)


def vertical_fit(base: TTFont, arabic: TTFont, scale: float = 1.0) -> tuple[float, int]:
    """(size factor ≤ 1 on top of scale, lift in base units) that put the Arabic letters inside the
    height the base font's own letters use: from its deepest descender (g, p, y, j, q) to the top of
    its capitals and tall letters (A, H, b, d, h, k, l). Tears of the Kingdom's titles cut text at
    exactly those two lines; Changa's final yeh reaches nearly half an em below the line and the dots
    of ث/ش nearly an em above it."""
    from fontTools.pens.boundsPen import BoundsPen
    gs, cm = base.getGlyphSet(), base.getBestCmap() or {}
    lows = []
    for ch in "gpyjq":
        if ord(ch) in cm:
            pen = BoundsPen(gs)
            gs[cm[ord(ch)]].draw(pen)
            if pen.bounds:
                lows.append(pen.bounds[1])
    upm_b = base["head"].unitsPerEm
    low = min(lows) if lows else base["hhea"].descent
    tops = []
    for ch in "AHbdhkl":
        if ord(ch) in cm:
            pen = BoundsPen(gs)
            gs[cm[ord(ch)]].draw(pen)
            if pen.bounds:
                tops.append(pen.bounds[3])
    high = max(tops) if tops else base["hhea"].ascent
    ags, acm = arabic.getGlyphSet(), arabic.getBestCmap() or {}
    k = upm_b / arabic["head"].unitsPerEm
    amin, amax = 0.0, 0.0
    for c, g in acm.items():
        if 0x0621 <= c <= 0x064A or 0xFE80 <= c <= 0xFEFC:  # the letters and their joined forms (not ligatures like ﷲ)
            pen = BoundsPen(ags)
            ags[g].draw(pen)
            if pen.bounds:
                amin, amax = min(amin, pen.bounds[1] * k), max(amax, pen.bounds[3] * k)
    amin, amax = amin * scale, amax * scale
    if (amin >= low and amax <= high) or amax <= amin:
        return 1.0, 0
    # smaller as much as needed (never below 60%), and lifted so the lowest dot sits on the lowest line
    factor = max(0.6, min(1.0, (high - low) / (amax - amin)))
    return factor, round(low - amin * factor)


def _shift(font: TTFont, dy: int) -> None:
    """Move every outline of the font up (dy > 0) or down, in font units."""
    if not dy or "glyf" not in font:
        return
    glyf = font["glyf"]
    for name in glyf.keys():
        g = glyf[name]
        if g.numberOfContours > 0:  # composites follow their (moved) parts
            g.coordinates.translate((0, dy))
            g.recalcBounds(glyf)


def _tweak_glyphs(font: TTFont, upm: int) -> None:
    """The glyph editor's moves («font and display»): each character's outline moved and its
    advance changed, in font units."""
    from . import display
    tweaks = display.current().get("glyph_tweaks") or {}
    if not tweaks or "glyf" not in font:
        return
    cmap, glyf, hmtx = font.getBestCmap() or {}, font["glyf"], font["hmtx"]
    done = set()
    for ch in tweaks:
        name = cmap.get(ord(ch))
        if not name or name in done or name not in glyf.keys():
            continue
        done.add(name)
        dx, dy, da = (round(v * upm) for v in display.tweak(ch))
        g = glyf[name]
        if (dx or dy) and g.numberOfContours > 0:
            g.coordinates.translate((dx, dy))
            g.recalcBounds(glyf)
        elif (dx or dy) and g.isComposite():  # its parts are shared with other letters: move it by its offsets
            for comp in g.components:
                comp.x += dx
                comp.y += dy
            g.recalcBounds(glyf)
        adv, lsb = hmtx[name]
        hmtx[name] = (max(0, adv + da), lsb + dx)


def _line_height(font: TTFont, k: float) -> None:
    """The font's declared line height times k (1.0: unchanged)."""
    if abs(k - 1) < 0.005:
        return
    hh, os2 = font["hhea"], font["OS/2"]
    hh.ascent, hh.descent = round(hh.ascent * k), round(hh.descent * k)
    os2.sTypoAscender, os2.sTypoDescender = round(os2.sTypoAscender * k), round(os2.sTypoDescender * k)
    os2.usWinAscent, os2.usWinDescent = round(os2.usWinAscent * k), round(os2.usWinDescent * k)


def scale_glyphs(src: Path, dst: Path, factor: float) -> None:
    """Write a copy of a font whose letters are `factor` times their size, with the same line
    metrics (the game's line height stays). For engines that load a font file as is (the user's
    text size: Klei, Risk of Rain 2, Celeste). The project's raise and line height (display options)
    apply too."""
    import shutil
    from . import display
    opts = display.current()
    lift, line = float(opts.get("raise") or 0), float(opts.get("line_height") or 100) / 100
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if abs(factor - 1.0) < 0.005 and not lift and abs(line - 1) < 0.005 and not opts.get("glyph_tweaks"):
        if Path(src).resolve() != dst.resolve():
            shutil.copy2(src, dst)
        return
    font = TTFont(io.BytesIO(Path(src).read_bytes()))
    if "CFF " in font:
        _cff_to_glyf(font)
    upm = font["head"].unitsPerEm
    hh, os2 = font["hhea"], font["OS/2"]
    keep = (hh.ascent, hh.descent, hh.lineGap, os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap,
            os2.usWinAscent, os2.usWinDescent)
    # every outline, advance and kerning scaled by factor (scale_upem scales coordinates by
    # new/old em); then the em is put back, so the letters are factor times bigger
    scale_upem(font, round(upm * factor))
    font["head"].unitsPerEm = upm
    hh, os2 = font["hhea"], font["OS/2"]
    (hh.ascent, hh.descent, hh.lineGap, os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap,
     os2.usWinAscent, os2.usWinDescent) = keep
    if factor > 1:  # bigger letters must not be clipped by Windows renderers
        os2.usWinAscent = round(os2.usWinAscent * factor)
        os2.usWinDescent = round(os2.usWinDescent * factor)
    _shift(font, round(upm * lift / 100))
    _tweak_glyphs(font, upm)
    _line_height(font, line)
    font.save(str(dst))


def _single_subs(font: TTFont, feature: str) -> dict[str, str]:
    """glyph -> glyph map of a GSUB feature's single substitutions (e.g. 'init', 'fina')."""
    out: dict[str, str] = {}
    if "GSUB" not in font:
        return out
    gsub = font["GSUB"].table
    idx = {i for fr in gsub.FeatureList.FeatureRecord if fr.FeatureTag == feature
           for i in fr.Feature.LookupListIndex}
    for i in idx:
        lk = gsub.LookupList.Lookup[i]
        for st in lk.SubTable:
            if lk.LookupType == 7:  # extension wrapper
                st = st.ExtSubTable
            if getattr(st, "mapping", None):
                out.update(st.mapping)
    return out


def add_presentation_forms(src: Path, dst: Path) -> int:
    """Make a font usable for pre-shaped Arabic text: map every Arabic presentation-form code point
    (U+FB50-FEFF) to the glyph the font's own init/medi/fina features would pick.

    Engines without Arabic shaping get text that Muarrib already shaped into presentation forms,
    but modern fonts (Changa, most Google fonts) leave some of those code points empty."""
    import arabic_reshaper.letters as L

    font = TTFont(str(src))
    cmap = font.getBestCmap()
    forms = {"init": _single_subs(font, "init"), "medi": _single_subs(font, "medi"),
             "fina": _single_subs(font, "fina")}
    add: dict[int, str] = {}
    for base, (isol, init, medi, fina) in L.LETTERS_ARABIC.items():
        g = cmap.get(ord(base))
        if not g:
            continue
        for ch, glyph in ((isol, g), (init, forms["init"].get(g)), (medi, forms["medi"].get(g)),
                          (fina, forms["fina"].get(g))):
            if ch and glyph and ord(ch) not in cmap:
                add[ord(ch)] = glyph
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap.update(add)
    _fix_final_yeh(font)
    dst.parent.mkdir(parents=True, exist_ok=True)
    font.save(str(dst))
    return len(add)


def _fix_final_yeh(font: TTFont) -> bool:
    """Some fonts (Changa) build final yeh from dotless yeh + 'two dots below' stacked vertically,
    which at game text sizes merges into the stroke and reads as ب. Rebuild it with the two dots
    side by side, where the isolated yeh has them."""
    if "glyf" not in font:
        return False
    cmap = font.getBestCmap()
    glyf = font["glyf"]
    fina, dotless, yeh, dot = (cmap.get(c) for c in (0xFEF2, 0xFEF0, 0x064A, 0xFBB3))
    if not (fina and dotless and yeh and dot) or not glyf[fina].isComposite():
        return False
    parts = [c.glyphName for c in glyf[fina].components]
    if parts[0] != dotless or len(parts) != 2:
        return False
    # The dots of the isolated yeh: its contours that sit fully below the baseline
    g = glyf[yeh]
    if g.isComposite():
        return False
    coords, ends, _ = g.getCoordinates(glyf)
    dots, start = [], 0
    for e in ends:
        pts = coords[start:e + 1]
        start = e + 1
        if max(y for _, y in pts) < 0 and (max(x for x, _ in pts) - min(x for x, _ in pts)) < 300:
            dots.append((min(x for x, _ in pts), min(y for _, y in pts)))
    if len(dots) != 2:
        return False
    dc, _, _ = glyf[dot].getCoordinates(glyf)
    dx0, dy0 = min(x for x, _ in dc), min(y for _, y in dc)
    from fontTools.ttLib.tables._g_l_y_f import GlyphComponent
    comps = [glyf[fina].components[0]]
    for x, y in sorted(dots):
        c = GlyphComponent()
        c.glyphName, c.x, c.y, c.flags = dot, x - dx0, y - dy0, 0
        comps.append(c)
    glyf[fina].components = comps
    glyf[fina].recalcBounds(glyf)
    return True
