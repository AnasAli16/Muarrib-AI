"""RPG Maker XP/VX/VX Ace: RGSSAD archives, Ruby Marshal strings, and the engine."""
import shutil
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import rgss, rmarshal as M, rpgmaker_old as R  # noqa: E402
from muarrib.core import detector  # noqa: E402

CHARLOTTE = Path("F:/SteamLibrary/steamapps/common/Hello Charlotte")


# ------------------------------------------------------------------ a tiny Marshal writer for tests
class Dumper:
    def __init__(self):
        self.out = bytearray(b"\x04\x08")
        self.syms: list[str] = []

    def long(self, n):
        self.out += M._long(n)

    def sym(self, s):
        if s in self.syms:
            self.out += b";"
            self.long(self.syms.index(s))
        else:
            self.syms.append(s)
            b = s.encode()
            self.out += b":"
            self.long(len(b))
            self.out += b

    def dump(self, v):
        if v is None:
            self.out += b"0"
        elif v is True:
            self.out += b"T"
        elif isinstance(v, int):
            self.out += b"i"
            self.long(v)
        elif isinstance(v, str):
            b = v.encode()
            self.out += b'I"'
            self.long(len(b))
            self.out += b
            self.long(1)
            self.sym("E")
            self.out += b"T"
        elif isinstance(v, list):
            self.out += b"["
            self.long(len(v))
            for x in v:
                self.dump(x)
        elif isinstance(v, dict):
            self.out += b"{"
            self.long(len(v))
            for k, x in v.items():
                self.dump(k)
                self.dump(x)
        elif isinstance(v, tuple):  # (class, {ivar: value})
            self.out += b"o"
            self.sym(v[0])
            self.long(len(v[1]))
            for k, x in v[1].items():
                self.sym("@" + k)
                self.dump(x)
        return bytes(self.out)


def cmd(code, *params):
    return ("RPG::EventCommand", {"code": code, "indent": 0, "parameters": list(params)})


def a_map():
    page = ("RPG::Event::Page", {"list": [
        cmd(101, "Actor1", 0, 0, 2),
        cmd(401, "Since I've tutored Felix and Bennett"), cmd(401, "on first aid, I know what to do."),
        cmd(102, ["Yes", "No"], 2), cmd(402, 0, "Yes"), cmd(401, "\\C[2]Good\\C[0]."), cmd(0),
        cmd(320, 1, "Charlotte"),
    ]})
    return Dumper().dump(("RPG::Map", {"display_name": "Town", "events": {1: ("RPG::Event", {"pages": [page]})}}))


def items():
    return Dumper().dump([None, ("RPG::Item", {"name": "Potion", "description": "Heals 50 HP.", "note": "x"})])


TABLE = {"Since I've tutored Felix and Bennett on first aid, I know what to do.":
         "بما أنني درّستُ فيليكس وبينيت الإسعافات الأولية فأنا أعرف ما أفعل.",
         "Yes": "نعم", "No": "لا", "\\C[2]Good\\C[0].": "\\C[2]جيد\\C[0].", "Charlotte": "شارلوت",
         "Town": "البلدة", "Potion": "جرعة", "Heals 50 HP.": "تعيد 50 نقطة صحة."}


class Tr:
    def translate_all(self, texts, *a, **k):
        return {t: TABLE[t] for t in texts if t in TABLE}


class Archive(unittest.TestCase):
    def test_v3_and_v1_roundtrip(self):
        for version, name in ((3, "Game.rgss3a"), (1, "Game.rgssad")):
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / name
                rgss.build(p, {"Data/Map001.rvdata2": a_map(), "Graphics/x.png": b"\x89PNG" + bytes(range(50))},
                           version)
                a = rgss.Archive(p)
                self.assertEqual(a.version, version)
                self.assertEqual(a.read("Data/Map001.rvdata2"), a_map())
                out = Path(d) / "new"
                a.save(out, {"Data/Map001.rvdata2": b"changed"})
                b = rgss.Archive(out)
                self.assertEqual(b.read("Data/Map001.rvdata2"), b"changed")
                self.assertEqual(b.read("Graphics/x.png"), b"\x89PNG" + bytes(range(50)))


class Marshal(unittest.TestCase):
    def test_strings_replaced_in_place(self):
        data = a_map()
        loader = M.Loader(data)
        obj = loader.load()
        self.assertEqual(loader.p, len(data))
        strs = [x for x in loader.objs if isinstance(x, M.RStr)]
        self.assertEqual(M.replace(data, [(s, s.text) for s in strs]), data)  # unchanged = identical
        town = obj.get("display_name")
        new = M.replace(data, [(town, "بلدة طويلة الاسم جداً " * 10)])  # a longer length field
        self.assertEqual(M.load(new).get("display_name").text, "بلدة طويلة الاسم جداً " * 10)

    def test_slots_group_message_lines(self):
        found = R.slots("Data/Map001.rvdata2", M.load(a_map()))
        texts = [it.text for it in found]
        self.assertEqual(texts, ["Town", "Since I've tutored Felix and Bennett on first aid, I know what to do.",
                                 "Yes", "No", "Yes", "\\C[2]Good\\C[0].", "Charlotte"])
        self.assertNotIn("Actor1", texts)                    # a face file, not text
        self.assertIsInstance(found[1], R.Block)

    def test_split_lines(self):
        self.assertEqual(R.split_lines("a b", 3), ["a", "b", ""])
        self.assertEqual(R.split_lines("واحد", 2), ["واحد", ""])


def scripts(*titles):
    """A Scripts.rvdata2 array of [id, title, zlib(code)] (titles and code as plain strings)."""
    import zlib
    out = bytearray(b"\x04\x08[" + M._long(len(titles)))
    for i, t in enumerate(titles):
        out += M.script_entry(i + 1, t, f"# {t}\n")
    return bytes(out)


class RtlScript(unittest.TestCase):
    def test_inserted_before_main(self):
        import zlib
        data = scripts("Vocab", "Scene_Title", "Main", "")      # an empty script after Main, like Hello Charlotte
        new = R.add_rtl_script(data)
        items = M.load(new)
        self.assertEqual([it[1].text for it in items], ["Vocab", "Scene_Title", R.RTL_TITLE, "Main", ""])
        code = zlib.decompress(items[2][2].raw).decode()
        self.assertIn("def process_character", code)
        self.assertEqual(R.add_rtl_script(new), new)            # never twice
        loader = M.Loader(new)
        loader.load()
        self.assertEqual(loader.p, len(new))

    def test_no_main_goes_last(self):
        new = R.add_rtl_script(scripts("A", "B"))
        self.assertEqual([it[1].text for it in M.load(new)], ["A", "B", R.RTL_TITLE])


class Engine(unittest.TestCase):
    def test_archive_game(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            root.mkdir()
            rgss.build(root / "Game.rgss3a", {"Data/Map001.rvdata2": a_map(), "Data/Items.rvdata2": items()})
            original = (root / "Game.rgss3a").read_bytes()
            (root / "Game.exe").write_bytes(b"MZ")
            self.assertEqual(detector.detect(root).engine, "rpgmaker_old")
            ctx = types.SimpleNamespace(translator=Tr(), mode="full", log=lambda m: None, progress=None,
                                        should_stop=None, cache_only=True, font_file=None, size=1.0)
            self.assertEqual(R.run(root, ctx), 9)  # 7 on the map (one a 2-line message) + item name and description
            a = rgss.Archive(root / "Game.rgss3a")
            m = M.load(a.read("Data/Map001.rvdata2"))
            lst = m.get("events")[1].get("pages")[0].get("list")
            lines = [c.get("parameters")[0].text for c in lst if c.get("code") == 401]
            self.assertEqual(len(lines), 3)                  # the message keeps its two lines
            self.assertTrue(all(lines[:2]) and "\\C[" in lines[2])
            self.assertEqual(M.load(a.read("Data/Items.rvdata2"))[1].get("note").text, "x")  # untouched
            R.remove(root, lambda m: None)
            self.assertEqual((root / "Game.rgss3a").read_bytes(), original)

    @unittest.skipUnless((CHARLOTTE / "Game.rgss3a").is_file(), "Hello Charlotte is not installed")
    def test_hello_charlotte_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "HC"
            (root / "Fonts").mkdir(parents=True)
            src = CHARLOTTE / "Game.rgss3a"
            shutil.copy2(src.with_name(src.name + ".muarrib.bak") if src.with_name(src.name + ".muarrib.bak").is_file()
                         else src, root / "Game.rgss3a")
            for name in ("VL-Gothic-Regular.ttf", "coders_crux.ttf"):  # the originals (the game may be arabized)
                font = CHARLOTTE / "Fonts" / name
                bak = font.with_name(font.name + ".muarrib.bak")
                shutil.copy2(bak if bak.is_file() else font, root / "Fonts" / name)
            texts = R.collect(root)
            self.assertGreater(len(texts), 4000)

            class Every:
                def translate_all(self, texts, *a, **k):
                    return {t: "نص عربي للتجربة" for t in texts}
            ctx = types.SimpleNamespace(translator=Every(), mode="full", log=lambda m: None, progress=None,
                                        should_stop=None, cache_only=True, font_file=None, size=1.0)
            R.run(root, ctx)
            a = rgss.Archive(root / "Game.rgss3a")
            self.assertEqual(len(a.names()), len(rgss.Archive(root / "Game.rgss3a.muarrib.bak").names()))
            titles = [it[1].text for it in M.load(a.read("Data/Scripts.rvdata2"))]
            self.assertEqual(titles[titles.index(R.RTL_TITLE) + 1], "Main")  # runs before the game starts
            for n in a.names():
                if n.startswith("Data/") and n.endswith(".rvdata2"):
                    loader = M.Loader(a.read(n))
                    loader.load()                            # every file still reads to its end
            from muarrib.core import fontmerge
            self.assertTrue(fontmerge.has_arabic(root / "Fonts" / "VL-Gothic-Regular.ttf"))
            from fontTools.ttLib import TTFont
            cc = TTFont(root / "Fonts" / "coders_crux.ttf")
            from fontTools.pens.boundsPen import BoundsPen
            gs, cm = cc.getGlyphSet(), cc.getBestCmap()
            for cp in (0x0627, 0xFEF2, 0xFEDF):          # alef, final yeh, initial lam: inside the declared height
                pen = BoundsPen(gs)
                gs[cm[cp]].draw(pen)
                self.assertLessEqual(pen.bounds[3], cc["hhea"].ascent)
                self.assertGreaterEqual(pen.bounds[1], cc["hhea"].descent)
            R.remove(root, lambda m: None)
            self.assertFalse(fontmerge.has_arabic(root / "Fonts" / "VL-Gothic-Regular.ttf"))


if __name__ == "__main__":
    unittest.main()
