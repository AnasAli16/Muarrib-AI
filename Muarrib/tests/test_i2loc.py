"""I2 Localization tables inside Unity assets."""
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import i2loc  # noqa: E402

NEVA = Path("F:/SteamLibrary/steamapps/common/Neva/Neva_Data/resources.assets")


def s(v: str) -> bytes:
    b = v.encode()
    return struct.pack("<i", len(b)) + b + bytes(-len(b) % 4)


def i(v: int) -> bytes:
    return struct.pack("<i", v)


def table(terms, langs, extra=0, desc=False, touch=True) -> bytes:
    out = bytes(12) + i(1) + bytes(12) + s("I2Languages") + bytes(4) + i(0) * extra
    out += i(len(terms))
    for name, cols in terms:
        out += s(name) + i(0) + (s("a note") if desc else b"")
        out += i(len(cols)) + b"".join(s(c) for c in cols)
        out += i(len(cols)) + bytes(len(cols)) + bytes(-len(cols) % 4)
        if touch:
            out += i(0)
    out += i(0) + i(1) + s("")
    out += i(len(langs)) + b"".join(s(n) + s(c) + i(0) for n, c in langs)
    out += i(0) * 3 + s("") * 4 + i(0) * 3 + bytes(4) + i(0)  # the tail is copied, never parsed
    return out


TERMS = [("Menu/Start", ["", "Start Game", "Empezar"]), ("Menu/Quit", ["", "Quit", "Salir"]),
         ("Menu/Empty", ["", "", "Nada"])]
LANGS = [("Description", ""), ("English", "en"), ("Spanish", "es")]


class Table(unittest.TestCase):
    def test_versions(self):
        for extra in (0, 2):
            for desc in (False, True):
                for touch in (False, True):
                    t = i2loc.Table(table(TERMS, LANGS, extra, desc, touch))
                    self.assertEqual(t.languages, LANGS)
                    self.assertEqual(t.texts(t.column("en")), ["Start Game", "Quit"])

    def test_rebuild_only_changes_the_english_column(self):
        raw = table(TERMS, LANGS, extra=2)
        t = i2loc.Table(raw)
        new, n = t.rebuilt(1, {"Start Game": "ابدأ اللعب", "Quit": "خروج"})
        self.assertEqual(n, 2)
        t2 = i2loc.Table(new)
        self.assertEqual(t2.texts(1), ["ابدأ اللعب", "خروج"])
        self.assertEqual(t2.texts(2), ["Empezar", "Salir", "Nada"])
        self.assertEqual(new[-60:], raw[-60:])  # the rest copied byte for byte

    def test_unknown_layout_is_refused(self):
        with self.assertRaises(i2loc.BadLayout):
            i2loc.Table(table(TERMS, LANGS)[:-200])
        with self.assertRaises(i2loc.BadLayout):
            i2loc.Table(table(TERMS, LANGS, extra=2)).column("ar")

    @unittest.skipUnless(NEVA.is_file(), "Neva is not installed")
    def test_neva_write_and_restore(self):
        from muarrib.core import integrity
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "Neva" / "Neva_Data"
            data.mkdir(parents=True)
            f = data / "resources.assets"
            # the game's original (Neva itself may be arabized already)
            bak = NEVA.with_name(NEVA.name + ".muarrib.bak")
            shutil.copy2(bak if bak.is_file() else NEVA, f)
            for side in NEVA.parent.glob("resources.assets.resS"):
                shutil.copy2(side, data / side.name)
            original = f.read_bytes()
            root = data.parent
            texts = i2loc.collect(root)
            self.assertIn("Choose a level of difficulty", texts)
            n = i2loc.write(root, {"Choose a level of difficulty": "اختر مستوى الصعوبة", "Yes": "نعم"},
                            "none", log=lambda m: None)
            self.assertGreaterEqual(n, 2)  # "Yes" is in several entries
            import UnityPy
            env = UnityPy.load(f.read_bytes())
            o = next(o for o in env.objects if o.type.name == "MonoBehaviour" and o.peek_name() == "I2Languages")
            t = i2loc.Table(o.get_raw_data())
            got = t.texts(t.column("en"))
            self.assertIn("اختر مستوى الصعوبة", got)
            self.assertIn("نعم", got)
            self.assertEqual(i2loc.collect(root)[0], "Choose a level of difficulty")  # reads the original
            self.assertEqual(integrity.file_state(f), "ok")
            from muarrib.adapters import unity_fonts
            unity_fonts.restore(root, lambda m: None)
            self.assertEqual(f.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
