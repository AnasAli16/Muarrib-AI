"""Import/export: every format there and back with Arabic, new lines and {name} codes, column
guessing, encodings, and the three merge modes."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import exchange as X  # noqa: E402

DATA = [
    {"key": "greet", "src": "Hello, {name}!", "ar": "مرحباً يا {name}!", "status": "reviewed", "note": "main menu"},
    {"key": "two", "src": "Line one\nLine two", "ar": "السطر الأول\nالسطر الثاني", "status": "translated", "note": ""},
    {"key": "amp", "src": "Fish & <chips> \"now\"", "ar": "سمك و<بطاطا> \"الآن\"", "status": "needs_review", "note": "x"},
    {"key": "empty", "src": "Not yet", "ar": "", "status": "untranslated", "note": ""},
]


class RoundTrip(unittest.TestCase):
    def roundtrip(self, fmt, ext, keep_status=True, keep_empty=True):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / f"out{ext}"
            X.write(f, DATA, fmt)
            t = X.read(f)
            back = X.rows(t, X.guess_mapping(t.columns))
            want = DATA if keep_empty else [r for r in DATA if r["ar"]]
            self.assertEqual([r["src"] for r in back], [r["src"] for r in want], fmt)
            self.assertEqual([r["ar"] for r in back], [r["ar"] for r in want], fmt)
            if keep_status:
                self.assertEqual([r["status"] for r in back], [r["status"] for r in want], fmt)
            return back

    def test_xlsx(self):
        back = self.roundtrip("xlsx", ".xlsx")
        self.assertEqual(back[0]["key"], "greet")
        self.assertEqual(back[0]["note"], "main menu")

    def test_csv_tsv(self):
        self.roundtrip("csv", ".csv")
        self.roundtrip("tsv", ".tsv")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.csv"
            X.write(f, DATA, "csv")
            self.assertTrue(f.read_bytes().startswith(b"\xef\xbb\xbf"))  # BOM for Excel

    def test_json(self):
        self.roundtrip("json", ".json")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.json"
            f.write_text(json.dumps({"Start": "ابدأ", "Quit": None}, ensure_ascii=False), encoding="utf-8")
            t = X.read(f)
            self.assertEqual(X.rows(t, X.guess_mapping(t.columns)),
                             [{"key": "", "src": "Start", "ar": "ابدأ", "status": "", "note": ""},
                              {"key": "", "src": "Quit", "ar": "", "status": "", "note": ""}])

    def test_po(self):
        back = self.roundtrip("po", ".po", keep_status=False)
        self.assertEqual(back[2]["status"], "needs_review")  # fuzzy
        self.assertEqual(back[0]["key"], "greet")  # msgctxt

    def test_xliff(self):
        self.roundtrip("xliff", ".xliff")
        back = self.roundtrip("xliff2", ".xlf", keep_status=False)
        self.assertEqual(back[0]["status"], "reviewed")
        self.assertEqual(back[0]["note"], "main menu")

    def test_tmx(self):
        self.roundtrip("tmx", ".tmx", keep_status=False, keep_empty=False)

    def test_subtitles(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.srt"
            f.write_text("1\n00:00:01,000 --> 00:00:03,500\nHello there\nfriend\n\n2\n00:00:04,000 --> 00:00:05,000\nBye\n",
                         encoding="utf-8")
            t = X.read(f)
            rows = X.rows(t, X.guess_mapping(t.columns))
            self.assertEqual([r["src"] for r in rows], ["Hello there\nfriend", "Bye"])
            rows[0]["ar"], rows[1]["ar"] = "مرحباً\nيا صديقي", "وداعاً"
            out = Path(d) / "ar.srt"
            X.write(out, rows, "srt")
            text = out.read_text(encoding="utf-8")
            self.assertIn("00:00:01,000 --> 00:00:03,500\nمرحباً\nيا صديقي", text)  # the timing kept
            v = Path(d) / "ar.vtt"
            X.write(v, rows, "vtt")
            self.assertTrue(v.read_text(encoding="utf-8").startswith("WEBVTT"))


class Reading(unittest.TestCase):
    def test_guess_mapping(self):
        self.assertEqual(X.guess_mapping(["ID", "English", "Arabic", "Comment"]),
                         {"src": "English", "ar": "Arabic", "note": "Comment", "key": "ID"})
        self.assertEqual(X.guess_mapping(["A", "B"]), {"src": "A", "ar": "B"})  # no names: in order

    def test_cp1256_csv(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "old.csv"
            f.write_bytes("Source,Translation\nYes,نعم\n".encode("cp1256"))
            t = X.read(f)
            self.assertEqual(X.rows(t, X.guess_mapping(t.columns))[0]["ar"], "نعم")

    def test_status_names(self):
        self.assertEqual(X.norm_status("Final"), "reviewed")
        self.assertEqual(X.norm_status("fuzzy"), "needs_review")
        self.assertEqual(X.norm_status("مترجم"), "translated")
        self.assertEqual(X.norm_status("whatever"), "")


class Merge(unittest.TestCase):
    CUR = {"A": ("أ قديم", "reviewed"), "B": ("ب قديم", "translated"), "C": ("", "untranslated"), "D": ("د", "translated")}
    IN = [{"src": "A", "ar": "أ جديد", "status": "", "note": ""}, {"src": "B", "ar": "ب جديد", "status": "", "note": "n"},
          {"src": "C", "ar": "ج", "status": "reviewed", "note": ""}, {"src": "D", "ar": "د", "status": "", "note": ""},
          {"src": "E", "ar": "هـ", "status": "", "note": ""}, {"src": "B", "ar": "مكرر", "status": "", "note": ""}]

    def test_modes(self):
        w, st, notes, new, s = X.plan_import(self.IN, self.CUR, "keep_reviewed")
        self.assertEqual(w, {"B": "ب جديد", "C": "ج"})
        self.assertEqual(st, {"C": "reviewed"})
        self.assertEqual(notes, {"B": "n"})
        self.assertEqual((s["matched"], s["new"], s["same"], s["different"], s["reviewed_hit"], s["kept"]), (4, 1, 1, 2, 1, 1))
        w, *_ = X.plan_import(self.IN, self.CUR, "replace_all")
        self.assertEqual(w, {"A": "أ جديد", "B": "ب جديد", "C": "ج"})
        w, *_ = X.plan_import(self.IN, self.CUR, "empty_only")
        self.assertEqual(w, {"C": "ج"})

    def test_contradicting_status_ignored(self):
        """A file exported before translating says «untranslated» next to the new translation."""
        w, st, *_ = X.plan_import([{"src": "C", "ar": "ج", "status": "untranslated", "note": ""}], self.CUR)
        self.assertEqual((w, st), ({"C": "ج"}, {}))

    def test_add_new(self):
        w, _, _, new, _ = X.plan_import(self.IN, self.CUR, "keep_reviewed", add_new=True)
        self.assertEqual(new, ["E"])
        self.assertEqual(w["E"], "هـ")


if __name__ == "__main__":
    unittest.main()
