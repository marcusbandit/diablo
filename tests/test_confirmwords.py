import unittest

from hub import confirmwords


class ConfirmWordsTest(unittest.TestCase):
    def test_closing_confirmation_goes_and_his_words_stay(self):
        cases = {
            "Quite fun. Confirming.": "Quite fun.",
            "Quite fun, confirming": "Quite fun",
            "tanoshii desu. Yes, confirm.": "tanoshii desu.",
            "It is fun, I confirm": "It is fun",
            "Quite fun. Submit.": "Quite fun.",
            "Quite fun. Yes.": "Quite fun.",
            "I are happy. Confirming.": "I are happy.",
        }
        for said, left in cases.items():
            self.assertEqual(confirmwords.confirmed(said), (left, True), said)

    def test_only_a_confirmation_leaves_no_words(self):
        for said in ("Confirming.", "yes, confirming", "That's my answer."):
            self.assertEqual(confirmwords.confirmed(said), ("", True), said)

    def test_a_word_that_is_an_answer_stays(self):
        for said in ("yes", "Confirm.", "to confirm", "to send", "done", "to submit", "it was confirmed"):
            self.assertEqual(confirmwords.confirmed(said), (said, False), said)

    def test_strip_returns_the_line_when_nothing_is_left(self):
        self.assertEqual(confirmwords.strip("Quite fun. Confirming."), "Quite fun.")
        self.assertEqual(confirmwords.strip("Confirming."), "Confirming.")
        self.assertEqual(confirmwords.strip(""), "")


if __name__ == "__main__":
    unittest.main()
