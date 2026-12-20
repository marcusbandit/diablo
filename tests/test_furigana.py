import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, furigana, server

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
SUDACHI = importlib.util.find_spec("sudachipy") is not None and importlib.util.find_spec("sudachidict_core") is not None


class AlignCase(unittest.TestCase):
    def test_okurigana_gets_no_reading(self):
        self.assertEqual(furigana.align("食べ", "タベ"), [["食", "た"]])

    def test_kana_between_kanji_splits_the_reading(self):
        self.assertEqual(furigana.align("お疲れ様", "オツカレサマ"), [["疲", "つか"], ["様", "さま"]])

    def test_phrases_get_readings_over_the_kanji_only(self):
        for word, reading, pairs in (
            ("ちょっと待って", "ちょっとまって", [["待", "ま"]]),
            ("行きましょう", "いきましょう", [["行", "い"]]),
            ("行きます", "いきます", [["行", "い"]]),
            ("安い", "やすい", [["安", "やす"]]),
            ("駅", "えき", [["駅", "えき"]]),
            ("食べ物", "たべもの", [["食", "た"], ["物", "もの"]]),
            ("日本語", "にほんご", [["日本語", "にほんご"]]),
            ("すみません", "すみません", []),
        ):
            self.assertEqual(furigana.align(word, reading), pairs, word)

    def test_a_kanji_word_takes_the_whole_reading(self):
        self.assertEqual(furigana.align("大丈夫", "ダイジョウブ"), [["大丈夫", "だいじょうぶ"]])

    def test_the_repeat_mark_belongs_to_the_run(self):
        self.assertEqual(furigana.align("時々", "トキドキ"), [["時々", "ときどき"]])

    def test_a_reading_that_does_not_line_up_covers_the_word(self):
        self.assertEqual(furigana.align("3日", "ミッカ"), [["3日", "みっか"]])

    def test_kana_only_and_unknown_readings_give_nothing(self):
        self.assertEqual(furigana.align("すぐ", "スグ"), [])
        self.assertEqual(furigana.align("鬱", "鬱"), [])
        self.assertEqual(furigana.align("鬱", ""), [])

    def test_no_kanji_needs_no_reader(self):
        with mock.patch.object(furigana, "_words") as words:
            self.assertEqual(furigana.readings("Lights off, すぐに"), [])
        words.assert_not_called()

    def test_readings_follow_the_words_in_order(self):
        words = [("明日", "アス"), ("は", "ハ"), ("食べ", "タベ"), ("ます", "マス")]
        furigana._readings.cache_clear()
        with mock.patch.object(furigana, "_words", return_value=words):
            self.assertEqual(furigana.readings("明日は食べます"), [["明日", "あした"], ["食", "た"]])
        furigana._readings.cache_clear()


@unittest.skipUnless(SUDACHI, "sudachipy is not installed")
class SudachiCase(unittest.TestCase):
    def test_a_real_sentence(self):
        self.assertEqual(furigana.readings("今日はいい天気ですね。大丈夫、すぐに行きます。"),
                         [["今日", "きょう"], ["天気", "てんき"], ["大丈夫", "だいじょうぶ"], ["行", "い"]])


class EndpointCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def test_each_text_gets_its_pairs(self):
        with mock.patch.object(furigana, "available", return_value=True), \
                mock.patch.object(furigana, "readings", side_effect=lambda t: [["天気", "てんき"]] if "天気" in t else []):
            out = self.client.post("/v1/furigana", json={"texts": ["いい天気", "Lights off"]}, headers=HEADERS)
        self.assertEqual(out.status_code, 200)
        self.assertEqual(out.json(), {"ok": True, "ruby": [[["天気", "てんき"]], []]})

    def test_too_many_texts_are_refused(self):
        out = self.client.post("/v1/furigana", json={"texts": ["x"] * (furigana.MAX_TEXTS + 1)}, headers=HEADERS)
        self.assertEqual(out.status_code, 400)

    def test_it_needs_the_token(self):
        self.assertEqual(self.client.post("/v1/furigana", json={"texts": []}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
