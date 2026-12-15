"""A line heard in the window reopened after a question is his answer to it, at every layer.

2026-12-11: Diablo played two voices and asked "Which one do you like better?". Marcus said "I like
Ado better", Whisper wrote "I like the auto better", and the intro line answered "Understood,
switching you over to the auto setting now".
"""

import asyncio
import contextlib
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import answering, answerwindow, brains, context, db, devices, intro, personas, route, server, standby
from voice import ears, timeline

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
SAID = "Here is 草薙素子. And here is Ado. Which one do you like better?"
QUESTION = "Which one do you like better?"
DESKTOP = {
    "windows": [{"address": "0xbb", "class": "Spotify", "title": "Clairo - Juna", "workspace": 3, "focused": True}],
    "players": ["spotify"],
}


def asked(text="I like the auto better.", age=4.0, persona="diablo"):
    return answerwindow.parse({"question": QUESTION, "said": SAID, "persona": persona, "age_s": age}, text,
                              limit=answerwindow.WINDOW_S)


def jev_row(desktop, **extra):
    row = {"tier": "fast", "tier_confidence": 0.9, "action": "none", "action_confidence": 0.9,
           "desktop": desktop, "desktop_confidence": 0.97, "ms": 300}
    for key, value in extra.items():
        row[key] = value
        row.setdefault(f"{key}_confidence", 0.95)
    return row


class TestNames(unittest.TestCase):
    def test_the_names_offered_come_from_the_reply(self):
        self.assertEqual(answerwindow.options(SAID), ["草薙素子", "Ado"])

    def test_auto_is_heard_as_ado(self):
        self.assertEqual(answerwindow.heard_as("I like the auto better.", ["草薙素子", "Ado"]), [("auto", "Ado")])
        self.assertEqual(answerwindow.sound("auto"), answerwindow.sound("Ado"))

    def test_words_that_only_look_alike_are_not_names(self):
        for line in ("I like it better.", "The first one.", "Ado.", "Next.", "Otto, please.", "The other one."):
            with self.subTest(line=line):
                self.assertEqual(answerwindow.heard_as(line, ["草薙素子", "Ado"]), [])

    def test_the_brains_note_names_the_question_and_the_mishearing(self):
        found = asked()
        note = answerwindow.note(found, "I like the auto better.")
        self.assertIn(QUESTION, note)
        self.assertIn('"auto" is most likely "Ado"', note)
        self.assertIn("never as a new command", note)
        self.assertTrue(found.quiet)

    def test_words_that_only_open_a_sentence_come_last(self):
        self.assertEqual(answerwindow.options("Sounds good. Listen to this one, then pick. Here is Ado."),
                         ["Ado", "Sounds", "Listen"])
        self.assertFalse(answerwindow.sounds_like("fine", "wine"))

    def test_options_that_are_not_a_list_are_ignored(self):
        for options in (5, "Ado", None):
            found = answerwindow.parse({"question": QUESTION, "said": SAID, "options": options}, "auto",
                                       limit=answerwindow.WINDOW_S)
            self.assertEqual(found.options, ["草薙素子", "Ado"], options)

    def test_a_stale_or_empty_question_answers_nothing(self):
        self.assertIsNone(asked(age=answerwindow.WINDOW_S + 1))
        self.assertIsNone(answerwindow.parse({"question": " ", "said": SAID}, "auto"))
        self.assertIsNone(answerwindow.parse(None, "auto"))

    def test_a_name_that_opens_the_line_keeps_its_commands(self):
        self.assertFalse(asked("Diablo, next song.").quiet)
        self.assertTrue(asked("Next.").quiet)


class TestIntro(unittest.TestCase):
    def test_the_intro_knows_the_question_and_the_name(self):
        text = intro.prompt("I like the auto better.", personas.DIABLO, sir=False, nihongo="", asked=asked())
        self.assertIn(QUESTION, text)
        self.assertIn('"auto" is most likely "Ado"', text)
        self.assertIn("He is answering", text)
        self.assertIn("the label is PICK", text)
        self.assertNotIn("He is answering", intro.prompt("I like the auto better.", personas.DIABLO, sir=False, nihongo=""))

    def test_a_question_without_a_choice_is_not_called_one(self):
        for question, choice in (("Which animal is さかな?", False), ("Is さかな a fish or a bird?", False),
                                 ("Which phrase would you use to thank a baker, ありがとう or すみません?", False),
                                 ("Which would you pick to greet Alex, はい or やあ?", False),
                                 ("Which one do you like better, Amber or Mira?", True),
                                 ("Which one shall it be, Amber or Mira?", True), ("Should I take Amber or Mira?", True)):
            asked_now = answerwindow.Asked(question=question, options=answerwindow.options(question))
            with self.subTest(question):
                text = intro.prompt("A fish.", personas.MILIM, nihongo="", asked=asked_now)
                self.assertEqual("the label is PICK" in text, choice)

    def test_a_yes_to_an_offer_is_an_order(self):
        for question, offer in (("Shall I sort the garden log?", True), ("Do you want me to water it?", True),
                                ("Which animal is さかな?", False), ("How was the hike?", False)):
            with self.subTest(question):
                text = intro.prompt("Yes, please.", personas.DIABLO, nihongo="", asked=answerwindow.Asked(question=question))
                self.assertEqual("You offered to do something" in text, offer)

    def test_a_named_request_in_the_window_is_not_called_an_answer(self):
        text = intro.prompt("Diablo, next song.", personas.DIABLO, sir=False, nihongo="", asked=asked("Diablo, next song."))
        self.assertIn("may be a new request", text)
        self.assertNotIn("He is answering", text)

    def test_the_intro_rules_never_turn_an_answer_into_an_order(self):
        system = intro.quick(personas.DIABLO).system
        self.assertIn("his words are that answer and never an order", system)
        self.assertIn("never speak of switching", system)

    def test_the_gate_hands_the_question_to_the_writer(self):
        seen = {}

        async def write(text, persona, asked=None):
            seen["asked"] = asked
            return "Ado it is, then."

        async def run():
            said = []

            async def say(line):
                said.append(line)

            async def on_brain(beat, wait=None):
                pass

            g = intro.Gate("I like the auto better.", personas.DIABLO, say, on_brain, budget=0.5, writer=write,
                           asked=asked())
            g.start()
            await g.open()
            await g.settle()
            return said

        self.assertEqual(asyncio.run(run()), ["Ado it is, then."])
        self.assertEqual(seen["asked"].question, QUESTION)


class TestQuestionJudge(unittest.TestCase):
    def test_an_ask_user_answer_heard_wrong_still_picks_the_option(self):
        question = {"options": [{"label": "草薙素子"}, {"label": "Ado"}]}
        verdict = answering.by_rule(question, "I like the auto better.", spoken=True)
        self.assertEqual((verdict.kind, verdict.choices), ("pick", [1]))

    def test_a_line_that_turns_it_down_or_asks_about_it_picks_nothing(self):
        question = {"options": [{"label": "草薙素子"}, {"label": "Ado"}]}
        for line in ("Anything but auto", "Except auto", "Give me a minute to think about auto", "what is auto exactly",
                     "not auto", "is auto the singer?"):
            with self.subTest(line=line):
                verdict = answering.by_rule(question, line, spoken=True)
                self.assertFalse(verdict is not None and verdict.kind == "pick")

    def test_a_typed_line_is_never_matched_by_sound(self):
        question = {"options": [{"label": "Save"}, {"label": "Discard"}]}
        self.assertIsNone(answering.by_rule(question, "Is that safe"))
        self.assertIsNone(answering.by_rule(question, "the auto one", spoken=False))


class TestBrainQuickPaths(unittest.TestCase):
    def run_ask(self, text, answers=None, jev=None, decision=None):
        async def claude(*args, **kwargs):
            return brains.Turn(text="Ado it is.", backend="claude")

        guard = mock.Mock(line="", restricted=False)
        patches = [
            (brains, "backend", {"return_value": "claude"}),
            (brains.lockguard, "for_turn", {"return_value": guard}),
            (brains.lockguard, "arm", {}), (brains.lockguard, "note_turn", {}), (brains.lockguard, "turn_path", {}),
            (brains.context, "recent", {"return_value": []}),
            (brains.context, "card", {"return_value": ("", [])}),
            (brains.context, "record", {}), (brains.context, "answered", {}),
            (brains, "pick_tier", {"return_value": decision}),
            (brains, "usage_log", {}),
            (route.settings, "get", {"return_value": ""}),
            (brains, "run_claude", {"new": claude}),
            (brains, "conv_session", {"new": mock.AsyncMock(return_value=None)}),
            (brains.rolling, "enabled", {"return_value": False}),
            (brains.threads, "enabled", {"return_value": False}),
            (brains.onscreen, "note", {"return_value": ""}),
            (brains, "mail_note", {"return_value": ("", [])}),
            (brains, "facts_note", {"return_value": None}),
            (brains.japanese, "his_turn", {"return_value": False}),
        ]
        with contextlib.ExitStack() as stack:
            for target, name, kwargs in patches:
                stack.enter_context(mock.patch.object(target, name, **kwargs))
            ask_jev = stack.enter_context(mock.patch.object(brains, "jev_answer", return_value=jev))
            direct = stack.enter_context(mock.patch.object(
                brains, "run_direct", new=mock.AsyncMock(return_value=brains.Turn(text="Lights."))))
            turn = asyncio.run(brains._ask("x", text, origin="voice", desktop=DESKTOP, answers=answers))
        return turn, ask_jev, direct

    def test_next_after_which_one_is_an_answer_not_a_track_skip(self):
        turn, ask_jev, _ = self.run_ask("Next.", answers=asked("Next."), jev=jev_row("next", player="spotify"))
        ask_jev.assert_not_called()
        self.assertIsNone(turn.act)

    def test_stop_after_a_question_changes_no_light(self):
        decision = route.Decision(subject="home", tier="fast", reason="", path=[],
                                  direct={"kind": "hue", "action": "off", "target": "all"})
        turn, _, direct = self.run_ask("Stop.", answers=asked("Stop."), decision=decision)
        direct.assert_not_called()
        self.assertIsNone(decision.direct)

    def test_a_command_with_no_open_question_still_fires(self):
        turn, ask_jev, _ = self.run_ask("Next.", jev=jev_row("next", player="spotify"))
        ask_jev.assert_called_once()
        self.assertEqual(turn.act["action"], "next")

    def test_a_name_that_opens_the_line_still_runs_the_command(self):
        turn, ask_jev, _ = self.run_ask("Diablo, next song.", answers=asked("Diablo, next song."),
                                        jev=jev_row("next", player="spotify"))
        ask_jev.assert_called_once()
        self.assertEqual(turn.act["action"], "next")


class TestEars(unittest.TestCase):
    def setUp(self):
        ears.REPLIED.clear()
        ears.new_reply()
        ears.answer_window(None)
        for cleanup in (ears.REPLIED.clear, ears.new_reply, lambda: ears.asking(""), lambda: ears.answer_window(None)):
            self.addCleanup(cleanup)

    def window(self, *lines):
        for line in lines:
            ears.spoke(None, line)
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            return ears.follow_up({})

    def test_the_window_keeps_the_question_and_the_reply(self):
        ears.ADDRESSED["persona"] = personas.MILIM
        self.addCleanup(ears.ADDRESSED.update, persona=personas.DIABLO)
        self.assertEqual(self.window("Here is 草薙素子.", "And here is Ado. Which one do you like better?"),
                         ears.QUESTION_FOLLOW_S)
        found = ears.answer_window(ears.QUESTION_FOLLOW_S)
        self.assertEqual(found["question"], QUESTION)
        self.assertIn("Ado", found["said"])
        self.assertEqual(found["persona"], personas.MILIM)
        self.assertIsNone(ears.answer_window(ears.QUESTION_FOLLOW_S), "taken once")

    def test_an_ask_user_question_is_kept_whole(self):
        say = "Which voice? One, Ado. Two, Motoko."
        ears.asking(say)
        ears.LAST_LINE["text"] = say
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=1), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            ears.follow_up({})
        self.assertEqual(ears.answer_window(5.0)["question"], say)

    def test_a_wake_turn_answers_nothing(self):
        self.window("Which one do you like better?")
        self.assertIsNone(ears.answer_window(None))

    def turn(self, text, window, away=True):
        heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, text)
        sent = {}

        def answer_words(*args, answering=None, **kwargs):
            sent["answering"] = answering
            return "Ado it is."

        def background(work, tl, said):
            return work(mock.Mock(working=None, expect=None))

        with mock.patch.object(ears, "record", return_value=heard) as record, \
                mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), \
                mock.patch.object(ears, "sound_slack", return_value=0.0), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "chime"), \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), mock.patch.object(ears, "tour_line", return_value=None), \
                mock.patch.object(ears, "card_line", return_value=None) as card, \
                mock.patch.object(ears, "dismissed", return_value=away) as dismissed, \
                mock.patch.object(ears, "dismiss", return_value=False), \
                mock.patch.object(ears, "local_line", return_value=None) as local, \
                mock.patch.object(ears, "beat_for"), \
                mock.patch.object(ears, "answer_words", side_effect=answer_words), \
                mock.patch.object(ears, "answer_or_background", side_effect=background), \
                mock.patch.object(ears, "say_answer", return_value=False):
            around.Snapshot.return_value.get.return_value = ([], None)
            ears.turn(None, mock.Mock(get=lambda: {}), None, None, woke_at=None if window else 10.0,
                      tl=timeline.Timeline("follow-up"), window=window)
        return sent, record, card, dismissed, local

    def test_talk_over_the_end_of_a_reply_on_a_call_is_not_an_answer(self):
        lead = (np.zeros(1600, dtype=np.float32), 10.0, True)
        for calls, records in (({7}, False), (set(), True)):
            with self.subTest(calls=calls), mock.patch.object(ears.TAIL, "lead", return_value=lead), \
                    mock.patch.object(ears.duck.DUCK, "calls", return_value=calls):
                self.window("Which one do you like better?")
                sent, record, *_ = self.turn("No, I think we should go tomorrow.", ears.QUESTION_FOLLOW_S)
                self.assertEqual((record.called, bool(sent)), (records, records))

    def test_an_answer_after_the_reply_on_a_call_still_counts(self):
        with mock.patch.object(ears.TAIL, "lead", return_value=(None, None, False)), \
                mock.patch.object(ears.duck.DUCK, "calls", return_value={7}):
            self.window("Which one do you like better?")
            sent, record, *_ = self.turn("The second one.", ears.QUESTION_FOLLOW_S)
        self.assertTrue(record.called and sent)

    def test_a_one_word_answer_in_the_window_runs_no_quick_path(self):
        self.window("Here is 草薙素子.", "And here is Ado. Which one do you like better?")
        sent, record, card, dismissed, local = self.turn("Stop.", ears.QUESTION_FOLLOW_S)
        with mock.patch.object(ears, "early_read") as early:
            self.assertIsNone(record.call_args.kwargs["early"]("Stop."))
            record.call_args.kwargs["early"]("Diablo, next song.")
        early.assert_called_once()
        card.assert_not_called()
        dismissed.assert_not_called()
        self.assertTrue(local.call_args.kwargs["answer"])
        self.assertEqual(sent["answering"]["question"], QUESTION)

    def test_the_same_word_after_a_wake_is_a_command(self):
        self.window("Which one do you like better?")
        sent, record, card, dismissed, local = self.turn("Stop.", None)
        with mock.patch.object(ears, "early_read") as early:
            record.call_args.kwargs["early"]("Stop.")
        early.assert_called_once()
        dismissed.assert_called_once()
        self.assertEqual(sent, {})

    def test_the_name_inside_the_window_opens_the_quick_paths_again(self):
        self.window("Which one do you like better?")
        sent, _, card, _, local = self.turn("Diablo, next song.", ears.QUESTION_FOLLOW_S, away=False)
        card.assert_called_once()
        self.assertFalse(local.call_args.kwargs["answer"])

    def test_a_name_alone_can_be_the_answer(self):
        self.window("Which of us should handle it?")
        sent, *_ = self.turn("Milim.", ears.QUESTION_FOLLOW_S)
        self.assertEqual(sent["answering"]["question"], "Which of us should handle it?")

    def test_a_name_alone_after_another_question_still_opens_the_ears(self):
        self.window("Which voice do you like better?")
        sent, *_ = self.turn("Diablo.", ears.QUESTION_FOLLOW_S)
        self.assertEqual(sent, {})

    def test_the_hub_gets_the_question_with_the_line(self):
        bodies = []

        class Stream:
            headers = {"content-type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def raise_for_status(self):
                pass

            def read(self):
                pass

            def json(self):
                return {"reply": "Ado it is."}

        def stream(method, url, headers, json, timeout, **more):
            bodies.append(json)
            return Stream()

        found = {"question": QUESTION, "said": SAID, "persona": "milim", "at": time.monotonic() - 3}
        with mock.patch.object(ears.httpx, "stream", side_effect=stream):
            ears.ask({"hub_url": "http://hub.example"}, "I like the auto better.", answering=found)
        sent = bodies[0]["answering"]
        self.assertEqual((sent["question"], sent["persona"]), (QUESTION, "milim"))
        self.assertGreaterEqual(sent["age_s"], 3.0)


class TestChat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name)
        db.init(str(folder / "diablo.db"))
        context._events.clear()
        standby._state = {"state": "mirror"}
        self.config = {"hub_token": TOKEN}
        for patch in (mock.patch.object(context, "STATE", folder / "context.json"),
                      mock.patch.object(server, "get_config", side_effect=lambda: self.config),
                      mock.patch.object(devices, "get_config", side_effect=lambda: self.config),
                      mock.patch.object(standby, "get_config", side_effect=lambda: self.config)):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def chat(self, body, card=None):
        seen = {}

        async def fake_ask(conv, text, **kwargs):
            seen.update(kwargs, text=text)
            return brains.Turn(text="Ado it is.", backend="claude")

        with mock.patch.object(brains, "ask", fake_ask), \
                mock.patch.object(server, "proactive_turn", mock.AsyncMock(return_value=None)), \
                mock.patch.object(server, "workout_card_turn", mock.AsyncMock(return_value=card)) as carded:
            reply = self.client.post("/v1/chat", json=body, headers=HEADERS)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json(), seen, carded

    def test_an_answer_goes_to_whoever_asked_with_the_question_in_its_bracket(self):
        body = {"text": "I like the auto better.", "source": "voice",
                "answering": {"question": QUESTION, "said": SAID, "persona": "milim", "age_s": 3}}
        reply, seen, carded = self.chat(body)
        self.assertEqual(reply["persona"], personas.MILIM)
        self.assertEqual(seen["answers"].question, QUESTION)
        self.assertTrue(any('"auto" is most likely "Ado"' in note for note in seen["notes"]))
        carded.assert_not_called()
        stored = db.get_message(reply["user_id"])
        self.assertEqual(stored["meta"]["answers_aloud"], QUESTION)

    def test_a_line_with_no_question_keeps_every_quick_path(self):
        reply, seen, carded = self.chat({"text": "Start the timer.", "source": "voice"})
        carded.assert_called_once()
        self.assertNotIn("answers", seen)


if __name__ == "__main__":
    unittest.main()
