import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answering, db, personas, questions

WAKE = {
    "question": "What time should you get up every day?",
    "header": "Wake time",
    "options": [{"label": "Ten", "description": "Early"}, {"label": "Half past ten"}, {"label": "Eleven"}],
    "recommended": 2,
}


def says(answer, sure=0.95, **more):
    """Jev's answer, as hub/jev.py ask gives it."""
    out = {"answer": answer, "answer_confidence": sure, "ms": 170}
    for name, value in more.items():
        out[name] = value
        if not name.endswith("_confidence"):
            out.setdefault(f"{name}_confidence", more.get(f"{name}_confidence", sure))
    return out


class Judge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.question = questions.ask("main", WAKE, origin="desktop app")

    def judge(self, text, said=None, sure=0.95, question=None, **more):
        """said is what Jev answers: o3 for the third option, own or no. None means he may not be asked."""
        jev = mock.Mock(return_value=says(said, sure, **more)) if said is not None else mock.Mock(side_effect=AssertionError("no Jev"))
        with mock.patch.object(answering.jev, "choose", jev):
            verdict = asyncio.run(answering.judge(question or self.question, text))
        return verdict, jev

    def test_a_pick_by_number_answers_without_jev(self):
        verdict, jev = self.judge("option two")
        self.assertEqual((verdict.kind, verdict.choices, verdict.by), ("pick", [1], "rule"))
        jev.assert_not_called()

    def test_a_pick_by_label_answers_without_jev(self):
        verdict, jev = self.judge("half past ten")
        self.assertEqual((verdict.kind, verdict.choices), ("pick", [1]))
        jev.assert_not_called()

    def test_a_paraphrased_pick_answers_through_jev(self):
        verdict, _ = self.judge("The late one is best, I am a night owl", "o3")
        self.assertEqual((verdict.kind, verdict.choices, verdict.by), ("pick", [2], "jev"))

    def test_a_free_text_answer_answers(self):
        verdict, _ = self.judge("Let us make it a quarter past, starting tomorrow.", "own")
        self.assertTrue(verdict.answers)
        self.assertEqual(verdict.kind, "own")

    def test_give_me_a_moment_is_no_answer(self):
        for line in ("Give me a moment to think about this.", "let me think", "hold on", "wait", "Hmm, hang on a sec"):
            verdict, jev = self.judge(line)
            self.assertEqual(verdict.kind, "defer", line)
            self.assertFalse(verdict.answers)
            jev.assert_not_called()

    def test_a_defer_that_names_an_option_goes_to_jev(self):
        verdict, jev = self.judge("wait, eleven is fine actually", "o3")
        jev.assert_called_once()
        self.assertEqual(verdict.choices, [2])

    def test_filler_words_in_a_real_answer_go_to_jev(self):
        for line in ("Uh, I'd go with the later one", "Um, make it noon", "Hmm, wait, noon works better"):
            verdict, jev = self.judge(line, "own")
            self.assertTrue(verdict.answers, line)
            jev.assert_called_once()

    def test_a_counter_question_goes_to_jev(self):
        for line in ("Why not?", "What about noon?"):
            verdict, jev = self.judge(line, "own")
            self.assertTrue(verdict.answers, line)
            jev.assert_called_once()

    def test_a_question_about_the_options_is_no_answer(self):
        for line in ("what does option two mean?", "What's the difference between ten and eleven?"):
            verdict, jev = self.judge(line)
            self.assertEqual(verdict.kind, "clarify", line)
            self.assertFalse(verdict.answers)
            jev.assert_not_called()

    def test_an_unrelated_line_is_no_answer(self):
        verdict, _ = self.judge("Turn the lights in the office a bit warmer", "no")
        self.assertFalse(verdict.answers)
        self.assertEqual(verdict.kind, "other")

    def test_an_unsure_jev_is_never_an_answer(self):
        for said in ("o1", "o3", "own", "no"):
            verdict, _ = self.judge("Something only Jev could read", said, sure=0.5)
            self.assertEqual((verdict.kind, verdict.answers), ("unsure", False), said)

    def test_a_slow_jev_is_no_answer(self):
        def slow(*args, **kwargs):
            time.sleep(0.6)
            return says("own")

        with mock.patch.object(answering.jev, "choose", slow), mock.patch.object(answering, "timeout", return_value=0.05):
            verdict = asyncio.run(answering.judge(self.question, "Something only Jev could read"))
        self.assertEqual((verdict.kind, verdict.by), ("unsure", "timeout"))
        self.assertFalse(verdict.answers)

    def test_jev_off_failing_or_garbled_is_no_answer(self):
        for said in (None, {}, says("o9"), says("nonsense"), says("")):
            with mock.patch.object(answering.jev, "choose", return_value=said):
                verdict = asyncio.run(answering.judge(self.question, "Something only Jev could read"))
            self.assertEqual((verdict.kind, verdict.answers), ("unsure", False), said)
        with mock.patch.object(answering.jev, "choose", side_effect=RuntimeError("down")):
            verdict = asyncio.run(answering.judge(self.question, "Something only Jev could read"))
        self.assertEqual((verdict.kind, verdict.by), ("unsure", "error"))

    def test_a_yes_that_could_cost_him_needs_a_surer_jev(self):
        asked = ({"question": "Buy the blue lamp?", "options": ["Yes, buy it", "No, don't buy it"]}, {"question": "Merge the pull request?", "options": ["Merge it now", "Wait for a review"]},
                 {"question": "Shall I go on with the lamp fix?", "options": ["Delete it", "Keep the fix"]}, {"question": "Send the reply to Alex?", "options": ["Fine, send it", "No, don't send it"]})
        for each in asked:
            question = questions.ask("main", each)
            self.assertTrue(answering.weighty(question), each)
            self.assertEqual(self.judge("Sounds good I suppose", "o1", sure=0.85, question=question)[0].kind, "unsure", each)
            self.assertEqual(self.judge("By all means, go right ahead", "o1", sure=0.95, question=question)[0].choices, [0], each)
        for words in ("Shall I start deleting the old backups?", "Is merging it fine?", "Removing the folder, yes?", "Purchasing two, all right?",
                      "Ready for deployment?", "Wiping the card now?", "Was it approved by you?", "Replies go out now?"):
            self.assertTrue(answering.weighty({"question": words}), words)
        self.assertFalse(answering.weighty({"question": "Which lives longer, the oak or the birch?"}))
        self.assertFalse(answering.weighty(self.question))
        self.assertTrue(answering.weighty(dict(self.question, approval={"kind": "x"})))
        self.assertTrue(answering.weighty(dict(self.question, action={"kind": "x"})))

    def test_several_picks_need_a_sure_word_on_each_option(self):
        question = questions.ask("main", dict(WAKE, multi=True))
        verdict, _ = self.judge("the early one and the late one, not the middle", "some", question=question, o1="yes", o2="no", o3="yes")
        self.assertEqual((verdict.kind, verdict.choices), ("pick", [0, 2]))
        verdict, _ = self.judge("the early one and maybe the late one", "some", question=question, o1="yes", o2="no", o3="yes", o3_confidence=0.4)
        self.assertEqual(verdict.kind, "unsure")
        verdict, _ = self.judge("some of them I think", "some", question=question, o1="no", o2="no", o3="no")
        self.assertEqual(verdict.kind, "unsure")

    def test_jev_gets_the_question_its_options_and_the_line_only(self):
        question = dict(self.question, approval={"kind": "send_mail", "body": "Dear Alex, a private text"}, context="a private note")
        _, jev = self.judge("The late one is best", "o3", question=question)
        sent = jev.call_args.args[0] + json.dumps(jev.call_args.args[1])
        self.assertIn("Half past ten", sent)
        self.assertNotIn("private", sent)

    def test_recording_keeps_the_question_until_a_real_answer(self):
        defer, _ = self.judge("give me a moment")
        self.assertIn("does not answer", answering.still_open_note(self.question, defer))
        self.assertEqual(questions.get(self.question["id"])["state"], "pending")
        own, _ = self.judge("A quarter past ten", "own")
        answered = answering.record(self.question, own, "A quarter past ten", "voice")
        self.assertEqual(answered["answer"]["text"], "A quarter past ten")
        self.assertIn("in his own words", questions.answer_line(answered))

    def test_an_answer_in_words_on_an_options_only_question_stays_open(self):
        strict = questions.ask("main", dict(WAKE, allow_text=False))
        own = answering.Verdict("own", by="jev")
        self.assertIsNone(answering.record(strict, own, "noon", "voice"))
        self.assertEqual(questions.get(strict["id"])["state"], "pending")

    def test_lines_from_other_agents_keep_to_the_rules(self):
        found, verdict = asyncio.run(answering.match("main", "Let us make it a quarter past", judged=False))
        self.assertEqual(found["id"], self.question["id"])
        self.assertFalse(verdict.answers)
        self.assertIsNone(answering.still_open_note(found, verdict))


class TestTwoWhoAsk(unittest.TestCase):
    """Both have a question open: his line goes to the one it was for."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        yes_no = {"question": "Delete the old backup?", "options": ["Yes, delete it", "No, keep the backup"], "allow_text": True}
        self.hers = questions.ask("main", dict(yes_no, question="Add soup to the list?", options=["Yes, add the soup", "No, leave it off"]),
                                  persona=personas.MILIM)
        self.his = questions.ask("main", yes_no, persona=personas.DIABLO, now=self.hers["created"] + 5)

    def match(self, text, **more):
        found, verdict = asyncio.run(answering.match("main", text, **more))
        return found and found["id"], verdict and verdict.kind

    def test_a_yes_in_her_window_never_answers_him(self):
        self.assertEqual(self.match("Yes."), (self.his["id"], "pick"))
        self.assertEqual(self.match("Yes.", window=personas.MILIM), (self.hers["id"], "pick"))
        questions.choose(self.hers, [0], "", "voice")
        self.assertEqual(self.match("Yes.", window=personas.MILIM), (None, None))

    def test_the_one_he_calls_is_answered_first(self):
        self.assertEqual(self.match("Yes.", called=personas.MILIM)[0], self.hers["id"])
        self.assertEqual(self.match("Yes.", called=personas.DIABLO)[0], self.his["id"])

    def test_dropping_hers_never_drops_his(self):
        self.assertEqual(self.match("Let it go.", called=personas.MILIM), (self.hers["id"], "own"))
        questions.choose(self.hers, [0], "", "voice")
        self.assertEqual(self.match("Let it go.", called=personas.MILIM), (None, None))


if __name__ == "__main__":
    unittest.main()
