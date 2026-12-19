"""Character tables (.tbl) and pointer blocks (core/tbl.py), and the disc engine writing them."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import disc, engines  # noqa: E402
from muarrib.core import arabic, bps, iso9660, tbl  # noqa: E402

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
        self.assertEqual(tbl.block_texts(new, t, block), ["Open", "Hello\nThere[wait]", "Goodbye my friend"])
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
        block = tbl.clean({"tbl": TBL, "blocks": [{"file": "X", "start": text_at, "end": text_at + len(body), "ptr": found[0]}]})["blocks"][0]
        new, rep = tbl.write_block(data, t, block, {"Alpha one": "A much longer first text", "Echo five": "E"})
        self.assertEqual(rep["written"], 2)
        self.assertEqual(new[offs[2]:offs[2] + len(strings[2])], strings[2])  # kept byte for byte
        self.assertEqual(sorted(tbl.block_texts(new, t, block)), sorted(["A much longer first text", "Bravo two", "Delta four", "E"]))
        self.assertEqual(len(new), len(data))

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


if __name__ == "__main__":
    unittest.main()
