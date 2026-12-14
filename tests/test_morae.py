import unittest
from types import SimpleNamespace
from unittest import mock

from voice import morae, mouth

ROWS = ["アカサタナハマヤラワガザダバパ", "イキシチニヒミリギジビピ", "ウクスツヌフムユルグズブプ", "エケセテネヘメレゲゼデベペ", "オコソトノホモヨロヲゴゾドボポ"]


def spoken(kana, pace=0.08):
    """The sounds of a line in katakana said at an even pace, `pace` seconds for each."""
    return [(round(i * pace, 3), s.shape, s.weight, s.long) for i, s in enumerate(morae.sounds(kana))]


def cues(kana, pace=0.08):
    """What the mouth does while the line is said, [(start, shape), ...], without the rest that ends it."""
    return mouth.closed(morae.paced(spoken(kana, pace)))[:-1]


def shown(kana, pace=0.08):
    return [shape for _, shape in cues(kana, pace)]


class TableTest(unittest.TestCase):
    def test_every_kana_ends_on_the_mouth_of_its_vowel(self):
        for row, want in zip(ROWS, ("open", "ee", "oo", "mid", "oo")):
            for kana in row:
                self.assertEqual(shown(kana)[-1], want, kana)

    def test_the_lips_close_or_round_and_the_tongue_brings_the_jaw_up(self):
        self.assertEqual([shown(k) for k in "マバパメベペ"], [["rest", "open"]] * 3 + [["rest", "mid"]] * 3)
        self.assertEqual(shown("ワ"), ["oo", "open"])
        self.assertEqual(shown("ファ"), ["oo", "open"])
        for kana in "サタナザダ":
            self.assertEqual(shown(kana), ["h", "open"], kana)
        self.assertEqual(shown("ラ"), ["l", "open"])
        for kana in "カハヤガ":
            self.assertEqual(shown(kana), ["open"], kana)

    def test_the_same_vowel_again_moves_through_the_mouth_between(self):
        self.assertEqual(shown("アカガハ"), ["open", "mid", "open", "mid", "open", "mid", "open"])
        for kana, vowel in (("コドモト", "oo"), ("イキニシ", "ee"), ("エケテネ", "mid"), ("カタナサ", "open")):
            found = shown(kana)
            self.assertGreaterEqual(found.count(vowel), 3, kana)
            self.assertTrue(all(a != b for a, b in zip(found, found[1:])), kana)

    def test_one_vowel_after_another_passes_through_the_mouth_between(self):
        self.assertEqual(shown("アオ"), ["open", "mid", "oo"])
        self.assertEqual(shown("アイ"), ["open", "mid", "ee"])
        self.assertEqual(shown("アエ"), ["open", "mid"])

    def test_a_small_kana_is_one_mora_with_the_vowel_of_the_small_one(self):
        self.assertEqual([m.vowel for m in morae.morae("キャシュチョ")], ["a", "u", "o"])
        self.assertEqual(shown("キャ"), ["open"])
        self.assertEqual(shown("ビョ"), ["rest", "oo"])
        self.assertEqual(shown("ティ"), ["h", "ee"])
        self.assertEqual(shown("ウィ"), ["oo", "ee"])

    def test_every_sound_is_one_the_aligner_is_asked_for(self):
        for kana in morae.KANA:
            self.assertTrue(all(sound.phone for sound in morae.sounds(kana)), kana)


class NandakaTest(unittest.TestCase):
    """One vowel four times over, with only n, d and k between: it was a mouth held open from start to end."""

    MARK = ["h", "open", "h", "open", "mid", "open"]

    def test_the_mouth_comes_down_for_the_n_and_the_d(self):
        self.assertEqual(shown("ナンダカ"), self.MARK)

    def test_as_fast_as_the_voice_says_it(self):
        starts = (0.0, 0.04, 0.12, 0.18, 0.20, 0.28, 0.30)
        timed = [(at, s.shape, s.weight, s.long) for at, s in zip(starts, morae.sounds("ナンダカ"))]
        found = mouth.closed(morae.paced(timed, 0.38))[:-1]
        self.assertEqual([shape for _, shape in found], self.MARK)
        self.assertTrue(all(b[0] - a[0] >= morae.SHORTEST - 1e-6 for a, b in zip(found, found[1:])))
        down = next(at for at, shape in found if shape == "h" and at > 0)
        self.assertAlmostEqual(down, 0.12, delta=morae.LATE)


class SpecialMoraTest(unittest.TestCase):
    def test_n_closes_before_the_lips_and_nearly_closes_elsewhere(self):
        self.assertEqual(shown("アンポ"), ["open", "rest", "oo"])
        self.assertEqual(shown("アンカ"), ["open", "h", "open"])
        self.assertEqual(shown("ホン"), ["oo", "h"])
        self.assertEqual(shown("ミンナ"), ["rest", "ee", "h", "open"])

    def test_small_tsu_holds_the_next_consonant(self):
        self.assertEqual(shown("イッパイ"), ["ee", "rest", "open", "mid", "ee"])
        self.assertEqual(shown("ガッコー"), ["open", "h", "oo"])
        self.assertEqual(shown("イッタ"), ["ee", "h", "open"])
        self.assertEqual([s.shape for s in morae.sounds("アッ")], ["open"])

    def test_a_long_vowel_is_held(self):
        self.assertEqual(shown("オーイ"), ["oo", "h", "ee"])
        self.assertTrue(morae.sounds("コー")[-1].long)
        self.assertEqual(shown("センセー"), ["h", "mid", "h", "mid"])
        self.assertEqual(shown("ガッコウ"), shown("ガッコー"))

    def test_a_silent_vowel_gets_no_mouth(self):
        self.assertEqual(shown("デス。"), ["h", "mid", "h"])
        self.assertEqual(shown("タベマス"), ["h", "open", "rest", "mid", "rest", "open", "h"])
        self.assertEqual(shown("タベマシタ"), ["h", "open", "rest", "mid", "rest", "open", "h", "open"])
        self.assertEqual(shown("シタ"), ["h", "open"])
        self.assertEqual(shown("ス"), ["h", "oo"])

    def test_two_silent_vowels_never_follow_each_other(self):
        self.assertEqual(morae.silent(morae.morae("ツクシ")), [True, False, False])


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
    def test_the_mouths_around_a_short_one_make_room_for_it(self):
        timed = [(0.0, "open", morae.VOWEL, False), (0.2, "h", morae.HELD, False), (0.22, "open", morae.VOWEL, False), (0.4, "oo", morae.VOWEL, False)]
        found = morae.paced(timed)
        found = [found[0]] + [b for a, b in zip(found, found[1:]) if a[1] != b[1]]
        self.assertEqual([s for _, s in found], ["open", "h", "open", "mid", "oo"])
        self.assertGreaterEqual(found[2][0] - found[1][0], morae.SHORTEST - 1e-6)

    def test_where_there_is_no_room_the_one_that_matters_least_goes(self):
        timed = [(0.0, "open", morae.VOWEL, False), (0.1, "h", morae.TEETH, False), (0.11, "oo", morae.VOWEL, False),
                 (0.12, "rest", morae.LIP, False), (0.13, "open", morae.VOWEL, False), (0.14, "h", morae.HELD, False)]
        found = [s for _, s in morae.paced(timed, 0.2)]
        self.assertIn("rest", found)
        self.assertNotIn("oo", found)

    def test_a_long_vowel_rings_for_its_second_beat(self):
        self.assertEqual(morae.paced([(0.0, "oo", morae.VOWEL, True)]), [(0.0, "oo"), (morae.BEAT, "oo")])
        self.assertNotIn(morae.BEAT, [at for at, _ in morae.paced([(0.0, "oo", morae.VOWEL, True), (0.1, "ee", morae.VOWEL, False)])])

    def test_every_mouth_shows_long_enough_whatever_the_voice_does(self):
        import random

        rand = random.Random(7)
        for _ in range(400):
            at, timed = 0.0, []
            for _ in range(14):
                kind = rand.choice(list(morae.sounds("ナンダカマッタラワイオ")))
                timed.append((at, kind.shape, kind.weight, rand.random() < 0.2))
                at += rand.choice([0.02, 0.04, 0.06, 0.1, 0.2, 0.5])
            found = morae.paced(timed, at + 0.1)
            times = [t for t, _ in found]
            self.assertEqual(times, sorted(times))
            changes = [found[0]] + [b for a, b in zip(found, found[1:]) if a[1] != b[1]] + [(at + 0.1, "")]
            self.assertTrue(all(b[0] - a[0] >= morae.SHORTEST - 1e-6 for a, b in zip(changes, changes[1:])), changes)


class CutTest(unittest.TestCase):
    """Japanese has no spaces, so the words the card underlines come from the reader."""

    def written(self, text):
        return [word for word, _ in morae.cut(text)]

    def test_a_sentence_is_cut_into_words_with_their_particles(self):
        self.assertEqual(self.written("夏、川で泳ぐと、冷たい水がとても気持ちよかった。"),
                         ["夏、", "川で", "泳ぐと、", "冷たい", "水が", "とても", "気持ち", "よかった。"])
        self.assertEqual(self.written("日本語を勉強しています。"), ["日本語を", "勉強しています。"])
        self.assertEqual(self.written("「おはよう」と言いました。"), ["「おはよう」と", "言いました。"])

    def test_english_stays_cut_at_its_spaces(self):
        self.assertEqual(morae.cut("The word 猫が means a cat."),
                         [("The", 0), ("word", 1), ("猫が", 2), ("means", 3), ("a", 4), ("cat.", 5)])
        self.assertEqual(self.written("T3の猫が"), ["T3の", "猫が"])

    def test_the_words_joined_are_the_text(self):
        for text in ("3時に1,000円で買った！", "猫、犬…鳥？", "「はい」", "食べますmeans", "ー。", "ﾃｽﾄです"):
            self.assertEqual("".join(self.written(text)), text)

    def test_a_bracket_stays_with_what_it_opens(self):
        self.assertEqual(self.written("昨日「Sample」を見た。"), ["昨日", "「Sample」を", "見た。"])
        self.assertEqual(self.written("町（Town）です"), ["町", "（Town）です"])
        self.assertEqual(self.written("Say「窓」now"), ["Say", "「窓」", "now"])
        self.assertEqual(self.written("今日はSample「通話」で話す。"), ["今日は", "Sample", "「通話」で", "話す。"])

    def test_a_time_is_one_word(self):
        self.assertEqual(self.written("10:30に行く"), ["10:30に", "行く"])

    def test_every_letter_belongs_to_its_word_though_two_readers_spell_it(self):
        self.assertEqual(morae.whose("私は1,000円で買った", "ワタシワセンエンデカッタ"), [0] * 4 + [1] * 5 + [2] * 3)

    def test_a_name_the_voice_got_in_kana_keeps_every_word_on_its_own_sounds(self):
        self.assertEqual(morae.whose("昨日「Sample」を見た。", "キノウ「サンプル」ヲミタ。"), [0] * 3 + [1] * 7 + [2] * 3)
        whose = morae.whose("「taberu」と「nomu」は", "「タベル」ト「ノム」ワ")
        self.assertEqual(whose, [0] * 6 + [1] * 5)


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

    def test_the_sounds_of_a_japanese_line_are_spread_over_its_words(self):
        with mock.patch.object(morae, "read", return_value="ネコガミズオノム。"):
            self.assertEqual(sorted(set(self.aligner._targets("Say ねこがみずをのむ。 now")[1])), [0, 1, 2, 3, 4])
        self.assertEqual(morae.by_token("Say ねこがみずをのむ。 now", [0.0, 0.5, 0.8, 1.1, 1.6]), [0.0, 0.5, 1.6])

    def test_romaji_run_into_japanese_is_measured_all_the_same(self):
        for text, pieces in (("konnichiwaと言います。", {0, 1}), ("Say arigatou（ありがとう）, sir.", {0, 1, 2, 3})):
            ids, words, beats = self.aligner._targets(text)
            self.assertEqual(set(words), pieces, text)
            self.assertEqual(words, sorted(words))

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
                 (0.5, "h", morae.Sound("t", "h", morae.TEETH)), (0.6, "ee", morae.Sound("i", "ee")), (0.7, "h", morae.Sound("t", "h", morae.TEETH))]
        self.assertEqual([s for _, s in mouth.mixed(timed)], ["mid", "open", "mid", "h", "ee", "h"])

    def test_a_line_without_japanese_is_untouched(self):
        timed = [(0.0, "mid", None), (0.01, "open", None), (0.02, "rest", None)]
        self.assertEqual(mouth.mixed(timed), [(0.0, "mid"), (0.01, "open"), (0.02, "rest")])


if __name__ == "__main__":
    unittest.main()
