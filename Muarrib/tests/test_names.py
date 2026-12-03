"""The game names page: finding names, the model's Arabic, the user's approval and the glossary."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import names  # noqa: E402

TEXTS = [
    "We finally reached Scarlet Hollow.", "Stella waved at you.", "Did you see Stella today?",
    "I told Stella's mom about Scarlet Hollow.", "Ask Stella, she knows.", "Welcome to Scarlet Hollow!",
    "The hollow tree is old.", "A hollow sound.", "It was a hollow victory.", "Look, Stella! It's Scarlet Hollow.",
    "Monday came. On Monday we left. See you Monday.", "Then I left. Then I came back. Then I slept.",
    "{b}Stella{/b} smiled at [player_name].",
]


class FromTexts(unittest.TestCase):
    def test_names_in_the_middle_of_sentences(self):
        found = {n.src: n for n in names.from_texts(TEXTS, min_count=3)}
        self.assertIn("Stella", found)                 # tags and possessive ("Stella's") count too
        self.assertEqual(found["Stella"].count, 4)    # not at a sentence's start (2 of the 6)
        self.assertIn("Scarlet Hollow", found)
        self.assertNotIn("Scarlet", found)             # only part of "Scarlet Hollow"
        self.assertNotIn("Hollow", found)
        self.assertNotIn("Monday", found)              # a common capitalized word
        self.assertNotIn("Then", found)                # capital only because a sentence starts
        self.assertEqual(found["Stella"].sources, ["text"])

    def test_an_ordinary_word_is_not_a_name(self):
        texts = ["I saw the Tower.", "the tower fell", "a tower", "towers and a tower", "I like the Tower a lot",
                 "go to the Tower now"]
        self.assertNotIn("Tower", {n.src for n in names.from_texts(texts, 3)})

    def test_count_in_prefers_the_longest_name(self):
        lst = [names.Name("Stella"), names.Name("Stella Richmond")]
        names.count_in(["Stella Richmond came.", "Stella left.", "Stellar!"], lst)
        self.assertEqual([n.count for n in lst], [1, 1])


class EngineNames(unittest.TestCase):
    def test_renpy_characters(self):
        rpy = ('define s = Character("Stella", color="#fff")\n'
               "define e = Character(_('Enoch'))\n"
               'default p = Character("[player_name]")\n'
               'define n = Character(None, kind=nvl)\n'
               '    define k = DynamicCharacter("Kaneeka")\n')
        self.assertEqual(names.character_names(rpy), ["Stella", "Enoch", "Kaneeka"])
        self.assertEqual({n.kind for n in names.renpy_names([rpy])}, {"character"})

    def test_renpy_character_variables(self):
        rpy = ('define s = Character("Stella", color="#fff")\n'
               'default p = Character("[player_name]")\n'
               'define n = Character(None, kind=nvl)\n'
               "define e = Character(_('Enoch'))\n")
        self.assertEqual(names.character_vars(rpy), {"s": "Stella", "p": "@player", "e": "Enoch"})

    def test_rpgmaker_actors(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Actors.json").write_text(json.dumps(
                [None, {"name": "Harold", "nickname": "The Brave"}, {"name": "", "nickname": ""}]), encoding="utf-8")
            self.assertEqual(sorted(n.src for n in names.rpgmaker_names(Path(d))), ["Harold", "The Brave"])


class Model(unittest.TestCase):
    def test_arabic_only_arabic_letters(self):
        lst = [names.Name("Stella"), names.Name("Scarlet Hollow"), names.Name("Duke")]

        def ask(system, user):
            self.assertIn("Fake Game", system)
            return {"names": {"Stella": "ستيلا", "Scarlet Hollow": "Scarlet هولو", "Duke": ""}}
        self.assertEqual(names.arabic_for(lst, ask, "Fake Game"), 1)
        self.assertEqual([n.ar for n in lst], ["ستيلا", "", ""])  # Latin mixed in or empty: no suggestion

    def test_gender_with_the_arabic(self):
        lst = [names.Name("Stella", kind="character"), names.Name("Sheriff Earl", kind="character"),
               names.Name("Main Street", kind="place")]

        def ask(system, user):
            return {"names": {"Stella": {"ar": "ستيلا", "gender": "female"},
                              "Sheriff Earl": {"ar": "الشريف إيرل", "gender": "male"},
                              "Main Street": {"ar": "الشارع الرئيسي", "gender": "it"}}}
        names.arabic_for(lst, ask, "G")
        self.assertEqual([(n.ar, n.gender) for n in lst],
                         [("ستيلا", "female"), ("الشريف إيرل", "male"), ("الشارع الرئيسي", "")])

    def test_from_web(self):
        def ask(system, user):
            return {"names": [{"name": "Kaneeka", "kind": "character"}, {"name": "Main Street", "kind": "place"},
                              {"name": "x", "kind": "character"}, {"name": "Avery", "kind": "boss"}, "junk"]}
        got = {n.src: n for n in names.from_web("G", [("https://w", "page text")], ask, log=lambda m: None)}
        self.assertEqual(set(got), {"Kaneeka", "Main Street", "Avery"})
        self.assertEqual(got["Main Street"].kind, "place")
        self.assertEqual(got["Avery"].kind, "name")   # unknown kind
        self.assertEqual(got["Kaneeka"].sources, ["web"])


class Merge(unittest.TestCase):
    def test_user_choices_stay(self):
        old = [names.Name("Stella", "ستيلا", approved=True, sources=["text"])]
        found = [names.Name("Stella", "ستيلّا", kind="character", sources=["engine"], count=9),
                 names.Name("Duke", sources=["text"]), names.Name("Smart", sources=["text"])]
        got = {n.src: n for n in names.merge(old, found, ignored={"Smart"})}
        self.assertEqual(got["Stella"].ar, "ستيلا")
        self.assertTrue(got["Stella"].approved)
        self.assertEqual(got["Stella"].kind, "character")
        self.assertEqual(got["Stella"].sources, ["engine", "text"])
        self.assertNotIn("Smart", got)                 # deleted by the user before


class ServiceNames(unittest.TestCase):
    def test_approve_edit_delete_and_glossary(self):
        from muarrib import service
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(service, "WORK_DIR", Path(d) / "work"), \
                mock.patch.object(service, "SETTINGS_FILE", Path(d) / "settings.json"):
            s = service.Service()
            s.cfg = {}
            s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=Path(d) / "Game")
            work = s._work()
            names.save(work, [names.Name("Stella", "ستيلا"), names.Name("Smart", "سمارت"),
                              names.Name("Duke", "")], set())
            work.joinpath("glossary.json").write_text(json.dumps({"Stranger": "غريب"}), encoding="utf-8")
            listed = {n.src: n for n in s._names()}
            self.assertTrue(listed["Stranger"].approved)  # the glossary shows as approved names
            self.assertFalse(listed["Stella"].approved)

            r = s.names_save([{"src": "Stella", "approved": True}, {"src": "Smart", "deleted": True},
                              {"src": "Duke", "approved": True},  # no Arabic: can't be approved
                              {"src": "Bo", "ar": "بو", "approved": True}])
            self.assertTrue(r["ok"])
            gloss = json.loads(work.joinpath("glossary.json").read_text(encoding="utf-8"))
            self.assertEqual(gloss, {"Stranger": "غريب", "Stella": "ستيلا", "Bo": "بو"})
            _lst, ignored = names.load(work)
            self.assertIn("Smart", ignored)

            s.names_save([{"src": "Stella", "ar": "ستيلّا", "approved": True, "gender": "female"}])
            s.names_save([{"src": "Bo", "approved": False}])
            gloss = json.loads(work.joinpath("glossary.json").read_text(encoding="utf-8"))
            self.assertEqual(gloss, {"Stranger": "غريب", "Stella": "ستيلّا"})
            from muarrib.adapters import renpy
            self.assertEqual(renpy.name_genders(work / "glossary.json"), {"Stella": "female"})

    def test_player_gender_per_game(self):
        from muarrib import service
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(service, "WORK_DIR", Path(d) / "work"), \
                mock.patch.object(service, "SETTINGS_FILE", Path(d) / "settings.json"):
            s = service.Service()
            s.cfg = {}
            s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=Path(d) / "GameA")
            self.assertEqual(s._settings().player_gender, "")
            self.assertTrue(s.set_player_gender("female")["ok"])
            self.assertFalse(s.set_player_gender("robot")["ok"])
            self.assertEqual(s._settings().player_gender, "female")
            s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=Path(d) / "GameB")
            self.assertEqual(s._settings().player_gender, "")         # each game its own
            s.detection = types.SimpleNamespace(engine="renpy", extra={}, root=Path(d) / "GameA")
            s.set_player_gender("")
            self.assertEqual(s.cfg["player_gender"], {})


if __name__ == "__main__":
    unittest.main()
