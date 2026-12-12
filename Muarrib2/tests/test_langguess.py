import unittest

from muarrib.core.langguess import guess


class LangGuess(unittest.TestCase):
    def test_scripts(self):
        self.assertEqual(guess(["こんにちは、世界", "ゲームを始める"]), "ja")
        self.assertEqual(guess(["开始游戏", "设置"]), "zh")
        self.assertEqual(guess(["Начать игру", "Настройки звука"]), "ru")
        self.assertEqual(guess(["게임 시작", "설정"]), "ko")

    def test_latin_by_words(self):
        self.assertEqual(guess(["You know the drill.", "What is this place?", "Are you ready to play?"]), "en")
        self.assertEqual(guess(["Je ne sais pas.", "C'est la fin de la partie et vous avez perdu."]), "fr")
        self.assertEqual(guess(["Ich weiß es nicht.", "Das ist der Weg und die Tür ist nicht offen."]), "de")
        self.assertEqual(guess(["No sé que hacer.", "El juego es para los que tienen tiempo."]), "es")

    def test_labels_only_and_empty(self):
        self.assertEqual(guess(["START", "CONTROLLER", "AUDIO/VIDEO", "YOU KNOW THE DRILL."]), "en")
        self.assertEqual(guess([]), "")
        self.assertEqual(guess(["123", "%s"]), "")

    def test_mostly_latin_codes_with_some_japanese(self):
        texts = ["[l][r]", "#akane", "こんにちは。今日はいい天気ですね。", "はい、そうです。"]
        self.assertEqual(guess(texts), "ja")


if __name__ == "__main__":
    unittest.main()
