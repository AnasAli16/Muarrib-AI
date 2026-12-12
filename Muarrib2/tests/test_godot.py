import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from muarrib.adapters import engines, godot, godot_pck as gp, godot_res as gr

FONT = Path(__file__).resolve().parents[1] / "fonts" / "Changa_Bold.ttf"


class FakeTranslator:
    def __init__(self, table):
        self.table = table
        self.asked = []

    def translate_all(self, texts, progress=None, stop=None, cache_only=False):
        self.asked = list(texts)
        return {t: self.table[t] for t in texts if t in self.table}


def _sheet(loc, msgs):
    return gr.optimized(loc, msgs)


class ResourceTests(unittest.TestCase):
    def test_optimized_roundtrip_and_lookup(self):
        b = _sheet("EN", {"K_START": "START", "K_EXIT": "EXIT", "K_LANG": "日本語"})
        r = gr.parse(b)
        self.assertEqual(r.to_bytes(), b)
        self.assertEqual(gr.locale(r), "EN")
        self.assertEqual(gr.lookup(r, "K_EXIT"), "EXIT")
        self.assertEqual(sorted(m.text for m in gr.messages(r)), sorted(["START", "EXIT", "日本語"]))

    def test_set_messages_keeps_hashes(self):
        r = gr.parse(_sheet("EN", {f"K{i}": f"text {i}" for i in range(40)}))
        ms = {m.text: m for m in gr.messages(r)}
        gr.set_messages(r, {ms["text 7"].key: "النص السابع", ms["text 30"].key: "الثلاثون"})
        r2 = gr.parse(r.to_bytes())
        self.assertEqual(gr.lookup(r2, "K7"), "النص السابع")
        self.assertEqual(gr.lookup(r2, "K30"), "الثلاثون")
        self.assertEqual(gr.lookup(r2, "K8"), "text 8")
        self.assertEqual(r2.get("hash_table"), r.get("hash_table"))

    def test_smaz_strings_read(self):
        # a compressed entry: codebook bytes 1 ("the") + 0 (" ") + verbatim string "cat"
        self.assertEqual(gr.smaz_decompress(bytes([1, 0, 255, 2]) + b"cat"), b"the cat")

    def test_drop_props(self):
        r = gr.parse(gr.build("FontFile", [("data", gr.P_BYTE, b"abc"), ("cache/0/x", gr.STRING, "y"),
                                           ("font_name", gr.STRING, "F")]))
        self.assertEqual(r.drop("cache/"), 1)
        r2 = gr.parse(r.to_bytes())
        self.assertEqual([p.name for p in r2.props], ["data", "font_name"])
        self.assertEqual(r2.get("data"), b"abc")


class PackTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _check(self, version):
        files = {"a.txt": b"hello", "dir/b.bin": bytes(range(200)), "c": b"x" * 70}
        p = self.dir / f"v{version}.pck"
        gp.build(files, p, version=version, engine=(3 if version == 1 else 4, 1, 0))
        pk = gp.open_pack(p)
        self.assertEqual({k: pk.read(k) for k in pk.entries}, files)
        out = self.dir / f"v{version}_new.pck"
        gp.patch(p, out, {"dir/b.bin": b"changed and longer" * 10})
        pk2 = gp.open_pack(out)
        self.assertEqual(pk2.read("dir/b.bin"), b"changed and longer" * 10)
        self.assertEqual(pk2.read("a.txt"), b"hello")
        self.assertEqual(pk2.read("c"), b"x" * 70)
        self.assertEqual(p.read_bytes()[:20], out.read_bytes()[:20])

    def test_formats(self):
        for v in (1, 2, 3):
            with self.subTest(version=v):
                self._check(v)

    def test_embedded_in_exe(self):
        pck = self.dir / "inner.pck"
        gp.build({"x.translation": b"old"}, pck, version=2)
        body = pck.read_bytes()
        exe = self.dir / "game.exe"
        stub = b"MZ" + b"\0" * 1000
        exe.write_bytes(stub + body + struct.pack("<Q", len(body)) + gp.MAGIC)
        # an absolute file base, as Godot 4.1 writes it inside an exe
        pk = gp.open_pack(exe)
        self.assertTrue(pk.embedded)
        self.assertEqual(pk.read("x.translation"), b"old")
        gp.patch(exe, exe, {"x.translation": b"new bytes"})
        pk2 = gp.open_pack(exe)
        self.assertEqual(pk2.read("x.translation"), b"new bytes")
        self.assertEqual(exe.read_bytes()[:len(stub)], stub)

    def test_not_a_pack(self):
        f = self.dir / "a.exe"
        f.write_bytes(b"MZ" + b"\0" * 100)
        self.assertFalse(gp.is_pack(f))


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        game = self.dir / "Game_windows"
        game.mkdir()
        en = {"K_START": "START", "K_HI": "HELLO, %s!", "K_JA": "日本語", "K_EN": "ENGLISH"}
        ja = {"K_START": "開始", "K_HI": "こんにちは、%s！", "K_JA": "日本語", "K_EN": "ENGLISH"}
        files = {"loc/sheet.EN.translation": _sheet("EN", en), "loc/sheet.JA.translation": _sheet("JA", ja),
                 "project.binary": b"settings"}
        self.pck = game / "Game.pck"
        gp.build(files, self.pck, version=2)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_detect_and_collect(self):
        m, extra = engines.detect(self.dir)
        self.assertIs(m, godot)
        self.assertIn("Godot 4.1.1", extra["evidence"])
        # language names are the same in every language: they are not translated
        self.assertEqual(sorted(godot.collect(self.dir)), sorted(["START", "HELLO, %s!"]))

    def test_run_and_remove(self):
        tr = FakeTranslator({"START": "ابدأ", "HELLO, %s!": "مرحباً يا %s!"})
        n = godot.run(self.dir, engines.Ctx(tr, "none", work=self.dir / "work", font=FONT))
        self.assertEqual(n, 2)
        pk = gp.open_pack(self.pck)
        en = gr.parse(pk.read("loc/sheet.EN.translation"))
        self.assertEqual(gr.lookup(en, "K_START"), "ابدأ")
        self.assertEqual(gr.lookup(en, "K_HI"), "مرحباً يا %s!")
        self.assertEqual(gr.lookup(en, "K_JA"), "日本語")
        self.assertEqual(gr.lookup(gr.parse(pk.read("loc/sheet.JA.translation")), "K_START"), "開始")
        self.assertTrue(self.pck.with_name(self.pck.name + godot.BAK).is_file())
        # applying again starts from the untouched original
        godot.run(self.dir, engines.Ctx(tr, "none", work=self.dir / "work", font=FONT))
        self.assertEqual(gr.lookup(gr.parse(gp.open_pack(self.pck).read("loc/sheet.EN.translation")),
                                   "K_START"), "ابدأ")
        godot.remove(self.dir, log=lambda *_: None)
        self.assertEqual(gr.lookup(gr.parse(gp.open_pack(self.pck).read("loc/sheet.EN.translation")),
                                   "K_START"), "START")
        self.assertFalse(self.pck.with_name(self.pck.name + godot.BAK).exists())


if __name__ == "__main__":
    unittest.main()
