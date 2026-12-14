"""The target language drives the model's instructions, the quality check, display and the engines'
language files (phase 12)."""
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import arabic, langs, pofile, review  # noqa: E402
from muarrib.core.providers import mt  # noqa: E402
from muarrib.core.providers.prompting import system_prompt  # noqa: E402
from muarrib.core.translator import Settings, looks_bad  # noqa: E402


class Languages(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(langs.name("es"), "Spanish")
        self.assertEqual(langs.name("pt-BR"), "Portuguese")
        self.assertTrue(langs.arabic_script("fa") and langs.rtl("fa"))
        self.assertNotIn("he", langs.LANGS)  # the user doesn't want Hebrew
        self.assertFalse(langs.rtl("es") or langs.arabic_script("ru"))
        self.assertTrue(langs.is_arabic("ar") and not langs.is_arabic("fa"))

    def test_scripts(self):
        self.assertTrue(langs.written_in("Привет", "ru"))
        self.assertFalse(langs.written_in("Hello", "ru"))
        self.assertTrue(langs.written_in("مرحبا", "ar"))
        self.assertTrue(langs.written_in("你好", "zh") and langs.written_in("こんにちは", "ja"))
        self.assertEqual(langs.foreign_words("Hola amigo こんにちは", "es"), ["こんにちは"])
        self.assertEqual(langs.foreign_words("مرحبا Steve", "ar"), ["Steve"])

    def test_stray(self):
        self.assertEqual(langs.stray_scripts("Attack", "공격", "ar"), {"hang"})
        self.assertEqual(langs.stray_scripts("Attack", "Атака", "ru"), set())
        self.assertEqual(langs.stray_scripts("Attack", "攻撃", "ja"), set())
        self.assertEqual(langs.stray_scripts("Attack", "攻击", "zh"), set())

    def test_current(self):
        try:
            langs.set_current("es-ES")
            self.assertEqual(langs.current(), "es")
        finally:
            langs.set_current("ar")


class Instructions(unittest.TestCase):
    def test_arabic(self):
        p = system_prompt(Settings(game_name="G", dialect="gulf", tashkeel="none", player_gender="female"))
        self.assertIn("into Arabic", p)
        self.assertIn("Gulf", p)
        self.assertIn("diacritics", p)
        self.assertIn("feminine Arabic", p)

    def test_spanish(self):
        p = system_prompt(Settings(game_name="G", dialect="gulf", tashkeel="full", player_gender="female",
                                   target_lang="es"))
        self.assertIn("into Spanish", p)
        self.assertIn("Spanish translation", p)  # the editable rules' {lang}
        self.assertNotIn("Arabic", p)
        self.assertNotIn("diacritics", p)
        self.assertIn("feminine grammatical forms", p)

    def test_review(self):
        s = Settings(game_name="G", target_lang="ru")
        text = review._system(s, review.TASK_FIX)
        self.assertIn("Russian localization editor", text)
        self.assertNotIn("Arabic translation", text)


class QualityCheck(unittest.TestCase):
    def test_spanish(self):
        self.assertEqual(review.find_issues("Hello, friend!", "¡Hola, amigo!", lang="es"), [])
        self.assertEqual(review.find_issues("Open the door", "Open the door", lang="es"), ["untranslated"])
        self.assertIn("latin", review.find_issues("Open the door now", "Abre la puerta ドア", lang="es"))

    def test_russian(self):
        self.assertEqual(review.find_issues("Open the door", "Abre la puerta", lang="ru"), ["untranslated"])
        self.assertEqual(review.find_issues("Open the door", "Открой дверь", lang="ru"), [])
        self.assertIn("latin", review.find_issues("Open the door", "Открой door дверь", lang="ru"))

    def test_arabic_unchanged(self):
        self.assertEqual(review.find_issues("Open the door", "افتح الباب"), [])
        self.assertIn("latin", review.find_issues("Open the door", "افتح door الباب"))
        self.assertEqual(review.find_issues("Open the door", "Abre la puerta"), ["untranslated"])

    def test_bad_answer(self):
        self.assertFalse(looks_bad("Attack", "Атака", "ru"))
        self.assertTrue(looks_bad("Attack", "Атака", "ar"))
        self.assertFalse(looks_bad("Attack", "攻撃", "ja"))


class MachineTranslation(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(mt.DeepL.TGT["pt"], "PT-BR")
        self.assertTrue(mt.DeepL.supports("es") and not mt.DeepL.supports("fa"))
        self.assertTrue(mt.GoogleFree.supports("fa"))
        self.assertFalse(mt.Reverso.supports("fa"))

    def test_unsupported_target(self):
        p = mt.Reverso({})
        with self.assertRaises(mt.ProviderError):
            p.translate_batch(["Hi"], types.SimpleNamespace(source_lang="en", target_lang="fa"))


class Engines(unittest.TestCase):
    def test_plurals(self):
        self.assertEqual(pofile.nplurals("ar"), 6)
        self.assertEqual(pofile.nplurals("ja"), 1)
        self.assertEqual(pofile.nplurals("ru"), 3)
        self.assertEqual(pofile.nplurals("es"), 2)
        self.assertIn("Language: es", pofile.arabic_header("", "es"))

    def test_renpy_setup(self):
        from muarrib.adapters import renpy
        text = ("init -1 python:\n    config.rtl = True\n\ninit 1500 python:\n    take_over()\n\n"
                "    # Right-to-left only reverses the words\n    align()\n\n"
                "    # Changa_Bold's lines are 1.5 em tall\n    font_scale()\n\n"
                "    # an earlier Muarrib version switched\n    back()\n\n"
                "    for b in (False, True):\n        for i in (False, True):\n            config.font_replacement_map.update({})\n")
        es = renpy.setup_for_language(text, "es")
        self.assertNotIn("config.rtl", es)
        self.assertNotIn("align()", es)
        self.assertNotIn("font_replacement_map", es)
        self.assertNotIn("font_scale()", es)
        self.assertIn("take_over()", es)
        self.assertIn("back()", es)
        fa = renpy.setup_for_language(text, "fa")
        self.assertEqual(fa, text)
        self.assertEqual(renpy.setup_for_language(text, "ar"), text)

    def test_tyrano_css(self):
        from muarrib.adapters import tyrano
        self.assertIn("direction: rtl", tyrano.build_css(["F"], "ar"))
        self.assertIn("arabic.ttf", tyrano.build_css(["F"], "fa"))
        self.assertEqual(tyrano.build_css(["F"], "es").strip(), "")

    def test_no_arabic_merge(self):
        from muarrib.core import fontmerge
        with tempfile.TemporaryDirectory() as d:
            base, out = Path(d) / "base.ttf", Path(d) / "out.ttf"
            base.write_bytes(b"not really a font")
            try:
                langs.set_current("es")
                fontmerge.merge_arabic(base, Path(d) / "missing.ttf", out)
            finally:
                langs.set_current("ar")
            self.assertEqual(out.read_bytes(), base.read_bytes())

    def test_display_left_to_right(self):
        self.assertEqual(arabic.prepare("Hola mundo", "full"), "Hola mundo")


if __name__ == "__main__":
    unittest.main()


class StyleGuide(unittest.TestCase):
    def test_prompt(self):
        p = system_prompt(Settings(game_name="G", style={"numbers": "arabic", "names": "بالحروف العربية", "notes": "خاطب اللاعب بالجمع"}))
        self.assertIn("Style guide", p)
        self.assertIn("Arabic-Indic digits", p)
        self.assertIn("خاطب اللاعب بالجمع", p)
        self.assertNotIn("Style guide", system_prompt(Settings(game_name="G")))
        self.assertIn("Style guide", review._system(Settings(style={"notes": "x"}), review.TASK_FIX))

    def test_digits_check(self):
        import muarrib.service as service
        s = service.Service.__new__(service.Service)
        s.project = {"id": "x", "settings": {"style": {"numbers": "arabic"}}, "target_lang": "ar"}
        s.detection = None
        self.assertIn("digits", s._issues("Level 12", "المستوى 12"))
        self.assertNotIn("digits", s._issues("Level 12", "المستوى ١٢"))
        self.assertNotIn("digits", s._issues("Level {0}", "المستوى {0}"))  # codes don't count
        langs.set_current("ar")
