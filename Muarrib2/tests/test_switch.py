import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import engines, switch  # noqa: E402
from muarrib.core import arabic, bffnt, msbt, nintendo, restbl  # noqa: E402

FONT = Path(__file__).resolve().parents[1] / "fonts" / "Changa_Bold.ttf"


class Formats(unittest.TestCase):
    def test_yaz0_round_trip(self):
        data = (b"menu text " * 300) + bytes(range(256)) * 4
        packed = nintendo.yaz0_compress(data)
        self.assertLess(len(packed), len(data))
        self.assertEqual(nintendo.yaz0_decompress(packed), data)

    def test_sarc_keeps_files(self):
        s = nintendo.Sarc(nintendo.new_sarc({"a/b.msbt": b"x" * 10, "Font/f.bffnt": b"y" * 33}))
        s.files["a/b.msbt"] = b"changed"
        again = nintendo.Sarc(s.build())
        self.assertEqual(again.files, {"a/b.msbt": b"changed", "Font/f.bffnt": b"y" * 33})

    def test_msbt_tags_and_labels(self):
        text = "Press {E:0.3:0400ff00}A{F:0.3} to jump\nnow 😀"
        data = msbt.new_msbt([("Jump", text), ("Quit", "Quit")])
        m = msbt.Msbt(data)
        self.assertEqual(m.entries(), [("Jump", text), ("Quit", "Quit")])
        self.assertEqual(m.build(), data)  # unchanged texts: the same bytes

    def test_msbt_tag_pairs_after_reordering(self):
        out = arabic.prepare("مرحبا {E:0.3:0400ff00}بالعالم{F:0.3}", "full")
        self.assertLess(out.index("{E:0.3"), out.index("{F:0.3}"))  # still opens before it closes

    @unittest.skipUnless(FONT.is_file(), "Changa font missing")
    def test_bffnt_gets_arabic(self):
        out = bffnt.BffntFont(bffnt.add_arabic(bffnt.new_font(), FONT, log=lambda *_: None))
        m = out.mapping()
        self.assertIn(0x41, m)                       # the game's own letters stay
        for c in (0xFE8D, 0xFEDF, 0xFEFB, 0x0627):   # alef, lam initial, lam-alef, plain alef
            self.assertIn(c, m)
        self.assertGreater(out.sheet_upright().max(), 200)


class Engine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "My Game [0100ABCD12345000]"
        rf = self.root / "romfs"
        (rf / "Message").mkdir(parents=True)
        (rf / "Font").mkdir()
        en = nintendo.new_sarc({"Menu.msbt": msbt.new_msbt([("Start", "Start Game"), ("Code", "{E:1.0:}")]),
                                "Talk.msbt": msbt.new_msbt([("Hi", "Hello {E:0.3:0400ff00}friend{F:0.3}")])})
        (rf / "Message" / "USen.szs").write_bytes(nintendo.yaz0_compress(en))
        jp = nintendo.new_sarc({"Menu.msbt": msbt.new_msbt([("Start", "スタート")])})
        (rf / "Message" / "JPja.sarc.zs").write_bytes(nintendo.zstd_compress(jp))
        (rf / "Font" / "Main.bffnt").write_bytes(bffnt.new_font())
        self.before = {p: p.read_bytes() for p in rf.rglob("*") if p.is_file()}

    def tearDown(self):
        self.tmp.cleanup()

    def test_detect_and_collect(self):
        m, extra = engines.detect(self.root)
        self.assertIs(m, switch)
        self.assertEqual(extra["title_id"], "0100ABCD12345000")
        self.assertEqual(set(switch.collect(self.root)), {"Start Game", "Hello {E:0.3:0400ff00}friend{F:0.3}"})

    @unittest.skipUnless(FONT.is_file(), "Changa font missing")
    def test_resource_table_grows_with_the_font(self):
        rf = self.root / "romfs"
        (rf / "System" / "Resource").mkdir(parents=True)
        font_size = len(bffnt.new_font())
        table = restbl.new_table({"Font/Main.bffnt": font_size + 256, "Message/USen.szs": 99999})
        (rf / "System" / "Resource" / "ResourceSizeTable.Product.100.rsizetable.zs").write_bytes(nintendo.zstd_compress(table))

        class Tr:
            def translate_all(self, texts, *a):
                return {t: "(نص تجريبي)" for t in texts}
        with tempfile.TemporaryDirectory() as appdata, mock.patch.dict(os.environ, {"APPDATA": appdata}):
            switch.run(self.root, engines.Ctx(Tr(), "full", log=lambda *_: None, font=FONT))
        mod = self.root / switch.MOD_DIR / "romfs"
        new_font = (mod / "Font" / "Main.bffnt").read_bytes()
        t = restbl.Table(nintendo.zstd_decompress((mod / "System" / "Resource" / "ResourceSizeTable.Product.100.rsizetable.zs").read_bytes()))
        self.assertGreaterEqual(t.get("Font/Main.bffnt"), len(new_font) + 256)
        self.assertEqual(t.get("Message/USen.szs"), 99999)  # the texts got smaller: unchanged

    @unittest.skipUnless(FONT.is_file(), "Changa font missing")
    def test_run_makes_a_mod_and_remove_deletes_it(self):
        class Tr:
            def translate_all(self, texts, *a):
                return {t: "(نص تجريبي)" for t in texts}

        ctx = engines.Ctx(Tr(), "full", log=lambda *_: None, font=FONT)
        with tempfile.TemporaryDirectory() as appdata:
            (Path(appdata) / "Ryujinx").mkdir()
            with mock.patch.dict(os.environ, {"APPDATA": appdata}):
                n = switch.run(self.root, ctx)
                self.assertEqual(n, 2)
                mod = self.root / switch.MOD_DIR / "romfs"
                arc = nintendo.Sarc(nintendo.yaz0_decompress((mod / "Message" / "USen.szs").read_bytes()))
                texts = msbt.Msbt(arc.files["Menu.msbt"]).texts
                self.assertEqual(texts[0], arabic.prepare("(نص تجريبي)", "full"))
                self.assertEqual(texts[1], "{E:1.0:}")  # a code-only line is left as it was
                self.assertFalse((mod / "Message" / "JPja.sarc.zs").exists())
                self.assertIn(0xFE8D, bffnt.BffntFont((mod / "Font" / "Main.bffnt").read_bytes()).mapping())
                emu = Path(appdata) / "Ryujinx" / "mods" / "contents" / "0100abcd12345000" / switch.MOD_NAME / "romfs"
                self.assertTrue((emu / "Message" / "USen.szs").is_file())
                # the romfs itself is untouched
                self.assertEqual({p: p.read_bytes() for p in self.before}, self.before)
                self.assertEqual(switch.added_paths(self.root), [self.root / switch.MOD_DIR])
                switch.remove(self.root, log=lambda *_: None)
                self.assertFalse((self.root / switch.MOD_DIR).exists())
                self.assertFalse(emu.exists())


if __name__ == "__main__":
    unittest.main()
