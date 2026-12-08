import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import pronunciation, romaji


def said(text):
    return romaji.for_speech(text)


class ToKanaTest(unittest.TestCase):
    def test_hepburn_words_parse(self):
        self.assertEqual(romaji.to_kana("nemuranai"), "ねむらない")
        self.assertEqual(romaji.to_kana("kangaete"), "かんがえて")
        self.assertEqual(romaji.to_kana("arigatou"), "ありがとう")
        self.assertEqual(romaji.to_kana("konnichiwa"), "こんにちわ")
        self.assertEqual(romaji.to_kana("chotto"), "ちょっと")
        self.assertEqual(romaji.to_kana("matcha"), "まっちゃ")
        self.assertEqual(romaji.to_kana("shimbun"), "しんぶん")
        self.assertEqual(romaji.to_kana("Tōkyō"), "とうきょう")

    def test_words_that_are_not_romaji_do_not_parse(self):
        for word in ("workbox", "Diablo", "Spotify", "Milim", "Ubuntu", "think", "time", "si", "tu", "vim"):
            self.assertIsNone(romaji.to_kana(word), word)


class DetectTest(unittest.TestCase):
    def test_romaji_goes_to_kana(self):
        self.assertEqual(said("Running on nemuranai and kangaete."), "Running on ねむらない and かんがえて.")

    def test_english_made_names_stay_english(self):
        for line in ("workbox is up.", "Diablo here, sir.", "Open Spotify.", "Milim says hi.", "Ubuntu on the Pi."):
            self.assertEqual(said(line), line)

    def test_a_romaji_phrase_is_one_japanese_stretch(self):
        self.assertEqual(said("sugoi desu ne"), "すごい です ね")
        self.assertEqual(said("Sugoi desu ne!"), "すごい です ね!")
        self.assertEqual(pronunciation.spoken("Well, sugoi desu ne, sir.", "en", Path("/nonexistent.toml")),
                         [("en", "Well, "), ("ja", "すごい です ね"), ("en", ", sir.")])

    def test_english_words_that_parse_as_romaji_stay_english(self):
        for line in ("I made it.", "Take the same one home.", "Same time tomorrow.", "Go to Kobe.",
                     "Kobe beef, made to order.", "He said no to me.", "Open the repo.", "Is it the same, ne?"):
            self.assertEqual(said(line), line)

    def test_a_clearly_japanese_phrase_takes_its_english_looking_words_along(self):
        self.assertEqual(said("Kobe ni ikimasu."), "こべ に いきます.")
        self.assertEqual(said("Tanaka-san desu ka?"), "たなか-さん です か?")

    def test_a_name_inside_a_sentence_stays_english(self):
        self.assertEqual(said("Arigatou, Wanda."), "ありがとう, Wanda.")
        self.assertEqual(said("Say arigatou gozaimasu to Tessa."), "Say ありがとう ございます to Tessa.")

    def test_one_romaji_word_among_english_goes_alone(self):
        self.assertEqual(said("So sugoi."), "So すごい.")
        self.assertEqual(said("Oyasumi nasai, sir."), "おやすみ なさい, sir.")

    def test_kana_already_there_counts_as_japanese(self):
        self.assertEqual(said("ネムレナイ yo"), "ネムレナイ よ")

    def test_acronyms_and_lone_short_words_stay_english(self):
        for line in ("Ask the AI.", "Me too.", "NASA again.", "Go ahead."):
            self.assertEqual(said(line), line)

    def test_the_box_lists_override(self):
        with mock.patch.dict(os.environ, {"DIABLO_SAY_ENGLISH": "kangaete", "DIABLO_SAY_JAPANESE": "kobe"}):
            self.assertEqual(said("kangaete in Kobe"), "kangaete in こべ")

    def test_a_missing_word_list_changes_nothing(self):
        with mock.patch.object(romaji, "ENGLISH_PATH", Path("/nonexistent/words.txt")):
            romaji.english.cache_clear()
            try:
                self.assertEqual(said("Diablo here, sugoi."), "Diablo here, sugoi.")
            finally:
                romaji.english.cache_clear()


class SpokenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "pronunciation.toml"
        self.path.write_text('[da]\nwords = ["Kangaete Vej"]\n', encoding="utf-8")

    def test_romaji_reaches_the_voice_as_japanese(self):
        self.assertEqual(pronunciation.spoken("On it, on nemuranai and workbox.", "en", self.path),
                         [("en", "On it, on "), ("ja", "ねむらない"), ("en", " and workbox.")])

    def test_only_english_replies_are_read_for_romaji(self):
        self.assertEqual(pronunciation.spoken("sugoi desu ne", "da", self.path), [("da", "sugoi desu ne")])
        self.assertEqual(pronunciation.spoken("to Kangaete Vej", "en", self.path),
                         [("en", "to "), ("da", "Kangaete Vej")])


if __name__ == "__main__":
    unittest.main()
