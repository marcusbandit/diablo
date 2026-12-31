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


class TestAskedSince(unittest.TestCase):
    """A short answer goes to what he was asked last, and only words that name the option reach an older question."""

    ASKED = "Merge pull request 12 in example?"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.question = questions.ask("main", {"question": self.ASKED, "options": ["Yes, merge it", "No, leave it open"], "allow_text": True})

    def reply(self, text):
        db.add_message("voice", "assistant", text, {"section": "diablo", "persona": personas.DIABLO})

    def match(self, text, **more):
        return asyncio.run(answering.match("main", text, judged=False, **more))

    def test_a_bare_yes_right_after_the_question_answers_it(self):
        for text in ("Yes.", "Yes please", "No"):
            self.assertTrue(self.match(text)[1].answers, text)

    def test_a_bare_answer_after_another_question_leaves_it_open(self):
        self.reply("Dry until six. Shall I put the lights on?")
        for text in ("Yes", "Yes please", "Sure", "Go ahead", "Okay", "No"):
            found, verdict = self.match(text)
            self.assertFalse(found is not None and verdict.answers, text)

    def test_the_words_of_an_option_still_answer_it(self):
        self.reply("Dry until six. Shall I put the lights on?")
        self.assertEqual(self.match("Yes, merge it")[1].choices, [0])

    def test_a_question_about_another_thing_of_the_kind_is_another_question(self):
        for asked in ("Shall I also merge pull request 13 in example?", "Merge pull request 13 in example?", "Merge pull request 12 in desk?",
                      "Shall I put the lights on? And did you want me to merge pull request 12 in example?"):
            self.assertFalse(self.match("Yes", about=asked)[1].answers, asked)
        self.reply("Shall I also merge pull request 13 in example?")
        self.assertFalse(self.match("Yes")[1].answers)

    def test_the_reply_that_showed_the_card_may_ask_it_in_other_words(self):
        said = "It is green. Shall I put it in?"
        db.add_message("voice", "assistant", said, {"section": "diablo", "persona": personas.DIABLO, "objects": [questions.public(self.question)]})
        self.assertEqual(self.match("Yes", about="Shall I put it in?")[1].choices, [0])

    def test_asking_it_again_is_no_other_question(self):
        self.reply("Still open. Shall I merge pull request 12 in example now?")
        self.assertEqual(self.match("Yes")[1].choices, [0])

    def beside(self, said, asked=ASKED, options=("Yes, merge it", "No, leave it open")):
        """What a bare yes picks when the reply that shows the card says this."""
        question = questions.ask("main", {"question": asked, "options": list(options)})
        db.add_message("voice", "assistant", said, {"section": "diablo", "persona": personas.DIABLO, "objects": [questions.public(question)]})
        found, verdict = self.match("Yes")
        self.assertEqual(verdict.answers, self.match("Yes", about=said)[1].answers, said)
        questions.close(question, "")
        return found["id"] == question["id"] and verdict.answers and verdict.choices

    def test_a_reply_beside_the_card_that_asks_for_anything_else(self):
        for said in ("12 is green. Shall I merge pull request 13 too?", "Pull request 13 is green. Shall I merge it?", "It is green. Shall I delete the branch after the merge?",
                     "Shall I merge the desk one?", "Shall I leave pull request 12 open?", "So you don't want me to merge it?", "Shall I check the pull request?",
                     "Shall I keep it open?", "Shall I run the checks?", "Is it green?", "Did you merge it?", "Has the merge been done?", "Is it ready?", "Is it approved?",
                     "The checks have not run yet. Shall I run them?", "Shall I start them?", "Shall I merge it when it is green?", "Thirteen is green too. Shall I merge it?",
                     "Shall I merge all?", "When did you merge it?", "Did you merge pull request 12 in example?",
                     "The branch is behind. Shall I put that right?", "The desk one is bigger. Shall I merge that one?"):
            self.assertFalse(self.beside(said), said)
        backup = ("Delete the old backup?", ("Yes, delete it", "No, keep the backup"))
        self.assertFalse(self.beside("Shall I keep the old backup?", *backup))
        self.assertEqual(self.beside("Shall I delete it now?", *backup), [0])
        self.assertFalse(self.beside("So you don't want me to send it?", "Send the letter to Alex?", ("Yes, send it", "No, leave the letter")))
        self.assertFalse(self.beside("Shall I merge main into dev?", "Merge dev into main?"))
        self.assertEqual(self.beside("Shall I merge dev into main?", "Merge dev into main?"), [0])

    def test_the_ways_a_reply_asks_to_go_on(self):
        for said in ("Want me to do it?", "Do you want me to go ahead?", "Are you sure?", "Good to go?", "The checks passed. Ready to merge it?", "Shall I put it in?",
                     "All 14 checks passed. Shall I merge it tonight?", "Happy for me to merge it?", "Do you approve?", "Shall I merge the fix?", "Shall I merge PR 12 on example?",
                     "Shall I go ahead and merge it?", "Shall I merge this pull request?", "Shall I merge it into main?", "Is it okay if I merge it?", "All good to merge?",
                     "It closes #44. Shall I merge it?", "Three files changed. Shall I merge it?", "Twelve is green. Shall I merge it?", "Is that okay?",
                     "Is it okay?", "Is this okay with you?", "Shall I merge it right away?"):
            self.assertEqual(self.beside(said), [0], said)
        bill = ("Pay the bill from Alex?", ("Yes, pay the bill", "No, leave the bill"))
        self.assertEqual(self.beside("It is 412 kr. Shall I pay it?", *bill), [0])
        self.assertFalse(self.beside("Did you pay it?", *bill))
        self.assertFalse(self.beside("Did you pay the bill from Alex?", *bill))
        self.assertFalse(self.beside("Shall I run the tests?", "Run the release script?", ("Yes, run the release script", "No, leave the release")))
        self.assertFalse(self.beside("Shall I delete the files?", "Delete the backup from May?", ("Yes, delete the backup", "No, keep the backup")))
        self.assertFalse(self.beside("Shall I send the files?", "Send the letter to Alex?", ("Yes, send it", "No, leave the letter")))
        self.assertEqual(self.beside("Shall I send it off?", "Send the letter to Alex?", ("Yes, send it", "No, leave the letter")), [0])
        self.assertEqual(self.beside("It is 40 GB. Shall I delete it?", "Delete the old backup?", ("Yes, delete it", "No, keep the backup")), [0])
        self.assertEqual(self.beside("It has 2 attachments. Shall I send it?", "Send the letter to Alex?", ("Yes, send it", "No, leave the letter")), [0])
        self.assertEqual(self.beside("Shall I run it?", "Run the migration?", ("Yes, run the migration", "No, leave the database")), [0])
        self.assertEqual(self.beside("Shall I cancel it?", "Cancel the order?", ("Yes, cancel the order", "No, keep the order")), [0])

    def test_the_order_of_the_words_is_part_of_a_question(self):
        question = {"question": "Merge dev into main?", "options": []}
        self.assertTrue(answering.is_it("Shall I merge dev into main now?", question))
        self.assertFalse(answering.is_it("Shall I merge main into dev?", question))

    def test_asking_again_about_it_when_nothing_else_came_up(self):
        db.add_message("voice", "user", "is it green", {"section": "diablo"})
        self.reply("Green. They passed. Shall I merge it?")
        for text in ("Yes", "Yes, merge it"):
            self.assertEqual(self.match(text)[1].choices, [0], text)
            self.assertEqual(self.match(text, about="Green. They passed. Shall I merge it?", spoken=True)[1].choices, [0], text)

    def test_asking_later_for_the_opposite(self):
        for asked in ("Shall I leave pull request 12 open?", "Shall I check the pull request?", "So you don't want me to merge it?", "Did you merge it?", "Is it ready?"):
            self.reply(asked)
            self.assertFalse(self.match("Yes")[1].answers, asked)
            self.assertFalse(self.match("Yes", about=asked)[1].answers, asked)

    def test_asking_again_after_he_turned_it_down(self):
        db.add_message("voice", "user", "no leave it open", {"section": "diablo"})
        self.reply("Good. Shall I merge it?")
        self.assertFalse(self.match("Yes")[1].answers)

    def test_asking_about_it_after_something_else_came_up(self):
        db.add_message("voice", "user", "and what about the desk one", {"section": "diablo"})
        self.reply("Green. Shall I merge it?")
        for text in ("Yes", "Yes, merge it"):
            self.assertFalse(self.match(text)[1].answers, text)

    def test_a_number_alone_names_nothing(self):
        questions.choose(self.question, [1], "", "voice")
        light = questions.ask("main", {"question": "Which lamp in the living room shall I dim?", "options": ["Desk", "Window"], "allow_text": True})
        self.reply("Two rooms are warm. Which one shall I cool, 1 or 2?")
        for text in ("2", "two", "option 2"):
            self.assertFalse(self.match(text)[1].answers, text)
        found, verdict = self.match("Window")
        self.assertEqual((found["id"], verdict.choices), (light["id"], [1]))

    def test_words_both_questions_share_name_neither(self):
        self.reply("Pull request 13 is green too. Shall I merge it?")
        for text in ("Merge it", "Yes, merge it"):
            self.assertFalse(self.match(text)[1].answers, text)
            self.assertFalse(self.match(text, about="Shall I merge it now that 13 is green?")[1].answers, text)
        self.assertEqual(self.match("No, leave it open")[1].choices, [1])

    def test_a_bare_yes_after_another_line_of_his_leaves_a_costly_one_open(self):
        db.add_message("voice", "user", "Is it dry out?", {"section": "diablo"})
        self.reply("Dry until six.")
        for text in ("Okay.", "Okay, thanks.", "Sure", "Yes"):
            self.assertFalse(self.match(text)[1].answers, text)
        self.assertEqual(self.match("Yes, merge it")[1].choices, [0])
        self.reply("So now: merge pull request 12 in example?")
        self.assertEqual(self.match("Yes")[1].choices, [0])

    def test_a_reply_that_shows_the_card_and_asks_something_else(self):
        said = "It is green. Shall I put the lights on too?"
        db.add_message("voice", "assistant", said, {"section": "diablo", "persona": personas.DIABLO, "objects": [questions.public(self.question)]})
        self.assertFalse(self.match("Yes")[1].answers)
        self.assertFalse(self.match("Yes", about="Shall I put the lights on too?")[1].answers)

    def test_a_small_word_in_common_makes_it_no_question_about_the_card(self):
        for asked in ("Shall I put the lights on in the kitchen?", "Shall I leave the lights on?", "Shall I open the window?"):
            question = questions.ask("main", {"question": self.ASKED, "options": ["Yes, merge it", "No, leave it open"]})
            db.add_message("voice", "assistant", f"It is green. {asked}", {"section": "diablo", "persona": personas.DIABLO, "objects": [questions.public(question)]})
            self.assertFalse(self.match("Yes")[1].answers, asked)
            self.assertFalse(self.match("Yes", about=asked)[1].answers, asked)

    def test_his_own_line_stored_first_is_no_other_line(self):
        said = db.add_message("voice", "user", "Yes", {"section": "diablo"})
        self.assertEqual(self.match("Yes", skip=said)[1].choices, [0])

    def test_naming_it_after_small_talk_when_its_own_reply_asked_in_other_words(self):
        db.add_message("voice", "assistant", "Twelve is green. Shall I merge it?", {"section": "diablo", "persona": personas.DIABLO, "objects": [questions.public(self.question)]})
        db.add_message("voice", "user", "is it dry", {"section": "diablo"})
        self.reply("Dry until six.")
        self.assertEqual(self.match("Yes, merge it")[1].choices, [0])

    def test_a_line_he_speaks_may_be_for_any_room(self):
        db.add_message("voice", "assistant", "Shall I dim the lamp?", {"section": "garden", "persona": personas.DIABLO})
        self.assertTrue(self.match("Yes")[1].answers)
        self.assertFalse(self.match("Yes", spoken=True)[1].answers)

    def test_a_chat_of_the_web_app_reads_its_own_lines(self):
        asked = questions.ask("web-abc", {"question": self.ASKED, "options": ["Yes, merge it", "No, leave it open"]})
        found, verdict = asyncio.run(answering.match("web-abc", "Yes", judged=False))
        self.assertEqual((found["id"], verdict.answers), (asked["id"], True))
        db.add_message("api", "assistant", "Shall I put the lights on?", {"chat": "abc"})
        self.assertFalse(asyncio.run(answering.match("web-abc", "Yes", judged=False))[1].answers)

    def test_a_room_that_keeps_its_own_lines_hands_them_over(self):
        self.assertFalse(self.match("Yes", later=["Shall I put the lights on?"])[1].answers)
        self.assertTrue(self.match("Yes", later=["Dry until six.", self.ASKED])[1].answers)

    def test_a_reply_that_asks_nothing_changes_nothing(self):
        self.reply("Dry until six.")
        self.assertEqual(self.match("Yes")[1].choices, [0])

    def test_an_answer_to_this_question_or_its_card_still_counts(self):
        self.reply("Dry until six. Shall I put the lights on?")
        self.assertEqual(self.match("Yes", about=self.ASKED)[1].choices, [0])
        self.assertEqual(self.match("Yes", cards=[self.question["id"]])[1].choices, [0])
        self.assertFalse(self.match("Yes", about="Shall I put the lights on?")[1].answers)


class TestUntoldVoice(unittest.TestCase):
    """A line too short to tell the voice by says no yes that costs something."""

    def ask(self, asked, yes="Yes, do it", no="No, leave it"):
        return {"id": "q", "question": asked, "options": [{"label": yes}, {"label": no}]}

    def test_a_yes_that_costs_something_does_not_count(self):
        for asked in ("Merge pull request 12?", "Delete the old backup?", "Run it with sudo?", "Skal jeg slette den?", "Buy two tickets?", "Ship it to production?", "Push it to main?",
                      "Skal jeg fjerne den?", "Trash the photos?", "Format the disk?", "Drop the table?", "Transfer the money?", "Book the flight?"):
            self.assertTrue(answering.unknown_voice(self.ask(asked), "unchecked", "Yes."), asked)
            self.assertFalse(answering.unknown_voice(self.ask(asked), "unchecked", "No."), asked)
            self.assertFalse(answering.unknown_voice(self.ask(asked), "", "Yes."), asked)

    def test_a_harmless_question_is_answered_as_before(self):
        self.assertFalse(answering.unknown_voice(self.ask("Shall I put the lights on?"), "unchecked", "Yes."))

    def test_what_he_says_yes_to_is_read_from_the_start_of_the_option(self):
        asked = self.ask("Delete the old backup?", "Yes, delete it without a copy", "Keep it")
        self.assertTrue(answering.unknown_voice(asked, "unchecked", "yes"))
        for text in ("no", "keep it", "2", "never mind"):
            self.assertFalse(answering.unknown_voice(asked, "unchecked", text), text)

    def test_an_approval_and_a_plain_question_need_his_voice(self):
        self.assertTrue(answering.unknown_voice(dict(self.ask("Go on?"), approval={"title": "Go on"}), "unchecked", "Yes."))
        plain = {"id": "q", "question": "Shall I restart nginx?", "plain": True, "options": []}
        self.assertTrue(answering.unknown_voice(plain, "unchecked", "Yes, go ahead."))
        self.assertFalse(answering.unknown_voice(plain, "unchecked", "No."))

    def test_a_pick_already_read_is_judged_by_its_option(self):
        asked = self.ask("Merge pull request 12?")
        self.assertTrue(answering.unknown_voice(asked, "unchecked", "the first", [0]))
        self.assertFalse(answering.unknown_voice(asked, "unchecked", "the second", [1]))

    def test_calling_something_off_is_a_yes_too(self):
        for asked, yes in ((self.ask("Shall I cancel the meeting?", "Cancel the meeting", "Keep it"), 0), (self.ask("Stop the release?", "Stop it", "Leave it running"), 0),
                           (self.ask("Shall I call off the subscription?", "Cancel the subscription", "Let it renew"), 0)):
            self.assertTrue(answering.unknown_voice(asked, "unchecked", "one", [yes]), asked["question"])
            self.assertFalse(answering.unknown_voice(asked, "unchecked", "two", [1]), asked["question"])
        self.assertFalse(answering.unknown_voice(self.ask("Buy the blue lamp?", "Buy it", "Cancel"), "unchecked", "cancel", [1]))

    def test_letting_in_and_leaving_are_a_yes(self):
        for asked, said in ((self.ask("Open the front door?", "Let him in", "Keep it shut"), 0), (self.ask("Open the gate?", "Let them in", "Ignore it"), 0),
                            (self.ask("Leave and delete the group chat?", "Leave it", "Stay"), 0)):
            self.assertTrue(answering.unknown_voice(asked, "unchecked", "one", [said]), asked["question"])

    def test_a_card_that_asks_for_a_thread_is_judged_by_its_words(self):
        asked = self.ask("The lamp thread asks: merge pull request 12?", "Yes, merge it", "Not yet")
        for kind in ("t3_held", "t3_pick"):
            self.assertTrue(answering.unknown_voice(dict(asked, action={"kind": "proactive", "checkin": kind}), "unchecked", "one", [0]))
        self.assertFalse(answering.unknown_voice(dict(asked, action={"kind": "proactive", "goal": "x"}), "unchecked", "one", [0]))

    def test_a_no_with_more_behind_it_is_no_plain_no(self):
        asked = self.ask("Delete the old backup?", "Yes, delete it", "Keep it")
        for text in ("No, delete everything", "No, all of them", "no send it now"):
            self.assertTrue(answering.unknown_voice(asked, "unchecked", text), text)

    def test_what_costs_him_and_what_does_not(self):
        for words in ("Kill the process?", "Make the repo public?", "Text Alex?", "Forward it?", "Renew the domain?", "Commit it to main?", "Open the front door?", "Let him in?",
                      "Spend 40 euros on it?", "Wire 200 to Alex?", "Charge the card?", "Unsubscribe from the letter?", "Stop the server?", "Revert the change?",
                      "Give Alex access?", "Skal jeg flette den?", "Sell the bike?", "Rent the car?", "Run the migration?", "Move the files to the bin?"):
            self.assertTrue(answering.costly({"question": words}), words)
        self.assertTrue(answering.costly({"question": "Take the second one?", "options": [{"label": "Yes", "description": "It is 40 kr a month"}]}))
        for words in ("Stop the music?", "Stop the timer?", "Shall I charge the phone tonight?", "Shall I dim the bookshelf lamp?", "Show the signal in the plot?", "Open the live view?"):
            self.assertFalse(answering.costly({"question": words}), words)
        self.assertFalse(answering.costly({"question": "Did you pay the rent?", "action": {"kind": "reminder"}}))


class TestWhichOne(unittest.TestCase):
    """A question between things is asked again by its short form, never by one about other things or what was done."""

    def test_the_same_question_in_other_words(self):
        branches = {"question": "Which branch shall I delete?", "options": [{"label": "old-login"}, {"label": "old-shop"}], "action": {"kind": "example"}}
        for words, same in (("Which branch shall I delete?", True), ("The copy has finished. Which branch shall I delete?", True), ("Which branch did I delete?", False),
                            ("Which branch shall I merge?", False), ("Which backup shall I delete?", False)):
            self.assertEqual(answering._fits(words, branches), same, words)
        projects = {"question": "Which project gets the new thread?", "options": [{"label": "example-shop"}, {"label": "Diablo"}], "action": {"kind": "newthread"}}
        self.assertTrue(answering._fits("Which project?", projects))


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
