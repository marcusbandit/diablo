import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class TestPlaceNames(unittest.TestCase):
    table = hearing.parse((Path(__file__).resolve().parent.parent / "hub" / "hearing.example.txt").read_text())

    def test_a_split_name_before_its_second_word(self):
        self.assertEqual(hearing.fix("drive to coral centrum", self.table), "drive to Quorle Centrum")

    def test_the_same_words_elsewhere_stay(self):
        for said in ("the coral is bleaching", "the data center by the coral reef", "is it coral or in the center"):
            self.assertEqual(hearing.fix(said, self.table), said)

    def test_a_word_alone_on_the_list_of_mishearings(self):
        self.assertEqual(hearing.fix("the ferry from Sorvane", self.table), "the ferry from Z\u00f8rvane")

    def test_japanese_stays_as_it_was(self):
        for said in ("What does \u306f\u306a mean?", "\u99c5\u306f\u3069\u3053\u3067\u3059\u304b", "I said tenki, is that weather?"):
            self.assertEqual(hearing.fix(said, self.table), said)


class TestListedFile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "hearing.txt"
        for patch in (mock.patch.object(hearing, "PATH", self.path),
                      mock.patch.object(hearing.settings, "get", lambda key: self.setting)):
            patch.start()
            self.addCleanup(patch.stop)
        self.setting = ""

    def test_no_file_means_no_rules_and_no_prompt(self):
        self.assertEqual((hearing.rules(), hearing.terms(), hearing.prompt()), ([], [], ""))

    def test_the_file_joins_the_setting_and_is_read_again(self):
        self.setting = "Zorvane = Sore Vane"
        self.path.write_text("# places\nPlimbeck = plim back\nQuorle\n", encoding="utf-8")
        self.assertEqual(hearing.fix("sore vane to plim back"), "Zorvane to Plimbeck")
        self.assertEqual(hearing.terms(), ["Zorvane", "Plimbeck", "Quorle"])
        self.assertEqual(hearing.prompt(), "Names that may come up: Plimbeck, Quorle.")
        self.path.write_text("Quorle = coral\n", encoding="utf-8")
        self.assertEqual(hearing.fix("coral"), "Quorle")

    def test_the_prompt_stays_short_and_holds_no_address(self):
        self.path.write_text("sam@example.com\n" + "\n".join(f"Placename{n:03d}" for n in range(200)), encoding="utf-8")
        with self.assertLogs("diablo.hearing", "WARNING"):
            told = hearing.prompt()
        self.assertLessEqual(len(told), hearing.PROMPT_CHARS)
        self.assertNotIn("@", told)

    def test_a_phrase_in_the_file_is_fixed_but_never_told(self):
        self.path.write_text("call Zorvane = call Sorvane\nQuorle\n", encoding="utf-8")
        self.assertEqual(hearing.fix("call Sorvane"), "call Zorvane")
        self.assertEqual(hearing.prompt(), "Names that may come up: Quorle.")

    def test_the_prompt_read_back_is_known(self):
        told = "Names that may come up: Zorvane, Plimbeck, Quorle."
        for said in ("Names that may come up.", "Zorvane, Plimbeck.", "Quorle, Quorle, Quorle, Quorle"):
            self.assertTrue(hearing.echoes(said, told), said)
        self.assertFalse(hearing.echoes("take me to Zorvane", told))
        self.assertFalse(hearing.echoes("", told))


if __name__ == "__main__":
    unittest.main()
