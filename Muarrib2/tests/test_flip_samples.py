"""The user's samples copied from the original reversal tool (2026-12-14): V.1 (studio), V.2 (v4)
and V.3 (2.2) must give exactly the same characters, default settings (automatic protection on,
freezing, splitting and no-break spaces off)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import arabic, flip  # noqa: E402

LINES = [
    "اضغط Press Start الآن 2026",
    "استخدم (المفتاح) لفتح [الباب] {player}",
    "مرحباً <color=red>يا بطل</color>، لديك 50% من الطاقة!",
    "سطح الطاولة غير المكتمل مصدر ثمين للشظايا... أقصد، <i>أعواد الأسنان!</i>",
    "النتيجة: 3.5 من 10 - Game Over",
    '<link="BEACHCHAIR">كرسي الشاطئ</link>',
]

WANT = {
    "studio": [
        "2026 ﻥﻵﺍ Press Start ﻂﻐﺿﺍ",
        "{player} [ﺏﺎﺒﻟﺍ] ﺢﺘﻔﻟ (ﺡﺎﺘﻔﻤﻟﺍ) ﻡﺪﺨﺘﺳﺍ",
        "!ﺔﻗﺎﻄﻟﺍ ﻦﻣ 50% ﻚﻳﺪﻟ ،<color=red>ﻞﻄﺑ ﺎﻳ</color> ًﺎﺒﺣﺮﻣ",
        "<i>!ﻥﺎﻨﺳﻷﺍ ﺩﺍﻮﻋﺃ</i> ،ﺪﺼﻗﺃ ...ﺎﻳﺎﻈﺸﻠﻟ ﻦﻴﻤﺛ ﺭﺪﺼﻣ ﻞﻤﺘﻜﻤﻟﺍ ﺮﻴﻏ ﺔﻟﻭﺎﻄﻟﺍ ﺢﻄﺳ",
        "10 - Game Over ﻦﻣ : 3.5ﺔﺠﻴﺘﻨﻟﺍ",
        '<link="BEACHCHAIR">ﺊﻃﺎﺸﻟﺍ ﻲﺳﺮﻛ</link>',
    ],
    "v4": [
        "2026 ﻥﺂﻟﺍ Press Start ﻂﻐﺿﺍ",
        "{player} [ﺏﺎﺒﻟﺍ] ﺢﺘﻔﻟ (ﺡﺎﺘﻔﻤﻟﺍ) ﻡﺪﺨﺘﺳﺍ",
        "!ﺔﻗﺎﻄﻟﺍ ﻦﻣ 50% ﻚﻳﺪﻟ ،</color>ﻞﻄﺑ ﺎﻳ<color=red> ًﺎﺒﺣﺮﻣ",
        "!</i>ﻥﺎﻨﺳﺄﻟﺍ ﺩﺍﻮﻋﺃ<i> ،ﺪﺼﻗﺃ ...ﺎﻳﺎﻈﺸﻠﻟ ﻦﻴﻤﺛ ﺭﺪﺼﻣ ﻞﻤﺘﻜﻤﻟﺍ ﺮﻴﻏ ﺔﻟﻭﺎﻄﻟﺍ ﺢﻄﺳ",
        "10 - Game Over ﻦﻣ : 3.5ﺔﺠﻴﺘﻨﻟﺍ",
        '</link>ﺊﻃﺎﺸﻟﺍ ﻲﺳﺮﻛ<link="BEACHCHAIR">',
    ],
    "v22": [
        "2026 ﻥﻵﺍ Start Press ﻂﻐﺿﺍ",
        "{player} [الباب] ﺢﺘﻔﻟ (ﺡﺎﺘﻔﻤﻟﺍ) ﻡﺪﺨﺘﺳﺍ",
        "!ﺔﻗﺎﻄﻟﺍ ﻦﻣ 50% ﻚﻳﺪﻟ ،<color=red>ﻞﻄﺑ ﺎﻳ</color> ًﺎﺒﺣﺮﻣ",
        "<i>!ﻥﺎﻨﺳﻷﺍ ﺩﺍﻮﻋﺃ</i> ،ﺪﺼﻗﺃ ...ﺎﻳﺎﻈﺸﻠﻟ ﻦﻴﻤﺛ ﺭﺪﺼﻣ ﻞﻤﺘﻜﻤﻟﺍ ﺮﻴﻏ ﺔﻟﻭﺎﻄﻟﺍ ﺢﻄﺳ",
        "Over Game - 10 ﻦﻣ 3.5 :ﺔﺠﻴﺘﻨﻟﺍ",
        '<link="BEACHCHAIR">ﺊﻃﺎﺸﻟﺍ ﻲﺳﺮﻛ</link>',
    ],
}


class Samples(unittest.TestCase):
    def test_every_engine(self):
        for engine, want in WANT.items():
            for line, out in zip(LINES, want):
                with self.subTest(engine=engine, line=line):
                    self.assertEqual(flip.reverse(line, engine, arabic._PROTECT_RE), out)


if __name__ == "__main__":
    unittest.main()
