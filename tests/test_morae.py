import unittest
from types import SimpleNamespace
from unittest import mock

from voice import morae, mouth

ROWS = ["アカサタナハマヤラワガザダバパ", "イキシチニヒミリギジビピ", "ウクスツヌフムユルグズブプ", "エケセテネヘメレゲゼデベペ", "オコソトノホモヨロヲゴゾドボポ"]


def shown(kana):
    """The mouths of a line in katakana, one for each change."""
    out = []
    for sound in morae.sounds(kana):
        if not out or out[-1] != sound.shape:
            out.append(sound.shape)
    return out


class TableTest(unittest.TestCase):
    def test_every_kana_ends_on_the_mouth_of_its_vowel(self):
        for row, want in zip(ROWS, ("open", "ee", "oo", "mid", "oo")):
            for kana in row:
                self.assertEqual(shown(kana)[-1], want, kana)

    def test_only_the_lips_give_a_consonant_a_mouth(self):
        self.assertEqual([shown(k) for k in "マバパメベペ"], [["rest", "open"]] * 3 + [["rest", "mid"]] * 3)
        self.assertEqual(shown("ワ"), ["oo", "open"])
        self.assertEqual(shown("ファ"), ["oo", "open"])
        for kana in "カサタナハヤラガザダ":
            self.assertEqual(shown(kana), ["open"], kana)

    def test_a_small_kana_is_one_mora_with_the_vowel_of_the_small_one(self):
        self.assertEqual([m.vowel for m in morae.morae("キャシュチョ")], ["a", "u", "o"])
        self.assertEqual(shown("キャ"), ["open"])
        self.assertEqual(shown("ビョ"), ["rest", "oo"])
        self.assertEqual(shown("ティ"), ["ee"])
        self.assertEqual(shown("ウィ"), ["oo", "ee"])

    def test_every_sound_is_one_the_aligner_is_asked_for(self):
        for kana in morae.KANA:
            self.assertTrue(all(sound.phone for sound in morae.sounds(kana)), kana)


class SpecialMoraTest(unittest.TestCase):
    def test_n_closes_before_the_lips_and_nearly_closes_elsewhere(self):
        self.assertEqual(shown("サンポ"), ["open", "rest", "oo"])
        self.assertEqual(shown("サンカ"), ["open", "h", "open"])
        self.assertEqual(shown("ホン"), ["oo", "h"])
        self.assertEqual(shown("ミンナ"), ["rest", "ee", "open"])

    def test_small_tsu_holds_the_next_consonant(self):
        self.assertEqual(shown("イッパイ"), ["ee", "rest", "open", "ee"])
        self.assertEqual(shown("ガッコー"), ["open", "h", "oo"])
        self.assertEqual(shown("イッタ"), ["ee", "open"])
        self.assertEqual(morae.sounds("アッ")[-1].shape, "open")

    def test_a_long_vowel_is_held(self):
        self.assertEqual(shown("コーヒー"), ["oo", "ee"])
        self.assertTrue(morae.sounds("コー")[-1].long)
        self.assertEqual(shown("センセー"), ["mid", "h", "mid"])
        self.assertEqual(shown("ガッコウ"), shown("ガッコー"))

    def test_a_silent_vowel_gets_no_mouth(self):
        self.assertEqual(shown("デス。"), ["mid"])
        self.assertEqual(shown("タベマス"), ["open", "rest", "mid", "rest", "open"])
        self.assertEqual(shown("タベマシタ"), ["open", "rest", "mid", "rest", "open"])
        self.assertEqual(shown("シタ"), ["h", "open"])
        self.assertEqual(shown("スゴイ"), ["oo", "ee"])
        self.assertEqual(shown("ス"), ["oo"])

    def test_two_silent_vowels_never_follow_each_other(self):
        self.assertEqual(morae.silent(morae.morae("ツクシ")), [True, False, False])

    def test_a_comma_lets_go_of_the_mouth_before_it(self):
        self.assertEqual(shown("ア、シタ"), ["open", "h", "open"])


class ReadTest(unittest.TestCase):
    def test_hiragana_comes_back_as_katakana(self):
        with mock.patch.object(morae, "_reader", [None]):
            self.assertEqual(morae.read("たべます"), "タベマス")

    def said(self, *words):
        parts = [{"string": string, "pron": pron, "pos": pos} for string, pron, pos in words]
        reader = SimpleNamespace(run_frontend=lambda text: parts)
        with mock.patch.object(morae, "_reader", [reader]):
            return morae.read("".join(string for string, _, _ in words))

    def test_nihon_is_said_the_everyday_way_and_its_compounds_as_the_reader_has_them(self):
        self.assertEqual(self.said(("日本", "ニッポン", "名詞"), ("です", "デス’", "助動詞")), "ニホンデス")
        self.assertEqual(self.said(("日本海", "ニホンカイ", "名詞")), "ニホンカイ")

    def test_ei_is_long_inside_a_word_and_never_across_two(self):
        self.assertEqual(self.said(("せんせい", "センセイ", "名詞")), "センセー")
        self.assertEqual(self.said(("毛糸", "ケイト", "名詞")), "ケイト")
        self.assertEqual(self.said(("食べ", "タベ", "動詞"), ("て", "テ", "助詞"), ("い", "イ", "動詞"), ("ます", "マス’", "助動詞")),
                         "タベテイマス")

    def test_punctuation_comes_through(self):
        self.assertEqual(self.said(("はい", "ハイ", "感動詞"), ("。", "、", "記号")), "ハイ。")

    def test_a_dictionary_that_did_not_come_is_asked_for_again(self):
        broken = SimpleNamespace(run_frontend=mock.Mock(side_effect=[OSError("offline"), []]))
        with mock.patch.dict("sys.modules", pyopenjtalk=broken), mock.patch.object(morae, "_reader", []), \
                mock.patch.object(morae, "_retry", [0.0]), mock.patch.object(morae.time, "monotonic", side_effect=[10.0, 10.0, 20.0, 400.0]):
            self.assertIsNone(morae._load())
            self.assertIsNone(morae._load())
            self.assertIs(morae._load(), broken)

    def test_a_word_splits_by_script(self):
        self.assertEqual(morae.runs("食べます。"), [(True, "食べます。")])
        self.assertEqual(morae.runs("食べますmeans"), [(True, "食べます"), (False, "means")])
        self.assertEqual(morae.runs("3時"), [(True, "3時")])
        self.assertEqual(morae.runs("T3の"), [(False, "T3"), (True, "の")])
        for word in ("1,000円です", "3.5度", "10:30に", "100%です"):
            self.assertEqual(morae.runs(word), [(True, word)])


class PacedTest(unittest.TestCase):
    def test_a_mouth_too_short_to_see_is_left_out(self):
        timed = [(0.0, "open", False, False), (0.2, "ee", False, False), (0.24, "oo", False, False), (0.5, "mid", False, False)]
        self.assertEqual([s for _, s in morae.paced(timed)], ["open", "open", "oo", "mid"])

    def test_two_short_ones_in_a_row_become_the_second(self):
        timed = [(0.0, "open", False, False), (0.2, "ee", False, False), (0.26, "oo", False, False), (0.32, "open", False, False)]
        self.assertEqual(mouth.closed(morae.paced(timed))[:3], [(0.0, "open"), (0.2, "oo"), (0.32, "open")])

    def test_closed_lips_always_show(self):
        timed = [(0.0, "open", False, False), (0.2, "rest", True, False), (0.22, "ee", False, False), (0.4, "oo", False, False)]
        self.assertEqual(morae.paced(timed), [(0.0, "open"), (0.2, "rest"), (0.25, "ee"), (0.4, "oo")])

    def test_a_short_first_mouth_gives_its_start_to_the_next(self):
        timed = [(0.1, "h", False, False), (0.14, "open", False, False)]
        self.assertEqual(mouth.closed(morae.paced(timed))[0], (0.1, "open"))

    def test_a_long_vowel_rings_for_its_second_beat(self):
        self.assertEqual(morae.paced([(0.0, "oo", False, True)]), [(0.0, "oo"), (morae.BEAT, "oo")])
        self.assertEqual(morae.paced([(0.0, "oo", False, True), (0.1, "ee", False, False)]), [(0.0, "oo"), (0.1, "ee")])

    def test_times_never_run_backwards(self):
        import random

        rand = random.Random(7)
        for _ in range(300):
            at, timed = 0.0, []
            for _ in range(12):
                shape = rand.choice(["open", "ee", "oo", "mid", "h", "rest"])
                timed.append((at, shape, shape == "rest", rand.random() < 0.2))
                at += rand.choice([0.02, 0.04, 0.06, 0.1, 0.2])
            times = [t for t, _ in morae.paced(timed, at)]
            self.assertEqual(times, sorted(times))


class Tokenizer:
    """Stands in for the aligner's tokenizer, whose reader stays in the language last asked for."""

    phonemizer_lang = "en-us"

    def __init__(self):
        self.backend, self.read = "en-us", []

    def init_backend(self, lang):
        self.backend = lang

    def phonemize(self, word, phonemizer_lang=None):
        if phonemizer_lang != self.phonemizer_lang:
            self.init_backend(phonemizer_lang)
        self.read.append((self.backend, word))
        return "t uː"


class AlignerTest(unittest.TestCase):
    def setUp(self):
        self.aligner = mouth.Aligner()
        self.tokenizer = Tokenizer()
        self.aligner._proc = SimpleNamespace(tokenizer=self.tokenizer)
        phones = {"t", "uː", "ɴ"} | {s.phone for kana in morae.KANA for s in morae.sounds(kana)}
        self.aligner._vocab = {phone: i for i, phone in enumerate(sorted(phones))}
        patched = mock.patch.object(morae, "_reader", [None])
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_japanese_word_in_an_english_line_is_never_spelled_out(self):
        ids, words, beats = self.aligner._targets("Say たべます, please.")
        self.assertEqual([word for _, word in self.tokenizer.read], ["Say", "please"])
        self.assertEqual(words, [0, 0] + [1] * 7 + [2, 2])
        self.assertEqual([beat is None for beat in beats], [True] * 2 + [False] * 7 + [True] * 2)
        self.assertEqual(len(ids), len(beats))

    def test_romaji_is_read_as_the_japanese_the_voice_says(self):
        self.assertEqual(mouth.as_said("That was sugoi desu ne, really."), ["That", "was", "すごい", "です", "ね,", "really."])
        self.assertEqual(mouth.as_said("Very well, sir!"), ["Very", "well,", "sir!"])
        self.assertEqual(mouth.as_said("sugoi desu ne", "da"), ["sugoi", "desu", "ne"])

    def test_a_reading_of_several_words_moves_no_other_word(self):
        with mock.patch.object(mouth.pronunciation, "whole", return_value="Hey, ヤマボックス is up."):
            self.assertEqual(mouth.as_said("Hey! yama box is up!"), ["Hey!", "ヤマボックス", "", "is", "up!"])

    def test_a_number_alone_is_japanese_only_in_a_japanese_line(self):
        with mock.patch.object(morae, "read", return_value="サン、") as read:
            self.assertEqual(self.aligner._targets("3、", "ja")[1], [0] * 3)
            read.assert_called_once_with("3、")
        self.aligner._targets("3,", "en")
        self.assertEqual(self.tokenizer.read, [("en-us", "3")])

    def test_the_reader_goes_back_to_english_after_another_language(self):
        self.aligner._targets("goddag", "da")
        self.aligner._targets("hello", "en")
        self.assertEqual(self.tokenizer.read, [("da", "goddag"), ("en-us", "hello")])


class MixedTest(unittest.TestCase):
    def test_each_word_moves_by_its_own_rules(self):
        timed = [(0.0, "mid", None), (0.02, "open", None), (0.04, "mid", None),
                 (0.5, "open", morae.Sound("t", "open")), (0.6, "ee", morae.Sound("i", "ee")), (0.62, "open", morae.Sound("t", "open"))]
        self.assertEqual([s for _, s in mouth.mixed(timed)], ["mid", "open", "mid", "open", "open", "open"])

    def test_a_line_without_japanese_is_untouched(self):
        timed = [(0.0, "mid", None), (0.01, "open", None), (0.02, "rest", None)]
        self.assertEqual(mouth.mixed(timed), [(0.0, "mid"), (0.01, "open"), (0.02, "rest")])


if __name__ == "__main__":
    unittest.main()
