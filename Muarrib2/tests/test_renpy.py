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


Say, Translate, EndTranslate, TranslateString, UserStatement, Init, Label, Menu = (
    _cls(n) for n in ("Say", "Translate", "EndTranslate", "TranslateString", "UserStatement", "Init", "Label",
                      "Menu"))


def node(cls, **kw):
    o = cls()
    o.__dict__.update(kw)
    return o


def rpyc(stmts, slot2=None) -> bytes:
    """A compiled script; slot2: the script after Ren'Py's static transforms (translate blocks)."""
    payloads = [zlib.compress(pickle.dumps(({"version": 5}, s), protocol=2))
                for s in ([stmts] + ([slot2] if slot2 is not None else []))]
    start = 10 + 12 * (len(payloads) + 1)
    table, body = b"", b""
    for n, p in enumerate(payloads, 1):
        table += struct.pack("<III", n, start + len(body), len(p))
        body += p
    return b"RENPY RPC2" + table + struct.pack("<III", 0, 0, 0) + body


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

    def translate_batch(self, texts, ctx, before=None, notes=None):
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
            # who speaks each line goes to the model as a note
            src = renpy.read_source(root, lambda m: None)
            notes = renpy.speaker_notes(src)
            self.assertEqual(notes.get('Hello, "friend"!'), "spoken by the character 'ant'")
            # the shown name and its gender (names page), and the player
            notes = renpy.speaker_notes(src, {"ant": "Antonia"}, {"Antonia": "female"})
            self.assertEqual(notes.get('Hello, "friend"!'), "spoken by Antonia (female)")
            notes = renpy.speaker_notes(src, {"ant": "@player"})
            self.assertEqual(notes.get('Hello, "friend"!'), "spoken by the player")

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

    def check_setup_runs(self, setup: str, text_mod=None):
        """Run the setup's init 1500 block as Ren'Py would, against a stand-in translator.
        text_mod: a stand-in for renpy.text.text (its Layout gets the RTL patch)."""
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
                                       ftfont_vertical_extent_scale={}, change_language_callbacks=[])
        fake_renpy = types.SimpleNamespace(game=types.SimpleNamespace(script=types.SimpleNamespace(translator=tl)))
        if text_mod is not None:
            fake_renpy.text = types.SimpleNamespace(text=text_mod)
        prefs = types.SimpleNamespace(language="muarrib")
        # a game from Ren'Py's template: dialogue aligned left, choices centered
        gui = types.SimpleNamespace(dialogue_text_xalign=0.0, choice_button_text_xalign=0.5, dialogue_width=1350)
        style = types.SimpleNamespace(say_dialogue=types.SimpleNamespace(), nvl_dialogue=types.SimpleNamespace(),
                                      history_text=types.SimpleNamespace(),
                                      choice_button_text=types.SimpleNamespace())
        exec(code, {"renpy": fake_renpy, "config": config, "_preferences": prefs, "gui": gui, "style": style})
        self.assertEqual(style.say_dialogue.text_align, 1.0)             # left paragraphs go right
        self.assertEqual(style.say_dialogue.min_width, 1350)             # one-line text too
        self.assertFalse(hasattr(style.nvl_dialogue, "min_width"))       # no width known: left alone
        self.assertFalse(hasattr(style.choice_button_text, "xalign"))    # centered stays centered
        # the template's deferred style statements run at each language change, after our code
        style.say_dialogue.text_align = 0.0
        for cb in config.change_language_callbacks:
            cb()
        self.assertEqual(style.say_dialogue.text_align, 1.0)
        self.assertEqual(tl.language_translates["a_1", "english"], "AR")
        self.assertEqual(tl.language_translates["b_2", "english"], "EN2")  # untranslated stays English
        self.assertEqual(tl.strings["english"].translations, {"Начать": "ابدأ", "Выход": "Exit"})
        self.assertEqual(config.language, "english")  # left over from the old forced language
        self.assertEqual(config.font_replacement_map["font/main.ttf", True, False][0], renpy.FONT_FILE)
        line = config.ftfont_scale[renpy.FONT_FILE] * config.ftfont_vertical_extent_scale[renpy.FONT_FILE] * 1.84
        self.assertAlmostEqual(line, 1.1, delta=0.05)  # Changa's lines as tall as a usual game font's

    def test_rtl_tagged_pieces_keep_their_place(self):
        """Ren'Py 8.0 laid the pieces of an RTL paragraph (split by {color} etc.) out left to right:
        "...من {color}Scarlet Hollow{/color}." showed the name at the start of the line."""
        import importlib.util
        layout_src = (
            "from __future__ import division\n"
            "class Layout(object):\n"
            "    def __init__(self, paragraphs):\n"
            "        self.order, self.typed = [], []\n"
            "        for p in paragraphs:\n"
            "            p, rtl = self.rtl_paragraph(p)\n"
            "            seg_glyphs = [(ts, list(s)) for ts, s in p]\n"
            "            if rtl:\n"
            "                for ts, glyphs in seg_glyphs:\n"
            "                    glyphs.reverse()\n"
            "            self.order.append([ts for ts, s in p])\n"
            "            for ts, glyphs in seg_glyphs:\n"
            "                self.typed.append(ts)\n"
            "    def rtl_paragraph(self, p):\n"
            "        return list(p), any(ord(c) > 0x5ff for ts, s in p for c in s)\n")
        with tempfile.TemporaryDirectory() as d:
            g = Path(d)
            (g / "fake_text.py").write_text(layout_src, encoding="utf-8")
            spec = importlib.util.spec_from_file_location("fake_text", g / "fake_text.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            font = g / "f.ttf"
            font.write_bytes(b"x")
            renpy.write_setup(g, ["font/main.ttf"], font, "english", lambda m: None)
            self.check_setup_runs((g / renpy.SETUP_FILE).read_text(encoding="utf-8"), text_mod=mod)
            lay = mod.Layout([[("ar", "لقد اقتربت من "), ("name", "Scarlet Hollow"), ("dot", ".")],
                              [("en", "Hello "), ("b", "you")]])
            self.assertEqual(lay.order, [["dot", "name", "ar"], ["en", "b"]])  # placed right to left
            self.assertEqual(lay.typed, ["ar", "name", "dot", "en", "b"])     # typed in reading order
            self.assertTrue(mod.Layout._muarrib_rtl)

    def test_text_size_from_muarrib(self):
        with tempfile.TemporaryDirectory() as d:
            g = Path(d)
            font = g / "f.ttf"
            font.write_bytes(b"x")
            renpy.write_setup(g, [], font, "english", lambda m: None, text_scale=1.2)
            setup = (g / renpy.SETUP_FILE).read_text(encoding="utf-8")
            self.assertIn(f'config.ftfont_scale["{renpy.FONT_FILE}"] = {round(renpy.FONT_SCALE * 1.2, 3)}', setup)
            self.assertIn(f'config.ftfont_vertical_extent_scale["{renpy.FONT_FILE}"] = {renpy.LINE_SCALE}', setup)

    def test_final_yeh_has_two_dots_side_by_side(self):
        from fontTools.ttLib import TTFont
        src = renpy.FONTS / "Changa_Bold.ttf"
        if not src.is_file():
            self.skipTest("Changa_Bold.ttf غير موجود")
        with tempfile.TemporaryDirectory() as d:
            renpy.install_font(src, Path(d) / "f.ttf")
            f = TTFont(str(Path(d) / "f.ttf"))
            comps = f["glyf"][f.getBestCmap()[0xFEF2]].components
            dots = comps[1:]
            self.assertEqual(len(dots), 2)                  # two dots, not one stacked pair
            self.assertEqual(dots[0].y, dots[1].y)          # on one line
            self.assertGreater(abs(dots[0].x - dots[1].x), 100)
            # Ren'Py 8.0 shapes into presentation forms itself: isolated alef, dal, reh, waw and
            # lam-alef must be in the font (they were empty in Changa, so the letters vanished)
            cmap = f.getBestCmap()
            for u in (0xFE8D, 0xFEA9, 0xFEAD, 0xFEED, 0xFEE9, 0xFEFB, 0xFEF2):
                self.assertIn(u, cmap, hex(u))

    def test_service_font_size_setting(self):
        import muarrib.service as service
        with tempfile.TemporaryDirectory() as d:
            old = service.SETTINGS_FILE
            service.SETTINGS_FILE = Path(d) / "settings.json"
            try:
                s = service.Service()
                s.cfg = {}
                self.assertFalse(s.set_font_size(120)["ok"])  # no game yet
                s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=Path(d) / "My Game")
                self.assertEqual(s._font_size(), 100)
                self.assertEqual(s.set_font_size(123)["font_size"], 125)  # steps of 5
                self.assertEqual(s.set_font_size(999)["font_size"], service.FONT_SIZE_MAX)
                self.assertEqual(s._font_size(), service.FONT_SIZE_MAX)
                self.assertEqual(s.cfg["game_font_sizes"], {"My Game": service.FONT_SIZE_MAX})
                s.detection.engine = "klei"
                self.assertTrue(s.set_font_size(90)["ok"])   # the font mod's letters are scaled
                s.detection.engine = "unity_il2cpp"
                self.assertTrue(s.set_font_size(90)["ok"])  # saved for every engine (the «font and display» page notes which write it)
            finally:
                service.SETTINGS_FILE = old

    def test_game_font_choice(self):
        """Each game can have its own Arabic font, picked from the fonts folder."""
        import shutil
        from unittest import mock
        import muarrib.service as service
        from muarrib.core.fontmerge import arabic_fonts
        black = renpy.FONTS / "Changa_Black.ttf"
        if not black.is_file():
            self.skipTest("Changa_Black.ttf غير موجود")
        with tempfile.TemporaryDirectory() as d:
            fonts = Path(d) / "fonts"
            fonts.mkdir()
            shutil.copy2(renpy.FONTS / "Changa_Bold.ttf", fonts)
            (fonts / "latin.ttf").write_bytes(b"not a font")
            other = Path(d) / "Changa_Black.ttf"
            shutil.copy2(black, other)
            with mock.patch.object(service, "FONTS_DIR", fonts), \
                    mock.patch.object(service, "SETTINGS_FILE", Path(d) / "settings.json"):
                s = service.Service()
                s.cfg = {}
                s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=Path(d) / "Game")
                self.assertEqual([f["file"] for f in s.font_list()["fonts"]], ["Changa_Bold.ttf"])
                self.assertFalse(s.add_font(str(fonts / "latin.ttf"))["ok"])        # no Arabic letters
                self.assertEqual(s.add_font(str(other))["file"], "Changa_Black.ttf")  # copied in
                self.assertFalse(s.set_game_font("missing.ttf")["ok"])
                s.set_game_font("Changa_Black.ttf")
                self.assertEqual(s._game_font(), fonts / "Changa_Black.ttf")
                self.assertTrue(s.font_preview("Changa_Black.ttf")["url"].startswith("data:font/ttf;base64,"))
                s.set_game_font("")
                self.assertIsNone(s._game_font())                                    # back to Changa Bold
            self.assertEqual(arabic_fonts(other), [other])                           # one chosen file
            # Ren'Py: the chosen font goes in, with a line extent for its own line height
            g = Path(d) / "g"
            g.mkdir()
            renpy.write_setup(g, [], renpy._font(other), None, lambda m: None)
            setup = (g / renpy.SETUP_FILE).read_text(encoding="utf-8")
            em = renpy.line_em(other)
            self.assertIn(f"= {round(renpy.LINE_TARGET / (renpy.FONT_SCALE * em), 3)}", setup)

    def test_setup_runs_on_renpy_6(self):
        """Ren'Py 6 has no config.ftfont_scale and no gui module: the setup checks for both, and
        a font copy with the size built in is there for it."""
        with tempfile.TemporaryDirectory() as d:
            g = Path(d)
            renpy.write_setup(g, ["a.ttf"], renpy._font(None), None, lambda m: None)
            setup = (g / renpy.SETUP_FILE).read_text(encoding="utf-8")
            self.assertIn('if hasattr(config, "ftfont_scale"):', setup)
            self.assertIn('_muarrib_gui = globals().get("gui")', setup)
            self.assertNotIn("getattr(gui,", setup)
            self.assertTrue((g / renpy.OLD_FONT_FILE).is_file())
            em = renpy.line_em(g / renpy.OLD_FONT_FILE)
            self.assertAlmostEqual(em, renpy.LINE_TARGET, delta=0.05)

    def test_old_renpy_ids_computed_like_renpy(self):
        """Ren'Py 6/7 keeps no ids in the .rpyc: they are the md5 of each line's code after the
        last label, as Ren'Py's Restructurer computes them (Sakura Angels: all 3226 matched)."""
        import hashlib

        def ident(label, code):
            return label + "_" + hashlib.md5(code.encode("utf-8") + b"\r\n").hexdigest()[:8]

        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "G"
            (root / "renpy").mkdir(parents=True)
            (root / "game").mkdir()
            say = [node(Say, who="e", what="Hi  there", attributes=None, with_=None, interact=True),
                   node(Say, who="e", what="Hi  there", attributes=None, with_=None, interact=True)]
            script = [node(Label, name="start", hide=False, block=say)]
            (root / "game" / "script.rpyc").write_bytes(rpyc(script))
            src = renpy.read_source(root, lambda m: None)
            first = ident("start", 'e "Hi \\ there"')
            self.assertEqual([b.identifier for b in src.blocks], [first, first + "_1"])
            self.assertEqual(src.blocks[0].texts, ["Hi  there"])

    def test_english_original_game(self):
        """A game written in English with no tl: its lines (slot 2 of the .rpyc, in translate None
        blocks), menu choices and _() strings; our blocks replace the default ones."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "G"
            g = root / "game"
            (root / "renpy").mkdir(parents=True)
            g.mkdir()
            plain = [node(Label, name="start", block=[node(Say, who="mc", what="Hello there.")])]
            choice = node(Menu, items=[("Run away", "True", [node(Say, who=None, what="You run.")]),
                                       ("Stay", "True", [])])
            restructured = [node(Label, name="start", block=(
                tl_block(None, "start_1a2b3c4d", "Hello there.", who="mc") + [choice]))]
            # the choice's own line is inside the menu: restructured there too
            choice.items[0] = ("Run away", "True", tl_block(None, "start_5e6f7a8b", "You run."))
            (g / "archive.rpa").write_bytes(rpa({"script.rpyc": rpyc(plain, slot2=restructured),
                                                 "screens.rpy": b'textbutton _("Start") action Start()\n'
                                                                b'define s = Character("Stranger", color="#fff")\n'
                                                                b'define p = Character("[player_name]")\n'}))
            cache = TranslationCache("en", Path(d))
            tr = Translator(Settings(game_name="en", provider="local"), cache, log=lambda m: None)
            tr._provider = Fake()
            renpy.run(root, tr, "none", lambda m: None, lambda a, b: None, lambda: False)
            cache.close()
            out = (g / "tl" / renpy.LANG / "script.rpy").read_text(encoding="utf-8")
            self.assertIn('translate muarrib start_1a2b3c4d:\n    mc "ع:Hello there."', out)
            self.assertIn('translate muarrib start_5e6f7a8b:\n    "ع:You run."', out)
            self.assertIn('old "Run away"\n    new "ع:Run away"', out)
            strings = (g / "tl" / renpy.LANG / "screens.rpy").read_text(encoding="utf-8")
            self.assertIn('old "Start"\n    new "ع:Start"', strings)
            # the name box: Ren'Py looks speakers' names up in the strings
            self.assertIn('old "Stranger"\n    new "ع:Stranger"', strings)
            self.assertNotIn("player_name", strings)

            setup = (g / renpy.SETUP_FILE).read_text(encoding="utf-8")
            code = "\n".join(line[4:] for line in setup.split("init 1500 python:\n", 1)[1].splitlines())

            class Strings:
                def __init__(self, d):
                    self.translations = d

            tl = types.SimpleNamespace(
                default_translates={"start_1a2b3c4d": "EN"},
                language_translates={("start_1a2b3c4d", "muarrib"): "AR", ("gone_1", "muarrib"): "AR2"},
                strings={None: Strings({}), "muarrib": Strings({"Start": "ابدأ"})})
            config = types.SimpleNamespace(font_replacement_map={}, language=None, ftfont_scale={},
                                           ftfont_vertical_extent_scale={})
            fake_renpy = types.SimpleNamespace(game=types.SimpleNamespace(script=types.SimpleNamespace(translator=tl)))
            exec(code, {"renpy": fake_renpy, "config": config,
                        "_preferences": types.SimpleNamespace(language=None),
                        "gui": types.SimpleNamespace(), "style": types.SimpleNamespace()})
            self.assertEqual(tl.default_translates, {"start_1a2b3c4d": "AR"})  # no new ids added
            self.assertEqual(tl.strings[None].translations, {"Start": "ابدأ"})
            self.assertIsNone(config.language)


if __name__ == "__main__":
    unittest.main()
