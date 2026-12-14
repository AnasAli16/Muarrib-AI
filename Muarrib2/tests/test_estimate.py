"""Before a cloud translation: tokens, cost from the user's prices, time from measured speeds."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import estimate  # noqa: E402


class Estimate(unittest.TestCase):
    def test_ai(self):
        texts = ["Hello there, traveller."] * 40  # 23 characters each
        e = estimate.estimate(texts, "ai", batch_size=20, prompt_tokens=400, price={"in": 3, "out": 15}, speed=46)
        self.assertEqual(e["batches"], 2)
        self.assertEqual(e["tokens_in"], 40 * 6 + 2 * 400)
        self.assertEqual(e["cost"], round(1040 / 1e6 * 3 + e["tokens_out"] / 1e6 * 15, 2))
        self.assertEqual(e["seconds"], 20)
        self.assertIsNone(estimate.estimate(texts, "ai")["cost"])  # no price typed: no cost

    def test_mt_and_local(self):
        e = estimate.estimate(["a" * 1000] * 10, "mt", price={"in": 20})
        self.assertEqual((e["chars"], e["tokens_in"], e["cost"]), (10000, 0, 0.2))
        self.assertEqual(estimate.estimate(["x"], "local")["cost"], 0.0)

    def test_speed(self):
        s = estimate.record_speed({}, "google", 1000, 10)
        self.assertEqual(s["google"], 100)
        self.assertEqual(estimate.record_speed(s, "google", 3000, 10)["google"], 180.0)
        self.assertEqual(estimate.record_speed(s, "google", 50, 10), s)  # too little to measure


if __name__ == "__main__":
    unittest.main()


class Placeholder(unittest.TestCase):
    def test_pseudo(self):
        import tempfile
        from muarrib.core import langs, pseudo
        from muarrib.core.translator import Settings
        out = pseudo.pseudo("Hello {name}, you have 3 items.")
        self.assertTrue(out.startswith("«") and out.endswith("»"))
        self.assertIn("{name}", out)
        self.assertIn(" 3 ", out)
        self.assertTrue(langs.written_in(out, "ar"))
        self.assertGreaterEqual(len(out), len("Hello {name}, you have 3 items."))
        self.assertEqual(pseudo.pseudo("1234"), "1234")  # nothing to replace
        self.assertIn("<b>", pseudo.pseudo("<b>Warning</b>: low HP!"))
        with tempfile.TemporaryDirectory() as d:
            tr = pseudo.PseudoTranslator(Settings(), Path(d) / "p")
            got = tr.translate_all(["Start", "Quit", "   "])
            self.assertEqual(set(got), {"Start", "Quit"})
            tr.close()
