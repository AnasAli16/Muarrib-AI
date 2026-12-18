"""The project flow through Service: create a project for a game, extract its texts, translate, apply
to the game (replace, with the original kept), copy to a separate folder, and put everything back."""
import gc
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib import service as svc  # noqa: E402
from muarrib.adapters import textfiles  # noqa: E402
from muarrib.core import cache as cache_mod  # noqa: E402
from muarrib.core import methods, projects  # noqa: E402
from muarrib.core.cache import TranslationCache  # noqa: E402

LINES = {"title": "Start Game", "items": ["Sword", "Shield"], "id": "menu_main"}


class TextFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_xml_text_only(self):
        f = self.d / "s.xml"
        f.write_text('<root><t id="a">Hello &amp; bye</t><t id="b"> Go </t><!-- note --></root>', encoding="utf-8")
        self.assertEqual(textfiles.extract(f), ["Hello & bye", "Go"])
        textfiles.apply(f, {"Hello & bye": "مرحباً وداعاً", "Go": "اذهب"})
        out = f.read_text(encoding="utf-8")
        self.assertIn('<t id="a">مرحباً وداعاً</t>', out)
        self.assertIn('<t id="b"> اذهب </t>', out)
        self.assertTrue(textfiles.restore(f))
        self.assertIn("Hello &amp; bye", f.read_text(encoding="utf-8"))

    def test_apply_twice_reads_original(self):
        f = self.d / "a.ini"
        f.write_text("name=Sword\n", encoding="utf-8")
        textfiles.apply(f, {"Sword": "سيف"})
        textfiles.apply(f, {"Sword": "سيف حاد"})
        self.assertEqual(f.read_text(encoding="utf-8"), "name=سيف حاد\n")
        self.assertEqual((self.d / "a.ini.muarrib.bak").read_text(encoding="utf-8"), "name=Sword\n")


class Methods(unittest.TestCase):
    def test_each_engine_has_a_working_method(self):
        for eng in ("unreal", "klei", "langfolder", "celeste", "rpgmaker_mvmz", "rpgmaker_old", "renpy", "tyrano",
                    "gettext", "godot", "switch", "unity_mono", "unknown"):
            ms = {m["id"]: m for m in methods.for_engine(eng)}
            self.assertTrue(ms["inject"]["works"] or ms["replace"]["works"], eng)
            self.assertTrue(all(m["desc"] for m in ms.values()), eng)
        self.assertEqual(methods.default("renpy"), "inject")
        self.assertEqual(methods.default("godot"), "replace")
        self.assertFalse(methods.check("renpy", "replace")[0])


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(self.tmp.name)
        self.game = base / "MyGame"
        (self.game / "data").mkdir(parents=True)
        (self.game / "data" / "strings.json").write_text(json.dumps(LINES), encoding="utf-8")
        (self.game / "MyGame.exe").write_bytes(b"MZ")
        patches = [mock.patch.object(svc, "SETTINGS_FILE", base / "settings.json"),
                   mock.patch.object(svc, "OUTPUT_DIR", base / "output"),
                   mock.patch.object(projects, "PROJECTS_DIR", base / "projects"),
                   mock.patch.object(svc.Service, "steam_games", lambda self: []),
                   mock.patch("os.startfile", lambda p: None, create=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.s = svc.Service()
        self.addCleanup(cache_mod.set_resolver, None)

    def tearDown(self):
        gc.collect()  # the old code leaves SQLite connections to the garbage collector
        self.tmp.cleanup()

    def wait(self):
        while True:
            e = self.s.events.get(timeout=30)
            if e["type"] == "done":
                self.assertTrue(e["ok"], e.get("error"))
                return e

    def test_team_report(self):
        pid = self.s.project_create(str(self.game), extract=False)["project"]["id"]
        self.s.text_files_set(["data/strings.json"])
        self.s.project_scan()
        self.wait()
        tc = TranslationCache("x")
        tc.set_lines({"Start Game": "ابدأ اللعبة"}, source="user")
        tc.set_lines({"Sword": "سيف"}, source="sheets:سارة", status="reviewed")
        tc.set_lines({"Shield": "درع"}, source="translator")
        r = self.s.team_report()
        people = {p["name"]: p for p in r["people"]}
        self.assertEqual(people["أنت"]["done"], 1)
        self.assertEqual((people["سارة"]["kind"], people["سارة"]["reviewed"]), ("person", 1))
        self.assertEqual(people["translator"]["kind"], "tool")
        self.assertEqual(r["people"][-1]["kind"], "tool")  # people first
        del pid

    def test_game_update(self):
        """A game update: unchanged lines keep their translation, a slightly changed one gets the old
        translation as a suggestion (needs review, with a note), a new one stays untranslated."""
        pid = self.s.project_create(str(self.game), extract=False)["project"]["id"]
        self.s.text_files_set(["data/strings.json"])
        self.s.project_scan()
        self.wait()
        TranslationCache("x").set_lines({"Start Game": "ابدأ اللعبة", "Sword": "سيف"})
        upd = dict(LINES, title="Start the Game", items=["Sword", "Shield", "Bow"])
        (self.game / "data" / "strings.json").write_text(json.dumps(upd), encoding="utf-8")
        self.s.project_scan()
        e = self.wait()
        u = e["result"]["update"]
        self.assertEqual((u["added"], u["removed"], u["changed"], u["new"]), (2, 1, 1, 1))
        tc = TranslationCache("x")
        self.assertEqual(tc.get("Start the Game"), "ابدأ اللعبة")
        self.assertEqual(tc.status("Start the Game"), "needs_review")
        self.assertIn("Start Game", dict((l[0], l[3]) for l in tc.lines())["Start the Game"])
        self.assertEqual(tc.get("Sword"), "سيف")
        self.assertIsNone(tc.get("Bow"))
        self.assertEqual(projects.load(pid)["settings"]["last_update"]["changed"], 1)

    def test_shared_memory(self):
        """A linked project's translations of the same lines are taken before any provider is asked."""
        a = self.s.project_create(str(self.game), name="A", extract=False)["project"]["id"]
        TranslationCache("x").set_lines({"Sword": "سيف", "Shield": "Shield"})  # the copied one isn't taken
        b = self.s.project_create(str(self.game), name="B", extract=False)["project"]["id"]
        self.s.project_open(b)
        self.assertTrue(any(p["id"] == a for p in self.s.memory_sources()["projects"]))
        self.s.memory_link([a, "nope"])
        self.assertEqual(self.s.project["settings"]["memory_from"], [a])
        self.assertEqual(self.s._memory_fill(["Sword", "Shield", "Bow"]), 1)
        self.assertEqual(TranslationCache("x").get("Sword"), "سيف")
        self.assertIsNone(TranslationCache("x").get("Bow"))

    def test_unknown_engine_flow(self):
        det = self.s.detect_game(str(self.game))
        self.assertTrue(det["ok"])
        self.assertFalse(det["supported"])
        r = self.s.project_create(str(self.game), extract=False)
        self.assertTrue(r["ok"], r)
        pid = r["project"]["id"]
        # the user ticks the file the program found
        files = self.s.text_files_scan()["files"]
        self.assertEqual([f["path"] for f in files], ["data/strings.json"])
        self.assertEqual(files[0]["strings"], 4)
        self.s.text_files_set(["data/strings.json", "../outside.txt"])
        self.assertEqual(self.s.project["settings"]["text_files"], ["data/strings.json"])
        self.s.project_scan()
        self.wait()
        self.assertEqual(projects.stats(pid)["untranslated"], 4)
        # translations land in the project's own database (whatever name the code asks for)
        TranslationCache("anything").put_many({"Start Game": "ابدأ اللعبة", "Sword": "سيف"})
        self.assertEqual(projects.stats(pid)["translated"], 2)
        # injection does not work for an unknown engine
        self.assertFalse(self.s.arabize(cache_only=True, method="inject")["ok"])
        self.s.cfg["mode"] = "none"
        self.assertTrue(self.s.arabize(cache_only=True, method="replace")["ok"])
        self.wait()
        data = json.loads((self.game / "data" / "strings.json").read_text(encoding="utf-8"))
        self.assertEqual(data["title"], "ابدأ اللعبة")
        self.assertEqual(data["items"], ["سيف", "Shield"])
        self.assertTrue((self.game / "data" / "strings.json.muarrib.bak").is_file())
        # one button puts the game back
        self.s.remove_arabization()
        self.wait()
        self.assertEqual(json.loads((self.game / "data" / "strings.json").read_text(encoding="utf-8")), LINES)
        self.assertFalse((self.game / "data" / "strings.json.muarrib.bak").exists())

    def test_folder_output_leaves_game_untouched(self):
        r = self.s.project_create(str(self.game), extract=False)
        self.s.text_files_set(["data/strings.json"])
        TranslationCache("x").put_many({"Sword": "سيف"})
        self.s.cfg["mode"] = "none"
        out = Path(self.tmp.name) / "share"
        self.assertTrue(self.s.arabize(cache_only=True, method="folder", out_dir=str(out), keep_in_game=False)["ok"])
        self.wait()
        self.assertIn("سيف", (out / "data" / "strings.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.game / "data" / "strings.json").read_text(encoding="utf-8")), LINES)
        self.assertTrue(r["ok"])

    def test_open_close_and_missing_game(self):
        r = self.s.project_create(str(self.game), extract=False)
        pid = r["project"]["id"]
        self.s.project_set_font = None
        self.s.project_close()
        self.assertIsNone(self.s.project)
        projects.update(pid, game_path=str(Path(self.tmp.name) / "gone"))
        r = self.s.project_open(pid)
        self.assertTrue(r["ok"])
        self.assertTrue(r["warning"])
        self.assertIsNone(self.s.detection)
        r = self.s.project_set_game(str(self.game))
        self.assertTrue(r["ok"] and r["game"])

    def test_per_project_settings(self):
        self.s.project_create(str(self.game), extract=False)
        self.s.set_player_gender("female")
        self.assertEqual(self.s._player_gender(), "female")
        self.assertNotIn("player_gender", json.loads(svc.SETTINGS_FILE.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
