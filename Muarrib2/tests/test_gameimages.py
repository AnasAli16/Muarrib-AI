"""Images of any engine (phase 16): loose files, RPG Maker MV/MZ encrypted images, Ren'Py archives."""
import io
import json
import pickle
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import gameimages  # noqa: E402


def png(color=(255, 0, 0)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, "PNG")
    return buf.getvalue()


class Loose(unittest.TestCase):
    def test_replace_and_back(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "art").mkdir()
            (root / "art" / "title.png").write_bytes(png())
            (root / "BepInEx").mkdir()
            (root / "BepInEx" / "x.png").write_bytes(png())
            src = gameimages.source_for("unknown", root)
            self.assertEqual(src.list(), ["art/title.png"])  # Muarrib's own folders are left out
            orig = src.read("art/title.png")
            src.write({"art/title.png": png((0, 255, 0))})
            self.assertEqual(src.read("art/title.png"), orig)  # the original, from its backup
            self.assertTrue((root / "art" / "title.png.muarrib.bak").is_file())


class RpgMaker(unittest.TestCase):
    def test_encrypted_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data = root / "www" / "data"
            data.mkdir(parents=True)
            key = bytes(range(16))
            (data / "System.json").write_text(json.dumps({"encryptionKey": key.hex()}), encoding="utf-8")
            img = root / "www" / "img" / "pictures"
            img.mkdir(parents=True)
            raw = png()
            header = b"RPGMV\x00\x00\x00\x00\x03\x01\x00\x00\x00\x00\x00"
            enc = header + bytes(b ^ key[i] for i, b in enumerate(raw[:16])) + raw[16:]
            (img / "sign.rpgmvp").write_bytes(enc)
            src = gameimages.source_for("rpgmaker_mvmz", root, {"data_dir": str(data)})
            self.assertEqual(src.list(), ["www/img/pictures/sign.rpgmvp"])
            self.assertEqual(src.read("www/img/pictures/sign.rpgmvp"), raw)
            new = png((0, 0, 255))
            src.write({"www/img/pictures/sign.rpgmvp": new})
            stored = (img / "sign.rpgmvp").read_bytes()
            self.assertEqual(stored[:16], header)  # the game's own header kept
            self.assertEqual(bytes(b ^ key[i] for i, b in enumerate(stored[16:32])) + stored[32:], new)


class Renpy(unittest.TestCase):
    def test_archived_image_written_loose(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            game = root / "game"
            game.mkdir()
            data = png()
            head = b"RPA-3.0 0000000000000000 00000000\n"
            body = head + data
            index = {"images/bg.png": [(len(head), len(data), b"")]}
            idx = zlib.compress(pickle.dumps(index, protocol=2))
            offset = len(body)
            body = f"RPA-3.0 {offset:016x} 00000000\n".encode() + body[len(head):]
            (game / "archive.rpa").write_bytes(body + idx)
            src = gameimages.source_for("renpy", root)
            self.assertEqual(src.list(), ["images/bg.png"])
            self.assertEqual(src.read("images/bg.png"), data)
            src.write({"images/bg.png": png((1, 2, 3))})
            self.assertTrue((game / "images" / "bg.png").is_file())  # loose, over the archive
            self.assertEqual(gameimages.source_for("renpy", root).read("images/bg.png"), data)  # still the original
            self.assertEqual([p.name for p in gameimages.added_paths(root)], ["bg.png", "muarrib_images.json"])
            gameimages.remove_added(root, log=lambda *_: None)
            self.assertFalse((game / "images" / "bg.png").exists())


class Godot(unittest.TestCase):
    def test_webp_and_plain_textures(self):
        import struct
        from PIL import Image

        def ctex(df, fmt, payload, w=8, h=8):
            head = b"GST2" + struct.pack("<5I", 1, w, h, 0, 0) + b"\0" * 12
            return head + struct.pack("<IHHII", df, w, h, 1, fmt) + payload

        buf = io.BytesIO()
        Image.new("RGBA", (8, 8), (9, 9, 9, 255)).save(buf, "WEBP", lossless=True)
        files = {"a.ctex": ctex(2, 5, struct.pack("<I", len(buf.getvalue())) + buf.getvalue()),
                 "b.ctex": ctex(0, 4, bytes([1, 2, 3]) * 64),
                 "c.ctex": ctex(0, 19, b"dxt")}  # GPU-compressed: left out

        class Pack:
            entries = dict.fromkeys(files)

            def read(self, p):
                return files[p]

        src = gameimages.GodotSource(Path("."), Pack())
        self.assertEqual(src.list(), ["a.ctex", "b.ctex"])
        for name in ("a.ctex", "b.ctex"):
            img = Image.open(io.BytesIO(src.read(name)))
            self.assertEqual(img.size, (8, 8))
            new = io.BytesIO()
            Image.new("RGB", (8, 8), (200, 10, 10)).save(new, "PNG")
            files[name] = src.encode(name, new.getvalue())
            self.assertEqual(Image.open(io.BytesIO(src.read(name))).convert("RGB").getpixel((0, 0)), (200, 10, 10))


if __name__ == "__main__":
    unittest.main()


class LooseFonts(unittest.TestCase):
    def test_merge_and_skip(self):
        import shutil
        from muarrib.core import display, loosefonts
        changa = Path(__file__).resolve().parents[1] / "fonts" / "Changa_Bold.ttf"
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "www" / "fonts").mkdir(parents=True)
            from fontTools import subset  # a Latin-only game font: Changa without its Arabic
            from fontTools.ttLib import TTFont
            f = TTFont(str(changa))
            sub = subset.Subsetter()
            sub.populate(unicodes=range(0x20, 0x7F))
            sub.subset(f)
            f.save(str(root / "www" / "fonts" / "game.ttf"))
            shutil.copy(changa, root / "www" / "fonts" / "arabic.ttf")  # has Arabic: left as is
            self.assertEqual(loosefonts.merge(root, changa, 1.0, log=lambda *_: None), 1)
            self.assertTrue((root / "www" / "fonts" / "game.ttf.muarrib.bak").is_file())
            self.assertFalse((root / "www" / "fonts" / "arabic.ttf.muarrib.bak").exists())
            from muarrib.core import fontmerge
            self.assertTrue(fontmerge.has_arabic(root / "www" / "fonts" / "game.ttf"))
            try:
                display.set_current({"font_actions": {"game.ttf": "skip"}})
                self.assertEqual(loosefonts.merge(root, changa, 1.0, log=lambda *_: None), 0)
            finally:
                display.set_current({})


class UnityCatalog(unittest.TestCase):
    def test_crc_names_renamed(self):
        import base64
        from muarrib.core import unitycatalog
        extra = b"\x00\x01" + b'{"m_Hash":"ab","m_Crc":123456,"m_BundleSize":5}' + "m_Crc".encode("utf-16-le")
        cat = {"m_InternalIds": ["a.bundle"], "m_ExtraDataString": base64.b64encode(extra).decode()}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            aa = root / "Game_Data" / "StreamingAssets" / "aa"
            (aa / "StandaloneWindows64").mkdir(parents=True)
            (aa / "catalog.json").write_text(json.dumps(cat), encoding="utf-8")
            (aa / "catalog.hash").write_text("old", encoding="utf-8")
            self.assertFalse(unitycatalog.changed_bundles(root))
            (aa / "StandaloneWindows64" / "fonts.bundle.muarrib.bak").write_bytes(b"x")
            self.assertTrue(unitycatalog.changed_bundles(root))
            self.assertEqual(unitycatalog.unlock(root, log=lambda *_: None), 2)
            new = json.loads((aa / "catalog.json").read_text(encoding="utf-8"))
            raw = base64.b64decode(new["m_ExtraDataString"])
            self.assertNotIn(b"m_Crc", raw)
            self.assertEqual(len(raw), len(extra))  # same length: nothing else moved
            self.assertNotEqual((aa / "catalog.hash").read_text(encoding="utf-8"), "old")
            self.assertTrue((aa / "catalog.json.muarrib.bak").is_file())
            self.assertEqual(unitycatalog.unlock(root, log=lambda *_: None), 2)  # again: from the original


class LocresMerge(unittest.TestCase):
    def test_later_pak_wins_and_keys_join(self):
        from muarrib.adapters import locres
        E, N, L = locres.Entry, locres.Namespace, locres.LocRes
        base = L(2, [N("UI", 1, [E("a", 1, 1, "Start"), E("b", 2, 2, "Quit")])])
        dlc = L(3, [N("UI", 1, [E("b", 2, 3, "Exit")]), N("DLC", 9, [E("c", 3, 4, "New area")])])
        m = locres.merge([base, dlc])
        self.assertEqual(m.version, 3)
        self.assertEqual([(ns.name, e.key, e.text) for ns, e in m.entries()],
                         [("UI", "a", "Start"), ("UI", "b", "Exit"), ("DLC", "c", "New area")])
