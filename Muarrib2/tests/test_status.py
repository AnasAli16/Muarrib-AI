"""The editor: statuses, reviewed lines left alone by the translator, undo/redo, Arabic-tolerant search,
find and replace."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import editor  # noqa: E402
from muarrib.core.cache import TranslationCache  # noqa: E402
from muarrib.core.translator import Settings, Translator  # noqa: E402


class FakeProvider:
    batch_size = 10
    parallel = 1

    def __init__(self):
        self.seen = []

    def translate_batch(self, texts, s, before=None, notes=None):
        self.seen += texts
        return [f"ع {t}" for t in texts]


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "t.db"
        tc = self.tc()
        tc.register(["Hello Ahmad", "Hi", "Run away", "Open the door"])
        tc.close()
        self.ed = editor.Editor(self.tc)

    def tearDown(self):
        self.tmp.cleanup()

    def tc(self):
        return TranslationCache(path=self.db)

    def lines(self):
        tc = self.tc()
        try:
            return tc.lines()
        finally:
            tc.close()

    def test_copied_automatic_and_counts(self):
        self.ed.change("x", ["Hi"], lambda tc: tc.set_lines({"Hi": "Hi"}))
        rows = editor.filter_rows(self.lines(), editor.Query(status=["copied"]))
        self.assertEqual([r["src"] for r in rows], ["Hi"])
        self.assertEqual(rows[0]["n"], 2)  # numbered in the game's order

    def test_translator_skips_reviewed(self):
        tc = self.tc()
        tc.set_lines({"Run away": "اهرب"})
        tc.set_status(["Run away"], "reviewed")
        tr = Translator(Settings(game_name="g", context=False), cache=tc, log=lambda m: None)
        fake = tr._provider = FakeProvider()
        tr.retranslate = True
        got = tr.translate_all(["Hello Ahmad", "Run away"])
        self.assertNotIn("Run away", fake.seen)
        self.assertEqual(got["Run away"], "اهرب")
        self.assertEqual(tc.get("Run away"), "اهرب")
        self.assertEqual(tc.status("Hello Ahmad"), "translated")
        tc.close()

    def test_undo_redo_restore_status(self):
        tc = self.tc()
        tc.set_lines({"Run away": "اهرب"})
        tc.set_status(["Run away"], "reviewed")
        tc.close()
        self.ed.change("edit", ["Run away"], lambda tc: tc.set_lines({"Run away": "انجُ"}, force=True))
        tc = self.tc()
        self.assertEqual((tc.get("Run away"), tc.status("Run away")), ("انجُ", "translated"))
        tc.close()
        self.ed.undo()
        tc = self.tc()
        self.assertEqual((tc.get("Run away"), tc.status("Run away")), ("اهرب", "reviewed"))
        tc.close()
        self.ed.redo()
        tc = self.tc()
        self.assertEqual(tc.get("Run away"), "انجُ")
        tc.close()
        self.assertEqual(self.ed.state(), {"undo": "edit", "redo": ""})

    def test_undo_a_new_line_removes_it(self):
        self.ed.change("x", ["Hi"], lambda tc: tc.set_lines({"Hi": "أهلاً"}))
        self.ed.undo()
        tc = self.tc()
        self.assertIsNone(tc.get("Hi"))
        self.assertEqual(tc.status("Hi"), "untranslated")
        tc.close()

    def test_arabic_tolerant_search(self):
        self.ed.change("x", ["Hello Ahmad"], lambda tc: tc.set_lines({"Hello Ahmad": "مرحباً يا أحمد"}))
        rows = editor.filter_rows(self.lines(), editor.Query(text="احمد"))
        self.assertEqual([r["src"] for r in rows], ["Hello Ahmad"])
        rows = editor.filter_rows(self.lines(), editor.Query(text="ahmad", field="ar"))
        self.assertEqual(rows, [])
        with self.assertRaises(ValueError):
            editor.filter_rows(self.lines(), editor.Query(text="(", regex=True))

    def test_find_replace_skips_reviewed(self):
        tc = self.tc()
        tc.set_lines({"Run away": "اهرب بسرعة", "Open the door": "افتح الباب بسرعة"})
        tc.set_status(["Run away"], "reviewed")
        tc.close()
        hits = editor.replace_preview(self.lines(), "بسرعة", "حالاً")
        self.assertEqual([h["src"] for h in hits], ["Open the door"])
        self.assertEqual(hits[0]["after"], "افتح الباب حالاً")
        self.assertEqual(len(editor.replace_preview(self.lines(), "بسرعة", "حالاً", include_reviewed=True)), 2)


if __name__ == "__main__":
    unittest.main()


class History(unittest.TestCase):
    def test_changes_are_kept(self):
        import tempfile
        from muarrib.core.cache import TranslationCache
        with tempfile.TemporaryDirectory() as d:
            tc = TranslationCache(path=Path(d) / "t.db")
            tc.set_lines({"Hi": "مرحبا"}, source="translator")
            tc.set_lines({"Hi": "مرحبا"}, source="user")  # same text: no entry
            tc.set_lines({"Hi": "أهلاً"}, source="user")
            snap = tc.snapshot(["Hi"])
            tc.set_lines({"Hi": "سلام"}, source="tool")
            tc.restore(snap)
            h = tc.history("Hi")
            self.assertEqual([(x["old"], x["new"], x["by"]) for x in h],
                             [("سلام", "أهلاً", "undo"), ("أهلاً", "سلام", "tool"), ("مرحبا", "أهلاً", "user"), ("", "مرحبا", "translator")])
            tc.close()
