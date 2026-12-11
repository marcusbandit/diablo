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
        self.assertEqual(romaji.to_kana("wakaranai"), "わからない")
        self.assertEqual(romaji.to_kana("tabetai"), "たべたい")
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
        self.assertEqual(said("Running on wakaranai and tabetai."), "Running on わからない and たべたい.")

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
        self.assertEqual(said("Doko desu ka?"), "どこ です か?")

    def test_names_stay_english(self):
        self.assertEqual(said("Arigatou, Wanda."), "ありがとう, Wanda.")
        self.assertEqual(said("Say arigatou gozaimasu to Tessa."), "Say ありがとう ございます to Tessa.")
        for line in ("Wanda, your timer is done.", "Tessa says hi.", "We flew to San Jose.", "San Jose is warm.",
                     "Jackie Chan is here.", "Go to Kobe ni hairu."):
            self.assertEqual(said(line), line.replace("hairu", "はいる"))

    def test_an_english_particle_before_english_stays_english(self):
        self.assertEqual(said("Say arigatou to someone."), "Say ありがとう to someone.")
        self.assertEqual(said("Oyasumi to you too."), "おやすみ to you too.")

    def test_words_that_only_parse_as_romaji_stay_english(self):
        line = "Yes, it's a monorepo. Everything of mine is in that one repository..."
        self.assertEqual(said(line), line)
        for word in ("monorepo", "repo", "workbox", "Diablo", "tomato", "potato", "piano", "demo", "tokamak",
                     "Onshape", "ahora", "donde", "machen", "netto"):
            self.assertEqual(said(f"It is {word} here."), f"It is {word} here.", word)

    def test_japanese_loanwords_in_english_stay_english(self):
        for word in ("karate", "kimono", "karaoke", "tsunami", "ramen", "matcha", "gyoza", "sushi", "anime"):
            self.assertEqual(said(f"Some {word} later."), f"Some {word} later.", word)

    def test_japanese_words_still_go_to_kana(self):
        cases = {"nemuranai": "ねむらない", "omoshiroi": "おもしろい", "sugoi": "すごい", "nagare": "ながれ",
                 "wakaranai": "わからない", "ikimashita": "いきました", "tabetakatta": "たべたかった",
                 "benkyoushimasu": "べんきょうします", "arigato": "ありがと", "kufufu": "くふふ",
                 "konnichiwa": "こんにちわ", "oishikatta": "おいしかった"}
        for word, kana in cases.items():
            self.assertTrue(romaji.is_japanese(word), word)
            self.assertEqual(said(f"Running on {word} now."), f"Running on {kana} now.", word)

    def test_conjugations_and_joined_honorifics_are_found(self):
        for word in ("aishiteru", "tabeteiru", "wakatteru", "ittara", "tabechatta", "mattete", "tabezu",
                     "ikanakatta", "osshatta", "kudasatta", "irassharanai", "ikimasho", "ganbarimasho",
                     "tabeyo", "oniichan", "gomennasai", "tsundere"):
            self.assertTrue(romaji.is_japanese(word), word)
        self.assertEqual(said("Osshatta toori desu."), "おっしゃった とおり です.")

    def test_words_made_in_japan_from_english_are_found(self):
        for word in ("konbini", "terebi", "sumaho", "pasokon", "arubaito", "depaato", "geemu"):
            self.assertTrue(romaji.is_japanese(word), word)

    def test_a_missing_japanese_list_changes_nothing(self):
        with mock.patch.object(romaji, "JAPANESE_PATH", Path("/nonexistent/words.txt")):
            romaji.japanese.cache_clear()
            try:
                self.assertEqual(said("Running on wakaranai."), "Running on wakaranai.")
            finally:
                romaji.japanese.cache_clear()

    def test_rarer_english_words_stay_english(self):
        for line in ("The bed is unmade.", "Hereupon we start."):
            self.assertEqual(said(line), line)

    def test_one_romaji_word_among_english_goes_alone(self):
        self.assertEqual(said("So sugoi."), "So すごい.")
        self.assertEqual(said("Oyasumi nasai, sir."), "おやすみ なさい, sir.")

    def test_kana_already_there_counts_as_japanese(self):
        self.assertEqual(said("サンプルボックス yo"), "サンプルボックス よ")

    def test_acronyms_and_lone_short_words_stay_english(self):
        for line in ("Ask the AI.", "Me too.", "NASA again.", "Go ahead."):
            self.assertEqual(said(line), line)

    def test_the_box_lists_override(self):
        with mock.patch.dict(os.environ, {"DIABLO_SAY_ENGLISH": "tabetai", "DIABLO_SAY_JAPANESE": "kobe"}):
            self.assertEqual(said("tabetai in kobe"), "tabetai in こべ")

    def test_a_listed_japanese_word_that_is_not_hepburn_is_left_alone(self):
        with mock.patch.dict(os.environ, {"DIABLO_SAY_JAPANESE": "fuzisan"}):
            self.assertEqual(said("I climbed fuzisan."), "I climbed fuzisan.")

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
        self.path.write_text('[da]\nwords = ["Tabetai Vej"]\n', encoding="utf-8")

    def test_romaji_reaches_the_voice_as_japanese(self):
        self.assertEqual(pronunciation.spoken("On it, on wakaranai and workbox.", "en", self.path),
                         [("en", "On it, on "), ("ja", "わからない"), ("en", " and workbox.")])

    def test_only_english_replies_are_read_for_romaji(self):
        self.assertEqual(pronunciation.spoken("sugoi desu ne", "da", self.path), [("da", "sugoi desu ne")])
        self.assertEqual(pronunciation.spoken("to Tabetai Vej", "en", self.path),
                         [("en", "to "), ("da", "Tabetai Vej")])


if __name__ == "__main__":
    unittest.main()
