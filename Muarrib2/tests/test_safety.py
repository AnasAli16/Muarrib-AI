"""Before the first Arabization: the player's saves copied, and anti-cheat systems named."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import safety  # noqa: E402


class Safety(unittest.TestCase):
    def test_anticheat(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual(safety.anticheats(root), [])
            (root / "EasyAntiCheat").mkdir()
            (root / "Bin").mkdir()
            (root / "Bin" / "BEService_x64.exe").write_bytes(b"")
            self.assertEqual(safety.anticheats(root), ["EasyAntiCheat", "BattlEye"])

    def test_saves_copied(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            root = base / "Game"
            (root / "Game_Data").mkdir(parents=True)
            (root / "Game_Data" / "app.info").write_text("Studio\nGame\n", encoding="utf-8")
            saves = base / "LocalLow" / "Studio" / "Game"
            saves.mkdir(parents=True)
            (saves / "slot1.sav").write_bytes(b"progress")
            with mock.patch.object(safety, "LOCALLOW", base / "LocalLow"):
                dirs = safety.save_dirs(root, "unity_mono")
            self.assertEqual(dirs, [saves])
            out = safety.backup_saves(dirs, base / "backup", log=lambda *_: None)
            self.assertEqual((out / "1_Game" / "slot1.sav").read_bytes(), b"progress")
            self.assertIsNone(safety.backup_saves([base / "nothing"], base / "backup", log=lambda *_: None))


if __name__ == "__main__":
    unittest.main()


class Live(unittest.TestCase):
    def test_renpy_live_file(self):
        from muarrib.adapters import renpy
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "game").mkdir()
            renpy.set_live(root, True)
            f = root / "game" / renpy.LIVE_FILE
            self.assertIn("config.developer = True", f.read_text(encoding="utf-8"))
            self.assertNotIn(f, renpy.added_paths(root))  # never shipped to players
            renpy.remove(root, log=lambda *_: None)
            self.assertFalse(f.exists())
