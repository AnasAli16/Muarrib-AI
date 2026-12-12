"""Projects (folders with project.json + translations.db) and line statuses in the translation memory."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import projects  # noqa: E402
from muarrib.core.cache import TranslationCache  # noqa: E402


class Projects(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "projects"

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, name="Hollow Knight"):
        return projects.create(name, r"C:\Games\HK", engine="unity_mono", root=self.root)

    def test_create_load_list(self):
        p = self.make()
        d = self.root / p["id"]
        self.assertTrue((d / "project.json").is_file())
        self.assertTrue((d / "work").is_dir() and (d / "chats").is_dir())
        q = projects.load(p["id"], self.root)
        self.assertEqual(q["name"], "Hollow Knight")
        self.assertEqual(q["target_lang"], "ar")
        self.assertEqual(q["settings"]["font_size"], 100)
        self.assertEqual([x["id"] for x in projects.list_all(self.root)], [p["id"]])

    def test_rename_update_delete(self):
        p = self.make()
        projects.rename(p["id"], "  HK عربي ", self.root)
        projects.update(p["id"], self.root, settings={"dialect": "msa"})
        q = projects.load(p["id"], self.root)
        self.assertEqual(q["name"], "HK عربي")
        self.assertEqual(q["settings"]["dialect"], "msa")
        self.assertEqual(q["settings"]["font_size"], 100)  # other settings kept
        projects.delete(p["id"], self.root)
        self.assertEqual(projects.list_all(self.root), [])

    def test_bad_id_rejected(self):
        with self.assertRaises(ValueError):
            projects.pdir("../x", self.root)

    def test_stats(self):
        p = self.make()
        tc = TranslationCache(path=projects.db_path(p["id"], self.root))
        tc.register(["Hello", "Hi", "Bye", "Start"])
        tc.put_many({"Hello": "مرحباً", "Hi": "Hi"})
        tc.close()
        st = projects.stats(p["id"], self.root)
        self.assertEqual((st["total"], st["translated"], st["copied"], st["untranslated"]), (4, 1, 1, 2))
        self.assertEqual(st["progress"], 50)

    def test_export_import_roundtrip(self):
        p = self.make()
        tc = TranslationCache(path=projects.db_path(p["id"], self.root))
        tc.register(["One", "Two"])
        tc.put_many({"One": "واحد"})
        tc.close()
        (self.root / p["id"] / "glossary.json").write_text('{"Knight": "الفارس"}', encoding="utf-8")
        out = projects.export_zip(p["id"], Path(self.tmp.name) / "hk", self.root)
        self.assertEqual(out.suffix, ".mproj")
        self.assertEqual(projects.peek_zip(out)["name"], "Hollow Knight")
        q = projects.import_zip(out, self.root)  # same id exists: a new one is given
        self.assertNotEqual(q["id"], p["id"])
        tc = TranslationCache(path=projects.db_path(q["id"], self.root))
        self.assertEqual(dict(tc.all()), {"One": "واحد"})
        self.assertEqual(tc.counts().get("untranslated"), 1)
        tc.close()
        self.assertIn("الفارس", (self.root / q["id"] / "glossary.json").read_text(encoding="utf-8"))
        self.assertEqual(len(projects.list_all(self.root)), 2)

    def test_import_rejects_escaping_paths(self):
        bad = Path(self.tmp.name) / "bad.mproj"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("project.json", '{"id": "x", "name": "x"}')
            z.writestr("../evil.txt", "no")
        with self.assertRaises(ValueError):
            projects.import_zip(bad, self.root)
        self.assertFalse((Path(self.tmp.name) / "evil.txt").exists())
        self.assertEqual(projects.list_all(self.root), [])


class Statuses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tc = TranslationCache(path=Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tc.close()
        self.tmp.cleanup()

    def test_copied_is_automatic(self):
        self.tc.set_lines({"Hi": " Hi ", "Go": "اذهب"})
        self.assertEqual(self.tc.status("Hi"), "copied")
        self.assertEqual(self.tc.status("Go"), "translated")

    def test_reviewed_is_locked(self):
        self.tc.set_lines({"Go": "اذهب"})
        self.tc.set_status(["Go"], "reviewed")
        self.assertEqual(self.tc.set_lines({"Go": "امشِ"}, source="translator"), {})
        self.assertEqual(self.tc.get("Go"), "اذهب")
        self.tc.set_lines({"Go": "اذهب"}, force=True)  # same text: stays reviewed
        self.assertEqual(self.tc.status("Go"), "reviewed")
        self.tc.set_lines({"Go": "امشِ"}, force=True)
        self.assertEqual((self.tc.get("Go"), self.tc.status("Go")), ("امشِ", "translated"))

    def test_old_cache_without_statuses(self):
        self.tc._db.execute("INSERT INTO translations VALUES ('A', 'أ'), ('B', 'B'), ('C', '')")
        self.tc._db.commit()
        self.assertEqual(self.tc.counts(), {"translated": 1, "copied": 1, "untranslated": 1})

    def test_note_keeps_status(self):
        self.tc.set_lines({"Go": "اذهب"})
        self.tc.set_note("Go", "تحقق من السياق")
        self.assertEqual(self.tc.status("Go"), "translated")


if __name__ == "__main__":
    unittest.main()
