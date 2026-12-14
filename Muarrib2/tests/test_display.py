"""The «font and display» page: a project's own text processing and size markup, over its engine's."""
import unittest
from types import SimpleNamespace
from unittest import mock

from muarrib import service as S


def make(engine="renpy", target="ar", settings=None):
    s = S.Service.__new__(S.Service)
    s.cfg = {"mode": "full"}
    s.detection = SimpleNamespace(engine=engine, engine_name=engine, root=".")
    s.project = {"id": "p", "target_lang": target, "settings": dict(settings or {})}
    return s


class TextMode(unittest.TestCase):
    def test_engine_default_then_project_choice(self):
        s = make("klei")
        self.assertEqual(s._text_mode(), "full")
        s.project["settings"]["text_mode"] = "rtl"
        self.assertEqual(s._text_mode(), "rtl")
        s.project["settings"]["text_mode"] = "bogus"
        self.assertEqual(s._text_mode(), "full")

    def test_other_language_writes_as_is(self):
        s = make("klei", target="es", settings={"text_mode": "full"})
        self.assertEqual(s._text_mode(), "none")


class SizeFormat(unittest.TestCase):
    def test_engine_formats(self):
        self.assertEqual(make("renpy")._size_format(),
                         {"size_tag": "renpy", "size_open": "{size=*{scale}}", "size_close": "{/size}"})
        self.assertIsNone(make("godot")._size_format()["size_tag"])  # no markup Muarrib relies on

    def test_project_overrides(self):
        s = make("godot", settings={"size_tag": "custom", "size_open": "[size={pct}]", "size_close": "[/size]"})
        self.assertEqual(s._size_format(), {"size_tag": "custom", "size_open": "[size={pct}]", "size_close": "[/size]"})
        s = make("renpy", settings={"size_tag": "off"})
        self.assertIsNone(s._size_format()["size_tag"])
        s = make("godot", settings={"size_tag": "tmp"})
        self.assertEqual(s._size_format()["size_open"], "<size={pct}%>")


class Save(unittest.TestCase):
    def setUp(self):
        self.s = make("godot")
        saved = {}

        def upd(pid, settings=None, **_):
            saved.update(settings)
            return {"id": pid, "target_lang": "ar", "settings": dict(saved)}
        p = mock.patch.object(S.projects, "update", side_effect=upd)
        p.start()
        self.addCleanup(p.stop)
        for name in ("display_info", "_game_info"):
            q = mock.patch.object(S.Service, name, return_value={})
            q.start()
            self.addCleanup(q.stop)

    def test_saves_mode_and_custom_tag(self):
        self.assertTrue(self.s.display_save({"mode": "full_base"})["ok"])
        self.assertEqual(self.s._text_mode(), "full_base")
        r = self.s.display_save({"size_tag": "custom", "size_open": "<s {pct}>", "size_close": "</s>"})
        self.assertTrue(r["ok"])
        self.assertEqual(self.s._size_format()["size_open"], "<s {pct}>")
        self.s.display_save({"mode": ""})
        self.assertEqual(self.s._text_mode(), "none")  # back to the engine's (Godot: none here)

    def test_refuses_bad_values(self):
        self.assertFalse(self.s.display_save({"mode": "sideways"})["ok"])
        self.assertFalse(self.s.display_save({"size_tag": "custom", "size_open": "<size>"})["ok"])  # no number
        self.assertFalse(self.s.display_save({"size_tag": "html"})["ok"])

    def test_preview_uses_the_mode(self):
        r = self.s.display_preview("مرحبا", "full")
        self.assertTrue(r["ok"])
        self.assertNotEqual(r["text"], "مرحبا")
        self.assertEqual(self.s.display_preview("مرحبا", "none")["text"], "مرحبا")


if __name__ == "__main__":
    unittest.main()
