"""The «font and display» page (phase 13): options, text processing with them, font tuning, the
too-wide check and the size markup."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import arabic, display, fontmerge, review  # noqa: E402

FONT = Path(__file__).resolve().parents[1] / "fonts" / "Changa_Bold.ttf"


class Options(unittest.TestCase):
    def test_clean(self):
        c = display.clean({"text_mode": "full", "wrap_chars": "30", "raise": 99, "nbsp": 1, "junk": 1,
                           "text_mode2": "x", "size_tag": "nope", "protect_patterns": ["%[A-Z]+%", "(", ""],
                           "font_actions": {"a.ttf": "skip", "b.ttf": "add", "c.ttf": "bad"}})
        self.assertEqual(c["text_mode"], "full")
        self.assertEqual(c["wrap_chars"], 30)
        self.assertEqual(c["raise"], 50)  # in range
        self.assertIs(c["nbsp"], True)
        self.assertNotIn("junk", c)
        self.assertEqual(c["size_tag"], "")
        self.assertEqual(c["protect_patterns"], ["%[A-Z]+%"])  # an invalid pattern is dropped
        self.assertEqual(c["font_actions"], {"a.ttf": "skip"})  # "add" is the default

    def test_effective(self):
        e = display.effective({"wrap_chars": 20})
        self.assertEqual(e["wrap_chars"], 20)
        self.assertEqual(e["line_height"], 100)
        self.assertEqual(display.separator({"wrap_sep": "\\n"}), "\n")
        self.assertEqual(display.separator({"wrap_sep": "<br>"}), "<br>")


class Wrapping(unittest.TestCase):
    def test_chars(self):
        self.assertEqual(display.wrap("one two three four", 9), "one two\nthree\nfour")
        self.assertEqual(display.wrap("one two", 0), "one two")
        self.assertEqual(display.wrap("a b\nc d", 1, sep="\n"), "a\nb\nc\nd")
        self.assertEqual(display.wrap("one two three", 7, sep="<br>"), "one two<br>three")

    def test_pixels(self):
        m = display.Measure(FONT, 20)
        one = m.width("مرحبا")
        self.assertGreater(one, 20)
        out = display.wrap("مرحبا مرحبا مرحبا", max_px=one * 2.5, measure=m)
        self.assertEqual(out.count("\n"), 1)

    def test_missing_letters(self):
        m = display.Measure(FONT, 20)
        self.assertEqual(m.missing("ﺍﺓ مرحبا 漢"), {"漢"})  # shaped forms count when their letters are there

    def test_ruler_and_probe(self):
        r = display.ruler(30)
        self.assertEqual(len(r), 30)
        self.assertEqual((r[9], r[19], r[29]), ("1", "2", "3"))
        p = display.separator_probe()
        self.assertTrue(p.startswith("0\\n1~n~2<br>3"))


class TextWithOptions(unittest.TestCase):
    def tearDown(self):
        display.set_current({})

    def test_wrap_nbsp_and_codes(self):
        display.set_current({"wrap_chars": 10, "nbsp": True, "protect_patterns": [r"%\w+%"], "wrap_sep": "<br>",
                             "protect_auto": True})
        out = arabic.prepare("مرحبا بك يا %NAME% في المدينة", "none")
        self.assertEqual(out.split("<br>")[1], "يا %NAME%")
        full = arabic.prepare("مرحبا بك يا %NAME% في المدينة", "full")
        self.assertEqual(full.count("<br>"), 2)
        self.assertIn("%NAME%", full)  # kept whole, not reversed
        self.assertNotIn(" ", full)  # every space is a no-break one

    def test_tag_spaces_stay(self):
        display.set_current({"nbsp": True, "protect_auto": True})
        out = arabic.prepare("مرحبا {# ff0000}بك{#}", "none")
        self.assertIn("{# ff0000}", out)

    def test_no_auto_protection(self):
        display.set_current({"protect_auto": False})
        self.assertIn("<b/>", arabic.prepare("مرحبا <b>بك</b>", "full"))  # reversed with the text
        display.set_current({})
        self.assertIn("<b>", arabic.prepare("مرحبا <b>بك</b>", "full"))


class FontTuning(unittest.TestCase):
    def tearDown(self):
        display.set_current({})

    def _bounds(self, path: Path, ch: str):
        from fontTools.ttLib import TTFont
        f = TTFont(str(path))
        g = f["glyf"][f.getBestCmap()[ord(ch)]]
        return g.yMax, f["hhea"].ascent

    def test_raise_and_line_height(self):
        with tempfile.TemporaryDirectory() as d:
            plain, tuned = Path(d) / "a.ttf", Path(d) / "b.ttf"
            fontmerge.scale_glyphs(FONT, plain, 1.0)
            display.set_current({"raise": 10, "line_height": 150})
            fontmerge.scale_glyphs(FONT, tuned, 1.0)
            (y0, a0), (y1, a1) = self._bounds(FONT, "ب"), self._bounds(tuned, "ب")
            self.assertEqual(plain.read_bytes(), FONT.read_bytes())  # nothing to change: a copy
            self.assertGreater(y1, y0)
            self.assertAlmostEqual(a1, a0 * 1.5, delta=2)

    def test_font_actions(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "Game.ttf"
            base.write_bytes(b"a game font fontTools can't read")
            out = Path(d) / "out.ttf"
            display.set_current({"font_actions": {"game.ttf": "skip"}})
            fontmerge.merge_arabic(base, FONT, out)
            self.assertEqual(out.read_bytes(), base.read_bytes())  # skipped: unchanged
            display.set_current({"font_actions": {"Game": "whole"}})
            fontmerge.merge_arabic(base, FONT, out, scale=1.0)
            self.assertEqual(out.read_bytes(), FONT.read_bytes())  # our whole font in its place
            self.assertEqual(display.font_action("Other.ttf"), "add")


class MoreFontOptions(unittest.TestCase):
    def tearDown(self):
        display.set_current({})

    def test_glyph_tweak(self):
        from fontTools.ttLib import TTFont
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "t.ttf"
            display.set_current({"glyph_tweaks": {"ب": {"adv": 10, "y": 5}}})
            fontmerge.scale_glyphs(FONT, out, 1.0)
            a, b = TTFont(str(FONT)), TTFont(str(out))
            name = a.getBestCmap()[ord("ب")]
            upm = a["head"].unitsPerEm
            self.assertEqual(b["hmtx"][name][0], a["hmtx"][name][0] + round(0.1 * upm))
            self.assertEqual(b["glyf"][name].yMax, a["glyf"][name].yMax + round(0.05 * upm))
        self.assertEqual(display.clean({"glyph_tweaks": {"ب": {"x": 99, "adv": "x"}, "ab": {"x": 1}}})["glyph_tweaks"],
                         {"ب": {"x": 50.0}})

    def test_needed_only(self):
        from fontTools.ttLib import TTFont
        need = display.chars_of(["ﺑﺎ"])
        self.assertTrue({0xFE91, 0x0628, 0x0627} <= need)  # the shaped forms with their letters
        display.set_current({"needed_only": True, "_needed": need})
        f = fontmerge._subset_arabic(TTFont(str(FONT)))
        arabic = [c for c in f.getBestCmap() if 0x0600 <= c <= 0x06FF]
        self.assertIn(0x0628, arabic)
        self.assertLess(len(arabic), 20)
        display.set_current({"_needed": need})  # switched off: everything
        self.assertIsNone(display.needed_chars())

    def test_plugin_config(self):
        from muarrib.adapters import unity
        with tempfile.TemporaryDirectory() as d:
            p = unity.write_display_config(Path(d), {"flip_lines": False, "mirror_rows": True})
            text = p.read_text(encoding="utf-8")
            self.assertIn("FlipWrappedLines = false", text)
            self.assertIn("MirrorRows = true", text)
            self.assertIn("FitInside = true", text)  # not set: the default

    def test_backup_name(self):
        display.set_current({"font_actions": {"Main.ttf": "skip"}})
        self.assertEqual(display.font_action("fonts/Main.ttf.muarrib.bak"), "skip")


class SizeMarkup(unittest.TestCase):
    def tearDown(self):
        review.set_custom_size()

    def test_custom_size_tags_are_not_broken_codes(self):
        review.set_custom_size("[size={pct}]", "[/size]")
        self.assertNotIn("codes", review.find_issues("Open the door now", "افتح [size=120]الباب[/size] الآن"))
        self.assertIn("codes", review.find_issues("Open the {0} door", "افتح [size=120]الباب[/size]"))


class Service(unittest.TestCase):
    def test_wide_warning(self):
        import muarrib.service as service
        s = service.Service.__new__(service.Service)
        s.project = None
        s.detection = None
        s._check_ctx = lambda: ({}, {}, set())
        try:
            display.set_current({"wrap_px": 60, "font_px": 20, "_measure_font": str(FONT)})
            self.assertIn("wide", s._issues("Hi", "مرحبامرحبامرحبامرحبا"))
            self.assertNotIn("wide", s._issues("Hi", "مرحبا"))
            display.set_current({})
            self.assertNotIn("wide", s._issues("Hi", "مرحبامرحبامرحبامرحبا"))
        finally:
            display.set_current({})


if __name__ == "__main__":
    unittest.main()


class Engines(unittest.TestCase):
    def tearDown(self):
        display.set_current({})

    def test_studio_and_rules(self):
        from muarrib.core import flip
        rx = arabic._PROTECT_RE
        line = "اضغط Press Start الآن {0}"
        studio = flip.reverse(line, "studio", rx)
        self.assertIn("Press Start", studio)  # V.1: Latin words in a row stay in their order
        self.assertIn("Start Press", flip.reverse(line, "v22", rx))  # V.3: each word alone
        self.assertTrue(studio.startswith("{0}"))
        self.assertTrue(flip.studio_check(line, studio, "studio", rx))
        self.assertEqual(flip.restore(studio, "studio", rx), line)
        self.assertIn("call(x)", flip.reverse("استدعِ call(x) الآن", "studio", rx))
        self.assertIn("(x)call", flip.reverse("استدعِ call(x) الآن", "v22", rx))
        self.assertIn("<b>", flip.reverse("مرحبا <b>بك</b>", "studio", rx).split("</b>")[0])

    def test_options_in_prepare(self):
        display.set_current({"engine": "studio", "protect_literals": ["%NAME%"], "protect_auto": False})
        self.assertIn("%NAME%", arabic.prepare("مرحبا يا %NAME% الآن", "full"))
        display.set_current({"order_only": True})
        self.assertEqual(arabic.prepare("ﺎﺒﺣﺮﻣ ﻚﺑ", "full"), "ﻚﺑ ﺎﺒﺣﺮﻣ")
        display.set_current({"freeze": True, "freeze_auto": False, "freeze_literals": ["~n~"], "engine": "studio"})
        out = arabic.prepare("مرحبا بك~n~في المدينة", "full")
        a, b = out.split("~n~")
        self.assertTrue(a.endswith("ﺎﺒﺣﺮﻣ") and b.endswith("ﻲﻓ"))  # each piece reversed alone, the code in place

    def test_code_counts_and_nbsp_char(self):
        display.set_current({"wrap_chars": 8, "code_fixed": True, "code_chars": 0, "nbsp": True, "nbsp_char": "\u202f"})
        out = arabic.prepare("ابدأ <color=red>الآن</color> هنا", "none")
        self.assertEqual(out.count("\n"), 1)  # tags count as nothing: "ابدأ الآن" (8) then "هنا"
        self.assertIn("\u202f", out)
        display.set_current({"wrap_chars": 8})  # tags counted: every word on its own line
        self.assertEqual(arabic.prepare("ابدأ <color=red>الآن</color> هنا", "none").count("\n"), 2)

    def test_line_settings(self):
        display.set_current({"engine": "muarrib", "_by_text": {"خاص جدا": {"text_mode": "none"}}})
        self.assertEqual(arabic.prepare("خاص جدا", "full"), "خاص جدا")  # its own settings: no processing
        self.assertNotEqual(arabic.prepare("عام جدا", "full"), "عام جدا")


class ArabicTools(unittest.TestCase):
    def test_tools(self):
        from muarrib.core import arabtools as at
        self.assertEqual(at.apply("punct_ar", "أهلاً, كيف حالك? 1,000"), "أهلاً، كيف حالك؟ 1,000")
        self.assertEqual(at.apply("punct_space", "أهلاً ،كيف حالك ؟"), "أهلاً، كيف حالك؟")
        self.assertEqual(at.apply("digits_ar", "المستوى 12 {0}"), "المستوى ١٢ {0}")  # codes stay
        self.assertEqual(at.apply("digits_en", "١٢"), "12")
        self.assertEqual(at.apply("strip_tashkeel", "مَرْحَبًا"), "مرحبا")
        self.assertEqual(at.apply("hamza", "أإآ"), "ااا")
        self.assertEqual(at.apply("quotes", 'قال "مرحبا"'), "قال «مرحبا»")
        self.assertEqual(at.apply("spaces", " مرحبا   بك "), "مرحبا بك")
        self.assertEqual(at.apply("end_dot", "مرحبا\nبك"), "مرحبا.\nبك.")
        self.assertEqual(at.apply("affix", "نص", {"prefix": "[", "suffix": "]"}), "[نص]")
        tag = {"open": "<color=red>", "close": "</color>"}
        self.assertEqual(at.apply("tag", "انتبه", tag), "<color=red>انتبه</color>")
        self.assertEqual(at.apply("tag", "<color=red>انتبه</color>", tag), "<color=red>انتبه</color>")  # not twice
        self.assertEqual(at.apply("tag", "خذ السيف {sword} والسيف", {**tag, "match": "السيف"}),
                         "خذ <color=red>السيف</color> {sword} و<color=red>السيف</color>")
        k = at.apply("kashida", "المدينة <b>ر</b>")
        self.assertIn("ـ", k)
        self.assertEqual(at.apply("strip_kashida", k), "المدينة <b>ر</b>")


class MatchesTheOriginalTool(unittest.TestCase):
    """The user's samples copied from the original reversal tool (2026-12-14): every engine must
    give exactly the same characters."""

    def test_link_line(self):
        from muarrib.core import flip
        line = '<link="BEACHCHAIR">كرسي الشاطئ</link>'
        want = {"studio": '<link="BEACHCHAIR">ﺊﻃﺎﺸﻟﺍ ﻲﺳﺮﻛ</link>',
                "v4": '</link>ﺊﻃﺎﺸﻟﺍ ﻲﺳﺮﻛ<link="BEACHCHAIR">',
                "v22": '<link="BEACHCHAIR">ﺊﻃﺎﺸﻟﺍ ﻲﺳﺮﻛ</link>'}
        for engine, out in want.items():
            self.assertEqual(flip.reverse(line, engine, arabic._PROTECT_RE), out, engine)
