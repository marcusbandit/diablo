import datetime as dt
import json
import random
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import checkins, db, personas, proactive, questions, settings

from tests.test_checkins import CFG, LoopBase, said_at

CPH = ZoneInfo("Europe/Copenhagen")
NOON = dt.datetime(2026, 12, 10, 12, 0, tzinfo=CPH).timestamp()
MINUTE = 60


def at(year, month, day, hour, minute=0):
    return dt.datetime(year, month, day, hour, minute, tzinfo=CPH).timestamp()


class DayCase(unittest.TestCase):
    def test_the_day_starts_at_five_in_copenhagen(self):
        self.assertEqual(checkins.creatine_day(at(2026, 12, 10, 4, 59)), "2026-12-09")
        self.assertEqual(checkins.creatine_day(at(2026, 12, 10, 5, 0)), "2026-12-10")
        self.assertEqual(checkins.creatine_day(at(2026, 12, 10, 23, 59)), "2026-12-10")
        self.assertEqual(checkins.creatine_day(at(2026, 12, 11, 1, 30)), "2026-12-10")

    def test_the_boundary_holds_across_summer_time(self):
        self.assertEqual(checkins.creatine_day(at(2026, 7, 1, 4, 59)), "2026-06-30")
        self.assertEqual(checkins.creatine_day(at(2026, 7, 1, 5, 0)), "2026-07-01")


class SeenCase(unittest.TestCase):
    def test_the_first_sight_of_the_day_starts_the_record(self):
        record = checkins.creatine_seen({}, True, NOON)
        self.assertEqual(record, {"day": "2026-12-10", "up_at": NOON})
        self.assertEqual(checkins.creatine_seen(record, True, NOON + 3600), record)

    def test_an_open_card_keeps_its_day_past_five(self):
        open_card = {"day": "2026-12-10", "up_at": NOON, "asked_at": at(2026, 12, 11, 4, 56), "question": "q1"}
        self.assertEqual(checkins.creatine_seen(open_card, True, at(2026, 12, 11, 5, 1)), open_card)

    def test_nothing_starts_while_the_desktop_is_down(self):
        old = {"day": "2026-12-09", "up_at": NOON - 86400, "asked_at": NOON - 86000}
        self.assertEqual(checkins.creatine_seen(old, False, NOON), old)
        self.assertEqual(checkins.creatine_seen({}, False, NOON), {})

    def test_a_late_night_session_belongs_to_the_day_before(self):
        asked = {"day": "2026-12-10", "up_at": NOON, "asked_at": NOON + 300}
        late = at(2026, 12, 11, 2, 0)
        self.assertEqual(checkins.creatine_seen(asked, True, late), asked)
        self.assertEqual(checkins.creatine_due(asked, CFG, late), "asked today already")
        morning = at(2026, 12, 11, 9, 0)
        self.assertEqual(checkins.creatine_seen(asked, True, morning)["day"], "2026-12-11")


class DueCase(unittest.TestCase):
    def test_the_buffer_after_the_desktop_comes_up(self):
        record = checkins.creatine_seen({}, True, NOON)
        self.assertEqual(checkins.creatine_due(record, CFG, NOON + 3 * MINUTE), "the desktop came up 180 s ago")
        self.assertIsNone(checkins.creatine_due(record, CFG, NOON + 4 * MINUTE))
        self.assertIsNone(checkins.creatine_due(record, dict(CFG, creatine_buffer_min=0), NOON))

    def test_once_a_day(self):
        record = {"day": "2026-12-10", "up_at": NOON, "asked_at": NOON + 300}
        self.assertEqual(checkins.creatine_due(record, CFG, NOON + 3600), "asked today already")
        self.assertEqual(checkins.creatine_due(dict(record, question="q1"), CFG, NOON + 3600), "an ask is still open")
        self.assertEqual(checkins.creatine_due(record, CFG, at(2026, 12, 11, 12, 0)), "the desktop has not come up today")

    def test_a_reminder_comes_when_due(self):
        record = {"day": "2026-12-10", "up_at": NOON, "asked_at": NOON + 300, "remind_at": NOON + 2100}
        self.assertEqual(checkins.creatine_due(record, CFG, NOON + 2000), "the reminder is not due yet")
        self.assertIsNone(checkins.creatine_due(record, CFG, NOON + 2100))


class ChoiceCase(unittest.TestCase):
    def test_short_answers(self):
        for text in ("yes", "Yes I did", "I took it", "yeah, already took it this morning", "Diablo, I have",
                     "Yes, thanks", "yes thank you", "Yes, I've taken it", "I did"):
            self.assertEqual(checkins.creatine_choice(text), 0, text)
        for text in ("no", "not yet", "I forgot", "No, I haven't taken it yet", "nope, I didn't", "No, I did not",
                     "No I have not", "Not yet, I will take it now"):
            self.assertEqual(checkins.creatine_choice(text), 1, text)
        for text in ("", "I took it with my protein shake after the gym", "what creatine", "Have I?", "did I",
                     "did I take it?"):
            self.assertIsNone(checkins.creatine_choice(text), text)

    def test_the_card_reads_them(self):
        card = {"action": {"checkin": "creatine"}}
        self.assertEqual(checkins.reply_choice(card, "yes I did"), 0)
        self.assertEqual(checkins.persona_of(card), personas.DIABLO)


class TakenCase(unittest.TestCase):
    def test_lines_that_say_he_took_it(self):
        for text in ("I drank matcha with creatine when I woke up", "Yes I took my creatine",
                     "Milim, I already had my creatine this morning", "Took creatine with breakfast",
                     "jeg tog kreatin i morges", "I took my creatine, will eat later", "Have taken my creatine",
                     "Did my creatine already", "My creatine is done for today"):
            self.assertTrue(checkins.creatine_taken(text), text)
        for text in ("I haven't taken my creatine yet", "Did I take my creatine?", "Remind me to take creatine later",
                     "I need to buy creatine", "I took the bus", "Where is my creatine", "I forgot my creatine",
                     "I will take creatine after lunch", "I am out of creatine, I had the last of it yesterday",
                     "I already ordered creatine", "I already have creatine at home", "I did some reading on creatine",
                     "I had a question about creatine dosage", "I am done with creatine", "Have I taken my creatine",
                     "I put creatine in the cart"):
            self.assertFalse(checkins.creatine_taken(text), text)

    def test_a_yes_to_a_creatine_question(self):
        for text in ("yes", "Yes, with my matcha", "yeah I did, thanks Milim", "Yes I had it with breakfast"):
            self.assertTrue(checkins.creatine_yes(text), text)
        for text in ("no", "Yes, but I will take it later", "not yet", "what?"):
            self.assertFalse(checkins.creatine_yes(text), text)

    def test_only_a_question_about_taking_it_counts_as_asked(self):
        self.assertTrue(checkins.creatine_asked("Morning! Did you take your creatine yet?"))
        self.assertTrue(checkins.creatine_asked("Have you had your creatine today?"))
        self.assertFalse(checkins.creatine_asked("Your creatine runs out Friday, shall I add it to the shopping list?"))
        self.assertFalse(checkins.creatine_asked("I logged your creatine."))

    def test_a_meal_without_creatine_does_not_count(self):
        self.assertTrue(checkins.meal_has_creatine({"text": "matcha with creatine"}))
        for text in ("protein shake, no creatine", "shake without creatine", "creatine-free shake", "oatmeal"):
            self.assertFalse(checkins.meal_has_creatine({"text": text}), text)

    def test_the_day_starts_at_five(self):
        self.assertEqual(checkins.creatine_day_start(NOON), at(2026, 12, 10, 5, 0))
        self.assertEqual(checkins.creatine_day_start(at(2026, 12, 11, 2, 0)), at(2026, 12, 10, 5, 0))


class CreatineLoopCase(LoopBase):
    def setUp(self):
        super().setUp()
        settings.set_setting("checkins.meal", "off")
        settings.set_setting("checkins.creatine", "on")
        self.log = Path(self.tmp.name) / "creatine.jsonl"
        self.now = NOON
        clock = types.SimpleNamespace(**{name: getattr(time, name) for name in dir(time) if not name.startswith("_")})
        clock.time = lambda: self.now
        patches = [mock.patch.object(checkins, "CREATINE_LOG", self.log)]
        patches += [mock.patch.object(module, "time", clock) for module in (questions, proactive, checkins)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def ticks(self, times, loop=None, **kwargs):
        loop = loop or self.loop()
        tick = loop.tick

        def timed(at):
            self.now = at
            return tick(at)

        loop.tick = timed
        try:
            return super().ticks(times, loop=loop, **kwargs)
        finally:
            loop.tick = tick

    def loop(self):
        return checkins.Loop(path=self.state, get=self.github, rng=random.Random(2))

    def answers(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_asked_once_after_the_buffer_in_his_voice(self):
        out, loop = self.ticks([NOON + i * MINUTE for i in range(12)], loop=self.loop())
        self.assertEqual(out.count("creatine"), 1)
        self.assertEqual(out[:4], [None] * 4)
        self.assertEqual(loop.last.get("creatine"), "an ask is still open")
        self.assertEqual(self.said, [("say", checkins.LINES["creatine"], personas.DIABLO)])
        self.assertEqual(proactive.pending_offer()["action"]["checkin"], "creatine")

    def test_a_restart_or_a_second_boot_does_not_ask_again(self):
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=self.loop())
        card = proactive.pending_offer()
        checkins.answer(questions.choose(card, [0], "", "voice"), now=NOON + 6 * MINUTE, path=self.state)
        self.said.clear()
        out, _ = self.ticks([NOON + 3 * 3600 + i * MINUTE for i in range(10)], loop=self.loop())
        self.assertEqual(self.said, [])
        out, _ = self.ticks([at(2026, 12, 11, 12, 0) + i * MINUTE for i in range(6)], loop=self.loop())
        self.assertEqual(out.count("creatine"), 1)

    def test_a_locked_screen_holds_it_until_unlock(self):
        loop = self.loop()
        out, _ = self.ticks([NOON + i * MINUTE for i in range(10)], loop=loop, screen="locked")
        self.assertEqual(out, [None] * 10)
        self.assertIn("the screen is locked", loop.last["held"]["creatine"])
        out, _ = self.ticks([NOON + 10 * MINUTE], loop=loop)
        self.assertEqual(out, ["creatine"])

    def test_no_ask_without_the_desktop(self):
        loop = self.loop()
        with mock.patch.object(proactive, "desk_call", side_effect=self.desk), \
                mock.patch("hub.selfrestart.ears_view", return_value={"state": None, "age": None}):
            self.fullscreen = False
            for i in range(8):
                self.assertIsNone(loop.tick(NOON + i * MINUTE))
        self.assertEqual(loop.last["creatine"], "the desktop has not come up today")

    def test_his_own_mention_holds_it_but_a_reply_does_not(self):
        said_at(NOON - 600, "assistant", "I moved the creatine note to your list.", {"persona": "diablo"})
        said_at(NOON - 590, "assistant", "Done.", {"persona": "diablo"})
        out, loop = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertIn("creatine", out)

    def test_waits_after_a_turn_about_creatine(self):
        said_at(NOON - 600, "user", "Remind me where my creatine is", {"persona": "diablo"})
        out, loop = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertEqual(out, [None] * 8)
        self.assertIn("creatine came up in the conversation lately", loop.last["held"]["creatine"])

    def test_a_no_sets_one_real_reminder_and_every_answer_is_logged(self):
        loop = self.loop()
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=loop)
        card = proactive.pending_offer()
        with mock.patch("hub.duereminders.set_again", return_value=(41, "Reminder #41 set")) as again:
            line = checkins.answer(questions.choose(card, [1], "", "voice"), now=NOON + 6 * MINUTE, path=self.state)
        again.assert_called_once_with(checkins.LINES["creatine_reminder"], 30.0)
        self.assertEqual(line, "Then I shall remind you in half an hour.")
        self.said.clear()
        out, _ = self.ticks([NOON + (7 + i * 5) * MINUTE for i in range(12)], loop=loop)
        self.assertNotIn("creatine", out)
        self.assertEqual(self.said, [])
        self.assertEqual(json.loads(self.state.read_text())["creatine"]["reminder_id"], 41)
        checkins.creatine_done("reminder", NOON + 40 * MINUTE, path=self.state)
        self.assertEqual([(a["day"], a["answer"], a["reminder"]) for a in self.answers()],
                         [("2026-12-10", "no", False), ("2026-12-10", "yes", True)])
        self.assertEqual(self.answers()[-1]["source"], "reminder")

    def test_a_spoken_not_yet_with_minutes_sets_that_reminder(self):
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=self.loop())
        card = proactive.pending_offer()
        said = "Not yet, I am still making tea. Could you remind me again in 10 minutes?"
        self.assertEqual(checkins.reply_choice(card, said), 1)
        with mock.patch("hub.duereminders.set_again", return_value=(42, "Reminder #42 set")) as again:
            line = checkins.answer(questions.choose(card, [1], "", "voice"), now=NOON + 6 * MINUTE, path=self.state)
        again.assert_called_once_with(checkins.LINES["creatine_reminder"], 10)
        self.assertEqual(line, "Then I shall remind you in 10 minutes.")

    def test_a_line_with_its_own_subject_is_no_snooze(self):
        for said in ("Yes I took it, now remind me in ten minutes to stretch", "What's the weather in two hours?",
                     "Yes, in ten minutes", "Set a timer for ten minutes"):
            with self.subTest(said=said):
                self.assertIsNone(checkins.creatine_snooze({"id": "q"}, said))

    def test_done_before_the_desktop_is_up_counts_for_the_new_day(self):
        self.state.write_text(json.dumps({"creatine": {"day": "2026-12-09", "up_at": NOON - 86400, "asked_at": NOON - 86000}}))
        checkins.creatine_done("reminder", NOON, path=self.state)
        record = json.loads(self.state.read_text())["creatine"]
        self.assertEqual((record["day"], record["taken"]), ("2026-12-10", "reminder"))
        self.assertEqual(checkins.creatine_due(checkins.creatine_seen(record, True, NOON + 60), CFG, NOON + 600), checkins.TAKEN_WHY)

    def test_yesterdays_reminder_never_settles_today(self):
        self.state.write_text(json.dumps({"creatine": {"day": "2026-12-10", "up_at": NOON}}))
        checkins.creatine_done("reminder", NOON, path=self.state, due=NOON - 86400)
        self.assertNotIn("taken", json.loads(self.state.read_text())["creatine"])
        self.assertEqual(self.answers()[-1]["day"], "2026-12-09")

    def test_a_reminder_that_cannot_be_set_falls_back_to_asking_again(self):
        loop = self.loop()
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=loop)
        card = proactive.pending_offer()
        with mock.patch("hub.duereminders.set_again", return_value=(None, "not set: the store is down")):
            checkins.answer(questions.choose(card, [1], "", "voice"), now=NOON + 6 * MINUTE, path=self.state)
        self.said.clear()
        out, _ = self.ticks([NOON + (36 + i) * MINUTE for i in range(4)], loop=loop)
        self.assertEqual(out.count("creatine"), 1)
        self.assertEqual(self.said[0][1], checkins.LINES["creatine_again"])
        card = proactive.pending_offer()
        line = checkins.answer(questions.choose(card, [1], "", "voice"), now=NOON + 40 * MINUTE, path=self.state)
        self.assertEqual(line, checkins.LINES["creatine_no_again"])

    def test_creatine_in_todays_meal_log_settles_the_day(self):
        db.add_meal(at(2026, 12, 10, 8, 0), "matcha with creatine", 40, {"what": "matcha with creatine"}, "milim")
        out, loop = self.ticks([NOON + i * MINUTE for i in range(12)], loop=self.loop())
        self.assertEqual(out, [None] * 12)
        self.assertEqual(self.said, [])
        self.assertEqual(loop.last["creatine"], "he already told us he took it today")
        self.assertEqual([(a["answer"], a["source"]) for a in self.answers()], [("yes", "meal")])
        out, _ = self.ticks([NOON + 3600 + i * MINUTE for i in range(6)], loop=self.loop())
        self.assertEqual(len(self.answers()), 1)

    def test_yesterdays_creatine_meal_does_not_count(self):
        db.add_meal(at(2026, 12, 10, 4, 30), "matcha with creatine", 40, {}, "milim")
        out, _ = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertEqual(out.count("creatine"), 1)

    def test_a_yes_told_to_milim_settles_it_for_diablo(self):
        said_at(at(2026, 12, 10, 8, 0), "assistant", "Morning! Did you take your creatine yet?", {"persona": "milim"})
        said_at(at(2026, 12, 10, 8, 1), "user", "yes I took it", {"persona": "milim"})
        out, loop = self.ticks([NOON + i * MINUTE for i in range(12)], loop=self.loop())
        self.assertNotIn("creatine", out)
        self.assertEqual(self.said, [])
        self.assertEqual([(a["answer"], a["source"]) for a in self.answers()], [("yes", "said")])

    def test_telling_milim_in_passing_settles_it(self):
        said_at(at(2026, 12, 10, 8, 0), "user", "I drank matcha with creatine when I woke up", {"persona": "milim"})
        said_at(at(2026, 12, 10, 8, 1), "assistant", "Logged it!", {"persona": "milim"})
        out, _ = self.ticks([NOON + i * MINUTE for i in range(12)], loop=self.loop())
        self.assertNotIn("creatine", out)

    def test_a_yes_to_something_else_does_not_count(self):
        said_at(at(2026, 12, 10, 8, 0), "assistant", "Shall I start the build?", {"persona": "milim"})
        said_at(at(2026, 12, 10, 8, 1), "user", "yes I did", {"persona": "milim"})
        out, _ = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertEqual(out.count("creatine"), 1)

    def test_a_yes_to_a_shopping_question_does_not_count(self):
        said_at(at(2026, 12, 10, 8, 0), "assistant", "Your creatine runs out Friday, shall I add it to the list?",
                {"persona": "milim"})
        said_at(at(2026, 12, 10, 8, 1), "user", "yes", {"persona": "milim"})
        out, _ = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertEqual(out.count("creatine"), 1)

    def test_a_scheduled_prompt_is_not_his_word(self):
        said_at(at(2026, 12, 10, 8, 0), "user", "Check he took his creatine with breakfast", None, source="schedule")
        out, _ = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertEqual(out.count("creatine"), 1)

    def test_a_long_yes_to_milim_counts_even_with_diablo_talking_between(self):
        said_at(at(2026, 12, 10, 8, 0), "assistant", "Did you take your creatine?", {"persona": "milim"})
        said_at(at(2026, 12, 10, 8, 0) + 20, "assistant", "The build finished.", {"persona": "diablo"})
        said_at(at(2026, 12, 10, 8, 1), "user", "Yes, with my matcha", {"persona": "milim"})
        out, _ = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertNotIn("creatine", out)

    def test_he_tells_milim_while_the_ask_is_held(self):
        loop = self.loop()
        out, _ = self.ticks([NOON + i * MINUTE for i in range(6)], loop=loop, screen="locked")
        self.assertNotIn("creatine", out)
        said_at(NOON + 5 * MINUTE + 50, "user", "I took my creatine", {"persona": "milim"}, source="telegram")
        out, _ = self.ticks([NOON + 100 * MINUTE + i * MINUTE for i in range(4)], loop=loop)
        self.assertNotIn("creatine", out)
        self.assertEqual([(a["answer"], a["source"]) for a in self.answers()], [("yes", "said")])

    def test_nothing_logged_or_said_still_asks(self):
        db.add_meal(at(2026, 12, 10, 8, 0), "oatmeal", 300, {}, "app")
        said_at(at(2026, 12, 10, 8, 1), "user", "I haven't taken my creatine yet", {"persona": "milim"})
        out, _ = self.ticks([NOON + i * MINUTE for i in range(8)], loop=self.loop())
        self.assertEqual(out.count("creatine"), 1)
        self.assertEqual(self.said, [("say", checkins.LINES["creatine"], personas.DIABLO)])
        self.assertFalse(self.log.exists())

    def test_telling_milim_after_a_no_skips_the_reminder(self):
        loop = self.loop()
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=loop)
        card = proactive.pending_offer()
        checkins.answer(questions.choose(card, [1], "", "voice"), now=NOON + 6 * MINUTE, path=self.state)
        said_at(NOON + 10 * MINUTE, "user", "Milim, I took my creatine now", {"persona": "milim"})
        self.said.clear()
        out, loop = self.ticks([NOON + (101 + i) * MINUTE for i in range(6)], loop=loop)
        self.assertNotIn("creatine", out)
        self.assertEqual(loop.last["creatine"], checkins.TAKEN_WHY)
        self.assertEqual([(a["answer"], a.get("source")) for a in self.answers()], [("no", None), ("yes", "said")])

    def test_a_bad_log_line_is_skipped(self):
        self.log.write_text('{"at": "x"}\n[1]\nnot json\n' + json.dumps({"day": "2026-12-10", "at": NOON, "answer": "yes"}) + "\n")
        self.assertEqual([a["answer"] for a in checkins.creatine_log(now=NOON + 60)], ["yes"])

    def test_a_no_after_five_counts_for_the_day_it_was_asked(self):
        settings.set_setting("checkins.creatine_buffer_min", "0")
        loop = self.loop()
        start = at(2026, 12, 11, 4, 54)
        self.ticks([start + i * MINUTE for i in range(3)], loop=loop)
        self.assertIsNotNone(proactive.pending_offer())
        self.ticks([at(2026, 12, 11, 5, 1)], loop=loop)
        card = proactive.pending_offer()
        checkins.answer(questions.choose(card, [1], "", "voice"), now=at(2026, 12, 11, 5, 2), path=self.state)
        self.assertEqual(self.answers()[-1]["day"], "2026-12-10")
        self.said.clear()
        out, _ = self.ticks([at(2026, 12, 11, 12, 0) + i * MINUTE for i in range(3)], loop=loop)
        self.assertEqual(self.said[0][1], checkins.LINES["creatine"])

    def test_a_withdrawn_ask_is_logged_and_not_repeated(self):
        loop = self.loop()
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=loop)
        self.assertIsNotNone(proactive.withdraw())
        out, _ = self.ticks([NOON + (10 + i * 10) * MINUTE for i in range(6)], loop=loop)
        self.assertNotIn("creatine", out)
        self.assertEqual([a["answer"] for a in self.answers()], ["withdrawn"])

    def test_an_expired_ask_is_logged_as_unanswered(self):
        loop = self.loop()
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=loop)
        questions.sweep(now=NOON + 86400)
        out, _ = self.ticks([NOON + (10 + i * 10) * MINUTE for i in range(6)], loop=loop)
        self.assertNotIn("creatine", out)
        self.assertEqual([a["answer"] for a in self.answers()], ["unanswered"])

    def test_a_yes_is_acknowledged_and_logged(self):
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=self.loop())
        card = proactive.pending_offer()
        line = checkins.answer(questions.choose(card, [0], "", "voice"), now=NOON + 6 * MINUTE, path=self.state)
        self.assertEqual(line, checkins.LINES["creatine_yes"])
        self.assertEqual([a["answer"] for a in self.answers()], ["yes"])


if __name__ == "__main__":
    unittest.main()
