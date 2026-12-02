"""Ren'Py adapter: a tiny fake game (compiled scripts, an .rpa archive, an English and a partial
official Arabic translation) built on the fly, so no real game is needed."""
import pickle
import struct
import sys
import tempfile
import types
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import renpy  # noqa: E402
from muarrib.adapters.renpy_files import GameFiles, load_rpyc  # noqa: E402
from muarrib.core.cache import TranslationCache  # noqa: E402
from muarrib.core.translator import Settings, Translator  # noqa: E402

# Stand-ins for Ren'Py's own classes, only to write compiled scripts like Ren'Py does
_ast = types.ModuleType("renpy.ast")
sys.modules.setdefault("renpy", types.ModuleType("renpy"))
sys.modules["renpy.ast"] = _ast


def _cls(name):
    c = type(name, (), {"__module__": "renpy.ast"})
    setattr(_ast, name, c)
    return c


Say, Translate, EndTranslate, TranslateString, UserStatement, Init, Label = (
    _cls(n) for n in ("Say", "Translate", "EndTranslate", "TranslateString", "UserStatement", "Init", "Label"))


def node(cls, **kw):
    o = cls()
    o.__dict__.update(kw)
    return o


def rpyc(stmts) -> bytes:
    payload = zlib.compress(pickle.dumps(({"version": 5}, stmts), protocol=2))
    start = 10 + 12 * 2
    return b"RENPY RPC2" + struct.pack("<III", 1, start, len(payload)) + struct.pack("<III", 0, 0, 0) + payload


def rpa(files: dict[str, bytes]) -> bytes:
    key = 0x42424242
    body, index, pos = b"", {}, 34
    for name, data in files.items():
        index[name] = [(pos ^ key, len(data) ^ key, b"")]
        body += data
        pos += len(data)
    head = f"RPA-3.0 {pos:016x} {key:08x}\n".encode()
    assert len(head) == 34
    return head + body + zlib.compress(pickle.dumps(index, protocol=2))


def tl_block(lang, ident, text, who=None, voice=None, with_=None):
    block = []
    if voice:
        block.append(node(UserStatement, line=f'voice "{voice}"', translatable=True))
    block.append(node(Say, who=who, what=text, with_=with_))
    return [node(Translate, identifier=ident, language=lang, block=block), node(EndTranslate)]


def make_game(d: Path) -> Path:
    root = d / "Game"
    g = root / "game"
    (root / "renpy").mkdir(parents=True)
    g.mkdir()
    original = [node(Label, name="start", block=[node(Say, who=None, what=f"Русский текст {i}") for i in range(5)])]
    english = (tl_block("english", "start_1", "Anton opened the door.")
               + tl_block("english", "start_2", "Hello, \"friend\"!", who="ant", voice="v/1.ogg")
               + tl_block("english", "start_3", "Where is Anton?", with_="hpunch")
               + tl_block("english", "start_4", "It was {i}cold{/i}.")
               + [node(Init, block=[node(TranslateString, language="english", old="Антон", new="Anton"),
                                    node(TranslateString, language="english", old="Начать", new="Start")])])
    arabic = (tl_block("arabic", "start_1", ".فتح أنطون الباب")         # punctuation moved to the front
              + tl_block("arabic", "start_2", "")                          # empty = not translated yet
              + tl_block("arabic", "start_old", ".سطر من نسخة قديمة")
              + [node(Init, block=[node(TranslateString, language="arabic", old="Антон", new="أنطون")])])
    for i in range(30):  # enough lines for the punctuation check to decide
        english += tl_block("english", f"x_{i}", f"Line {i}.")
        arabic += tl_block("arabic", f"x_{i}", f".سطر {i}")
    (g / "archive.rpa").write_bytes(rpa({"script.rpyc": rpyc(original), "tl/english/script.rpyc": rpyc(english)}))
    (g / "tl" / "arabic").mkdir(parents=True)
    (g / "tl" / "arabic" / "script.rpyc").write_bytes(rpyc(arabic))
    (g / "font").mkdir()
    (g / "font" / "main.ttf").write_bytes(b"font")
    return root


class Fake:
    name, batch_size, parallel = "fake", 50, 1

    def translate_batch(self, texts, ctx):
        return [f"ع:{t}" for t in texts]


class RenpyFiles(unittest.TestCase):
    def test_archive_and_scripts(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_game(Path(d))
            gf = GameFiles(root / "game")
            self.assertIn("tl/english/script.rpyc", gf.names())
            self.assertIn("tl/arabic/script.rpyc", gf.names())  # loose file
            stmts = load_rpyc(gf.read("tl/english/script.rpyc"))
            self.assertEqual(stmts[0].get("identifier"), "start_1")

    def test_untrusted_pickle_runs_nothing(self):
        class Evil:
            def __reduce__(self):
                return (print, ("pwned",))
        data = zlib.compress(pickle.dumps(({}, [Evil()])))
        stmts = load_rpyc(data)
        self.assertNotEqual(stmts[0], None)
        self.assertNotIsInstance(stmts[0], type(None))

    def test_defaultdict_in_script(self):
        import collections
        stmts = load_rpyc(zlib.compress(pickle.dumps(({}, [collections.defaultdict(list, {"a": [1]})]))))
        self.assertEqual(dict(stmts[0]), {"a": [1]})


class RenpyText(unittest.TestCase):
    def test_quote(self):
        self.assertEqual(renpy.quote('a "b"\\c\nd'), '"a \\"b\\"\\\\c\\nd"')

    def test_unflip(self):
        self.assertEqual(renpy.unflip_punctuation(".مرحبا"), "مرحبا.")
        self.assertEqual(renpy.unflip_punctuation(".و تجادل في شيء ما..."), "...و تجادل في شيء ما.")
        self.assertEqual(renpy.unflip_punctuation("?!لماذا"), "لماذا!?")
        self.assertEqual(renpy.unflip_punctuation("Hello."), "Hello.")


class RenpyRun(unittest.TestCase):
    def test_full_run(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_game(Path(d))
            cache = TranslationCache("rp", Path(d))
            tr = Translator(Settings(game_name="rp", provider="local"), cache, log=lambda m: None)
            tr._provider = Fake()
            gloss = Path(d) / "glossary.json"
            renpy.run(root, tr, "none", lambda m: None, lambda a, b: None, lambda: False, glossary_file=gloss)

            g = root / "game"
            out = (g / "tl" / renpy.LANG / "script.rpy").read_text(encoding="utf-8")
            # official Arabic kept, punctuation put back; the rest from the model
            self.assertIn('translate muarrib start_1:\n    "فتح أنطون الباب."', out)
            self.assertIn('    voice "v/1.ogg"\n    ant "ع:Hello, \\"friend\\"!"', out)
            self.assertIn('"ع:Where is Anton?" with hpunch', out)
            self.assertIn('ع:It was {i}cold{/i}.', out)
            self.assertNotIn("start_old", out)        # outdated official lines are not written
            self.assertIn('old "Антон"\n    new "أنطون"', out)
            self.assertIn('old "Начать"\n    new "ع:Start"', out)
            self.assertIn('"Anton": "أنطون"', gloss.read_text(encoding="utf-8"))

            setup = (g / renpy.SETUP_FILE).read_text(encoding="utf-8")
            self.assertIn('("font/main.ttf", b, i)', setup)
            self.assertTrue((g / renpy.FONT_FILE).is_file())
            self.assertNotIn("\\ ", out + setup)  # an invalid Python escape where Ren'Py evals strings
            self.check_setup_runs(setup)

            renpy.remove(root, lambda m: None)
            self.assertFalse((g / "tl" / renpy.LANG).exists())
            self.assertFalse((g / renpy.SETUP_FILE).exists())
            self.assertTrue((g / "archive.rpa").exists())
            cache.close()

    def check_setup_runs(self, setup: str):
        """Run the setup's init 1500 block as Ren'Py would, against a stand-in translator."""
        code = setup.split("init 1500 python:\n", 1)[1]
        code = "\n".join(line[4:] for line in code.splitlines())

        class Strings:
            def __init__(self, d):
                self.translations = d

        tl = types.SimpleNamespace(
            language_translates={("a_1", "english"): "EN", ("a_1", "muarrib"): "AR", ("b_2", "english"): "EN2"},
            strings={"english": Strings({"Начать": "Start", "Выход": "Exit"}),
                     "muarrib": Strings({"Начать": "ابدأ"})})
        config = types.SimpleNamespace(font_replacement_map={}, language=None, ftfont_scale={},
                                       ftfont_vertical_extent_scale={})
        fake_renpy = types.SimpleNamespace(game=types.SimpleNamespace(script=types.SimpleNamespace(translator=tl)))
        prefs = types.SimpleNamespace(language="muarrib")
        exec(code, {"renpy": fake_renpy, "config": config, "_preferences": prefs})
        self.assertEqual(tl.language_translates["a_1", "english"], "AR")
        self.assertEqual(tl.language_translates["b_2", "english"], "EN2")  # untranslated stays English
        self.assertEqual(tl.strings["english"].translations, {"Начать": "ابدأ", "Выход": "Exit"})
        self.assertEqual(config.language, "english")  # left over from the old forced language
        self.assertEqual(config.font_replacement_map["font/main.ttf", True, False][0], renpy.FONT_FILE)
        line = config.ftfont_scale[renpy.FONT_FILE] * config.ftfont_vertical_extent_scale[renpy.FONT_FILE] * 1.84
        self.assertAlmostEqual(line, 1.1, delta=0.05)  # Changa's lines as tall as a usual game font's

    def test_english_original_is_refused_clearly(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "G"
            (root / "renpy").mkdir(parents=True)
            (root / "game").mkdir()
            (root / "game" / "script.rpyc").write_bytes(rpyc([node(Say, who=None, what="Hello there")]))
            with self.assertRaises(RuntimeError):
                renpy.read_source(root, lambda m: None)


if __name__ == "__main__":
    unittest.main()
