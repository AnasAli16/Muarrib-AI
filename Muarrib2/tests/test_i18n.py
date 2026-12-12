"""The interface's two languages: the same keys in both, and every key the page uses exists."""
import json
import re
import sys
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "muarrib" / "web"
sys.path.insert(0, str(WEB.parents[1]))


def load(lang: str) -> dict:
    text = (WEB / "i18n" / f"{lang}.js").read_text(encoding="utf-8")
    body = text[text.index("{", text.index(f"I18N.{lang}")):text.rindex("}") + 1]
    return json.loads(body)


def sources() -> str:
    files = [WEB / "index.html", WEB / "app.js", *sorted((WEB / "pages").glob("*.js"))]
    return "\n".join(f.read_text(encoding="utf-8") for f in files)


class I18n(unittest.TestCase):
    def setUp(self):
        self.ar, self.en = load("ar"), load("en")

    def test_same_keys(self):
        self.assertEqual(sorted(set(self.ar) - set(self.en)), [])
        self.assertEqual(sorted(set(self.en) - set(self.ar)), [])

    def test_no_empty_values(self):
        for lang, d in (("ar", self.ar), ("en", self.en)):
            self.assertEqual([k for k, v in d.items() if not str(v).strip()], [], lang)

    def test_used_keys_exist(self):
        src = sources()
        used = set(re.findall(r'data-i18n(?:-title|-ph)?="([^"]+)"', src))
        used |= set(re.findall(r'\bt\("([a-zA-Z0-9_.]+)"', src))
        missing = sorted(k for k in used if k not in self.ar and not k.endswith("."))  # t("st." + x): dynamic
        self.assertEqual(missing, [])

    def test_dynamic_keys(self):
        for st in ("untranslated", "translated", "reviewed", "copied", "needs_review", "all"):
            self.assertIn(f"st.{st}", self.ar)
        for page in re.findall(r'data-page="([a-z]+)"', sources()):
            for part in ("nav", "title", "desc"):
                self.assertIn(f"page.{page}.{part}", self.ar)

    def test_placeholders_match(self):
        for k, v in self.ar.items():
            self.assertEqual(sorted(re.findall(r"\{(\w+)\}", v)), sorted(re.findall(r"\{(\w+)\}", self.en[k])), k)

    def test_unique_ids(self):
        """Two elements with one id: $("#x") finds the first (the import dialog opened the project one)."""
        ids = re.findall(r'\sid="([^"]+)"', (WEB / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(sorted({i for i in ids if ids.count(i) > 1}), [])

    def test_icons_built(self):
        from muarrib.web import build_icons
        built = set(re.findall(r'"([a-z0-9-]+)":', (WEB / "icons.js").read_text(encoding="utf-8")))
        self.assertTrue(build_icons.used_names() <= built, "run: python muarrib/web/build_icons.py")


if __name__ == "__main__":
    unittest.main()
