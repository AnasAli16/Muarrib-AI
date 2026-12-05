"""The model sometimes invents ⟦n⟧ markers for words in 「」 (Forever Time's controls screen):
those answers are retried with a hint instead of failing every run."""
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import translator as T  # noqa: E402


class InventingModel(T.LocalLLMProvider):
    """Answers with made-up markers unless the request carries the no-markers hint."""

    def __init__(self):  # no LM Studio
        self.base, self.model, self.temperature, self.parallel = "", "fake", 0.2, 1
        self.calls = []

    def _chat(self, system, user):
        self.calls.append(user)
        ids = re.findall(r'"(\d+)":', user.rsplit("{", 1)[-1])
        if "no ⟦n⟧ markers" in user:
            return json.dumps({i: "امسح مربع الرسائل بالمسافة أو بالنقر الأيمن." for i in ids}, ensure_ascii=False)
        return json.dumps({i: "امسح مربع الرسائل بالضغط على ⟦0⟧ أو ⟦1⟧." for i in ids}, ensure_ascii=False)


class Markers(unittest.TestCase):
    def test_detects_invented(self):
        self.assertTrue(T.invented_markers("「space」で消去", "بالضغط على ⟦0⟧"))
        self.assertFalse(T.invented_markers("Press ⟦0⟧", "اضغط ⟦0⟧"))
        self.assertTrue(T.invented_markers("Press ⟦0⟧", "اضغط ⟦0⟧ ثم ⟦ 1 ⟧"))

    def test_retried_with_hint(self):
        m = InventingModel()
        out = m.translate_batch(["「space」または「右クリック」でメッセージ枠消去。"], T.Settings(game_name="G"))
        self.assertEqual(out, ["امسح مربع الرسائل بالمسافة أو بالنقر الأيمن."])
        self.assertIn("no ⟦n⟧ markers", m.calls[1])  # the first retry already carries the hint


if __name__ == "__main__":
    unittest.main()
