"""The Arabic text size in every engine, and Unity's TextMeshPro atlas from the game's font."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import fontmerge, tmpfont  # noqa: E402

APP = Path(__file__).resolve().parents[1]
CHANGA = APP / "fonts" / "Changa_Bold.ttf"


@unittest.skipUnless(CHANGA.is_file(), "Changa_Bold.ttf not in Muarrib/fonts")
class ScaleGlyphs(unittest.TestCase):
    def width(self, ttf):
        from PIL import ImageFont
        f = ImageFont.truetype(str(ttf), 40)
        b = f.getbbox("بسم الله")
        return b[2] - b[0], f.getmetrics()

    def test_letters_grow_line_stays(self):
        with tempfile.TemporaryDirectory() as d:
            big, small, same = Path(d) / "big.ttf", Path(d) / "small.ttf", Path(d) / "same.ttf"
            fontmerge.scale_glyphs(CHANGA, big, 1.3)
            fontmerge.scale_glyphs(CHANGA, small, 0.8)
            fontmerge.scale_glyphs(CHANGA, same, 1.0)
            (w, line), (wb, lb), (ws, ls) = self.width(CHANGA), self.width(big), self.width(small)
            self.assertAlmostEqual(wb / w, 1.3, delta=0.03)
            self.assertAlmostEqual(ws / w, 0.8, delta=0.03)
            self.assertEqual(line, lb)                       # same line height: layouts keep their lines
            self.assertEqual(line, ls)
            self.assertEqual(same.read_bytes(), CHANGA.read_bytes())

    def test_in_place(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "font.ttf"
            f.write_bytes(CHANGA.read_bytes())
            fontmerge.scale_glyphs(f, f, 1.5)
            self.assertAlmostEqual(self.width(f)[0] / self.width(CHANGA)[0], 1.5, delta=0.04)


@unittest.skipUnless(CHANGA.is_file(), "Changa_Bold.ttf not in Muarrib/fonts")
class TmpAtlas(unittest.TestCase):
    def test_built_from_the_font_once_per_size(self):
        from muarrib.adapters import unity_fonts
        ttf = unity_fonts.arabic_ttf(CHANGA)
        chars = tmpfont.atlas_chars(ttf)
        self.assertIn("ﻻ", chars)                       # lam-alef: shaped text needs the forms
        self.assertIn("ب", chars)
        self.assertNotIn("A", chars)                         # Latin stays the game's own font
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tmpfont, "build", wraps=tmpfont.build) as b, \
                mock.patch.object(tmpfont, "atlas_chars", return_value=" بتﻻ"):  # a small atlas: fast
            out = Path(d) / "atlas"
            tmpfont.build_for_game(ttf, out, 1.2, log=lambda m: None)
            tmpfont.build_for_game(ttf, out, 1.2, log=lambda m: None)   # cached
            self.assertEqual(b.call_count, 1)
            face = json.loads((out / "arabic_sdf.json").read_text(encoding="utf-8"))["face"]
            self.assertAlmostEqual(face["Scale"], tmpfont.SCALE * 1.2)
            tmpfont.build_for_game(ttf, out, 0.9, log=lambda m: None)   # another size: built again
            self.assertEqual(b.call_count, 2)

    def test_plugin_gets_the_games_atlas(self):
        from muarrib.adapters import unity
        if not (unity.TOOLS_TMP / "MuarribTMP.dll").is_file():
            self.skipTest("MuarribTMP.dll not built")
        with tempfile.TemporaryDirectory() as d:
            atlas = Path(d) / "atlas"
            atlas.mkdir()
            for n in tmpfont.FILES:
                (atlas / n).write_text("mine", encoding="utf-8")
            game = Path(d) / "game"
            unity.install_tmp_plugin(game, lambda m: None, atlas)
            plug = game / "BepInEx" / "plugins" / "MuarribTMP"
            self.assertTrue((plug / "MuarribTMP.dll").is_file())
            self.assertEqual((plug / "arabic_sdf.txt").read_text(encoding="utf-8"), "mine")
            unity.install_tmp_plugin(game, lambda m: None)          # default: Muarrib's Changa atlas
            self.assertNotEqual((plug / "arabic_sdf.txt").read_text(encoding="utf-8"), "mine")


@unittest.skipUnless(CHANGA.is_file(), "Changa_Bold.ttf not in Muarrib/fonts")
class MergeScale(unittest.TestCase):
    def test_scale_multiplies(self):
        """merge_arabic's scale makes the Arabic that many times its size (it used to divide)."""
        from PIL import ImageFont
        from fontTools.ttLib import TTFont
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "base.ttf"
            f = TTFont(str(CHANGA))
            del f["cmap"].tables[1:]  # a "Latin" base: keep only what merges cleanly
            f["cmap"].tables[0].cmap = {c: g for c, g in f.getBestCmap().items() if c < 0x80}
            for t in ("GSUB", "GPOS", "GDEF"):
                if t in f:
                    del f[t]
            f.save(str(base))
            widths = {}
            for s in (0.85, 1.2):
                out = Path(d) / f"m{s}.ttf"
                fontmerge.merge_arabic(base, CHANGA, out, scale=s)
                b = ImageFont.truetype(str(out), 40).getbbox("بسم")
                widths[s] = b[2] - b[0]
            self.assertAlmostEqual(widths[1.2] / widths[0.85], 1.2 / 0.85, delta=0.06)


@unittest.skipUnless(CHANGA.is_file(), "Changa_Bold.ttf not in Muarrib/fonts")
class UnityRefonts(unittest.TestCase):
    """Fonts that already have Arabic aren't merged again: a new font or size puts them back first."""

    def test_restore_only_when_font_or_size_changed(self):
        from muarrib import service
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(service, "WORK_DIR", Path(d) / "work"), \
                mock.patch.object(service, "SETTINGS_FILE", Path(d) / "settings.json"), \
                mock.patch.object(service.unity_fonts, "restore", return_value=3) as restore, \
                mock.patch("muarrib.core.tmpfont.build_for_game", return_value=Path(d) / "atlas") as atlas:
            s = service.Service()
            s.cfg = {}
            s.log = lambda m: None
            s.detection = types.SimpleNamespace(engine="unity_mono", extra={}, root=Path(d) / "G")
            ttf, a, size = s._unity_fonts(Path(d) / "G")         # merged before the fix: merged again
            self.assertEqual((a, size), (None, 1.0))
            self.assertEqual(restore.call_count, 1)
            atlas.assert_not_called()                              # Changa at 100%: the prebuilt atlas
            s._unity_fonts(Path(d) / "G")                          # same again: nothing to redo
            self.assertEqual(restore.call_count, 1)
            s.cfg["game_font_sizes"] = {"G": 120}
            ttf, a, size = s._unity_fonts(Path(d) / "G")
            self.assertEqual((a, size), (Path(d) / "atlas", 1.2))
            self.assertEqual(restore.call_count, 2)
            s._unity_fonts(Path(d) / "G")
            self.assertEqual(restore.call_count, 2)


if __name__ == "__main__":
    unittest.main()
