"""Gettext catalogs: reading and writing .po/.mo, and the engine on both layouts."""
import gettext
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import gettext_po as G  # noqa: E402
from muarrib.core import detector, pofile  # noqa: E402

POT = '''msgid ""
msgstr ""
"Project-Id-Version: Demo\\n"
"Content-Type: text/plain; charset=UTF-8\\n"

#: src/menu.cpp:10
msgid "Start Game"
msgstr ""

#: src/menu.cpp:11
msgctxt "menu"
msgid "Quit"
msgstr ""

#, c-format
msgid "%d level"
msgid_plural "%d levels"
msgstr[0] ""
msgstr[1] ""

msgid "You found a secret area!"
msgstr ""
'''

AR_PO = '''msgid ""
msgstr ""
"Language: ar\\n"

msgid "You found a secret area!"
msgstr "لقد وجدتَ منطقة سرية!"
'''

TABLE = {"Start Game": "ابدأ اللعب", "Quit": "خروج", "%d level": "%d مستوى", "%d levels": "%d مستويات",
         "You found a secret area!": "وجدت منطقة سرية"}


class Tr:
    def __init__(self):
        self.asked = []

    def translate_all(self, texts, *a, **k):
        texts = list(texts)
        self.asked += texts
        return {t: TABLE[t] for t in texts if t in TABLE}


class PoFile(unittest.TestCase):
    def test_parse_write_roundtrip(self):
        h, e = pofile.parse_po(POT)
        self.assertIn("Project-Id-Version: Demo", h)
        self.assertEqual([x.msgid for x in e], ["Start Game", "Quit", "%d level", "You found a secret area!"])
        self.assertEqual(e[1].ctx, "menu")
        self.assertEqual(e[2].plural, "%d levels")
        self.assertIn("c-format", e[2].flags)
        e[0].msgstr = ['قال "مرحباً"\nثم ذهب']
        h2, e2 = pofile.parse_po(pofile.write_po(h, e))
        self.assertEqual(e2[0].msgstr, ['قال "مرحباً"\nثم ذهب'])
        self.assertEqual([x.key for x in e2], [x.key for x in e])

    def test_mo_readable_by_python(self):
        e = [pofile.Entry("Start Game", ["ابدأ"]), pofile.Entry("Quit", ["خروج"], ctx="menu"),
             pofile.Entry("%d level", ["0", "1", "2", "3", "4", "5"], plural="%d levels"),
             pofile.Entry("Untranslated", [""])]
        mo = pofile.write_mo(pofile.arabic_header(""), e)
        cat = gettext.GNUTranslations(io.BytesIO(mo))
        self.assertEqual(cat.gettext("Start Game"), "ابدأ")
        self.assertEqual(cat.pgettext("menu", "Quit"), "خروج")
        self.assertEqual(cat.ngettext("%d level", "%d levels", 2), "2")   # Arabic plural rule: two
        self.assertEqual(cat.ngettext("%d level", "%d levels", 11), "4")
        h, back = pofile.read_mo(mo)
        self.assertEqual(len(back), 3)
        self.assertIn("nplurals=6", h)


class WmlVariables(unittest.TestCase):
    def test_protected(self):
        from muarrib.core import translator as T
        text, toks = T.protect("$player_$side_number|.name| has $gold gold, costs $5")
        self.assertEqual("".join(toks[:2]), "$player_$side_number|")  # nested names: kept whole either way
        self.assertEqual(toks[2:], ["$gold"])
        self.assertEqual(T.restore(text, toks), "$player_$side_number|.name| has $gold gold, costs $5")
        self.assertIn("$5", text)  # money, not a variable


class FullBaseMode(unittest.TestCase):
    def test_isolated_forms_become_base_letters(self):
        from fontTools.ttLib import TTFont
        from muarrib.core import arabic
        out = arabic.prepare("ابدأ اللعبة خيارات خروج", "full_base")
        self.assertNotIn("ﺍ", out)                       # isolated alef: written as U+0627
        self.assertIn("ا", out)
        self.assertIn("ﺑ", out)                           # joined forms stay (initial beh)
        self.assertEqual(out.split()[0], arabic.prepare("خروج", "full_base"))  # visual order kept
        # lam-alef stays one ligature (split, its letters came out swapped: «بإلطارات»)
        lam = arabic.prepare("التنبؤ بالإطارات", "full_base")
        self.assertTrue("ﻹ" in lam or "ﻺ" in lam)
        self.assertNotIn("إل", lam)
        self.assertNotIn("لإ", lam)
        font = Path("F:/SteamLibrary/steamapps/common/SuperTux/data/fonts/SuperTux-Medium.ttf")
        if font.is_file():
            cm = TTFont(font).getBestCmap()
            self.assertEqual([c for c in out if c != " " and ord(c) not in cm], [])

    def test_supertux_fonts_pick_it(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data" / "fonts").mkdir(parents=True)
            (root / "data" / "fonts" / "ara-white.stf").write_text('(supertux-font\n  (rtl #t)\n)', encoding="utf-8")
            self.assertEqual(G.display_mode(root), "full_base")


SUPERTUX_FONT = Path("F:/SteamLibrary/steamapps/common/SuperTux/data/fonts/SuperTux-Medium.ttf")


class GameFont(unittest.TestCase):
    @unittest.skipUnless(SUPERTUX_FONT.is_file(), "SuperTux is not installed")
    def test_arabic_letters_replaced_by_chosen_font(self):
        import shutil
        from fontTools.ttLib import TTFont
        from muarrib.core import arabic
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fonts = root / "data" / "fonts"
            fonts.mkdir(parents=True)
            f = fonts / "SuperTux-Medium.ttf"
            orig = SUPERTUX_FONT.with_name(SUPERTUX_FONT.name + ".muarrib.bak")  # the game may be arabized
            orig = orig if orig.is_file() else SUPERTUX_FONT
            shutil.copy2(orig, f)
            (fonts / "Latin.ttf").write_bytes(b"not a font")  # skipped, not fatal
            before = TTFont(f)
            glyph_a = before["glyf"][before.getBestCmap()[0x0627]].coordinates if hasattr(
                before["glyf"][before.getBestCmap()[0x0627]], "coordinates") else None
            self.assertEqual(G.merge_fonts(root, None, 1.0, lambda m: None), 1)
            after = TTFont(f)
            cm = after.getBestCmap()
            self.assertEqual(cm[0x41], before.getBestCmap()[0x41])          # Latin letters untouched
            new_a = after["glyf"][cm[0x0627]]
            self.assertNotEqual(getattr(new_a, "coordinates", None), glyph_a)  # Arabic now Changa's
            s = arabic.prepare("ابدأ اللعبة خيارات", "full_base")
            self.assertEqual([c for c in s if c != " " and ord(c) not in cm], [])
            self.assertEqual(G.restore_fonts(root), 1)
            self.assertEqual(f.read_bytes(), orig.read_bytes())


class Engine(unittest.TestCase):
    def ctx(self):
        return types.SimpleNamespace(translator=Tr(), mode="none", log=lambda m: None, progress=None,
                                     should_stop=None, cache_only=False)

    def test_flat_layout_like_supertux(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            loc = root / "data" / "locale"
            loc.mkdir(parents=True)
            (loc / "messages.pot").write_text(POT, encoding="utf-8")
            (loc / "ar.po").write_text(AR_PO, encoding="utf-8")
            (loc / "de.po").write_text(AR_PO.replace("ar", "de"), encoding="utf-8")
            self.assertEqual(detector.detect(root).engine, "gettext")
            ctx = self.ctx()
            G.run(root, ctx)
            self.assertNotIn("You found a secret area!", ctx.translator.asked)  # official Arabic kept
            h, e = pofile.parse_po((loc / "ar.po").read_text(encoding="utf-8"))
            got = {x.key: x.msgstr for x in e}
            from muarrib.core import arabic  # no bidi library shipped: shaped, visual order (SuperTux)
            self.assertEqual(G.display_mode(root), "full")
            self.assertEqual(got[(None, "You found a secret area!")], [arabic.prepare("لقد وجدتَ منطقة سرية!", "full")])
            self.assertEqual(got[("menu", "Quit")], [arabic.prepare("خروج", "full")])
            self.assertEqual(got[(None, "%d level")][1], arabic.prepare("%d مستوى", "full"))
            self.assertEqual(len(got[(None, "%d level")]), 6)
            self.assertIn("Plural-Forms: nplurals=6", h)
            # arabizing again starts from the game's own Arabic, not from ours
            G.run(root, self.ctx())
            G.remove(root, lambda m: None)
            self.assertEqual((loc / "ar.po").read_text(encoding="utf-8"), AR_PO)

    def test_lc_layout_like_wesnoth(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            for lang, strs in (("de", {"Start Game": "Spiel starten", "Quit": "Beenden"}),
                               ("fr", {"Start Game": "Jouer", "Options": "Options"})):
                p = root / "translations" / lang / "LC_MESSAGES"
                p.mkdir(parents=True)
                (p / "game.mo").write_bytes(pofile.write_mo("", [pofile.Entry(k, [v]) for k, v in strs.items()]))
            (root / "game.exe").write_bytes(b"MZ")
            (root / "libpango-1.0-0.dll").write_bytes(b"MZ")  # Pango lays out Arabic itself (Wesnoth)
            self.assertEqual(G.display_mode(root), "none")
            self.assertEqual(detector.detect(root).engine, "gettext")
            ctx = self.ctx()
            G.run(root, ctx)
            target = root / "translations" / "ar" / "LC_MESSAGES" / "game.mo"
            cat = gettext.GNUTranslations(io.BytesIO(target.read_bytes()))
            self.assertEqual(cat.gettext("Start Game"), "ابدأ اللعب")
            self.assertEqual(sorted(set(ctx.translator.asked)), ["Options", "Quit", "Start Game"])
            self.assertIn(target, G.added_paths(root))
            G.remove(root, lambda m: None)
            self.assertFalse(target.exists())
            self.assertFalse((root / G.ADDED).exists())


if __name__ == "__main__":
    unittest.main()
