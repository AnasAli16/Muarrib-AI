"""The shared project's merge (no network): new here, new in the sheet, the newer change wins,
reviewed lines change only by the owner, unknown and duplicate rows."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core.gsheets import merge, sheet_id  # noqa: E402


def L(ar, st="translated", upd="2026-12-10T10:00:00", note=""):
    return {"ar": ar, "status": st, "note": note, "updated": upd}


def R(n, src, ar, st="translated", upd="2026-12-10T10:00:00", by="sara", note=""):
    return [str(n), src, ar, st, note, upd, by]


class Merge(unittest.TestCase):
    def test_new_and_same(self):
        local = {"A": L("أ"), "B": L("ب")}
        out = merge(local, [R(1, "A", "أ")], owner="anas", me="anas")
        self.assertEqual(out["stats"]["same"], 1)
        self.assertEqual([r[1] for r in out["append"]], ["B"])  # new here: added to the sheet
        self.assertEqual(out["append"][0][0], "2")
        self.assertEqual(out["append"][0][6], "anas")

    def test_newer_wins(self):
        local = {"A": L("أ قديم", upd="2026-12-10T10:00:00"), "B": L("ب جديد", upd="2026-12-12T10:00:00")}
        remote = [R(1, "A", "أ جديد", upd="2026-12-11T10:00:00"), R(2, "B", "ب قديم", upd="2026-12-11T10:00:00")]
        out = merge(local, remote, owner="anas", me="anas")
        self.assertEqual(out["pull"]["A"]["ar"], "أ جديد")
        self.assertEqual(out["update"][3][2], "ب جديد")  # row 3: header + row 2
        self.assertEqual((out["stats"]["pulled"], out["stats"]["pushed"]), (1, 1))

    def test_empty_side_loses(self):
        local = {"A": L("", "untranslated", upd="2026-12-12T00:00:00"), "B": L("ب", upd="2026-12-01T00:00:00")}
        remote = [R(1, "A", "أ", upd="2026-12-01T00:00:00"), R(2, "B", "", "untranslated", upd="2026-12-12T00:00:00")]
        out = merge(local, remote, owner="anas", me="anas")
        self.assertIn("A", out["pull"])
        self.assertIn(3, out["update"])

    def test_reviewed_protected(self):
        # reviewed here, changed in the sheet by someone who isn't the owner: kept, a conflict
        local = {"A": L("أ مدقق", "reviewed", upd="2026-12-10T00:00:00")}
        out = merge(local, [R(1, "A", "أ آخر", upd="2026-12-11T00:00:00", by="sara")], owner="anas", me="anas")
        self.assertEqual((out["pull"], out["conflicts"]), ({}, ["A"]))
        # the owner changed it in the sheet: taken
        out = merge(local, [R(1, "A", "أ آخر", upd="2026-12-11T00:00:00", by="anas")], owner="anas", me="sara")
        self.assertIn("A", out["pull"])
        # reviewed in the sheet: a newer change here from someone else doesn't overwrite it
        local = {"A": L("تعديلي", upd="2026-12-12T00:00:00")}
        out = merge(local, [R(1, "A", "مدقق", "reviewed", upd="2026-12-11T00:00:00", by="anas")], owner="anas", me="sara")
        self.assertEqual((out["update"], out["conflicts"]), ({}, ["A"]))
        # ... but the owner's does
        out = merge(local, [R(1, "A", "مدقق", "reviewed", upd="2026-12-11T00:00:00", by="anas")], owner="anas", me="anas")
        self.assertIn(2, out["update"])

    def test_unknown_and_duplicates(self):
        out = merge({"A": L("أ")}, [R(1, "Z", "ز"), R(2, "A", "أ"), R(3, "A", "مكرر"), ["4"]], owner="", me="x")
        self.assertEqual((out["stats"]["unknown"], out["stats"]["same"], out["pull"]), (1, 1, {}))

    def test_sheet_id(self):
        sid = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
        self.assertEqual(sheet_id(f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid=0"), sid)
        self.assertEqual(sheet_id(sid), sid)
        with self.assertRaises(ValueError):
            sheet_id("https://example.com/x")


if __name__ == "__main__":
    unittest.main()
