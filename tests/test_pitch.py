"""The pitch accent steps of a practice line (hub/parts/practice/pitch.py): its morae, where the voice is high, and no
steps at all when the accent is not certain."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db
from hub.parts.practice import practice_words
from hub.parts.practice import pitch

REAL_PITCH = True

try:
    import pyopenjtalk
except ImportError:
    pyopenjtalk = None


def word(pron, accent, joined=False):
    return {"pron": pron, "acc": accent, "mora_size": len(pitch.morae(pron)), "chain_flag": 1 if joined else 0}


def steps(contour):
    return " ".join("".join(str(high) for _, high in phrase["moras"]) + ("!" if phrase["drop"] else "") for phrase in contour)


class MoraCase(unittest.TestCase):
    def test_a_small_kana_belongs_to_the_one_before(self):
        self.assertEqual(pitch.morae("きょう"), ["きょ", "う"])
        self.assertEqual(pitch.morae("いきましょう"), ["い", "き", "ま", "しょ", "う"])
        self.assertEqual(pitch.morae("ファミリー"), ["ふぁ", "み", "り", "ー"])

    def test_the_small_tsu_n_and_the_long_mark_stand_alone(self):
        self.assertEqual(pitch.morae("がっこう"), ["が", "っ", "こ", "う"])
        self.assertEqual(pitch.morae("コーヒー"), ["こ", "ー", "ひ", "ー"])
        self.assertEqual(pitch.morae("ほん"), ["ほ", "ん"])

    def test_what_is_no_kana_is_left_out(self):
        self.assertEqual(pitch.morae("えき、どこ?"), ["え", "き", "ど", "こ"])
        self.assertEqual(pitch.morae("お’ねがい"), ["お", "ね", "が", "い"])


class LevelCase(unittest.TestCase):
    def test_the_four_patterns(self):
        for name, count, accent, want in (("heiban", 4, 0, [0, 1, 1, 1]), ("atamadaka", 3, 1, [1, 0, 0]),
                                          ("nakadaka", 4, 3, [0, 1, 1, 0]), ("odaka", 3, 3, [0, 1, 1]),
                                          ("one flat", 1, 0, [0]), ("one that falls", 1, 1, [1])):
            self.assertEqual(pitch.levels(count, accent), want, name)

    def test_a_word_that_falls_at_its_end_is_told_from_a_flat_one(self):
        flat, falls = pitch.contour([word("ミズ", 0)], "みず"), pitch.contour([word("イヌ", 2)], "いぬ")
        self.assertEqual((steps(flat), steps(falls)), ("01", "01!"))

    def test_words_join_into_the_accent_phrases_of_the_line(self):
        contour = pitch.contour([word("ネコ", 1), word("ガ", 0, True), word("スキ", 2), word("デス", 1, True)], "ねこがすきです")
        self.assertEqual(steps(contour), "100 0100")
        self.assertEqual("".join(kana for phrase in contour for kana, _ in phrase["moras"]), "ねこがすきです")

    def test_gozaimasu_goes_on_in_the_phrase_of_a_flat_word(self):
        polite = [dict(word("ゴザイ", 4), orig="ござる"), word("マス", 1, True)]
        self.assertEqual(steps(pitch.contour([word("オハヨー", 0), *polite], "おはようございます")), "011111110")
        self.assertEqual(steps(pitch.contour([word("アリガトー", 2), *polite], "ありがとうございます")), "01000 01110")

    def test_the_kana_are_the_written_ones(self):
        contour = pitch.contour([word("コンニチワ", 0)], "こんにちは")
        self.assertEqual(contour[0]["moras"][-1], ["は", 1])
        contour = pitch.contour([word("ガッコー", 0)], "がっこう")
        self.assertEqual([kana for kana, _ in contour[0]["moras"]], ["が", "っ", "こ", "う"])

    def test_another_reading_or_none_gets_no_contour(self):
        self.assertIsNone(pitch.contour([word("ナニ", 1)], "なん"))
        self.assertIsNone(pitch.contour([word("アイ", 1)], "すいた"))
        self.assertIsNone(pitch.contour([word("ネコ", 5)], "ねこ"))
        self.assertIsNone(pitch.contour([], "ねこ"))
        self.assertIsNone(pitch.contour([word("ネコ", 1)], ""))


class KeepCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_a_line_is_worked_out_once_and_kept(self):
        found = pitch.contour([word("ネコ", 1)], "ねこ")
        with mock.patch.object(pitch, "_ask", return_value=[found, None]) as ask:
            self.assertIsNone(pitch.of("猫", "ねこ"))
            self.assertEqual(pitch.work([("猫", "ねこ"), ("謎", "なぞ"), ("猫", "ねこ")]), 2)
            self.assertEqual(pitch.work([("猫", "ねこ"), ("謎", "なぞ")]), 0)
            ask.assert_called_once()
        self.assertEqual((pitch.of("猫", "ねこ"), pitch.of("謎", "なぞ")), (found, None))
        pitch._kept["path"] = None
        self.assertEqual(pitch.of("猫", "ねこ"), found)

    def test_a_line_that_broke_is_tried_again(self):
        found = pitch.contour([word("ネコ", 1)], "ねこ")
        with mock.patch.object(pitch, "_ask", side_effect=[[False], [found]]):
            pitch.work([("猫", "ねこ")])
            self.assertIsNone(pitch.of("猫", "ねこ"))
            self.assertEqual(pitch.work([("猫", "ねこ")]), 1)
        self.assertEqual(pitch.of("猫", "ねこ"), found)

    def test_a_database_opened_meanwhile_gets_nothing_beside_it(self):
        with tempfile.TemporaryDirectory() as other:
            def ask(pairs):
                db.init(str(Path(other) / "diablo.db"))
                return [None]

            with mock.patch.object(pitch, "_ask", side_effect=ask):
                self.assertEqual(pitch.work([("犬", "いぬ")]), 0)
            self.assertFalse((Path(other) / pitch.FILE).exists())
            self.assertIsNone(pitch.of("犬", "いぬ"))

    def test_a_broken_file_or_a_failing_process_leaves_practice_without_steps(self):
        (Path(self.tmp.name) / pitch.FILE).write_text("{")
        pitch._kept["path"] = None
        self.assertIsNone(pitch.of("猫", "ねこ"))
        with mock.patch.object(pitch, "_ask", side_effect=RuntimeError("no dictionary")), \
                mock.patch.dict(pitch._work, {"thread": None, "mark": None, "after": 0.0}), self.assertLogs(pitch.logger, "WARNING"):
            pitch.learn(lambda: [("猫", "ねこ")], "m")
            pitch._work["thread"].join(5)
            with mock.patch.object(pitch.threading, "Thread", side_effect=AssertionError("it waits first")):
                pitch.learn(lambda: [("猫", "ねこ")], "m")
        self.assertIsNone(pitch.of("猫", "ねこ"))


@unittest.skipUnless(pyopenjtalk, "pyopenjtalk is not installed")
class DictionaryCase(unittest.TestCase):
    def test_known_words_have_the_accent_of_the_dictionaries(self):
        lines = [("水", "みず", "01"), ("猫", "ねこ", "10"), ("犬", "いぬ", "01!"), ("お願いします", "おねがいします", "0111110"),
                 ("今日", "きょう", "10"), ("学校", "がっこう", "0111"), ("おはようございます", "おはようございます", "011111110")]
        with tempfile.TemporaryDirectory() as folder:
            db.init(str(Path(folder) / "diablo.db"))
            pitch.work([(line, reading) for line, reading, _ in lines] + [("何ですか", "なんですか")])
            for line, reading, want in lines:
                self.assertEqual(steps(pitch.of(line, reading)), want, line)
            self.assertIsNone(pitch.of("何ですか", "なんですか"))
            kept = json.loads((Path(folder) / pitch.FILE).read_text())
            self.assertEqual(len(kept["lines"]), len(lines) + 1)

    def test_nearly_every_word_of_the_bank_has_steps(self):
        bank = [(item["line"], item["reading"]) for item in practice_words.BANK]
        have = [pitch._read(*pair) for pair in bank]
        self.assertGreater(sum(map(bool, have)), len(bank) * 0.9)


if __name__ == "__main__":
    unittest.main()
