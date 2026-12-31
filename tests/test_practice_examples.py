"""Every shipped practice word has three more example sentences that fit the ear, hold the word and read as they say."""

import importlib.util
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import furigana
from hub.parts.practice import practice_aids, practice_examples, practice_words

SUDACHI = importlib.util.find_spec("sudachipy") is not None and importlib.util.find_spec("sudachidict_core") is not None
SENTENCE = re.compile(f"[ぁ-ゖァ-ヺー、{furigana.KANJI}]+")
READING = re.compile("[ぁ-ゖァ-ヺー、]+")
KATAKANA = re.compile("[ァ-ヺー]+")
DASHES = chr(8211) + chr(8212)


def stands_alone(word, sentence):
    return any(word in (found["surface"], found["lemma"]) for found in furigana.words(sentence))


class ExamplesCase(unittest.TestCase):
    def test_every_word_has_three_in_the_order_of_the_aids(self):
        self.assertEqual(list(practice_examples.EXAMPLES), [row[0] for row in practice_aids.ROWS])
        for word, examples in practice_examples.EXAMPLES.items():
            with self.subTest(word=word):
                self.assertGreaterEqual(len(examples), 3)
                for example in examples:
                    self.assertEqual(set(example), {"sentence", "reading", "meaning"})

    def test_a_sentence_holds_its_word_and_is_short_and_plain(self):
        for word, sentence, reading, _ in practice_examples.ROWS:
            with self.subTest(sentence=sentence):
                self.assertIn(word, sentence)
                self.assertNotEqual(word, sentence)
                self.assertLessEqual(len(sentence), 20)
                self.assertTrue(SENTENCE.fullmatch(sentence))
                self.assertFalse(sentence.endswith("、"))
                self.assertTrue(READING.fullmatch(reading))
                self.assertEqual(KATAKANA.findall(reading), KATAKANA.findall(sentence))

    def test_no_sentence_comes_twice(self):
        sentences = [row[1] for row in practice_examples.ROWS]
        self.assertEqual(len(sentences), len(set(sentences)))
        self.assertFalse(set(sentences) & {row[1] for row in practice_aids.ROWS})
        self.assertFalse(set(sentences) & {row[1] for row in practice_words.ROWS})

    def test_the_english_is_short_and_plain(self):
        for _, sentence, _, meaning in practice_examples.ROWS:
            with self.subTest(sentence=sentence):
                self.assertLessEqual(len(meaning.split()), 9)
                self.assertRegex(meaning, "^(I\\b|[a-z])")
                self.assertNotRegex(meaning, "[.?]$")
                self.assertNotRegex(meaning, "[!()\"" + DASHES + "]")

    @unittest.skipUnless(SUDACHI, "needs sudachipy")
    def test_the_word_is_a_word_of_its_own(self):
        for word, sentence, _, _ in practice_examples.ROWS:
            if stands_alone(word, practice_aids.AIDS[word]["sentence"]):
                with self.subTest(sentence=sentence):
                    self.assertTrue(stands_alone(word, sentence))

    @unittest.skipUnless(SUDACHI, "needs sudachipy")
    def test_the_reading_is_the_one_drawn_above_it(self):
        for _, sentence, reading, _ in practice_examples.ROWS:
            with self.subTest(sentence=sentence):
                self.assertEqual(furigana.hiragana(furigana.in_kana(sentence)), furigana.hiragana(reading))


if __name__ == "__main__":
    unittest.main()
