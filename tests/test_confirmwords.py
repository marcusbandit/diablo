import json
import unittest
from pathlib import Path

from hub.parts.practice import confirmwords

CASES = json.loads((Path(__file__).resolve().parent.parent / "app" / "test" / "confirm-cases.json").read_text())


class ConfirmWordsTest(unittest.TestCase):
    def test_the_cases_the_app_reads_the_same_way(self):
        for said, words, was in CASES:
            self.assertEqual(confirmwords.confirmed(said), (words, was), said)

    def test_strip_returns_the_line_when_nothing_is_left(self):
        self.assertEqual(confirmwords.strip("Quite fun. Confirming."), "Quite fun.")
        self.assertEqual(confirmwords.strip("Confirming."), "Confirming.")
        self.assertEqual(confirmwords.strip("I will send it"), "I will send it")
        self.assertEqual(confirmwords.strip(""), "")


if __name__ == "__main__":
    unittest.main()
