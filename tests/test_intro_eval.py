import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.intro import run
from evals.intro.scenarios import scenarios
from hub import db, intro


class TestScenarios(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_every_good_reading_passes_and_no_bad_one_gets_through(self):
        self.assertEqual(run.dry(scenarios), [])

    def test_jev_is_given_the_question_he_answers_and_his_line(self):
        for scenario in scenarios:
            with self.subTest(scenario["id"]):
                before, _, after = run.state(scenario).partition("New line Marcus said")
                self.assertIn(scenario["say"], after)
                last = scenario["talk"][-1][1]
                self.assertEqual(last in before, "?" in last or bool(scenario.get("asked")))

    def test_an_answer_is_silent_and_an_order_is_not(self):
        kinds = {s["id"]: run.said(s, run.reading(*s["good"])) == intro.SILENT for s in scenarios}
        self.assertTrue(kinds["role-play-guess"] and kinds["meaning-of-a-greeting"] and kinds["attempts-a-phrase"])
        self.assertTrue(kinds["does-not-know"] and kinds["right-answer-not-judged"] and kinds["how-he-feels"] and kinds["general-knowledge"])
        self.assertFalse(kinds["order"] or kinds["lookup"] or kinds["a-pick-heard-wrong"])

    def test_the_checker_catches_a_line_about_something_else(self):
        scenario = next(s for s in scenarios if s["id"] == "lookup")
        wrong = run.reading("lookup", "mail")
        self.assertEqual(run.problems(scenario, wrong, run.said(scenario, wrong)), ["it is about mail"])


if __name__ == "__main__":
    unittest.main()
