"""3DS, Wii U, Wii/GameCube and DS games, on small made-up files of each console's formats."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from muarrib.adapters import engines, n3ds, nds, switch, wii, wiiu  # noqa: E402
from muarrib.core import arabic, bfttf, bmg, bps, ctrfont, msbt, nds as ndsrom, nftr, nintendo, ninwalk  # noqa: E402

FONT = Path(__file__).resolve().parents[1] / "fonts" / "Changa_Bold.ttf"
AR = "(نص تجريبي)"


class Tr:
    def translate_all(self, texts, *a):
        return {t: AR for t in texts}


def ctx():
    return engines.Ctx(Tr(), "full", log=lambda *_: None, font=FONT)


class Formats(unittest.TestCase):
    def test_lz10(self):
        data = b"message text " * 200 + bytes(range(200))
        self.assertEqual(nintendo.lz_decompress(nintendo.lz10_compress(data)), data)

    def test_archives_round_trip(self):
        u = nintendo.U8(nintendo.new_u8({"a.bmg": b"x" * 5, "msg/b.bmg": b"yy"}))
        u.files["msg/b.bmg"] = b"changed"
        self.assertEqual(nintendo.U8(u.build()).files, {"a.bmg": b"x" * 5, "msg/b.bmg": b"changed"})
        r = nintendo.Rarc(nintendo.new_rarc({"a.bmg": b"hello", "b.bin": b"q" * 40}))
        r.files["0:a.bmg"] = b"NEW" * 20
        self.assertEqual(nintendo.Rarc(r.build()).files, {"0:a.bmg": b"NEW" * 20, "1:b.bin": b"q" * 40})
        n = nintendo.Narc(nintendo.new_narc([b"one", b"two"]))
        n.files["1"] = b"x" * 9
        self.assertEqual(nintendo.Narc(n.build()).files, {"0": b"one", "1": b"x" * 9})

    def test_bmg_both_byte_orders(self):
        for big in (True, False):
            data = bmg.new_bmg(["", "Hello {B:06ff0000}there", "Bye"], big)
            b = bmg.Bmg(data)
            self.assertEqual(b.texts, ["", "Hello {B:06ff0000}there", "Bye"])
            self.assertEqual(b.build(), data)
            b.texts[2] = "وداعا"
            self.assertEqual(bmg.Bmg(b.build()).texts[2], "وداعا")
        self.assertFalse(bmg.Bmg(bmg.new_bmg(["abc"], True, 1)).writable)  # 1-byte: no room for Arabic

    def test_bps(self):
        src = bytes(range(256)) * 40
        dst = bytearray(src)
        dst[100:120] = b"A" * 20
        dst += b"tail" * 50
        p = bps.make(src, bytes(dst))
        self.assertLess(len(p), 400)
        self.assertEqual(bps.apply(src, p), bytes(dst))

    def test_nds_rom(self):
        rom = ndsrom.Rom(ndsrom.new_rom({"a.bin": b"A" * 10, "msg/m.bmg": b"hello", "msg/z.bin": b"z" * 600}))
        out = ndsrom.Rom(rom.build({"msg/m.bmg": b"H" * 20, "a.bin": b"B" * 5000}))
        self.assertEqual((out.read("msg/m.bmg"), out.read("a.bin"), out.read("msg/z.bin")), (b"H" * 20, b"B" * 5000, b"z" * 600))
        self.assertEqual(int.from_bytes(out.data[0x15E:0x160], "little"), ndsrom.crc16(bytes(out.data[:0x15E])))

    @unittest.skipUnless(FONT.is_file(), "Changa font missing")
    def test_nftr_gets_arabic(self):
        f = nftr.Nftr(nftr.add_arabic(nftr.new_font(), FONT, log=lambda *_: None))
        m = f.mapping()
        self.assertIn(0x41, m)
        self.assertIn(0xFEFB, m)
        self.assertEqual(f.n_glyphs, len(m))


class ClassicFonts(unittest.TestCase):
    def test_sheet_formats_round_trip(self):
        img = (np.arange(64 * 64).reshape(64, 64) * 7 % 256).astype(np.uint8)
        for wii_, table in ((True, ctrfont.GX), (False, ctrfont.CTR)):
            for fmt, (bpp, ch) in table.items():
                back = ctrfont.decode(ctrfont.encode(img, wii_, bpp, ch), 64, 64, wii_, bpp, ch)
                self.assertLessEqual(int(np.abs(back.astype(int) - img.astype(int)).max()), 17, (wii_, fmt))

    def test_upside_down_sheets_are_noticed(self):
        f = ctrfont.Font(ctrfont.new_font(False, 0xB))
        self.assertFalse(f.upside_down())
        img = ctrfont.decode(f.sheets[0], 64, 64, False, f.bpp, f.chans)
        f.sheets[0] = ctrfont.encode(img[::-1].copy(), False, f.bpp, f.chans)
        self.assertTrue(f.upside_down())

    @unittest.skipUnless(FONT.is_file(), "Changa font missing")
    def test_letters_added_on_new_sheets(self):
        for wii_, fmt in ((True, 0), (True, 2), (False, 0xB), (False, 9)):
            d = ctrfont.new_font(wii_, fmt)
            before = ctrfont.Font(d)
            out = ctrfont.Font(ctrfont.add_arabic(d, FONT, log=lambda *_: None))
            m = out.mapping()
            self.assertIn(0x41, m)
            self.assertIn(0xFEFB, m)
            self.assertEqual(out.sheets[0], before.sheets[0])  # the game's own sheet is untouched
            i = m[0xFE8D]
            sheet, k = divmod(i, out.cols * out.rows)
            img = ctrfont.decode(out.sheets[sheet], out.sheet_w, out.sheet_h, wii_, out.bpp, out.chans)
            r, c = divmod(k, out.cols)
            self.assertGreater(img[r * (out.cell_h + 1):(r + 1) * (out.cell_h + 1), c * (out.cell_w + 1):(c + 1) * (out.cell_w + 1)].max(), 100)


class ScrambledFonts(unittest.TestCase):
    def test_any_key_round_trip(self):
        for key in (0x49621806, 0xA6018502):
            data = bfttf.encode(b"OTTO" + bytes(range(37)), key)
            self.assertEqual(bfttf.key_of(data), key)
            self.assertEqual(bfttf.decode(data), (b"OTTO" + bytes(range(37)), key))

    @unittest.skipUnless(FONT.is_file(), "Changa font missing")
    def test_fit_only_for_the_fonts_the_user_chose(self):
        import io
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools.ttLib import TTFont
        from muarrib.core import display
        arial = Path("C:/Windows/Fonts/arial.ttf")
        if not arial.is_file():
            self.skipTest("no Latin font to stand for the game's")
        data = bfttf.encode(arial.read_bytes(), 0xA6018502)

        def lowest(blob):
            f = TTFont(io.BytesIO(bfttf.decode(blob)[0]))
            gs, cm = f.getGlyphSet(), f.getBestCmap()
            pen = BoundsPen(gs)
            gs[cm[0xFEF2]].draw(pen)
            g = BoundsPen(gs)
            gs[cm[ord("g")]].draw(g)
            return pen.bounds[1], g.bounds[1]
        try:
            display.set_current({})
            yeh, g = lowest(bfttf.add_arabic(data, FONT, log=lambda *_: None, name="Title.bfotf"))
            self.assertLess(yeh, g)  # as designed: the yeh's dots below the Latin letters
            display.set_current({"font_fit": ["title.bfotf"]})
            yeh, g = lowest(bfttf.add_arabic(data, FONT, log=lambda *_: None, name="Title.bfotf"))
            self.assertGreaterEqual(yeh, g - 12)  # fitted: no lower than the font's own g (rounding: a few units of 2048)
        finally:
            display.set_current({})

    @unittest.skipUnless(FONT.is_file(), "Changa font missing")
    def test_letters_merged_and_found_in_archives(self):
        import io
        from fontTools.ttLib import TTFont
        from fontTools import subset
        latin = TTFont(str(FONT))
        s = subset.Subsetter()
        s.populate(unicodes=range(0x20, 0x7F))
        s.subset(latin)
        buf = io.BytesIO()
        latin.save(buf)
        game_font = bfttf.encode(buf.getvalue(), 0xA6018502)  # a small font that draws letters is a text font
        arc = nintendo.zstd_compress(nintendo.new_sarc({"scft/Main.bfotf": game_font, "fcpx/Normal_00.bfcpx": b"FCPX"}))
        items = []
        ninwalk.walk(arc, ("Font/Font.bfarc.zs",), ninwalk.Dicts(None), items)
        self.assertEqual([(k, c[-1]) for k, c, _d in items], [("bfttf", "scft/Main.bfotf")])
        changes = {}
        self.assertEqual(ninwalk.add_font_letters(items, FONT, set(), 1.0, changes, lambda *_: None), 1)
        new = changes["Font/Font.bfarc.zs"][("scft/Main.bfotf",)]
        font, key = bfttf.decode(new)
        self.assertEqual(key, 0xA6018502)
        merged = TTFont(io.BytesIO(font))
        cmap = merged.getBestCmap()
        self.assertIn(0xFE8D, cmap)
        self.assertIn(0x41, cmap)
        # no composite glyphs: the final yeh keeps its dots in every text style
        self.assertFalse(merged["glyf"][cmap[0xFEF2]].isComposite())
        self.assertFalse(any(merged["glyf"][g].isComposite() for g in merged.getGlyphOrder()))


@unittest.skipUnless(FONT.is_file(), "Changa font missing")
class Consoles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.appdata = self.d / "appdata"
        self.appdata.mkdir()
        self.env = mock.patch.dict(os.environ, {"APPDATA": str(self.appdata)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_3ds(self):
        root = self.d / "Game [0004000000ABCD00]"
        rf = root / "romfs" / "Message"
        rf.mkdir(parents=True)
        (root / "exefs").mkdir()
        (root / "exefs" / "code.bin").write_bytes(b"\0")
        (rf / "EU_English.sarc").write_bytes(nintendo.new_sarc({"m.msbt": msbt.new_msbt([("a", "Play")])}))
        (rf / "EU_French.sarc").write_bytes(nintendo.new_sarc({"m.msbt": msbt.new_msbt([("a", "Jouer")])}))
        (root / "romfs" / "Font").mkdir()
        (root / "romfs" / "Font" / "main.bcfnt").write_bytes(ctrfont.new_font(False, 0xB))
        (self.appdata / "Azahar").mkdir()
        m, _extra = engines.detect(root)
        self.assertIs(m, n3ds)
        self.assertEqual(n3ds.collect(root), ["Play"])
        self.assertEqual(n3ds.run(root, ctx()), 1)
        emu = self.appdata / "Azahar" / "load" / "mods" / "0004000000ABCD00" / "romfs" / "Message" / "EU_English.sarc"
        self.assertTrue(emu.is_file())
        font = root / "muarrib_mod" / "romfs" / "Font" / "main.bcfnt"
        self.assertIn(0xFE8D, ctrfont.Font(font.read_bytes()).mapping())
        n3ds.remove(root, log=lambda *_: None)
        self.assertFalse(emu.exists())
        self.assertTrue((self.appdata / "Azahar" / "load").is_dir())  # the emulator's own folders stay

    def test_wiiu_graphic_pack(self):
        root = self.d / "WiiUGame"
        for sub in ("code", "meta", "content/Message"):
            (root / sub).mkdir(parents=True)
        (root / "meta" / "meta.xml").write_text('<menu><title_id type="hexBinary" length="8">0005000010101C00</title_id></menu>',
                                                encoding="utf-8")
        data = nintendo.yaz0_compress(nintendo.new_sarc({"a.msbt": msbt.new_msbt([("x", "Start")], little_endian=False)},
                                                         little_endian=False))
        (root / "content" / "Message" / "USen.szs").write_bytes(data)
        m, extra = engines.detect(root)
        self.assertIs(m, wiiu)
        self.assertEqual(extra["title_id"], "0005000010101C00")
        self.assertEqual(wiiu.run(root, ctx()), 1)
        out = root / "muarrib_mod"
        self.assertIn("titleIds = 0005000010101C00", (out / "rules.txt").read_text(encoding="utf-8"))
        sarc = nintendo.Sarc(nintendo.yaz0_decompress((out / "content" / "Message" / "USen.szs").read_bytes()))
        self.assertEqual(msbt.Msbt(sarc.files["a.msbt"]).texts, [arabic.prepare(AR, "full")])

    def test_wii_disc_in_place(self):
        root = self.d / "WiiGame"
        (root / "sys").mkdir(parents=True)
        (root / "sys" / "main.dol").write_bytes(b"\0" * 32)
        (root / "sys" / "boot.bin").write_bytes(b"RMGE01" + b"\0" * 26)
        (root / "files" / "US" / "message").mkdir(parents=True)
        arc = root / "files" / "US" / "message" / "message.arc"
        original = nintendo.new_u8({"msg/menu.bmg": bmg.new_bmg(["", "Save", "Load"])})
        arc.write_bytes(original)
        (root / "files" / "font.brfnt").write_bytes(ctrfont.new_font(True, 2))
        m, extra = engines.detect(root)
        self.assertIs(m, wii)
        self.assertEqual(extra["game_id"], "RMGE01")
        self.assertEqual(wii.run(root, ctx()), 2)
        self.assertEqual(wii.run(root, ctx()), 2)  # again: from the original, not over the Arabic
        texts = bmg.Bmg(nintendo.U8(arc.read_bytes()).files["msg/menu.bmg"]).texts
        self.assertEqual(texts, ["", arabic.prepare(AR, "full"), arabic.prepare(AR, "full")])
        self.assertIn(0xFE8D, ctrfont.Font((root / "files" / "font.brfnt").read_bytes()).mapping())
        wii.remove(root, log=lambda *_: None)
        self.assertEqual(arc.read_bytes(), original)
        self.assertNotIn(0xFE8D, ctrfont.Font((root / "files" / "font.brfnt").read_bytes()).mapping())

    def test_switch_nsp_folder_uses_the_emulators_dump(self):
        root = self.d / "Zelda"
        root.mkdir()
        (root / "Game [0100F2C0115B6000][v0].nsp").write_bytes(b"PFS0")
        (root / "Update.0100F2C0115B6800.v393216.nsp").write_bytes(b"PFS0")
        m, extra = engines.detect(root)
        self.assertIs(m, switch)
        self.assertTrue(extra["needs_dump"])
        with self.assertRaises(RuntimeError) as e:
            switch.collect(root)
        self.assertIn("Dump RomFS", str(e.exception))
        dump = self.appdata / "yuzu" / "dump" / "0100F2C0115B6000" / "romfs" / "Mals"
        dump.mkdir(parents=True)
        (dump / "USen.Product.sarc.zs").write_bytes(nintendo.zstd_compress(
            nintendo.new_sarc({"a.msbt": msbt.new_msbt([("x", "Link")])})))
        self.assertEqual(switch.collect(root), ["Link"])
        self.assertEqual(switch.run(root, ctx()), 1)
        mod = self.appdata / "yuzu" / "load" / "0100F2C0115B6000" / switch.MOD_NAME / "romfs" / "Mals" / "USen.Product.sarc.zs"
        self.assertTrue(mod.is_file())
        self.assertTrue((root / "muarrib_mod" / "romfs" / "Mals" / "USen.Product.sarc.zs").is_file())

    def test_nds_copy_and_patch(self):
        root = self.d / "DSGame"
        root.mkdir()
        narc = nintendo.lz10_compress(nintendo.new_narc([bmg.new_bmg(["", "Attack"], big_endian=False)]))
        rom_bytes = ndsrom.new_rom({"msg/battle.narc": narc, "font/main.NFTR": nftr.new_font(), "x.bin": b"x" * 100})
        (root / "game.nds").write_bytes(rom_bytes)
        m, _extra = engines.detect(root)
        self.assertIs(m, nds)
        self.assertEqual(nds.collect(root), ["Attack"])
        self.assertEqual(nds.run(root, ctx()), 1)
        self.assertEqual((root / "game.nds").read_bytes(), rom_bytes)  # the player's ROM is untouched
        out = ndsrom.Rom((root / "game (Arabic).nds").read_bytes())
        n = nintendo.Narc(nintendo.lz_decompress(out.read("msg/battle.narc")))
        self.assertEqual(bmg.Bmg(n.files["0"]).texts, ["", arabic.prepare(AR, "full")])
        self.assertIn(0xFE8D, nftr.Nftr(out.read("font/main.NFTR")).mapping())
        patch = (root / "game (Arabic).bps").read_bytes()
        self.assertEqual(bps.apply(rom_bytes, patch), bytes(out.data))
        self.assertEqual(nds.added_paths(root), [root / "game (Arabic).bps"])  # never the whole game
        nds.remove(root, log=lambda *_: None)
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["game.nds"])


if __name__ == "__main__":
    unittest.main()
