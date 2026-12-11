import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answering, db, questions

WAKE = {
    "question": "What time should you get up every day?",
    "header": "Wake time",
    "options": [{"label": "Ten", "description": "Early"}, {"label": "Half past ten"}, {"label": "Eleven"}],
    "recommended": 2,
}


class Judge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.question = questions.ask("main", WAKE, origin="desktop app")

    def judge(self, text, said=None):
        model = mock.AsyncMock(return_value=said) if said is not None else mock.AsyncMock(side_effect=AssertionError("no model"))
        with mock.patch.object(answering.quick, "ask", model):
            verdict = asyncio.run(answering.judge(self.question, text))
        return verdict, model

    def test_a_pick_by_number_answers_without_the_model(self):
        verdict, model = self.judge("option two")
        self.assertEqual((verdict.kind, verdict.choices, verdict.by), ("pick", [1], "rule"))
        model.assert_not_called()

    def test_a_pick_by_label_answers_without_the_model(self):
        verdict, model = self.judge("half past ten")
        self.assertEqual((verdict.kind, verdict.choices), ("pick", [1]))
        model.assert_not_called()

    def test_a_paraphrased_pick_answers_through_the_model(self):
        verdict, _ = self.judge("The late one is best, I am a night owl", '{"verdict": "pick", "options": [3]}')
        self.assertEqual((verdict.kind, verdict.choices, verdict.by), ("pick", [2], "model"))

    def test_a_free_text_answer_answers(self):
        verdict, _ = self.judge("Let us make it a quarter past, starting tomorrow.", '{"verdict": "own"}')
        self.assertTrue(verdict.answers)
        self.assertEqual(verdict.kind, "own")

    def test_give_me_a_moment_is_no_answer(self):
        for line in ("Give me a moment to think about this.", "let me think", "hold on", "wait", "Hmm, hang on a sec"):
            verdict, model = self.judge(line)
            self.assertEqual(verdict.kind, "defer", line)
            self.assertFalse(verdict.answers)
            model.assert_not_called()

    def test_a_defer_that_names_an_option_goes_to_the_model(self):
        verdict, model = self.judge("wait, eleven is fine actually", '{"verdict": "pick", "options": [3]}')
        model.assert_called_once()
        self.assertEqual(verdict.choices, [2])

    def test_filler_words_in_a_real_answer_go_to_the_model(self):
        for line in ("Uh, I'd go with the later one", "Um, make it noon", "Hmm, wait, noon works better"):
            verdict, model = self.judge(line, '{"verdict": "own"}')
            self.assertTrue(verdict.answers, line)
            model.assert_called_once()

    def test_a_counter_question_goes_to_the_model(self):
        for line in ("Why not?", "What about noon?"):
            verdict, model = self.judge(line, '{"verdict": "own"}')
            self.assertTrue(verdict.answers, line)
            model.assert_called_once()

    def test_a_question_about_the_options_is_no_answer(self):
        for line in ("what does option two mean?", "What's the difference between ten and eleven?"):
            verdict, model = self.judge(line)
            self.assertEqual(verdict.kind, "clarify", line)
            self.assertFalse(verdict.answers)
            model.assert_not_called()

    def test_an_unrelated_line_is_no_answer(self):
        verdict, _ = self.judge("Turn the lights in the office a bit warmer", '{"verdict": "no"}')
        self.assertFalse(verdict.answers)

    def test_a_slow_model_is_no_answer(self):
        async def slow(text):
            await asyncio.sleep(5)
            return '{"verdict": "own"}'

        with mock.patch.object(answering.quick, "ask", slow), mock.patch.object(answering, "timeout", return_value=0.05):
            verdict = asyncio.run(answering.judge(self.question, "Something only the model could read"))
        self.assertEqual((verdict.kind, verdict.by), ("unsure", "timeout"))
        self.assertFalse(verdict.answers)

    def test_a_failed_or_garbled_model_is_no_answer(self):
        verdict, _ = self.judge("Something only the model could read", "I think he means the second one")
        self.assertFalse(verdict.answers)
        verdict, _ = self.judge("Something only the model could read", '{"verdict": "pick", "options": [9]}')
        self.assertFalse(verdict.answers)

    def test_recording_keeps_the_question_until_a_real_answer(self):
        defer, _ = self.judge("give me a moment")
        self.assertIn("does not answer", answering.still_open_note(self.question, defer))
        self.assertEqual(questions.get(self.question["id"])["state"], "pending")
        own, _ = self.judge("A quarter past ten", '{"verdict": "own"}')
        answered = answering.record(self.question, own, "A quarter past ten", "voice")
        self.assertEqual(answered["answer"]["text"], "A quarter past ten")
        self.assertIn("in his own words", questions.answer_line(answered))

    def test_an_answer_in_words_on_an_options_only_question_stays_open(self):
        strict = questions.ask("main", dict(WAKE, allow_text=False))
        own = answering.Verdict("own", by="model")
        self.assertIsNone(answering.record(strict, own, "noon", "voice"))
        self.assertEqual(questions.get(strict["id"])["state"], "pending")

    def test_lines_from_other_agents_keep_to_the_rules(self):
        found, verdict = asyncio.run(answering.match("main", "Let us make it a quarter past", judged=False))
        self.assertEqual(found["id"], self.question["id"])
        self.assertFalse(verdict.answers)
        self.assertIsNone(answering.still_open_note(found, verdict))


if __name__ == "__main__":
    unittest.main()
