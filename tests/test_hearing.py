import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import hearing


class TestParse(unittest.TestCase):
    def test_lines_become_rules(self):
        raw = "# names\nZorvane = Sore Vane, Zorvana\n\nnot a rule\nBo = bo\n"
        self.assertEqual(hearing.parse(raw), [{"right": "Zorvane", "wrong": ["Sore Vane", "Zorvana"]}])

    def test_empty_setting_has_no_rules(self):
        self.assertEqual(hearing.parse(""), [])


class TestFix(unittest.TestCase):
    table = hearing.parse("Zorvane = Sore Vane, Zorvana\nPlimbeck = plim back")

    def test_whole_words_in_any_case(self):
        self.assertEqual(hearing.fix("Supper at ZORVANA's place", self.table), "Supper at Zorvane's place")

    def test_a_phrase_across_spaces(self):
        self.assertEqual(hearing.fix("pick her up at plim  back", self.table), "pick her up at Plimbeck")

    def test_part_of_a_longer_word_stays(self):
        self.assertEqual(hearing.fix("zorvanaed the data", self.table), "zorvanaed the data")

    def test_a_backslash_in_the_right_form_is_kept_as_written(self):
        table = hearing.parse("A\\B = ab")
        self.assertEqual(hearing.fix("say ab now", table), "say A\\B now")

    def test_the_right_form_stays(self):
        self.assertEqual(hearing.fix("Zorvane and Anna", self.table), "Zorvane and Anna")


class TestNameInContext(unittest.TestCase):
    table = hearing.parse("call Katrine = call Catherine, call Catrine\nring Katrine = ring Catherine")

    def test_a_call_gets_the_saved_spelling(self):
        self.assertEqual(hearing.fix("call catrine for me", self.table), "call Katrine for me")

    def test_a_sentence_it_opens_keeps_its_capital(self):
        self.assertEqual(hearing.fix("Call Catherine.", self.table), "Call Katrine.")

    def test_the_same_name_elsewhere_is_someone_else(self):
        self.assertEqual(hearing.fix("Catherine said hi, I met Catherine today", self.table), "Catherine said hi, I met Catherine today")

    def test_a_fixed_transcript_is_not_fixed_again(self):
        table = hearing.parse("call Sam Example = call Sam")
        once = hearing.fix("call Sam now", table)
        self.assertEqual(once, "call Sam Example now")
        self.assertEqual(hearing.fix(once, table), once)

    def test_a_capital_rule_is_kept_as_written(self):
        table = hearing.parse("iPhone = i phone")
        self.assertEqual(hearing.fix("I phone is dead", table), "iPhone is dead")


if __name__ == "__main__":
    unittest.main()
