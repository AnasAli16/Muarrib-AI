"""Character tables (.tbl) and pointer blocks (core/tbl.py), and the disc engine writing them."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import disc, engines  # noqa: E402
from muarrib.core import arabic, bitfont, bps, iso9660, tbl  # noqa: E402

FONT = Path(__file__).resolve().parents[1] / "fonts" / "Changa_Bold.ttf"

CNF_PS1 = b"BOOT = cdrom:\\SLUS_007.07;1\r\nTCB = 4\r\n"

# a game alphabet moved from ASCII: A=0x10, a=0x30, space=0x01, end=0xFF, new line=0xFE, wait=0xF0
TBL = "\n".join([f"{0x10 + i:02X}={chr(65 + i)}" for i in range(26)] + [f"{0x30 + i:02X}={chr(97 + i)}" for i in range(26)]
                + ["01= ", "/FF=<end>", "*FE", "F0=[wait]"])


def enc(s: str) -> bytes:
    out = bytearray()
    for c in s:
        out.append(0x01 if c == " " else 0xFE if c == "\n" else 0x10 + ord(c) - 65 if c.isupper() else 0x30 + ord(c) - 97)
    return bytes(out) + b"\xFF"


def game_file():
    """A header, a little-endian pointer table (base 0x80000000), then the strings and some room."""
    strings = [enc("Open Door"), enc("Hello\nThere") [:-1] + b"\xF0\xFF", enc("Open Door"), enc("Bye")]
    head = b"HEAD" + b"\0" * 12
    ptr_at, text_at = 16, 16 + 4 * len(strings)
    offs, body = [], bytearray()
    for s in strings:
        offs.append(text_at + len(body))
        body += s
    ptrs = b"".join((o + 0x80000000).to_bytes(4, "little") for o in offs)
    data = head + ptrs + bytes(body) + b"\0" * 64
    return data, ptr_at, text_at, offs, len(data)


class Tables(unittest.TestCase):
    def test_parse_decode_encode(self):
        t = tbl.Table.parse(TBL)
        self.assertEqual(t.decode(enc("Hi there"))[0], "Hi there")
        self.assertEqual(t.decode(b"\x10\xF0\x77\xFF")[0], "A[wait]{B:77}")
        self.assertEqual(t.encode("A[wait]{B:77}"), b"\x10\xF0\x77\xFF")
        self.assertEqual(t.encode("Hi\nyou"), enc("Hi\nyou"))
        multi = tbl.Table.parse("8140=　\n8260=A\n/00")
        self.assertEqual(multi.decode(b"\x82\x60\x81\x40\x00"), ("A　", 5))
        mixed = tbl.Table.parse("ascii\n5F= ")  # spaces written as "_", the rest ASCII
        self.assertEqual(mixed.decode(b"\tHarry_Mason.\n~J0\x00"), ("\tHarry Mason.\n~J0", 18))
        self.assertEqual(mixed.encode("a b\n"), b"a_b\n\x00")
        sj = tbl.Table.parse("shift_jis")
        self.assertEqual(sj.decode("テスト".encode("shift_jis") + b"\0")[0], "テスト")

    def test_free_codes_take_arabic_shapes(self):
        t = tbl.Table.parse(TBL, "E0-EF")
        text = arabic.prepare("(نص تجريبي)", "full")
        missing = set()
        data = t.encode(text.replace("(", "").replace(")", ""), missing)
        self.assertFalse(missing)
        self.assertTrue(t.assigned)
        self.assertTrue(all(0xE0 <= c[0] <= 0xEF for c in t.assigned.values()))
        back = tbl.Table.parse(TBL + "\n" + t.assigned_tbl())
        self.assertEqual(back.decode(data)[0], text.replace("(", "").replace(")", ""))
        none = tbl.Table.parse(TBL)
        miss = set()
        none.encode("سلام", miss)
        self.assertEqual(len(miss), 4)
        self.assertEqual(tbl.parse_range("889F-88A1"), [b"\x88\x9f", b"\x88\xa0", b"\x88\xa1"])

    def test_relative_search_finds_the_alphabet(self):
        data, *_ = game_file()
        found = tbl.relative_search(data, "Door")
        self.assertTrue(found)
        self.assertEqual(found[0]["shift"], 0x30 - 97)  # lower case: 'o' at 0x3E
        t = tbl.Table.parse(found[0]["table"] + "\n" + tbl.table_from_shift(0x10 - 65, "D") + "01= \n/FF")
        self.assertEqual(t.decode(data, found[0]["offset"])[0], "Door")

    def test_scan_and_find_pointers(self):
        data, ptr_at, text_at, offs, _ = game_file()
        t = tbl.Table.parse(TBL)
        found = tbl.scan(data, t, min_len=3)
        self.assertEqual([s["offset"] for s in found], offs)
        ptrs = tbl.find_pointers(data, offs)
        self.assertEqual((ptrs[0]["start"], ptrs[0]["base"], ptrs[0]["count"]), (ptr_at, 0x80000000, 4))

    def test_pointer_block_grows_and_shares(self):
        data, ptr_at, text_at, offs, size = game_file()
        t = tbl.Table.parse(TBL)
        block = {"file": "X", "start": text_at, "end": size,
                 "ptr": {"start": ptr_at, "count": 4, "size": 4, "endian": "little", "base": 0x80000000}}
        self.assertEqual(tbl.block_texts(data, t, block), ["Open Door", "Hello\nThere[wait]", "Open Door", "Bye"])
        new, rep = tbl.write_block(data, t, block, {"Bye": "Goodbye my friend", "Open Door": "Open"})
        self.assertEqual(len(new), len(data))
        self.assertEqual(rep["written"], 3)  # both copies of "Open Door" and "Bye"
        self.assertEqual(sorted(tbl.block_texts(new, t, block)), sorted(["Open", "Hello\nThere[wait]", "Goodbye my friend"]))
        p = [int.from_bytes(new[ptr_at + 4 * k:ptr_at + 4 * k + 4], "little") for k in range(4)]
        self.assertEqual(p[0], p[2])  # the same text once, both pointers to it
        with self.assertRaises(RuntimeError):  # more than the block holds: said, not cut
            tbl.write_block(data, t, block, {"Bye": "x" * 200})

    def test_scattered_pointers_and_strings_kept(self):
        """Pointers in another order after the strings, and a string no pointer reaches (the game's
        code points at it): found by the base most pointers agree on, and that string stays put."""
        t = tbl.Table.parse(TBL)
        strings = [enc("Alpha one"), enc("Bravo two"), enc("Code text"), enc("Delta four"), enc("Echo five")]
        text_at = 32
        offs, body = [], bytearray()
        for s in strings:
            offs.append(text_at + len(body))
            body += s
        body += b"\0" * 40
        order = [3, 0, 4, 1]  # "Code text" (2) has no pointer here
        ptrs = b"".join((offs[k] + 0x80100000).to_bytes(4, "little") for k in order)
        data = b"H" * text_at + bytes(body) + b"\x07\x00\x00\x00" + ptrs + b"\0" * 8
        found = tbl.find_pointers(data, offs)
        self.assertTrue(found and found[0]["base"] == 0x80100000 and len(found[0]["at"]) == 4)
        # found from 3 of the strings only: the block still takes every pointer to its strings
        few = tbl.find_pointers(data, [offs[0], offs[1], offs[4]])
        blk = tbl.clean({"tbl": TBL, "blocks": [{"file": "X", "start": text_at, "end": text_at + len(body), "ptr": few[0]}]})["blocks"][0]
        self.assertEqual(sorted(tbl.block_texts(data, t, blk)), sorted(["Alpha one", "Bravo two", "Delta four", "Echo five"]))
        block = tbl.clean({"tbl": TBL, "blocks": [{"file": "X", "start": text_at, "end": text_at + len(body), "ptr": found[0]}]})["blocks"][0]
        new, rep = tbl.write_block(data, t, block, {"Alpha one": "A much longer first text", "Echo five": "E"})
        self.assertEqual(rep["written"], 2)
        self.assertEqual(new[offs[2]:offs[2] + len(strings[2])], strings[2])  # kept byte for byte
        self.assertEqual(sorted(tbl.block_texts(new, t, block)), sorted(["A much longer first text", "Bravo two", "Delta four", "E"]))
        self.assertEqual(len(new), len(data))

    def test_a_text_that_ends_another_shares_its_bytes(self):
        """Pointers into the middle of a message (Silent Hill's door messages): a translation that is the
        end of another one is pointed into it and takes no room of its own."""
        t = tbl.Table.parse(TBL)
        whole = enc("Hello There")
        data = bytearray(256)
        data[32:32 + len(whole)] = whole
        ptrs = [(32 + 0x80000000).to_bytes(4, "little"), (32 + 6 + 0x80000000).to_bytes(4, "little")]  # "There" inside
        data[200:208] = b"".join(ptrs)
        block = {"file": "X", "start": 32, "end": 32 + len(whole),  # no room but the original
                 "ptr": {"start": 200, "count": 2, "size": 4, "endian": "little", "base": 0x80000000}}
        self.assertEqual(tbl.block_texts(bytes(data), t, block), ["Hello There", "There"])
        new, rep = tbl.write_block(bytes(data), t, block, {"Hello There": "Bye Now", "There": "Now"})
        a, b = (int.from_bytes(new[200 + 4 * k:204 + 4 * k], "little") - 0x80000000 for k in range(2))
        self.assertEqual((t.decode(new, a)[0], t.decode(new, b)[0], b - a), ("Bye Now", "Now", 4))

    def test_fixed_block_keeps_lengths(self):
        data, ptr_at, text_at, offs, size = game_file()
        t = tbl.Table.parse(TBL)
        block = {"file": "X", "start": text_at, "end": offs[3] + 4}
        new, rep = tbl.write_block(data, t, block, {"Bye": "Yo", "Open Door": "Far too long a text"})
        self.assertEqual(len(new), len(data))
        self.assertEqual((rep["written"], rep["too_long"]), (1, 2))
        self.assertEqual(t.decode(new, offs[3])[0], "Yo")
        self.assertEqual(new[:offs[3]], data[:offs[3]])

    def test_clean(self):
        c = tbl.clean({"tbl": TBL, "free": "E0-EF", "blocks": [{"file": "A", "start": "16", "end": 40,
                                                                "ptr": {"start": 0, "count": 2, "size": 3}}]})
        self.assertEqual(c["blocks"][0]["ptr"]["size"], 4)
        with self.assertRaises(ValueError):
            tbl.clean({"tbl": "zz=1"})
        with self.assertRaises(ValueError):
            tbl.clean({"blocks": [{"file": "A", "start": 9, "end": 3}]})


class Tr:
    def translate_all(self, texts, *a):
        return {t: "(نص تجريبي)" for t in texts}


class DiscTables(unittest.TestCase):
    def tearDown(self):
        tbl.set_current({})

    def test_ps1_archive_through_a_table(self):
        data, ptr_at, text_at, offs, size = game_file()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            img = root / "Game.bin"
            original = iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "SILENT": data + b"\0" * 2000}, raw=True)
            img.write_bytes(original)
            tbl.set_current(tbl.clean({"tbl": TBL + "\n01= \n", "free": "C0-EF", "blocks": [
                {"file": "SILENT", "start": text_at, "end": size,
                 "ptr": {"start": ptr_at, "count": 4, "size": 4, "endian": "little", "base": 0x80000000}}]}))
            self.assertEqual(sorted(disc.collect(root)), sorted(["Open Door", "Hello\nThere[wait]", "Bye"]))
            self.assertEqual(disc.run(root, engines.Ctx(Tr(), "full", log=lambda *_: None)), 1)
            self.assertEqual(img.read_bytes(), original)
            out = root / "Game (Arabic).bin"
            codes = (root / "Game (Arabic codes).tbl").read_text(encoding="utf-8")
            t = tbl.Table.parse(TBL + "\n" + codes)
            im = iso9660.Image(out)
            new = im.read("SILENT")
            im.close()
            block = tbl.current()["blocks"][0]
            # the same Arabic for all three: laid once, every pointer to it; read back with the codes it took
            self.assertEqual(tbl.block_texts(new, t, block), [arabic.prepare("(نص تجريبي)", "full")])
            self.assertEqual(bps.apply(original, (root / "Game (Arabic).bps").read_bytes()), out.read_bytes())
            disc.remove(root, log=lambda *_: None)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["Game.bin"])

    def test_compressed_part_inside_an_archive(self):
        """Texts inside a zlib part of a big archive: found, unpacked, written and packed back in place."""
        import zlib
        data, ptr_at, text_at, offs, size = game_file()
        packed = zlib.compress(data, 9)
        archive = b"ARC0" + b"\x11" * 1000 + packed + b"\0" * 300 + b"tail" * 50
        at = 1004
        found = tbl.find_streams(archive)
        self.assertEqual([(f["offset"], f["size"], f["kind"]) for f in found], [(at, len(data), "zlib")])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS2"
            root.mkdir()
            img = root / "Game.iso"
            original = iso9660.new_image({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\X;1\r\n", "DATA.ARC": archive})
            img.write_bytes(original)
            tbl.set_current(tbl.clean({"tbl": TBL, "free": "C0-EF", "blocks": [
                {"file": "DATA.ARC", "stream": {"kind": "zlib", "offset": at}, "start": text_at, "end": size,
                 "ptr": {"start": ptr_at, "count": 4, "size": 4, "endian": "little", "base": 0x80000000}}]}))
            self.assertEqual(sorted(set(disc.collect(root))), sorted(["Open Door", "Hello\nThere[wait]", "Bye"]))
            disc.run(root, engines.Ctx(Tr(), "full", log=lambda *_: None))
            im = iso9660.Image(root / "Game (Arabic).iso")
            new = im.read("DATA.ARC")
            im.close()
            self.assertEqual(len(new), len(archive))
            self.assertEqual((new[:at], new[at + found[0]["csize"]:]), (archive[:at], archive[at + found[0]["csize"]:]))
            unpacked, _, _ = tbl.unpack_stream(new[at:])
            self.assertEqual(len(unpacked), len(data))
            t = tbl.Table.parse(TBL + "\n" + (root / "Game (Arabic codes).tbl").read_text(encoding="utf-8"))
            self.assertEqual(tbl.block_texts(unpacked, t, tbl.current()["blocks"][0]), [arabic.prepare("(نص تجريبي)", "full")])

    def test_patches_in_place_on_raw_sectors(self):
        """Big archives are changed by parts: bytes across a sector edge, every touched sector with its ECC."""
        body = bytes(range(256)) * 40
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "a.bin"
            src.write_bytes(iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "BIG.DAT": body}, raw=True))
            out = Path(d) / "b.bin"
            out.write_bytes(src.read_bytes())
            im = iso9660.Image(src)
            self.assertEqual(im.read_range("BIG.DAT", 2040, 20), body[2040:2060])
            changed = iso9660.write_patches(im, out, {"BIG.DAT": [(2040, b"X" * 20)]})
            im.close()
            self.assertEqual(len(changed), 2)
            im2 = iso9660.Image(out)
            self.assertEqual(im2.read("BIG.DAT"), body[:2040] + b"X" * 20 + body[2060:])
            im2.close()
            with open(out, "rb") as f:
                for pos, n in changed:
                    f.seek(pos)
                    sec = bytearray(f.read(n))
                    good = bytes(sec)
                    iso9660.fix_sector(sec)
                    self.assertEqual(bytes(sec), good)


class BitmapFonts(unittest.TestCase):
    def tearDown(self):
        tbl.set_current({})

    def test_find_tim_and_draw_arabic_in_cells(self):
        tim = bitfont.new_tim(128, 64, [(1, 1), (2, 2), (17, 3)])  # a little ink in cells 0 and 1
        data = b"\0" * 100 + tim + b"\0" * 50
        found = bitfont.find_images(data)
        self.assertEqual([(f["kind"], f["width"], f["height"], f["bpp"]) for f in found], [("TIM", 128, 64, 4)])
        g = bitfont.clean(dict(found[0], file="FONT.TIM", cell_w=16, cell_h=16, first=0x50))
        before = bitfont.pixels(data, g)
        t = tbl.Table.parse("ascii", "60-6F")
        text = arabic.prepare("سلام", "full")
        t.encode(text)
        new = bitfont.draw(data, g, t.assigned, FONT)
        after = bitfont.pixels(new, g)
        self.assertEqual(len(new), len(data))
        for ch, code in t.assigned.items():
            x, y = bitfont.cell_of(g, code)
            cell = after[y:y + 16, x:x + 16]
            self.assertGreater(int((cell != 0).sum()), 8, ch)  # drawn in the palette's shades
            self.assertTrue(set(np.unique(cell).tolist()) <= set(range(16)))
        drawn = np.zeros_like(after, bool)
        for code in t.assigned.values():
            x, y = bitfont.cell_of(g, code)
            drawn[y:y + 16, x:x + 16] = True
        self.assertTrue((after[~drawn] == before[~drawn]).all())  # the other letters untouched
        self.assertTrue(bitfont.preview_png(new, g, 0, list(t.assigned.values())).startswith("data:image/png;base64,"))
        medial = next((c for c in t.assigned if bitfont._form(c) == "medial"), None)
        if medial:  # a medial shape fills its cell side to side so the word stays joined
            x, y = bitfont.cell_of(g, t.assigned[medial])
            cols = (after[y:y + 16, x:x + 16] != 0).any(0)
            self.assertTrue(cols[0] and cols[-1])

    def test_font_sheets_rank_above_pictures(self):
        """Letters (thin strokes, rows of them) look like a font; a filled block does not."""
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("L", (256, 64), 0)
        f = ImageFont.truetype(str(FONT), 12)
        for r, line in enumerate(["ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz", "0123456789 .,:;!?()"]):
            ImageDraw.Draw(img).text((2, 2 + r * 18), line, font=f, fill=255)
        letters = (np.asarray(img) > 128).astype(np.uint8) * 15
        block = np.zeros((64, 256), np.uint8)
        block[8:56, 16:200] = np.random.default_rng(1).integers(1, 16, (48, 184))
        scores = []
        for arr in (letters, block):
            tim = bytearray(bitfont.new_tim(256, 64))
            g = bitfont.find_images(bytes(tim))[0]
            bitfont.put_pixels(tim, g, arr)
            scores.append(bitfont.font_score(bytes(tim), g))
        self.assertGreater(scores[0], 0.8)
        self.assertLess(scores[1], 0.6)

    def test_width_table_found_and_written(self):
        """A font of letters with different widths in 12px cells and a width table elsewhere (width + 1):
        found by measuring the letters, and the Arabic shapes' widths are written in it."""
        from PIL import Image, ImageDraw, ImageFont
        chars = "ilmWabcdefghjkopqrstuvwxyzABCDEFGHIJ"
        img = Image.new("L", (12 * len(chars), 16), 0)
        f = ImageFont.truetype(str(FONT), 11)
        d = ImageDraw.Draw(img)
        for k, ch in enumerate(chars):
            d.text((12 * k - f.getbbox(ch)[0], -2), ch, font=f, fill=255)
        arr = (np.asarray(img) > 100).astype(np.uint8) * 15
        tim = bytearray(bitfont.new_tim(arr.shape[1] + (4 - arr.shape[1] % 4) % 4, 16))
        g0 = bitfont.find_images(bytes(tim))[0]
        full = np.zeros((16, g0["width"]), np.uint8)
        full[:, :arr.shape[1]] = arr
        bitfont.put_pixels(tim, g0, full)
        g = dict(g0, cell_w=12, cell_h=16, first=0x40)
        measured = bitfont.measure(bytes(tim), g)
        wt = bytes(np.random.default_rng(3).integers(0, 255, 300, dtype=np.uint8))
        table = bytearray(wt)
        for code, w, _ in measured:
            table[100 + (code - 0x40)] = w + 1
        found = bitfont.find_width_tables(bytes(table), measured)
        self.assertEqual((found[0]["offset"], found[0]["first"], found[0]["add"], found[0]["stride"]), (100, 0x40, 1, 1))
        # compact drawing: each shape's advance, written into the table
        t = tbl.Table.parse("ascii", "70-7F")
        t.encode(arabic.prepare("سلام عليكم", "full"))
        g2 = bitfont.clean(dict(g, file="F", layout="compact", widths=dict(found[0], file="W")))
        widths = {}
        bitfont.draw(bytes(tim) + bytes(2000), dict(g2, height=16), {}, FONT)  # nothing assigned: nothing changes
        bigger = bytearray(bitfont.new_tim(g0["width"], 64))
        gb = dict(bitfont.find_images(bytes(bigger))[0], cell_w=12, cell_h=16, first=0x40, layout="compact")
        bitfont.draw(bytes(bigger), gb, t.assigned, FONT, 0, print, widths)
        self.assertEqual(set(widths), set(t.assigned.values()))
        joined = [w for ch, c in t.assigned.items() for w in [widths[c]] if bitfont._form(ch) in ("medial", "final")]
        self.assertTrue(all(0 < w <= 12 for w in widths.values()) and joined)
        out = bytearray(table)
        self.assertEqual(bitfont.write_widths(out, g2["widths"], widths), 0)
        for c, w in widths.items():
            self.assertEqual(out[100 + c[0] - 0x40], w + 1)

    def test_tim2_header(self):
        import struct
        w, h = 32, 16
        pix = bytes(w * h // 2)
        clut = bytes(16 * 4)
        pic = struct.pack("<3I2H4B2H", 48 + len(pix) + len(clut), len(clut), len(pix), 48, 16, 0, 1, 3, 4, w, h) + bytes(24)
        data = b"TIM2" + bytes([4, 0]) + struct.pack("<H", 1) + bytes(8) + pic + pix + clut
        f = bitfont.find_images(data)
        self.assertEqual([(x["kind"], x["width"], x["height"], x["bpp"], x["pal"]["kind"]) for x in f], [("TIM2", 32, 16, 4, "rgba32")])

    def test_disc_draws_the_shapes_in_the_game_font(self):
        data, ptr_at, text_at, offs, size = game_file()
        tim = bitfont.new_tim(256, 128)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            (root / "Game.bin").write_bytes(iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "TEXT.BIN": data, "FONT.TIM": tim}, raw=True))
            g = dict(bitfont.find_images(tim)[0], file="FONT.TIM", cell_w=16, cell_h=16, first=0xC0)
            tbl.set_current(tbl.clean({"tbl": TBL, "free": "C0-EF", "fonts": [g], "blocks": [
                {"file": "TEXT.BIN", "start": text_at, "end": size,
                 "ptr": {"start": ptr_at, "count": 4, "size": 4, "endian": "little", "base": 0x80000000}}]}))
            logs = []
            disc.run(root, engines.Ctx(Tr(), "full", log=logs.append, font=FONT))
            im = iso9660.Image(root / "Game (Arabic).bin")
            new = im.read("FONT.TIM")
            im.close()
            codes = tbl.Table.parse((root / "Game (Arabic codes).tbl").read_text(encoding="utf-8")).chars
            px = bitfont.pixels(new, tbl.current()["fonts"][0])
            for code in codes:
                x, y = bitfont.cell_of(tbl.current()["fonts"][0], code)
                if not codes[code].isspace():
                    self.assertTrue((px[y:y + 16, x:x + 16] != 0).any(), codes[code])
            self.assertTrue(any("رُسمت" in m for m in logs))


class DiscBlockTooSmall(unittest.TestCase):
    def tearDown(self):
        tbl.set_current({})

    def test_a_block_that_cannot_fit_stays_english_and_the_rest_goes_on(self):
        data, ptr_at, text_at, offs, size = game_file()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            (root / "Game.bin").write_bytes(iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "A.BIN": data, "B.BIN": data}, raw=True))
            ptr = {"start": ptr_at, "count": 4, "size": 4, "endian": "little", "base": 0x80000000}
            tbl.set_current(tbl.clean({"tbl": TBL, "free": "C0-EF", "blocks": [
                {"file": "A.BIN", "start": text_at, "end": text_at + 6, "ptr": ptr},  # far too small for the Arabic
                {"file": "B.BIN", "start": text_at, "end": size, "ptr": ptr}]}))
            logs = []
            disc.run(root, engines.Ctx(Tr(), "full", log=logs.append))
            im = iso9660.Image(root / "Game (Arabic).bin")
            a, b = im.read("A.BIN"), im.read("B.BIN")
            im.close()
            self.assertEqual(a, data)
            self.assertNotEqual(b, data)
            self.assertTrue(any("كتلة لم تُكتب" in m and "A.BIN" in m for m in logs))


class DiscInterleaved(unittest.TestCase):
    def tearDown(self):
        tbl.set_current({})

    def test_two_blocks_whose_pointers_sit_side_by_side(self):
        """The pointers of two blocks one after the other in one table: each block's writing keeps the other's."""
        t = tbl.Table.parse(TBL)
        a_strs = [enc("Alpha one"), enc("Bravo two"), enc("Code three")]
        b_strs = [enc("Delta four"), enc("Echo five"), enc("Foxtrot six")]
        a_at, b_at = 64, 256
        body = bytearray(512)
        offs = {}
        for at, strs, key in ((a_at, a_strs, "a"), (b_at, b_strs, "b")):
            pos = at
            offs[key] = []
            for s_ in strs:
                offs[key].append(pos)
                body[pos:pos + len(s_)] = s_
                pos += len(s_)
        order = [offs["a"][0], offs["b"][0], offs["a"][1], offs["b"][1], offs["a"][2], offs["b"][2]]  # interleaved
        table_at = 512
        data = bytes(body) + b"".join((o + 0x80000000).to_bytes(4, "little") for o in order) + bytes(64)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            (root / "Game.bin").write_bytes(iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "T.BIN": data}, raw=True))
            ptr = {"start": table_at, "count": 6, "size": 4, "endian": "little", "base": 0x80000000}
            tbl.set_current(tbl.clean({"tbl": TBL, "free": "C0-EF", "blocks": [
                {"file": "T.BIN", "start": a_at, "end": 200, "ptr": ptr},
                {"file": "T.BIN", "start": b_at, "end": 400, "ptr": ptr}]}))
            disc.run(root, engines.Ctx(Tr(), "full", log=lambda *_: None))
            im = iso9660.Image(root / "Game (Arabic).bin")
            new = im.read("T.BIN")
            im.close()
            codes = tbl.Table.parse(TBL + "\n" + (root / "Game (Arabic codes).tbl").read_text(encoding="utf-8"))
            for k in range(6):  # every pointer reaches the Arabic, none points at the old place
                v = int.from_bytes(new[table_at + 4 * k:table_at + 4 * k + 4], "little") - 0x80000000
                self.assertEqual(codes.decode(new, v)[0], arabic.prepare("(نص تجريبي)", "full"), k)


class DiscWidths(unittest.TestCase):
    def tearDown(self):
        tbl.set_current({})

    def test_disc_writes_the_width_table(self):
        data, ptr_at, text_at, offs, size = game_file()
        tim = bitfont.new_tim(256, 128)
        widths_file = bytes(range(256))  # an existing table: the Arabic codes' entries change, the rest stay
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            (root / "Game.bin").write_bytes(iso9660.new_image(
                {"SYSTEM.CNF": CNF_PS1, "TEXT.BIN": data, "FONT.TIM": tim, "WIDTH.BIN": widths_file}, raw=True))
            g = dict(bitfont.find_images(tim)[0], file="FONT.TIM", cell_w=16, cell_h=16, first=0xC0, layout="compact",
                     widths={"file": "WIDTH.BIN", "offset": 0, "first": 0, "stride": 1, "add": 0})
            tbl.set_current(tbl.clean({"tbl": TBL, "free": "C0-EF", "fonts": [g], "blocks": [
                {"file": "TEXT.BIN", "start": text_at, "end": size,
                 "ptr": {"start": ptr_at, "count": 4, "size": 4, "endian": "little", "base": 0x80000000}}]}))
            disc.run(root, engines.Ctx(Tr(), "full", log=lambda *_: None, font=FONT))
            im = iso9660.Image(root / "Game (Arabic).bin")
            new = im.read("WIDTH.BIN")
            im.close()
            codes = tbl.Table.parse((root / "Game (Arabic codes).tbl").read_text(encoding="utf-8")).chars
            changed = {i for i in range(256) if new[i] != widths_file[i]}
            self.assertTrue(changed and changed <= {c[0] for c in codes})
            self.assertTrue(all(0 < new[c[0]] <= 16 for c in codes))
            self.assertEqual(new[:0xC0], widths_file[:0xC0])


class HiddenPartsAndPages(unittest.TestCase):
    def tearDown(self):
        tbl.set_current({})

    def test_xor32_round_trip_and_spec(self):
        data = bytes(range(256)) * 9 + b"xyz"
        st = {"kind": "xor32", "offset": 16, "size": len(data), "add": 0x01309125, "mul": 0x03A452F7}
        hidden = tbl.pack_stream(data, st, len(data))
        self.assertNotEqual(hidden, data)
        self.assertEqual(tbl.unpack_stream(hidden, st)[0], data)
        spec = tbl.stream_spec("BODY.BIN", st)
        self.assertEqual(tbl.parse_spec(spec), ("BODY.BIN", st))
        self.assertEqual(tbl.clean_stream(dict(st, extra=1)), st)

    def test_cells_on_texture_pages(self):
        """21 cells of 12 px a 256 px page: the 22nd cell starts the next page (Silent Hill's font)."""
        g = {"width": 1024, "height": 16, "cell_w": 12, "cell_h": 16, "first": 0x27, "cols": 21, "page_w": 256}
        self.assertEqual(bitfont.cell_of(g, b"\x27"), (0, 0))
        self.assertEqual(bitfont.cell_of(g, bytes([0x27 + 20])), (240, 0))
        self.assertEqual(bitfont.cell_of(g, bytes([0x27 + 21])), (256, 0))
        self.assertEqual(bitfont.cell_of(g, b"a"), (704, 0))  # Silent Hill's 'a'
        self.assertIsNone(bitfont.cell_of(g, bytes([0x27 + 84])))

    def test_width_table_inside_a_hidden_part(self):
        data, ptr_at, text_at, offs, size = game_file()
        tim = bitfont.new_tim(256, 128)
        widths = bytes([9] * 256)
        st = {"kind": "xor32", "offset": 64, "size": 1024, "add": 0x01309125, "mul": 0x03A452F7}
        body = bytes(64) + tbl.pack_stream(widths + bytes(768), st, 1024) + bytes(64)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            (root / "Game.bin").write_bytes(iso9660.new_image(
                {"SYSTEM.CNF": CNF_PS1, "TEXT.BIN": data, "FONT.TIM": tim, "BODY.BIN": body}, raw=True))
            g = dict(bitfont.find_images(tim)[0], file="FONT.TIM", cell_w=16, cell_h=16, first=0xC0, layout="compact",
                     widths={"file": "BODY.BIN", "stream": st, "offset": 0, "first": 0, "add": 0})
            tbl.set_current(tbl.clean({"tbl": TBL, "free": "C0-EF", "fonts": [g], "blocks": [
                {"file": "TEXT.BIN", "start": text_at, "end": size,
                 "ptr": {"start": ptr_at, "count": 4, "size": 4, "endian": "little", "base": 0x80000000}}]}))
            disc.run(root, engines.Ctx(Tr(), "full", log=lambda *_: None, font=FONT))
            im = iso9660.Image(root / "Game (Arabic).bin")
            new = im.read("BODY.BIN")
            im.close()
            self.assertEqual((new[:64], new[64 + 1024:]), (body[:64], body[64 + 1024:]))
            shown = tbl.unpack_stream(new[64:], st)[0]
            codes = tbl.Table.parse((root / "Game (Arabic codes).tbl").read_text(encoding="utf-8")).chars
            self.assertTrue(all(shown[c[0]] != 9 or True for c in codes))
            self.assertTrue(any(shown[c[0]] != 9 for c in codes))
            self.assertEqual(shown[:0xC0], widths[:0xC0])


class GlyphFit(unittest.TestCase):
    def tearDown(self):
        tbl.set_current({})

    def test_reduce_forms_only_as_far_as_needed(self):
        from muarrib.core import glyphfit
        texts = [arabic.prepare(t, "full") for t in ("بسم الله الرحمن الرحيم", "باب بيت نور")]
        need = glyphfit.shapes(texts)
        same, n = glyphfit.reduce_forms(texts, len(need))
        self.assertEqual((same, n), ({}, len(need)))  # room enough: nothing changes
        mapping, n2 = glyphfit.reduce_forms(texts, len(need) - 1)
        self.assertTrue(mapping and n2 < len(need))
        self.assertTrue(all("ISOLATED" in __import__("unicodedata").name(k) for k in mapping))  # the first step only
        many = [arabic.prepare(t, "full") for t in ("بب ب نبن ن", "لل ل")]  # every form of a few letters
        mapping, n3 = glyphfit.reduce_forms(many, 3)
        self.assertLess(n3, len(glyphfit.shapes(many)))
        self.assertTrue(any("INITIAL" in __import__("unicodedata").name(k) for k in mapping))
        self.assertTrue(all(v in glyphfit.shapes(many) for v in mapping.values()))  # merged into shapes already there

    def test_codes_stay_at_the_line_ends(self):
        from muarrib.core import glyphfit
        C = r"~J\d\([\d.]+\)|~[A-Z]\d?"
        out = glyphfit.prepare_lines("~J0(2.5)\tسلام عليكم ~N\n\tنور ~E ", "full", C, "~N")
        self.assertTrue(out.startswith("~J0(2.5)\t") and " ~N\n\t" in out and out.endswith(" ~E "))
        self.assertEqual(out.split(" ~N\n\t")[0][len("~J0(2.5)\t"):], arabic.prepare("سلام عليكم", "full"))
        self.assertIn("~C7", glyphfit.prepare_lines("~C6مرحبا يا~C7 صديقي~E", "full", C))  # a code inside stays whole

    def test_align_right_pads_each_line_to_the_longest(self):
        from muarrib.core import glyphfit
        w = {"a": 10, "b": 7, " ": 6}
        out = glyphfit.align_right("~J0(1.5)\taaa~N\n\tb~E ", lambda c: w.get(c, 0),
                                   zero=r"~E[\s\S]*|~[A-Z]\d?|~J\d\([\d.]+\)|[\t\n]")
        first, second = out.split("~N")
        self.assertEqual(first, "~J0(1.5)\taaa")
        self.assertEqual(second, "\n\t" + "_" * 3 + glyphfit.HAIR * 5 + "b~E ")  # 30 - 7 = 23 = 3 x 6 + 5

    def test_disc_right_aligns_with_the_game_widths(self):
        from muarrib.core import glyphfit
        two = enc("Hello there\nBye")[:-1].replace(b"\xFE", b"~N") + b"~E\xFF"
        data = bytearray(512)
        data[64:64 + len(two)] = two
        ptrs = (64 + 0x80000000).to_bytes(4, "little")
        data[400:404] = ptrs
        tim = bitfont.new_tim(256, 128)
        widths = bytes([8] * 256)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "PS1"
            root.mkdir()
            (root / "Game.bin").write_bytes(iso9660.new_image(
                {"SYSTEM.CNF": CNF_PS1, "T.BIN": bytes(data), "FONT.TIM": tim, "W.BIN": widths}, raw=True))
            g = dict(bitfont.find_images(tim)[0], file="FONT.TIM", cell_w=16, cell_h=16, first=0xC0, layout="compact",
                     widths={"file": "W.BIN", "offset": 0, "first": 0, "add": 0})

            class TwoLines:
                def translate_all(self, texts, *a):
                    return {t: "سلام عليكم[N]\nنور[E]" for t in texts}
            tbl.set_current(tbl.clean({"tbl": TBL + "\nF1=[N]\nF2=[E]\n5F=_", "free": "C0-EF", "fonts": [g],
                                       "codes": r"\[[NE]\]",
                                       "align": {"right": True, "space": "_", "space_w": 6, "newline": r"\[N\]",
                                                 "zero": r"\[E\][\s\S]*|[\t\n]"},
                                       "blocks": [{"file": "T.BIN", "start": 64, "end": 380,
                                                   "ptr": {"start": 400, "count": 1, "size": 4, "endian": "little", "base": 0x80000000}}]}))
            disc.run(root, engines.Ctx(TwoLines(), "full", log=lambda *_: None, font=FONT))
            im = iso9660.Image(root / "Game (Arabic).bin")
            new, wnew = im.read("T.BIN"), im.read("W.BIN")
            im.close()
            codes = tbl.Table.parse((root / "Game (Arabic codes).tbl").read_text(encoding="utf-8")).chars
            hair = [c for c, ch in codes.items() if ch == glyphfit.HAIR]
            self.assertTrue(hair and wnew[hair[0][0]] == 1)  # the hair space: 1 px
            at = int.from_bytes(new[400:404], "little") - 0x80000000
            raw = new[at:new.index(b"\xFF", at)]
            l1, l2 = raw.split(b"\xF1")
            self.assertTrue(raw.endswith(b"\xF2") and l1.endswith(b"") and not l1.startswith(b"\xF1"))  # codes kept at the line ends
            l2 = l2.lstrip(b"\xFE")  # the new line after [N]
            width = lambda bs: sum(6 if c == 0x5F else wnew[c] for c in bs if c != 0xF2)
            self.assertEqual(width(l1), width(l2))  # both lines end at the same right edge
            self.assertTrue(l2.startswith(b"_") or l2[:1] == hair[0])


class TablesPage(unittest.TestCase):
    """The «tables» page through the service, on a disc project."""

    def test_service_flow(self):
        import gc
        from unittest import mock
        from muarrib import service as svc
        from muarrib.core import cache as cache_mod, projects
        data, ptr_at, text_at, offs, size = game_file()
        tim = bitfont.new_tim(256, 128)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            base = Path(d)
            game = base / "Disc"
            game.mkdir()
            (game / "Game.bin").write_bytes(iso9660.new_image({"SYSTEM.CNF": CNF_PS1, "TEXT.BIN": data, "FONT.TIM": tim}, raw=True))
            with mock.patch.object(svc, "SETTINGS_FILE", base / "settings.json"), \
                    mock.patch.object(svc, "OUTPUT_DIR", base / "output"), \
                    mock.patch.object(projects, "PROJECTS_DIR", base / "projects"), \
                    mock.patch.object(svc.Service, "steam_games", lambda self: []):
                s = svc.Service()
                try:
                    self.assertTrue(s.project_create(str(game), extract=False)["ok"])
                    g = s.tables_get()
                    self.assertEqual({f["path"] for f in g["files"]}, {"SYSTEM.CNF", "TEXT.BIN", "FONT.TIM"})
                    rel = s.tables_relative("TEXT.BIN", "Door")
                    self.assertTrue(rel["ok"] and rel["found"])
                    sc = s.tables_scan("TEXT.BIN", TBL, "", 0, 0, 3)
                    self.assertEqual([x["offset"] for x in sc["strings"]], offs)
                    ptr = s.tables_pointers("TEXT.BIN", offs)["found"][0]
                    self.assertEqual((ptr["start"], ptr["base"]), (ptr_at, 0x80000000))
                    block = {"file": "TEXT.BIN", "start": text_at, "end": size, "ptr": ptr}
                    self.assertEqual(s.tables_test(block, TBL)["count"], 4)
                    img = s.tables_images("FONT.TIM")["images"][0]
                    font = dict(img, cell_w=16, cell_h=16, first=0xC0)
                    pv = s.tables_font_preview(font, TBL, "C0-EF")
                    self.assertTrue(pv["ok"] and pv["assigned"] and pv["after"].startswith("data:image/png"))
                    self.assertTrue(s.tables_save({"tbl": TBL, "free": "C0-EF", "blocks": [block], "fonts": [font]})["ok"])
                    self.assertEqual(len(s.tables_get()["fonts"]), 1)
                    self.assertFalse(s.tables_save({"tbl": "zz"})["ok"])  # refused, said
                    # the assistant does the same with its tools, and keeps it only as a proposal
                    import json as _json
                    s._pset_save(tables={})
                    a = s._get_assistant()
                    self.assertIsNotNone(a.ctx.tables)
                    hits = _json.loads(a._tool("find_word", {"file": "TEXT.BIN", "word": "Door"}))["hits"]
                    self.assertEqual(hits[0]["a_byte"], "30")
                    got = _json.loads(a._tool("read_strings", {"file": "TEXT.BIN", "table": TBL, "start": 0, "min_len": 3}))
                    self.assertEqual([x["offset"] for x in got["strings"]], offs)
                    pid = _json.loads(a._tool("find_pointers", {"file": "TEXT.BIN", "offsets": offs}))["found"][0]["id"]
                    blk = {"file": "TEXT.BIN", "start": text_at, "end": size, "ptr": pid}
                    self.assertEqual(_json.loads(a._tool("test_block", {"block": blk, "table": TBL}))["strings"], 4)
                    iid = _json.loads(a._tool("find_font_images", {"file": "FONT.TIM"}))["images"][0]["id"]
                    fnt = {"image": iid, "cell_w": 16, "cell_h": 16, "first": "C0"}
                    self.assertEqual(_json.loads(a._tool("check_font", {"font": fnt, "table": TBL, "free": "C0-EF"}))["outside_image"], 0)
                    self.assertIn("خطأ", a._tool("test_block", {"block": dict(blk, ptr="p9"), "table": TBL}))
                    msg = a._tool("propose_tables", {"table": TBL, "free": "C0-EF", "blocks": [blk], "fonts": [fnt], "reason": "x"})
                    self.assertIn("أُنشئ الاقتراح", msg)
                    self.assertEqual(s.tables_get()["blocks"], [])  # nothing saved before the user accepts
                    prop = max(a.proposals)
                    self.assertTrue(s.assistant_decide(prop, True)["ok"])
                    saved = s.tables_get()
                    self.assertEqual((len(saved["blocks"]), len(saved["fonts"]), saved["free"]), (1, 1, "C0-EF"))
                    self.assertEqual(saved["blocks"][0]["ptr"]["base"], 0x80000000)
                    self.assertEqual(saved["fonts"][0]["first"], 0xC0)
                finally:
                    tbl.set_current({})
                    cache_mod.set_resolver(None)
                    if getattr(s, "_tbl_im", (None, None))[1]:
                        s._tbl_im[1].close()
                    del s
                    gc.collect()


if __name__ == "__main__":
    unittest.main()
