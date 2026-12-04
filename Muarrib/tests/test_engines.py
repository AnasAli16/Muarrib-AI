"""Engine registry, the text-vs-code filter, asar archives and the TyranoScript engine."""
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.adapters import asar, engines, tyrano  # noqa: E402
from muarrib.core import detector, textfilter  # noqa: E402


class TextFilter(unittest.TestCase):
    def test_code_values(self):
        for s in ["ui_saveslot_move", "mdhr_logo_sting", "Menu.Title", "bgm/title.ogg", "PlayerController",
                  "isEnabled", "MAIN_MENU_TITLE", "lvl3_boss", "-", "100%", "https://x.com/a",
                  "3f2504e0-4f89-11d3-9a0c-0305e82c3301", "#ff00aa", "data/scenario/first.ks",
                  "function() { return 1; }"]:
            self.assertEqual(textfilter.classify(s)[0], "code", s)

    def test_player_text(self):
        for s in ["Start Game", "Choose a level of difficulty", "Wait — don't go……", "Hello!",
                  "待って、行かないで", "Options", "Well-known", "Level 2"]:
            self.assertEqual(textfilter.classify(s)[0], "text", s)

    def test_unsure(self):
        self.assertEqual(textfilter.classify("none")[0], "maybe")
        self.assertEqual(textfilter.classify("OK")[0], "maybe")
        self.assertTrue(textfilter.is_text("none", keep_maybe=True))
        self.assertFalse(textfilter.is_text("none"))


class AsarArchive(unittest.TestCase):
    def test_roundtrip_and_replace(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "app.asar"
            asar.build(p, {"index.html": b"<html></html>", "data/scenario/first.ks": b"Hello",
                           "big.bin": bytes(range(256)) * 100})
            a = asar.Asar(p)
            self.assertEqual(sorted(a.names()), ["big.bin", "data/scenario/first.ks", "index.html"])
            self.assertEqual(a.read("data/scenario/first.ks"), b"Hello")
            out = Path(d) / "new.asar"
            a.save(out, {"data/scenario/first.ks": "مرحبا".encode()}, {"data/others/x.css": b"a{}"})
            b = asar.Asar(out)
            self.assertEqual(b.read("data/scenario/first.ks").decode(), "مرحبا")
            self.assertEqual(b.read("big.bin"), bytes(range(256)) * 100)
            self.assertEqual(b.read("data/others/x.css"), b"a{}")
            self.assertIn("integrity", b.files["data/scenario/first.ks"])


KS = """*start
[cm]
[chara_new name="akane" jname="Akane" storage="chara/akane.png"]
; a comment
#akane
Hello, I'm Akane.[l][r]
Nice to meet you![p]
#Old Man
[font color="0xff0000"]Who goes there?[resetfont][p]
#
[glink text="Go left" target=*left x=100]
[glink text='Go right' target=*right]
@ptext text=Chapter&nbsp;One layer=0
[iscript]
var s = "do not translate";
[endscript]
[jump storage="next.ks" target=*start]
"""


class FakeTr:
    def __init__(self):
        self.seen = []

    def translate_all(self, texts, progress=None, should_stop=None, cache_only=False):
        texts = list(texts)
        self.seen += texts
        table = {"Hello, I'm Akane.": "مرحبا، أنا أكاني.", "Nice to meet you!": "تشرفت بلقائك!",
                 "Who goes there?": "من هناك؟", "Go left": "اذهب يساراً", "Go right": "اذهب يميناً",
                 "Akane": "أكاني", "Old Man": "العجوز", "Chapter&nbsp;One": "الفصل الأول",
                 "Return to the title screen?": "العودة إلى الشاشة الرئيسية؟"}
        return {t: table[t] for t in texts if t in table}


class KagScript(unittest.TestCase):
    def test_parse(self):
        slots = tyrano.parse_ks(KS, tyrano.chara_ids(KS))
        got = [(s.kind, s.text) for s in slots]
        self.assertIn(("attr", "Akane"), got)          # chara_new jname
        self.assertIn(("text", "Hello, I'm Akane."), got)
        self.assertIn(("text", "Nice to meet you!"), got)
        self.assertIn(("name", "Old Man"), got)         # not a character id: shown as written
        self.assertNotIn(("name", "akane"), got)        # an id: Tyrano shows its jname
        self.assertIn(("text", "Who goes there?"), got)
        self.assertIn(("attr", "Go left"), got)
        self.assertIn(("attr", "Go right"), got)
        self.assertIn(("attr", "Chapter&nbsp;One"), got)
        self.assertFalse(any("do not translate" in t for _, t in got))
        self.assertFalse(any("next.ks" in t or "akane.png" in t for _, t in got))

    def test_apply_keeps_tags_and_structure(self):
        slots = tyrano.parse_ks(KS, tyrano.chara_ids(KS))
        out, n = tyrano.apply_ks(KS, slots, FakeTr().translate_all([s.text for s in slots]), "none")
        self.assertEqual(n, 8)
        self.assertIn("مرحبا، أنا أكاني.[l][r]", out)
        self.assertIn('[font color="0xff0000"]من هناك؟[resetfont][p]', out)
        self.assertIn('[glink text="اذهب يساراً" target=*left x=100]', out)
        self.assertIn("[glink text='اذهب يميناً' target=*right]", out)
        self.assertIn('@ptext text="الفصل الأول" layer=0', out)
        self.assertIn('jname="أكاني"', out)
        self.assertIn("#العجوز", out)
        self.assertIn("#akane", out)
        self.assertIn('var s = "do not translate";', out)
        self.assertEqual(len(out.split("\n")), len(KS.split("\n")))

    def test_macro_params_and_new_lang_js(self):
        slots = tyrano.parse_ks('[glink text="%text" target=*a]\n[glink text="家に帰る" target=*b]\n', set())
        self.assertEqual([s.text for s in slots], ["家に帰る"])
        js = 'window.tyrano_lang = {\n word: {\n  go_title: "タイトルに戻ります。",\n  tag: "タグ",\n }\n};'
        self.assertEqual(tyrano.lang_texts(js), ["タイトルに戻ります。", "タグ"])
        out, n = tyrano.apply_lang(js, {"タグ": "وسم"}, "none")
        self.assertEqual(n, 1)
        self.assertIn('tag: "وسم"', out)

    def test_font_names_only(self):
        class Box:
            def read(self, n):
                return (b".a{font-family:'Quicksand', sans-serif/*{ffDefault}*/, Arial;}"
                        b".b{font-family:@\xef\xbc\xad\xef\xbc\xb3 x}")
        self.assertEqual(tyrano.font_families(Box(), ["tyrano/x.css"]), ["Quicksand", "Arial"])

    def test_shape_mode_keeps_logical_order(self):
        from muarrib.core import arabic
        s = arabic.prepare("من هناك؟", "shape")
        self.assertNotEqual(s, "من هناك؟")                         # letters joined (presentation forms)
        self.assertEqual(arabic.prepare("أهلاً Akane", "shape").split()[-1], "Akane")  # not reordered


def make_game(base: Path) -> dict:
    files = {
        "index.html": "<html><head><title>x</title></head><body></body></html>",
        "tyrano/tyrano.css": ".message_inner { font-family: 'MS Gothic', serif; }",
        "tyrano/lang.js": 'var tyrano_lang = {"word":{"go_title":"Return to the title screen?","ok":"OK"}};',
        "data/system/Config.tjs": ";userFace = Klee One;",
        "data/scenario/first.ks": KS,
    }
    return {k: v.encode("utf-8") for k, v in files.items()}


class TyranoGame(unittest.TestCase):
    def _check(self, root: Path):
        d = detector.detect(root)
        self.assertEqual(d.engine, "tyrano")
        self.assertEqual(d.engine_name, tyrano.NAME)
        self.assertIn("Hello, I'm Akane.", tyrano.collect(root))
        logs = []
        ctx = engines.Ctx(FakeTr(), tyrano.MODE, logs.append)
        self.assertEqual(tyrano.run(root, ctx), 9)  # 8 in the scenario + 1 system message
        box = tyrano.find_box(root)
        ks = box.read("data/scenario/first.ks").decode()  # reads the original (backup)
        self.assertIn("Hello", ks)
        return box

    def test_folder_build(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            app = root / "resources" / "app"
            for n, b in make_game(app).items():
                (app / n).parent.mkdir(parents=True, exist_ok=True)
                (app / n).write_bytes(b)
            self._check(root)
            ks = (app / "data/scenario/first.ks").read_text(encoding="utf-8")
            self.assertNotIn("Hello, I'm Akane.", ks)
            html = (app / "index.html").read_text(encoding="utf-8")
            self.assertIn(tyrano.LINK, html)
            css = (app / tyrano.CSS_NAME).read_text(encoding="utf-8")
            self.assertIn('font-family: "MS Gothic"', css)
            self.assertIn('font-family: "Klee One"', css)
            self.assertTrue((app / tyrano.FONT_NAME).is_file())
            lang = (app / "tyrano/lang.js").read_text(encoding="utf-8")
            self.assertNotIn("Return to the title", lang)
            self.assertIn('"ok":"OK"', lang)  # untranslated stays
            # arabize again: still from the originals, nothing doubled
            tyrano.run(root, engines.Ctx(FakeTr(), tyrano.MODE, lambda s: None))
            self.assertEqual((app / "index.html").read_text(encoding="utf-8").count(tyrano.LINK), 1)
            self.assertTrue(tyrano.remove(root, lambda s: None))
            self.assertEqual((app / "data/scenario/first.ks").read_bytes(), KS.encode())
            self.assertFalse((app / tyrano.OUR_DIR).exists())
            self.assertEqual(list(app.rglob("*.muarrib.*")), [])

    def test_game_one_folder_down(self):
        """Electron builds ship as <Game>-win32-x64 inside the folder Steam installs to."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            inner = root / "Game-win32-x64"
            app = inner / "resources" / "app"
            for n, b in make_game(app).items():
                (app / n).parent.mkdir(parents=True, exist_ok=True)
                (app / n).write_bytes(b)
            (inner / "Game.exe").write_bytes(b"MZ")
            self.assertEqual(detector.detect(root).engine, "tyrano")
            self.assertEqual(tyrano.find_box(root).path, app)

    def test_asar_build(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            (root / "resources").mkdir(parents=True)
            a = root / "resources" / "app.asar"
            asar.build(a, make_game(Path("x")))
            original = a.read_bytes()
            self._check(root)
            new = asar.Asar(a)
            self.assertNotIn("Hello, I'm Akane.", new.read("data/scenario/first.ks").decode())
            self.assertIn(tyrano.CSS_NAME, new.names())
            tyrano.remove(root, lambda s: None)
            self.assertEqual(a.read_bytes(), original)

    def test_nwjs_exe_with_zip(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            root.mkdir()
            exe = root / "Game.exe"
            stub = b"MZ" + b"\0" * 5000
            z = Path(d) / "app.zip"
            with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
                for n, b in make_game(Path("x")).items():
                    zf.writestr(n, b)
            exe.write_bytes(stub + z.read_bytes())
            original = exe.read_bytes()
            self._check(root)
            self.assertTrue(exe.read_bytes().startswith(stub))
            with zipfile.ZipFile(exe) as zf:
                self.assertNotIn("Hello, I'm Akane.", zf.read("data/scenario/first.ks").decode())
                self.assertIn(tyrano.FONT_NAME, zf.namelist())
            tyrano.remove(root, lambda s: None)
            self.assertEqual(exe.read_bytes(), original)


class ArabizeJob(unittest.TestCase):
    def test_text_size_is_not_shadowed(self):
        """A branch assigning `size` inside the job made every other engine fail with
        "cannot access local variable 'size'" (Forever Time)."""
        import types
        from muarrib import service
        job = next(c for c in service.Service.arabize.__code__.co_consts
                   if isinstance(c, types.CodeType) and c.co_name == "job")
        self.assertIn("size", job.co_freevars)
        self.assertNotIn("size", job.co_varnames)


if __name__ == "__main__":
    unittest.main()
