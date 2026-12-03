"""Core checks that must keep passing for every game: run with `run_tests.bat` (no model, no game needed)."""
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import arabic  # noqa: E402
from muarrib.core.cache import TranslationCache, _safe_name  # noqa: E402
from muarrib.core.translator import (LocalLLMProvider, Settings, Translator, looks_bad, protect,  # noqa: E402
                                     restore, should_translate)
from muarrib.adapters import unity  # noqa: E402


class Protect(unittest.TestCase):
    CASES = ["Hello {0}, you have %d coins", "<color=red>Danger</color> ahead", "Press [Jump] to \\C[2]fly\\n",
             "{n}|plural(one=item,other=items)", "Tom &amp; Jerry ${name}", "50%% off %1$s"]

    def test_round_trip(self):
        for s in self.CASES:
            masked, toks = protect(s)
            self.assertTrue(toks, s)
            self.assertEqual(restore(masked, toks), s)

    def test_markers_survive_reordering_and_spaces(self):
        masked, toks = protect("<b>Hi</b>")
        self.assertEqual(restore("⟦ 1 ⟧ مرحبا ⟦0⟧", toks), "</b> مرحبا <b>")

    def test_missing_or_invented_marker_fails(self):
        masked, toks = protect("Hi {0}")
        self.assertIsNone(restore("مرحبا", toks))
        self.assertIsNone(restore("مرحبا ⟦0⟧ ⟦1⟧", toks))


class Filters(unittest.TestCase):
    def test_should_translate(self):
        for s in ("Start Game", "Continue?", "Level 3"):
            self.assertTrue(should_translate(s), s)
        for s in ("", "  ", "123", "12:30", "file.png", "UI_MAIN_TITLE", "https://x.com/a", "---"):
            self.assertFalse(should_translate(s), s)

    def test_looks_bad(self):
        self.assertTrue(looks_bad("Go", ""))
        self.assertTrue(looks_bad("Open the door", "I'm sorry, I can't help with that"))
        self.assertTrue(looks_bad("Run", "هذه جملة طويلة جداً لا تبدو ترجمة لكلمة واحدة أبداً"))
        self.assertTrue(looks_bad("Attack", "공격"))
        self.assertFalse(looks_bad("Sorry, I can't help you.", "آسف، لا أستطيع مساعدتك."))
        self.assertFalse(looks_bad("Attack", "هجوم"))


class ParseModelReply(unittest.TestCase):
    def test_json_variants(self):
        p = LocalLLMProvider._parse
        self.assertEqual(p('```json\n{"0": "نعم"}\n```'), {"0": "نعم"})
        self.assertEqual(p('{"0": "سطر\nثانٍ"}'), {"0": "سطر\nثانٍ"})  # raw newline inside a string
        self.assertEqual(p('{"0": "C:\\x"}'), {"0": "C:\\x"})       # stray backslash
        self.assertEqual(p("no json here"), {})
        self.assertEqual(p("[1, 2]"), {})

    def test_clean_literal_newline(self):
        self.assertEqual(LocalLLMProvider._clean("a\nb", "أ\\nب"), "أ\nب")
        self.assertEqual(LocalLLMProvider._clean("a\\nb", "أ\\nب"), "أ\\nب")  # source had a real \n code
        self.assertIsNone(LocalLLMProvider._clean("a", 5))


class Arabic(unittest.TestCase):
    def test_none_and_english_untouched(self):
        self.assertEqual(arabic.prepare("مرحبا", "none"), "مرحبا")
        self.assertEqual(arabic.prepare("Hello", "full"), "Hello")

    def test_letters_are_joined(self):
        out = arabic.prepare("سلام", "full")
        self.assertNotEqual(out, "سلام")
        self.assertTrue(all(0xFE70 <= ord(c) <= 0xFEFF for c in out))

    def test_line_order_kept(self):
        out = arabic.prepare("أولاً\nثانياً", "full")
        self.assertEqual(len(out.split("\n")), 2)
        self.assertEqual(out.split("\n")[0], arabic.prepare("أولاً", "full"))

    def test_markup_kept_and_balanced(self):
        for mode in ("full", "rtl", "full_rtl"):
            out = arabic.prepare("<color=red>خطر</color> {0}", mode)
            self.assertIn("{0}", out)
            self.assertLess(out.index("<color=red>"), out.index("</color>"), mode)


class Cache(unittest.TestCase):
    def test_put_get_delete(self):
        with tempfile.TemporaryDirectory() as d:
            c = TranslationCache("My Game: 2", Path(d))
            self.assertEqual(c.path.name, "My_Game_2_cache.db")
            c.put_many({"Yes": "نعم", "No": "لا"})
            self.assertEqual(c.get_many(["Yes", "No", "x"]), {"Yes": "نعم", "No": "لا"})
            c.delete("No")
            self.assertEqual(c.count(), 1)
            c.close()

    def test_safe_name(self):
        self.assertEqual(_safe_name('a/b\\c:*?"<>|'), "a_b_c")
        self.assertEqual(_safe_name("///"), "default")


class FakeProvider:
    name, batch_size, parallel = "fake", 10, 1

    def __init__(self, answers):
        self.answers, self.calls = answers, 0

    def translate_batch(self, texts, ctx, before=None, notes=None):
        self.calls += 1
        return [self.answers.get(t) for t in texts]


class TranslatorFlow(unittest.TestCase):
    def make(self, d, answers, **kw):
        tr = Translator(Settings(game_name="T", provider="local", **kw), TranslationCache("T", Path(d)),
                        log=lambda m: None)
        tr._provider = FakeProvider(answers)
        return tr

    def test_cache_glossary_and_markers(self):
        with tempfile.TemporaryDirectory() as d:
            tr = self.make(d, {"Hi ⟦0⟧": "مرحبا ⟦0⟧", "Broken ⟦0⟧": "مكسور"}, glossary={"Quit": "خروج"})
            out = tr.translate_all(["Hi {name}", "Broken {x}", "Quit", "42"])
            self.assertEqual(out, {"Hi {name}": "مرحبا {name}", "Quit": "خروج"})
            calls = tr.provider.calls
            self.assertEqual(tr.translate_all(["Hi {name}"], cache_only=True), {"Hi {name}": "مرحبا {name}"})
            self.assertEqual(tr.provider.calls, calls)  # from the cache, no model call
            tr.cache.close()

    def test_context_lines_and_notes(self):
        """Each batch gets the game lines before it and per-line notes (speaker) as context."""
        seen = []

        class Spy(FakeProvider):
            batch_size = 2

            def translate_batch(self, texts, ctx, before=None, notes=None):
                seen.append((list(texts), before, notes))
                return [f"ع {t}" for t in texts]

        with tempfile.TemporaryDirectory() as d:
            tr = self.make(d, {})
            tr._provider = Spy({})
            tr.translate_all(["Line one", "Line two {x}", "Line three"], notes={"Line three": "spoken by 'mom'"})
            tr.cache.close()
        self.assertEqual(seen[0], (["Line one", "Line two ⟦0⟧"], None, None))
        self.assertEqual(seen[1], (["Line three"], ["Line one", "Line two ⟦0⟧"], {0: "spoken by 'mom'"}))

    def test_user_message(self):
        from muarrib.core.translator import user_message
        self.assertEqual(user_message({"0": "Hi"}), '{"0": "Hi"}')  # no context: bare JSON as before
        msg = user_message({"0": "Hi"}, ["Before"], {0: "spoken by 'mom'"})
        self.assertIn("- Before", msg)
        self.assertIn("- 0: spoken by 'mom'", msg)
        self.assertTrue(msg.endswith('{"0": "Hi"}'))

    def test_player_gender_in_prompts(self):
        from muarrib.core.review import TASK_FIX, _system
        from muarrib.core.translator import system_prompt
        self.assertIn("The player is female", system_prompt(Settings(player_gender="female")))
        self.assertIn("does not show gender", system_prompt(Settings(player_gender="neutral")))
        self.assertNotIn("The player", system_prompt(Settings()))           # unspecified: nothing said
        self.assertIn("The player is male", _system(Settings(player_gender="male"), TASK_FIX))

    def test_glossary_only_for_the_batch(self):
        from muarrib.core.translator import glossary_for, system_prompt
        g = {"Stella": "ستيلا", "Bo": "بو", "Scarlet Hollow": "سكارليت هولو"}
        self.assertEqual(glossary_for(g, ["Stella met Bob in scarlet hollow."]),
                         {"Stella": "ستيلا", "Scarlet Hollow": "سكارليت هولو"})  # not "Bo" inside "Bob"
        self.assertEqual(glossary_for(g, None), g)
        p = system_prompt(Settings(glossary=g), ["Bo waves."])
        self.assertIn("Bo => بو", p)
        self.assertNotIn("Stella", p)
        self.assertNotIn("Glossary", system_prompt(Settings(glossary=g), ["Nothing here."]))

    def test_tashkeel_none_strips(self):
        with tempfile.TemporaryDirectory() as d:
            tr = self.make(d, {"Go": "اِذْهَبْ"}, tashkeel="none")
            self.assertEqual(tr.translate_all(["Go"]), {"Go": "اذهب"})
            tr.cache.close()


class ReviewSizeTags(unittest.TestCase):
    """Size tags added in the reviewer to enlarge or shrink words aren't broken codes."""

    def test_added_size_tags_are_fine(self):
        from muarrib.core.review import find_issues
        self.assertNotIn("codes", find_issues("Welcome to the forest", "مرحباً بك في <size=150%>الغابة</size>"))
        self.assertNotIn("codes", find_issues("Welcome to the forest", "مرحباً {size=*1.2}بك{/size} في الغابة"))

    def test_lost_codes_still_flagged(self):
        from muarrib.core.review import find_issues
        # a source size tag dropped from the Arabic, or another code lost, is still an issue
        self.assertIn("codes", find_issues("Press <size=80%>any key</size> now", "اضغط أي مفتاح الآن"))
        self.assertIn("codes", find_issues("Hello {name}, welcome", "<size=120%>مرحباً</size> بك"))

    def test_service_size_tag_per_engine(self):
        from muarrib import service
        self.assertEqual(service.SIZE_TAG["unity_mono"], "tmp")
        self.assertEqual(service.SIZE_TAG["renpy"], "renpy")
        self.assertNotIn("unreal", service.SIZE_TAG)


class ReviewContext(unittest.TestCase):
    def test_reviewer_gets_lines_before_in_game_order(self):
        from muarrib.core.review import Item, add_context
        with tempfile.TemporaryDirectory() as d:
            c = TranslationCache("G", Path(d))
            c.put_many({"Zed arrives.": "يصل زيد.", "Alice waves.": "تلوّح أليس.", "Bob leaves.": "يغادر بوب."})
            c.set_order(["Zed arrives.", "Alice waves.", "Bob leaves."])
            rows = c.ordered()
            self.assertEqual([s for s, _ in rows], ["Zed arrives.", "Alice waves.", "Bob leaves."])
            it = Item("Bob leaves.", "يغادر بوب.")
            add_context([it], rows)
            self.assertEqual(it.before, ["Zed arrives. => يصل زيد.", "Alice waves. => تلوّح أليس."])
            c.close()

    def test_context_setting_off(self):
        seen = []

        class Spy(FakeProvider):
            batch_size = 1

            def translate_batch(self, texts, ctx, before=None, notes=None):
                seen.append((before, notes))
                return [f"ع {t}" for t in texts]

        with tempfile.TemporaryDirectory() as d:
            tr = Translator(Settings(game_name="T", context=False), TranslationCache("T", Path(d)), log=lambda m: None)
            tr._provider = Spy({})
            tr.translate_all(["One line", "Two line"], notes={"Two line": "spoken by 'mom'"})
            tr.cache.close()
        # no earlier lines; the short speaker note (who, and their gender) still goes
        self.assertEqual(seen, [(None, None), (None, {0: "spoken by 'mom'"})])


class ReviewKeepOriginal(unittest.TestCase):
    """Reviewer: selected lines go back to the original text, and aren't flagged or re-sent."""

    def test_keep_original(self):
        import types
        from unittest import mock
        from muarrib import service
        with tempfile.TemporaryDirectory() as d:
            caches = []

            def cache(name):
                caches.append(TranslationCache(name, Path(d) / "cache"))
                return caches[-1]

            with mock.patch.object(service, "TranslationCache", cache), \
                    mock.patch.object(service, "WORK_DIR", Path(d) / "work"), \
                    mock.patch.object(service, "SETTINGS_FILE", Path(d) / "settings.json"):
                s = service.Service()
                s.cfg = {}
                s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=Path(d) / "Game")
                cache("Game").put_many({"Open the door": "افتح الباب", "Quit game": "اخرج", "Save": "احفظ"})
                self.assertEqual(s.review_keep_original(["Open the door", "Quit game"])["count"], 2)
                rows = {r["src"]: r for r in s.review_rows()["rows"]}
                self.assertEqual(rows["Open the door"]["ar"], "Open the door")
                self.assertTrue(rows["Open the door"]["kept"])
                self.assertEqual(rows["Open the door"]["issues"], [])      # not "untranslated"
                self.assertFalse(rows["Save"]["kept"])
                self.assertFalse(s.review_keep_original([])["ok"])
                s.review_save("Open the door", "افتح الباب")               # translated again by hand
                s.review_delete(["Quit game"])
                self.assertEqual(s._kept(), set())
            for c in caches:
                c.close()


class BrowserMode(unittest.TestCase):
    """The headless switch: the browser restarts the new way at its next page, not mid-check."""

    def test_follows_the_setting(self):
        import types
        from muarrib.core import browser
        b = browser.Browser(log=lambda m: None, headless=True)
        starts = []
        page = types.SimpleNamespace(url="", set_default_timeout=lambda t: None)
        ctx = types.SimpleNamespace(pages=[page], new_page=lambda: page)

        def start(headless=None):
            if b._ctx is None:
                h = b.headless if headless is None else headless
                starts.append(h)
                b._ctx, b._headed = ctx, not h
            return b._ctx

        def relaunch(headless):
            b._ctx = None
            return start(headless)
        b._context, b._relaunch = start, relaunch
        b._page()
        b._page()
        self.assertEqual(starts, [True])            # headless, started once
        b.headless = False
        b._page()
        self.assertEqual(starts, [True, False])     # the user turned it off: a window
        b.headless, b._showing = True, True
        b._page()
        self.assertEqual(starts, [True, False])     # the user is answering a check: keep the window
        b._showing = False
        b._page()
        self.assertEqual(starts, [True, False, True])


class BrowserClosedByUser(unittest.TestCase):
    def test_starts_anew_once(self):
        from muarrib.core import browser
        b = browser.Browser(log=lambda m: None)
        b._ctx, b._headed = object(), True
        tries = []

        def job():
            tries.append(b._ctx)
            if len(tries) == 1:
                raise RuntimeError("BrowserContext.new_page: Target page, context or browser has been closed")
            return "ok"
        self.assertEqual(b._run(job), "ok")
        self.assertIsNone(tries[1])          # the closed browser was dropped before the retry

        def broken():
            raise RuntimeError("something else")
        with self.assertRaises(RuntimeError):
            b._run(broken)                   # other errors are not retried
        b._q.put((None, (), __import__("concurrent.futures").futures.Future()))


class HeadlessSearchBlocked(unittest.TestCase):
    """Without a window the model gets no search engine at all: the game's wiki and page reading."""

    class Web:
        def __init__(self, headless):
            self.headless = headless
            self.calls = []

        def search(self, q, n):
            self.calls.append("search")
            return [{"title": "T", "url": "https://x", "snippet": "s"}]

        def google_ai(self, q):
            self.calls.append("google")
            return "answer"

    def make(self, headless):
        import types
        from muarrib.core import assistant
        a = assistant.Assistant(assistant.Context("G", None, "", info=dict, glossary=dict), "http://x", "m")
        a.web = self.Web(headless)
        return a

    def test_assistant_tools(self):
        from unittest import mock
        on, off = self.make(True), self.make(False)
        names = lambda a: [t["name"] for t in a._web_tools()]  # noqa: E731
        self.assertEqual(names(on), ["web_search", "read_web_page"])            # no Google
        self.assertEqual(names(off), ["web_search", "read_web_page", "ask_google_ai"])
        with mock.patch("muarrib.core.browser.wiki_search", return_value=[]):
            on._tool("web_search", {"query": "Stella"})
            on._tool("ask_google_ai", {"question": "who"})                     # a model that tries anyway
            off._tool("web_search", {"query": "Stella"})
        self.assertEqual(on.web.calls, [])                                     # no engine touched
        self.assertEqual(off.web.calls, ["search"])
        on.web.headless = False                                                # the user switched it off
        self.assertIn("ask_google_ai", names(on))

    def test_reviewer_lookup(self):
        from unittest import mock
        from muarrib.core.review import Reviewer
        r = Reviewer.__new__(Reviewer)
        r.s, r.log = Settings(game_name="G"), lambda m: None
        r.web = self.Web(True)
        with mock.patch("muarrib.core.browser.wiki_search", return_value=[]):
            r._lookup("Stella")
            self.assertEqual(r.web.calls, [])
            r.web.headless = False
            r._lookup("Stella")
        self.assertEqual(r.web.calls, ["search"])


class XUnity(unittest.TestCase):
    def test_escape(self):
        self.assertEqual(unity._xunity_escape("a=b\nc\\d"), "a\\=b\\nc\\\\d")

    def test_config_has_no_spaces(self):
        with tempfile.TemporaryDirectory() as d:
            p = unity.configure_xunity(Path(d), log=lambda m: None)
            text = p.read_text(encoding="utf-8")
            self.assertIn("Endpoint=CustomTranslate", text)
            self.assertNotIn(" = ", text)

    def test_server_never_returns_english_as_success(self):
        class T:
            def translate_all(self, texts):
                return {t: "مرحبا" for t in texts if t == "Hello"}

        srv = unity.TranslationServer(T(), "none", port=5098, log=lambda m: None)
        srv.start()
        try:
            def get(t):
                try:
                    r = urllib.request.urlopen("http://127.0.0.1:5098/translate?text=" + urllib.parse.quote(t))
                    return r.status, r.read().decode()
                except urllib.error.HTTPError as e:
                    return e.code, None
            self.assertEqual(get("Hello"), (200, "مرحبا"))
            self.assertEqual(get("Goodbye")[0], 500)
            self.assertEqual(get("123"), (200, "123"))
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
