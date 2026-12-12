"""The assistant's group retranslation: pick lines, the model rewrites them, the user keeps some."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import assistant  # noqa: E402
from muarrib.core.cache import TranslationCache  # noqa: E402


class Tool(unittest.TestCase):
    def make(self, rows, items):
        seen = {}

        def select(search, speaker, limit):
            seen["args"] = (search, speaker, limit)
            return rows

        def retranslate(r, instr):
            seen["instr"] = instr
            return items
        ctx = assistant.Context("G", None, "", info=dict, glossary=dict, select_lines=select, retranslate=retranslate)
        a = assistant.Assistant(ctx, "http://x", "m", log=lambda m: None)
        return a, seen

    def test_batch_proposal(self):
        rows = [("I'm tired.", "أنا متعب."), ("Let's go.", "هيا بنا.")]
        items = [{"english": "I'm tired.", "old": "أنا متعب.", "arabic": "أنا متعبة."}]
        a, seen = self.make(rows, items)
        out = a._tool("propose_retranslate", {"instruction": "Stella is female", "speaker": "Stella", "limit": 999})
        self.assertIn("أُنشئ الاقتراح", out)
        self.assertIn("1 سطراً تغيّر من 2", out)
        self.assertEqual(seen["args"], ("", "Stella", assistant.RETRANSLATE_MAX))  # capped
        p = next(iter(a.proposals.values()))
        self.assertEqual((p.kind, p.data["lines"], p.data["items"]), ("batch", 1, items))

    def test_needs_instruction_and_a_selection(self):
        a, _ = self.make([], [])
        self.assertIn("التعليمة", a._tool("propose_retranslate", {"speaker": "Stella"}))
        self.assertIn("حدّد", a._tool("propose_retranslate", {"instruction": "x"}))
        self.assertIn("لم أجد", a._tool("propose_retranslate", {"instruction": "x", "search": "zzz"}))
        self.assertEqual(a.proposals, {})

    def test_unknown_speaker_message_goes_to_the_model(self):
        a, _ = self.make("لا أعرف متكلماً اسمه «Stela». الأقرب: Stella", [])
        self.assertIn("الأقرب: Stella", a._tool("propose_retranslate", {"instruction": "x", "speaker": "Stela"}))


class Service(unittest.TestCase):
    def setUp(self):
        from muarrib import service
        self.service = service
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.caches = []

        def cache(name):
            self.caches.append(TranslationCache(name, d / "cache"))
            return self.caches[-1]
        self.patches = [mock.patch.object(service, "TranslationCache", cache),
                        mock.patch.object(service, "WORK_DIR", d / "work"),
                        mock.patch.object(service, "SETTINGS_FILE", d / "settings.json")]
        for p in self.patches:
            p.start()
        s = service.Service()
        s.cfg, s.log = {}, lambda m: None
        s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=d / "G")
        cache("G").put_many({"I'm tired.": "أنا متعب.", "Go home, Stella.": "اذهبي للبيت يا ستيلا.",
                             "Untranslated": "Untranslated", "We did it!": "فعلناها!"})
        s._work().mkdir(parents=True, exist_ok=True)
        (s._work() / "glossary.json").write_text(json.dumps({"Stella": "ستيلا"}), encoding="utf-8")
        s._speakers = (str(s.detection.root), {"I'm tired.": "Stella", "We did it!": "player",
                                               "Go home, Stella.": "Duke"})
        self.s = s

    def tearDown(self):
        for c in self.caches:
            c.close()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_select_by_speaker_and_text(self):
        s = self.s
        self.assertEqual(s._select_lines(speaker="Stella"), [("I'm tired.", "أنا متعب.")])
        self.assertEqual(s._select_lines(speaker="ستيلا"), [("I'm tired.", "أنا متعب.")])   # Arabic name
        self.assertEqual(s._select_lines(speaker="اللاعب"), [("We did it!", "فعلناها!")])
        self.assertEqual(s._select_lines(search="ستيلا"), [("Go home, Stella.", "اذهبي للبيت يا ستيلا.")])
        self.assertEqual(s._select_lines(search="stella", speaker="Duke"),
                         [("Go home, Stella.", "اذهبي للبيت يا ستيلا.")])
        self.assertEqual(s._select_lines(search="Untranslated"), [])      # not translated: nothing to rewrite
        self.assertIn("الأقرب: Stella", s._select_lines(speaker="Stel"))

    def test_accept_only_the_checked_lines(self):
        s = self.s
        ctx_rows = s._select_lines(search="")  # every translated line
        self.assertEqual(len(ctx_rows), 3)
        a = assistant.Assistant(assistant.Context("G", None, "", info=dict, glossary=dict), "http://x", "m")
        s._assistant = a
        a._propose("batch", {"instruction": "x", "items": [
            {"english": "I'm tired.", "old": "أنا متعب.", "arabic": "أنا متعبة."},
            {"english": "We did it!", "old": "فعلناها!", "arabic": "لقد فعلناها!"}], "lines": 2})
        with mock.patch.object(s, "_save_chat"):
            r = s.assistant_decide(1, True, [{"english": "I'm tired.", "arabic": "أنا مُتعبة."},
                                             {"english": "Not in the proposal", "arabic": "لا"}])
        self.assertTrue(r["ok"])
        saved = dict(self.service.TranslationCache("G").all())
        self.assertEqual(saved["I'm tired."], "أنا مُتعبة.")              # the user's edit
        self.assertEqual(saved["We did it!"], "فعلناها!")                 # unchecked: unchanged
        self.assertNotIn("Not in the proposal", saved)
        items = a.proposals[1].data["items"]
        self.assertEqual([it["accepted"] for it in items], [True, False])


if __name__ == "__main__":
    unittest.main()
