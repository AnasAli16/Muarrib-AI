"""The game log page (phase 14): where logs are, what in them matters, what is new since before."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import gamelog  # noqa: E402

LOG = """[00:01] Loading Data/level1.assets
[00:02] Loading StreamingAssets/fonts.bundle
[00:03] [font] TMP_Text Title: Muarrib Arabic
[00:04] The character with Unicode value \\uFE8D was not found in the [LiberationSans SDF] font asset
[00:05] Loading Data/dialogue.json
[00:06] NullReferenceException: Object reference not set
  at Dialogue.Show () [0x00012]
[00:07] Unloading 12 assets
"""


class Analyse(unittest.TestCase):
    def test_kinds_and_last_file(self):
        lines = LOG.splitlines()
        info = gamelog.analyse(lines)
        self.assertEqual(info["kinds"][2], "muarrib")
        self.assertEqual(info["kinds"][3], "font")
        self.assertEqual(info["kinds"][5], "error")
        self.assertEqual(info["first_error"], 6)
        self.assertEqual(info["last_file"]["file"], "Data/dialogue.json")  # the last before the error
        self.assertEqual(info["exceptions"][0]["line"], 6)
        self.assertIn("Dialogue.Show", info["exceptions"][0]["after"][0])

    def test_new_since_baseline(self):
        before = ["[09:00] Loading Data/level1.assets", "[09:01] Warning: shader 3 missing"]
        after = ["[10:00] Loading Data/level1.assets", "[10:01] Warning: shader 7 missing",
                 "[10:02] Error: font Changa failed to load"]
        info = gamelog.analyse(after, before)
        self.assertEqual(info["new"], [3])  # times and numbers don't make a line new

    def test_read_encodings(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.log"
            p.write_bytes("سطر عربي\nline".encode("utf-16"))
            self.assertEqual(gamelog.read(p), ["سطر عربي", "line"])
            p.write_bytes("سطر\r\nline".encode("utf-8-sig"))
            self.assertEqual(gamelog.read(p), ["سطر", "line"])

    def test_ask_text(self):
        lines = LOG.splitlines()
        text = gamelog.ask_text("x.log", lines, gamelog.analyse(lines), "تتوقف عند الحوار", "Unity")
        self.assertIn("لا تخمّن", text)
        self.assertIn("تتوقف عند الحوار", text)
        self.assertIn("Data/dialogue.json", text)
        self.assertLessEqual(len(text), 6000)


class Places(unittest.TestCase):
    def test_unity_and_folder_logs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            (root / "Game_Data").mkdir(parents=True)
            (root / "Game_Data" / "app.info").write_text("Studio\nMy Game\n", encoding="utf-8")
            (root / "BepInEx").mkdir()
            (root / "BepInEx" / "LogOutput.log").write_text("x", encoding="utf-8")
            (root / "log.txt").write_text("y", encoding="utf-8")
            with mock.patch.object(gamelog, "LOCALLOW", Path(d) / "LocalLow"):
                got = {x["label"]: x for x in gamelog.candidates(root, "unity_mono")}
            self.assertIn("Player.log", got)
            self.assertFalse(got["Player.log"]["exists"])
            self.assertTrue(got["Player.log"]["path"].endswith(str(Path("Studio") / "My Game" / "Player.log")))
            self.assertTrue(got["BepInEx"]["exists"])
            self.assertTrue(got["log.txt"]["exists"])

    def test_emulators_listed(self):
        names = [e["name"] for e in gamelog.emulators()]
        self.assertEqual(len(names), 8)
        self.assertTrue(all(e["how"] for e in gamelog.emulators()))


if __name__ == "__main__":
    unittest.main()
