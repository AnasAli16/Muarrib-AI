"""PlayStation disc images: ISO 9660 (2048 and raw 2352 sectors with EDC/ECC), CSO, and the disc
engine (an Arabic copy beside the image, a patch from the changed ranges)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import disc, engines  # noqa: E402
from muarrib.core import arabic, bps, cso, iso9660  # noqa: E402

CNF_PS2 = b"BOOT2 = cdrom0:\\SLUS_123.45;1\r\nVER = 1.00\r\n"
CNF_PS1 = b"BOOT = cdrom:\\SLUS_007.07;1\r\nTCB = 4\r\n"
TEXT = b'{"title": "Start Game", "items": ["Sword"]}'


class Tr:
    def translate_all(self, texts, *a):
        return {t: "(نص تجريبي)" for t in texts}


class Formats(unittest.TestCase):
    def test_raw_sector_ecc_round_trip(self):
        sec = iso9660.new_raw_header(1234, 2)
        sec[24:24 + 2048] = bytes(range(256)) * 8
        iso9660.fix_sector(sec)
        before = bytes(sec)
        iso9660.fix_sector(sec)
        self.assertEqual(bytes(sec), before)
        self.assertNotEqual(before[0x818:0x81C], b"\0\0\0\0")  # EDC written

    def test_read_and_write_both_sector_sizes(self):
        for raw in (False, True):
            with tempfile.TemporaryDirectory() as d:
                src = Path(d) / "game.bin"
                src.write_bytes(iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "DATA.JSON": TEXT, "BIG.DAT": b"x" * 5000}, raw))
                im = iso9660.Image(src)
                self.assertEqual(im.raw, raw)
                self.assertEqual(im.read("DATA.JSON"), TEXT)
                out = Path(d) / "out.bin"
                out.write_bytes(src.read_bytes())
                bigger = b"y" * 9000  # no longer fits its 3 sectors: goes after the end
                changed = iso9660.write_changes(im, out, {"DATA.JSON": b'{"t": 1}', "BIG.DAT": bigger}, log=lambda *_: None)
                im.close()
                im2 = iso9660.Image(out)
                self.assertEqual((im2.read("DATA.JSON"), im2.read("BIG.DAT"), im2.read("SYSTEM.CNF")), (b'{"t": 1}', bigger, CNF_PS1))
                self.assertGreater(im2.volume_size, 24)
                if raw:  # every written sector carries a correct EDC/ECC
                    with open(out, "rb") as f:
                        for off, n in changed:
                            for s in range(off, off + n, 2352):
                                f.seek(s)
                                sec = bytearray(f.read(2352))
                                good = bytes(sec)
                                iso9660.fix_sector(sec)
                                self.assertEqual(bytes(sec), good)
                patch = bps.make_from_ranges(src, out, changed)
                self.assertEqual(bps.apply(src.read_bytes(), patch), out.read_bytes())
                im2.close()

    def test_cso_to_iso(self):
        image = iso9660.new_image({"PSP_GAME/X": b"a"}) if False else iso9660.new_image({"UMD_DATA.BIN": b"umd" * 100})
        with tempfile.TemporaryDirectory() as d:
            c = Path(d) / "g.cso"
            c.write_bytes(cso.from_iso(image))
            self.assertTrue(cso.is_cso(c))
            cso.to_iso(c, Path(d) / "g.iso")
            self.assertEqual((Path(d) / "g.iso").read_bytes(), image)


class Engine(unittest.TestCase):
    def test_ps2_text_files_into_an_arabic_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            root.mkdir()
            img = root / "game.iso"
            original = iso9660.new_image({"SYSTEM.CNF": CNF_PS2, "MENU.JSON": TEXT, "PAD.BIN": b"\0" * 3000})
            img.write_bytes(original)
            m, extra = engines.detect(root)
            self.assertIs(m, disc)
            self.assertEqual(extra["platform"], "PS2")
            self.assertEqual(sorted(disc.collect(root)), ["Start Game", "Sword"])
            self.assertEqual(disc.run(root, engines.Ctx(Tr(), "full", log=lambda *_: None)), 1)
            self.assertEqual(img.read_bytes(), original)  # the player's image is untouched
            out = root / "game (Arabic).iso"
            im = iso9660.Image(out)
            self.assertIn(arabic.prepare("(نص تجريبي)", "full"), im.read("MENU.JSON").decode("utf-8"))
            im.close()
            patch = (root / "game (Arabic).bps").read_bytes()
            self.assertEqual(bps.apply(original, patch), out.read_bytes())
            self.assertEqual(disc.added_paths(root), [root / "game (Arabic).bps"])  # never the game
            disc.remove(root, log=lambda *_: None)
            self.assertEqual([p.name for p in root.iterdir()], ["game.iso"])

    def test_ps1_bin_with_cue_and_archives_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            img = root / "Game (USA).bin"
            img.write_bytes(iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "SILENT": b"\x01" * 4000}, raw=True) + b"\0" * (1 << 20))
            (root / "Game (USA).cue").write_text('FILE "Game (USA).bin" BINARY\n  TRACK 01 MODE2/2352\n', encoding="utf-8")
            m, extra = engines.detect(root)
            self.assertIs(m, disc)
            self.assertEqual(extra["platform"], "PS1")
            with self.assertRaises(RuntimeError) as e:  # its texts are in the game's own archive: said, not silent
                disc.collect(root)
            self.assertIn("SILENT", str(e.exception))


if __name__ == "__main__":
    unittest.main()
