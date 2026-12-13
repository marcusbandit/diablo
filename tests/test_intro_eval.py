import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.intro import run
from evals.intro.scenarios import scenarios
from hub import intro


class TestScenarios(unittest.TestCase):
    def test_every_good_reply_passes_and_no_bad_one_gets_through(self):
        self.assertEqual(run.dry(scenarios), [])

    def test_the_fast_model_is_given_what_was_said_before(self):
        for scenario in scenarios:
            with self.subTest(scenario["id"]):
                text = run.prompt(scenario)
                before, _, after = text.partition("His new words: ")
                self.assertIn(scenario["talk"][-1][1], before)
                self.assertTrue(after.startswith(scenario["say"]))

    def test_an_answer_is_silent_and_an_order_is_not(self):
        kinds = {s["id"]: run.said(s, s["good"]) == intro.SILENT for s in scenarios}
        self.assertTrue(kinds["role-play-guess"] and kinds["meaning-of-a-greeting"] and kinds["attempts-a-phrase"])
        self.assertTrue(kinds["does-not-know"] and kinds["right-answer-not-judged"] and kinds["how-he-feels"])
        self.assertFalse(kinds["order"] or kinds["general-knowledge"] or kinds["a-pick-heard-wrong"])

    def test_the_checker_catches_a_judging_line(self):
        scenario = next(s for s in scenarios if s["id"] == "right-answer-not-judged")
        self.assertTrue(run.problems(scenario, "Exactly, that means red, well done!"))
        self.assertEqual(run.problems(scenario, intro.SILENT), [])


if __name__ == "__main__":
    unittest.main()
