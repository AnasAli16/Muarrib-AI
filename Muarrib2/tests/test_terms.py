"""The Terms page's options: whole word, letter case, standalone line; and the table writer."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import exchange  # noqa: E402
from muarrib.core.cache import TranslationCache  # noqa: E402
from muarrib.core.providers.prompting import glossary_for, term_in  # noqa: E402
from muarrib.core.translator import Settings, Translator  # noqa: E402


class Matching(unittest.TestCase):
    def test_term_in(self):
        self.assertTrue(term_in("Ana", "Hello ana!"))                       # any case, whole word
        self.assertFalse(term_in("Ana", "Banana"))                           # not inside a word
        self.assertTrue(term_in("Ana", "Banana", {"whole_word": False}))
        self.assertFalse(term_in("Ana", "hello ana", {"case": True}))
        self.assertTrue(term_in("Ana", "hello Ana", {"case": True}))

    def test_glossary_for(self):
        g = {"Ana": "آنا", "Core": "النواة"}
        self.assertEqual(glossary_for(g, ["the CORE of Banana"]), {"Core": "النواة"})
        self.assertEqual(glossary_for(g, ["the CORE of Banana"], {"Ana": {"whole_word": False}, "Core": {"case": True}}),
                         {"Ana": "آنا"})


class Misses(unittest.TestCase):
    def test_term_misses(self):
        from muarrib.core.review import find_issues, term_misses, term_used
        g = {"Devil": "الشيطان", "Ana": "آنا"}
        self.assertTrue(term_used("الشيطان", "فرّ للشيطان"))           # the article merged after لـ
        self.assertEqual(term_misses("The Devil came", "جاء إبليس", g), ["Devil"])
        self.assertEqual(term_misses("The Devil came", "جاء الشيطان", g), [])
        self.assertEqual(term_misses("Banana", "موز", g), [])               # «Ana» is a whole word only
        self.assertEqual(term_misses("Banana", "موز", g, {"Ana": {"whole_word": False}}), ["Ana"])
        self.assertEqual(term_misses("The Devil came", "", g), [])         # untranslated: nothing to miss
        self.assertIn("glossary", find_issues("The Devil came here", "جاء إبليس إلى هنا", g))


class WholeLine(unittest.TestCase):
    class Model:
        batch_size, max_chars, parallel, name = 10, 1000, 1, "M"

        def __init__(self):
            self.asked = []

        def translate_batch(self, texts, ctx, before=None, notes=None):
            self.asked += texts
            return ["نموذج" for _ in texts]

    def run_with(self, opts):
        with tempfile.TemporaryDirectory() as d:
            tr = Translator(Settings(game_name="T", context=False, glossary={"Start": "ابدأ"}, term_opts=opts),
                            TranslationCache("T", Path(d)), log=lambda m: None)
            tr._provider = m = self.Model()
            out = tr.translate_all(["Start", "start"])
            tr.cache.close()
            return out, m.asked

    def test_standalone_line_gets_the_term(self):
        out, asked = self.run_with({})
        self.assertEqual(out, {"Start": "ابدأ", "start": "ابدأ"})
        self.assertEqual(asked, [])

    def test_not_standalone_asks_the_model(self):
        out, asked = self.run_with({"Start": {"standalone": False}})
        self.assertEqual(sorted(asked), ["Start", "start"])

    def test_case_sensitive_line(self):
        out, asked = self.run_with({"Start": {"case": True}})
        self.assertEqual(out["Start"], "ابدأ")
        self.assertEqual(asked, ["start"])


class Table(unittest.TestCase):
    def test_write_table_round_trip(self):
        rows = [{"Source": "Ana", "Target": "آنا", "Whole word": "yes", "Enabled": "yes"},
                {"Source": "Core", "Target": "النواة", "Whole word": "", "Enabled": ""}]
        with tempfile.TemporaryDirectory() as d:
            for ext in ("xlsx", "csv", "json"):
                f = Path(d) / f"terms.{ext}"
                exchange.write_table(f, rows)
                t = exchange.read(f)
                m = exchange.guess_mapping(t.columns)
                self.assertEqual((m["src"], m["ar"]), ("Source", "Target"), ext)
                self.assertEqual([r["Target"] for r in t.records], ["آنا", "النواة"], ext)


if __name__ == "__main__":
    unittest.main()


class WarningsNeedReview(unittest.TestCase):
    """A translation the quality check warns about is written as «needs review» (only in the open
    project's database); the user's own copy of the original isn't one."""

    def test_checker(self):
        from muarrib.core import cache as C
        from muarrib.core.review import find_issues
        with tempfile.TemporaryDirectory() as d:
            db, other = Path(d) / "p.db", Path(d) / "o.db"
            C.set_checker(lambda s, a, by: not (a.strip() == s.strip() and by == "user") and bool(find_issues(s, a)), db)
            try:
                tc = TranslationCache(path=db)
                tc.set_lines({"Open the main menu now": "افتح main menu الآن", "Close the door": "أغلق الباب"})
                self.assertEqual(tc.status("Open the main menu now"), "needs_review")   # English left
                self.assertEqual(tc.status("Close the door"), "translated")
                tc.set_lines({"Keep this as it is please": "Keep this as it is please"}, source="user")
                self.assertEqual(tc.status("Keep this as it is please"), "copied")      # the user's choice
                tc.set_lines({"Open the main menu now": "افتح القائمة الرئيسية الآن"})
                self.assertEqual(tc.status("Open the main menu now"), "translated")   # fixed: no warning
                tc.close()
                o = TranslationCache(path=other)
                o.set_lines({"Open the main menu now": "افتح main menu الآن"})
                self.assertEqual(o.status("Open the main menu now"), "translated")      # another database
                o.close()
            finally:
                C.set_checker(None)


class Confirmed(unittest.TestCase):
    def test_user_confirmed_lines(self):
        with tempfile.TemporaryDirectory() as d:
            tc = TranslationCache(path=Path(d) / "p.db")
            tc.set_lines({"Open the menu": "افتح menu", "Quit": "Quit"})
            self.assertEqual(tc.confirmed(), set())
            tc.set_status(["Open the menu"], "translated", source="user")
            tc.set_status(["Quit"], "copied", source="user")
            self.assertEqual(tc.confirmed(), {"Open the menu", "Quit"})
            tc.set_lines({"Open the menu": "افتح القائمة"})  # a new text: no longer the user's decision
            self.assertEqual(tc.confirmed(), {"Quit"})
            tc.close()
