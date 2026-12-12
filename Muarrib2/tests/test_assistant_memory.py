"""The assistant: finding a line from screenshot text, and the game notes it remembers."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import assistant  # noqa: E402

ROWS = [("Your long journey is almost over.", "أوشكت رحلتك الطويلة على الانتهاء."),
        ("Is that Stella?", "هل هذه ستيلا؟"),
        ("Go home.", "اذهب إلى البيت.")]


class FindLines(unittest.TestCase):
    def find(self, q):
        hits, approx = assistant.find_lines(ROWS, q)
        return (hits[0]["en"] if hits else None), approx

    def test_plain_and_folded(self):
        self.assertEqual(self.find("رحلتك الطويلة"), (ROWS[0][0], False))
        self.assertEqual(self.find("هل هذة ستيلا"), (ROWS[1][0], False))       # ة/ه
        self.assertEqual(self.find("اِذْهَبْ إلي البيت"), (ROWS[2][0], False))  # tashkeel, ي/ى, hamza

    def test_presentation_forms(self):
        import arabic_reshaper
        self.assertEqual(self.find(arabic_reshaper.reshape("رحلتك الطويلة")), (ROWS[0][0], False))

    def test_reversed_letters_and_word_order(self):
        q = " ".join(w[::-1] for w in "الطويلة رحلتك".split())  # drawn left to right, read back
        self.assertEqual(self.find(q), (ROWS[0][0], False))

    def test_missing_dots_is_approximate(self):
        hit, approx = self.find("اوسكٮ رحلٮك")                          # dots lost in a small font
        self.assertEqual((hit, approx), (ROWS[0][0], True))
        hits, _ = assistant.find_lines(ROWS, "اوسكٮ رحلٮك")
        self.assertEqual(hits[0]["match"], "100%")

    def test_nothing_close(self):
        self.assertEqual(assistant.find_lines(ROWS, "قطار سريع جداً"), ([], True))


class Tokens(unittest.TestCase):
    def test_estimate(self):
        self.assertEqual(assistant.estimate_tokens(""), 0)
        self.assertEqual(assistant.estimate_tokens("ستيلا أنثى"), 4)      # 9 Arabic letters / 2.5
        self.assertEqual(assistant.estimate_tokens("Stella"), 2)
        self.assertGreater(assistant.estimate_tokens("أ\nب"), assistant.estimate_tokens("أب"))


class Notes(unittest.TestCase):
    def test_saved_limited_and_in_the_prompt(self):
        from muarrib import service
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(service, "WORK_DIR", Path(d) / "work"), \
                mock.patch.object(service, "SETTINGS_FILE", Path(d) / "settings.json"):
            s = service.Service()
            s.cfg, s.log = {"lm_profiles": {"assistant": {"context": 1000}}}, lambda m: None
            s.detection = types.SimpleNamespace(engine="renpy", engine_name="Ren'Py", extra={}, root=Path(d) / "G")
            r = s.game_notes()
            self.assertEqual((r["text"], r["tokens"], r["limit"], r["context"]), ("", 0, 100, 1000))
            self.assertTrue(s.save_game_notes("  ستيلا أنثى \n\n تجنّب الشتائم القاسية ")["ok"])
            self.assertEqual(s._notes_text(), "ستيلا أنثى\nتجنّب الشتائم القاسية\n")
            self.assertFalse(s.save_game_notes("كلمة " * 200)["ok"])         # over 10% of the context
            self.assertIn("ممتلئة", s._notes_room("ملاحظة " * 100))

            a = s._get_assistant()
            system = a._history()[0]["content"]
            self.assertIn("ستيلا أنثى", system)
            self.assertIn("propose_note", [t["name"] for t in assistant.TOOLS])
            self.assertIn("أُنشئ الاقتراح", a._tool("propose_note", {"text": "اللاعب يختار جنسه"}))
            self.assertIn("موجودة", a._tool("propose_note", {"text": "ستيلا أنثى"}))
            with mock.patch.object(s, "_save_chat"):
                self.assertTrue(s.assistant_decide(1, True, None)["ok"])
            self.assertIn("اللاعب يختار جنسه", s._notes_text())
            self.assertIn(s._work() / s.NOTES_FILE, s._cache_parts()["glossary"])  # kept with the user's decisions
            self.assertNotIn(s._work() / s.NOTES_FILE, s._cache_parts()["work"])


if __name__ == "__main__":
    unittest.main()
