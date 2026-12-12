"""The model's instructions: defaults unchanged, the user's edits used everywhere, reset back."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import prompts  # noqa: E402
from muarrib.core.translator import Settings, system_prompt  # noqa: E402


class Prompts(unittest.TestCase):
    def tearDown(self):
        prompts.set_user({})

    def test_defaults_are_what_was_sent_before(self):
        p = system_prompt(Settings(game_name="G", player_gender="male"))
        self.assertIn('for the video game "G" into Arabic.\nRegister:', p)
        self.assertIn("Rules:\n- Translate meaning and tone", p)
        self.assertIn("its Arabic translation.\n- The player is male", p)   # nothing lost at the seams
        from muarrib.core import assistant
        self.assertEqual(prompts.default("assistant"), assistant.SYSTEM)

    def test_user_versions_are_used(self):
        from muarrib.core import names, review
        from muarrib.core.assistant import Assistant, Context
        prompts.set_user({"translate": "Rules:\n- MY TRANSLATE RULE\n- Return only JSON.",
                          "review": "Rules:\n- MY REVIEW RULE",
                          "assistant": "MY ASSISTANT for {game}",
                          "names_ar": 'Names of "{game}". Return only JSON: {"names": {}}',
                          "unknown": "ignored", "names_web": "   "})
        self.assertIn("MY TRANSLATE RULE", system_prompt(Settings(game_name="G")))
        self.assertNotIn("Translate meaning and tone", system_prompt(Settings()))
        p = review._system(Settings(), review.TASK_FIX)
        self.assertIn("- MY REVIEW RULE\n- For each id", p)                # the task (JSON format) stays
        a = Assistant(Context("Hollow", None, "", info=dict, glossary=dict), "http://x", "m")
        self.assertTrue(a._history()[0]["content"].startswith("MY ASSISTANT for Hollow"))
        seen = []
        names.arabic_for([names.Name("Stella")], lambda s, u: seen.append(s) or {}, "Hollow")
        self.assertEqual(seen, ['Names of "Hollow". Return only JSON: {"names": {}}'])
        self.assertFalse(prompts.edited("names_web"))                        # blank: the default
        self.assertNotIn("unknown", prompts._user)

    def test_service_save_reset_preview(self):
        from muarrib import service
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(service, "SETTINGS_FILE", Path(d) / "settings.json"), \
                mock.patch.object(service, "WORK_DIR", Path(d) / "work"):
            s = service.Service()
            s.cfg = {}
            self.assertFalse(any(p["edited"] for p in s.prompts_list()["prompts"]))
            r = s.save_prompt("translate", "Rules:\n- Be poetic.\n- Return only JSON.")
            self.assertTrue(r["edited"])
            self.assertIn("Be poetic", s.cfg["prompts"]["translate"])
            self.assertIn("Be poetic", s.prompt_preview("translate")["text"])
            self.assertIn("Be poetic", service.Service().prompts_list()["prompts"][0]["text"])  # after a restart
            self.assertFalse(s.save_prompt("translate", prompts.default("translate"))["edited"])  # same as default
            s.save_prompt("review", "x")
            s.reset_prompt("review")
            self.assertEqual(s.cfg["prompts"], {})
            self.assertFalse(s.save_prompt("nope", "x")["ok"])
            s.detection = types.SimpleNamespace(engine="renpy", engine_name="Ren'Py", extra={}, root=Path(d) / "G")
            self.assertIn("Selected game: G", s.prompt_preview("assistant")["text"])


if __name__ == "__main__":
    unittest.main()
