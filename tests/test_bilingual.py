import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import furigana
from voice import bilingual
from voice.bilingual import Pass, Word

NAMES = frozenset({"hoshizora", "diablo", "milim"})


def said(line, start=0.0, each=0.4, sure=0.95, **unsure):
    """Words evenly spaced from start; unsure maps a word, as it is spelled, to its probability."""
    words, at = [], start
    for word in line.split():
        words.append(Word(" " + word, at, at + each, unsure.get(word.strip(".,?!"), sure)))
        at += each
    return words


class Clip:
    """A decoder over a made up clip: the English pass, its pieces with their languages, and what each
    stretch says in Japanese, keyed by the second it starts in."""

    def __init__(self, words, pieces=(), japanese=None, logprob=-0.2, sure=-0.3):
        self.first = Pass("".join(word.text for word in words).strip(), words, logprob)
        self.stretches, self.japanese, self.sure = pieces, japanese or {}, sure
        self.asked = []

    def words(self, language, start=0.0, end=None):
        self.asked.append((language, round(start, 1), end and round(end, 1)))
        if language == "en":
            return self.first
        near = [text for at, text in self.japanese.items() if abs(at - start) < 0.35]
        return Pass(near[0] if near else "", [], self.sure)

    def pieces(self):
        return [(start, end) for start, end, _, _ in self.stretches]

    def language(self, start, end):
        self.asked.append(("?", round(start, 1), round(end, 1)))
        return next((en, ja) for at, _, en, ja in self.stretches if at == start)


class EnglishCase(unittest.TestCase):
    def check_untouched(self, line, **unsure):
        clip = Clip(said(line, **unsure), [(0.0, 9.0, 0.99, 0.0)])
        self.assertEqual(bilingual.transcribe(clip, names=NAMES), (line, "en"))
        return clip

    def test_english_costs_one_decode(self):
        for line in ("Turn off the lights in the kitchen, please.", "No, not that one.", "I don't know.",
                     "Open the second project and run the tests.", "The sushi was good, so was the karaoke."):
            with self.subTest(line):
                self.assertEqual(self.check_untouched(line).asked, [("en", 0.0, None)])

    def test_a_name_that_looks_japanese_stays(self):
        self.check_untouched("Restart hoshizora when the build is done.")
        self.check_untouched("Restart Hoshisora when the build is done.", Hoshisora=0.4)

    def test_a_name_heard_as_two_words_stays(self):
        self.check_untouched("He did not say hoshi zora right in Japanese.")

    def test_one_japanese_word_in_plain_english_stays(self):
        self.check_untouched("We walked past the neko in the park.")

    def test_an_unsure_english_line_keeps_its_words(self):
        clip = Clip(said("Shut the viewer.", sure=0.5), [(0.0, 1.3, 0.8, 0.0)], logprob=-0.9)
        self.assertEqual(bilingual.transcribe(clip), ("Shut the viewer.", "en"))

    def test_accented_english_taken_for_a_third_language_stays(self):
        clip = Clip(said("Shut the viewer."), [(0.0, 1.2, 0.08, 0.04)], {0.0: "車のビューを閉じる"}, logprob=-0.6)
        self.assertEqual(bilingual.transcribe(clip, names=NAMES), ("Shut the viewer.", "en"))

    def test_a_breath_after_the_line_adds_nothing(self):
        clip = Clip(said("Shut the viewer."), [(0.0, 1.2, 0.9, 0.0), (2.5, 3.2, 0.02, 0.01)], {2.5: "はい"}, logprob=-0.6)
        self.assertEqual(bilingual.transcribe(clip, names=NAMES), ("Shut the viewer.", "en"))

    def test_silence(self):
        self.assertEqual(bilingual.transcribe(Clip([]), expected=True), ("", "en"))


class JapaneseCase(unittest.TestCase):
    def test_romaji_is_heard_again_from_the_sound(self):
        clip = Clip(said("Korewa oishi desu."), [(0.0, 1.3, 0.1, 0.1)], {0.0: "これはおいしいです"})
        self.assertEqual(bilingual.transcribe(clip), ("これはおいしいです", "mixed"))

    def test_a_translation_is_replaced_by_what_was_said(self):
        clip = Clip(said("It's cold today."), [(0.0, 1.5, 0.0, 0.98)], {0.0: "今日は寒いですね"}, logprob=-0.9)
        self.assertEqual(bilingual.transcribe(clip)[0], "今日は寒いですね")

    def test_speech_the_english_pass_left_out_comes_back(self):
        words = [Word(" Good,", 0.2, 6.0, 0.9)] + said("anyway, let us go on with the next one now.", 7.0)
        clip = Clip(words, [(0.1, 6.0, 0.1, 0.8), (7.0, 11.0, 1.0, 0.0)], {0.0: "おいしいですね。とてもおいしいです"})
        self.assertEqual(bilingual.transcribe(clip)[0],
                         "おいしいですね。とてもおいしいです anyway, let us go on with the next one now.")

    def test_made_up_lines_are_refused(self):
        for text, sure in (("ご視聴ありがとうございました", -0.3), ("はい", -1.6), ("ありがとう" * 9, -0.2), ("Korova", -0.2)):
            with self.subTest(text):
                clip = Clip(said("Korewa oishi."), [(0.0, 0.8, 0.1, 0.6)], {0.0: text}, sure=sure)
                self.assertEqual(bilingual.transcribe(clip), ("Korewa oishi.", "en"))

    def test_english_spelled_out_in_katakana_is_refused(self):
        clip = Clip(said("Visit samui or azei today."), [(0.0, 2.0, 0.3, 0.05)], {0.0: "ヴィジット、サムーイ、オア、アツイ、トゥデイ"})
        self.assertNotIn("ヴィジット", bilingual.transcribe(clip)[0])

    def test_an_expected_answer_is_heard_as_japanese_when_it_is_not_clearly_english(self):
        pieces = [(0.0, 0.8, 0.12, 0.02)]
        self.assertEqual(bilingual.transcribe(Clip(said("Necro."), pieces, {0.0: "ねこ"}))[0], "Necro.")
        self.assertEqual(bilingual.transcribe(Clip(said("Necro."), pieces, {0.0: "ねこ"}), expected=True)[0], "ねこ")

    def test_an_expected_answer_in_english_stays_english(self):
        clip = Clip(said("I don't know."), [(0.0, 1.2, 0.97, 0.0)], {0.0: "あいどんのう"})
        self.assertEqual(bilingual.transcribe(clip, expected=True), ("I don't know.", "en"))


class MixedCase(unittest.TestCase):
    def test_each_language_in_its_own_script(self):
        clip = Clip(said("How do I say eki wa doko desu ka again?", desu=0.8),
                    [(0.0, 4.0, 0.95, 0.02)], {1.6: "駅はどこですか"})
        self.assertEqual(bilingual.transcribe(clip)[0], "How do I say 駅はどこですか again?")

    def test_a_word_he_asks_about(self):
        clip = Clip(said("What does tomodachi mean?"), [(0.0, 1.6, 0.9, 0.0)], {0.8: "友達"})
        self.assertEqual(bilingual.transcribe(clip)[0], "What does 友達 mean?")

    def test_japanese_then_an_english_order(self):
        clip = Clip(said("Arigato. Can you turn off the lamp now, please?"),
                    [(0.0, 0.4, 0.2, 0.5), (0.5, 3.6, 1.0, 0.0)], {0.0: "ありがとう。"})
        self.assertEqual(bilingual.transcribe(clip)[0], "ありがとう。 Can you turn off the lamp now, please?")

    def test_japanese_the_english_pass_already_wrote_is_kept(self):
        words = said("So it is 寒いですね today, right?")
        clip = Clip(words, [(0.0, 2.4, 0.3, 0.6)], {0.8: "なにか"})
        self.assertEqual(bilingual.transcribe(clip), ("So it is 寒いですね today, right?", "en"))

    def test_the_english_words_after_a_japanese_one_stay(self):
        for line, at, heard, want in (
                ("Say arigato to the whole team.", 0.4, "ありがとう", "Say ありがとう to the whole team."),
                ("He said gomen, no problem at all.", 0.8, "ごめん", "He said ごめん no problem at all.")):
            with self.subTest(line):
                clip = Clip(said(line), [(0.0, 3.0, 0.95, 0.0)], {at: heard})
                self.assertEqual(bilingual.transcribe(clip)[0], want)

    def test_unsure_english_before_a_japanese_word_stays(self):
        clip = Clip(said("Please delete the old sugoi folder now.", delete=0.65, the=0.6, old=0.6),
                    [(0.0, 3.0, 0.95, 0.0)], {1.6: "すごい"})
        self.assertEqual(bilingual.transcribe(clip)[0], "Please delete the old すごい folder now.")

    def test_two_stretches_side_by_side_are_each_written_once(self):
        words = said("sugoi blah blah blah kawaii desu today friend", sugoi=0.5, blah=0.5, kawaii=0.5)
        clip = Clip(words, [(0.0, 3.3, 0.95, 0.0)], {0.0: "すごい", 1.6: "かわいいです"})
        self.assertEqual(bilingual.transcribe(clip)[0].count("かわいい"), 1)

    def test_known_words_keep_their_kana_when_only_the_sound_was_spelled_out(self):
        clip = Clip(said("And then he said genki desuka to me there."), [(0.0, 3.6, 0.95, 0.0)], {1.6: "ゲンキーダスカー"})
        self.assertIn("げんき", bilingual.transcribe(clip)[0])

    def test_a_hyphenated_word_is_one_word(self):
        words = [Word(" Go", 0.0, 0.2, 0.9), Word("-me", 0.2, 0.4, 0.9), Word("-en,", 0.4, 0.6, 0.9)]
        clip = Clip(words, [(0.0, 0.7, 0.1, 0.7)], {0.0: "ごめん"})
        self.assertEqual(bilingual.transcribe(clip)[0], "ごめん")

    def test_a_word_only_built_like_japanese_must_sound_like_what_was_heard(self):
        words = said("My answer is ocha nomimas.", ocha=0.6, nomimas=0.6)
        pieces = [(0.0, 2.0, 0.95, 0.0)]
        with mock.patch.object(furigana, "in_kana", lambda text: "おちゃをのみます"):
            self.assertEqual(bilingual.transcribe(Clip(words, pieces, {1.2: "お茶を飲みます"}))[0],
                             "My answer is お茶を飲みます")


class SoundCase(unittest.TestCase):
    def test_sounds(self):
        self.assertGreater(bilingual.sounds_like("おちゃをのみます", "Ochao nomimas"), 0.8)
        self.assertLess(bilingual.sounds_like("さようなら", "nomimas"), 0.5)

    def test_without_a_reader_kanji_are_trusted(self):
        with mock.patch.object(furigana, "in_kana", lambda text: text):
            self.assertEqual(bilingual.sounds_like("駅", "eki"), 1.0)


if __name__ == "__main__":
    unittest.main()
