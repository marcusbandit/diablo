import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, parts, personas, questions, settings
from hub.parts.desktop import checkins, proactive
from hub.parts.practice import coach, daily, practice, records
from hub.parts.practice import store as practicestore
from hub.parts.reminders import conditions, duereminders

from tests.test_checkins import CFG, ClockBase, said_at
from tests.test_creatine import MINUTE, NOON, at

HOUR = 3600
AFTERNOON = at(2026, 12, 10, 15, 0)
TODAY = "2026-12-10"
OURS = ("Practise your Japanese.", "Time for your Japanese practice.", "Do your Japanese practice session")


def session(ended, right=4, missed=1, left_open=False):
    """A practice session that was finished."""
    number = practicestore.coach_open("diablo", {}, ended - 600)
    practicestore.coach_save(number, "diablo", {"status": "ended", "right": right, "missed": missed, "left_open": left_open}, ended=ended)


class WordsCase(unittest.TestCase):
    def test_lines_that_say_he_practised(self):
        for text in ("I practised my Japanese", "I practiced Japanese this morning", "Yes, I did my Japanese practice", "Just finished my Japanese session",
                     "I've already done my Japanese today", "done with Japanese for today", "My Japanese is done", "Japanese practice done",
                     "I studied some kanji on the train", "I did my Japanese practice at university today", "I practised Japanese today since I had time", "I did my Japanese, what is next", "jeg har øvet japansk", "Okay, I finished my Japanese practice."):
            self.assertTrue(daily.says_so(text), text)

    def test_lines_that_do_not(self):
        for text in ("Did I practise Japanese today?", "I haven't practised my Japanese yet", "I will do my Japanese later", "I practised Japanese yesterday",
                     "Remind me to practise Japanese", "Let's practise Japanese", "I finished a Japanese film", "She practised Japanese", "I did not do my Japanese",
                     "I need to get my Japanese done", "I practise Japanese every day", "I had Japanese food", "I almost finished my Japanese practice",
                     "start Japanese practice", "my practice is done", "I did a Japanese dish for dinner", "when I have done my Japanese I will eat", "",
                     "I studied Japanese in high school", "I've been studying Japanese since 2020", "I practised Japanese on Monday", "I have studied Japanese before",
                     "I studied Japanese at university", "I studied Japanese as a kid", "I practised Japanese yesterday, today I rest"):
            self.assertFalse(daily.says_so(text), text)

    def test_what_counts_as_asking_him(self):
        for text in ("Did you do your Japanese practice today?", "Morning! Have you practised yet?", "Have you done your Japanese today, sir?",
                     "Did you get to practise today?", "Did you finish your Japanese session?", "Did you manage to study some kanji today?",
                     "Good evening, sir. It's Thursday. Have you practised yet?", "Yesterday went well. Did you practise your Japanese today?"):
            self.assertTrue(daily.asked(text), text)
        for text in ("Shall we practise some Japanese?", "Your Japanese went well.", "Did you practise Japanese yesterday?", "Did you eat?",
                     "Did you see the Japanese film?", "Did you have Japanese food?", "Did you practise the piano?", "Have you finished the Japanese book?"):
            self.assertFalse(daily.asked(text), text)

    def test_a_yes_to_the_question(self):
        for text in ("yes", "Yeah, on the train", "I did", "already done", "Yes, just now", "yes sir", "Yes I did, thanks", "yeah, this morning",
                     "I have", "I've practised already", "Yes, I finished it earlier", "Yes, I did ten minutes"):
            self.assertTrue(daily.agrees(text), text)
        for text in ("no", "not yet", "yes, but I will do it later", "yes?", "okay", "Yes, remind me in an hour", "Sure, start it", "sure",
                     "yes, let's start", "Yeah, ask me again in ten minutes", "yes, do it now", "yes, give me ten minutes", "yes, I'm about to", "yeah, go ahead",
                     "I have to eat first", "yes, on it", "yes, after dinner", "yes, at once", "I have ten minutes"):
            self.assertFalse(daily.agrees(text), text)

    def test_the_card_takes_a_yes_only_for_what_is_done(self):
        card = {"id": "q", "action": {"checkin": "practice"}}
        for text in ("yes", "Yes I did", "already done", "yes, I practised already", "I have", "Finished", "I just finished", "I practised", "I finished my practice",
                     "Just practised, thanks"):
            self.assertEqual(checkins.reply_choice(card, text), 0, text)
        for text in ("no", "not yet", "No, I haven't", "not yet, remind me in ten minutes"):
            self.assertEqual(checkins.reply_choice(card, text), 1, text)
        for text in ("okay, I will", "sure", "yes, I will do it now", "what is the weather", "have I?", "finished?", "I will have finished soon",
                     "almost finished", "when I have finished", "start practice", "I practised yesterday", "practise"):
            self.assertNotEqual(checkins.reply_choice(card, text), 0, text)
        self.assertEqual(checkins.persona_of(card), personas.DIABLO)

    def test_reminders_that_ask_for_practice_and_nothing_else(self):
        for text in (*OURS, "Let's start the day with a short round of Japanese practice.", "Practise Japanese at 14:00", "Practise kana with your Japanese cards",
                     "Practise Japanese with Diablo", "Practise Japanese at lunch", "Practise Japanese again at nine", "Practise Japanese with Anki"):
            self.assertTrue(daily.asks_for_it(text), text)
        for text in ("Buy the Japanese study book", "Take your creatine", "Email the Japanese teacher about the study plan", "Japanese exam",
                     "Japanese session with Alex at the library", "Japanese study group", "Japanese practice in room 3", "Study Japanese at the cafe"):
            self.assertFalse(daily.asks_for_it(text), text)


class DayBase(ClockBase):
    def setUp(self):
        super().setUp()
        settings.set_setting("checkins.meal", "off")
        settings.set_setting("checkins.creatine", "off")
        settings.set_setting("checkins.practice", "on")
        for module in (daily, practice):
            patch = mock.patch.object(module, "time", checkins.time)
            patch.start()
            self.addCleanup(patch.stop)

    def record(self):
        return json.loads(self.state.read_text())["practice"]

    def reply(self, pick, now, made=(7, "Reminder #7 set")):
        card = proactive.pending_offer()
        self.now = now
        with mock.patch("hub.parts.reminders.duereminders.set_again", return_value=made) as again:
            return checkins.answer(questions.choose(card, [pick], "", "voice"), now=now, path=self.state), again


class TickCase(DayBase):
    def test_the_day_is_the_creatines(self):
        for moment in (at(2026, 12, 10, 3, 59), at(2026, 12, 10, 4, 0), at(2026, 12, 11, 1, 30), at(2026, 7, 1, 3, 59), at(2026, 7, 1, 4, 0)):
            self.assertEqual(daily.day(moment), checkins.creatine_day(moment))
            self.assertEqual(daily.day_start(moment), checkins.creatine_day_start(moment))

    def test_nothing_is_ticked_without_a_sign(self):
        said_at(NOON, "assistant", "He practised Japanese today.", {"persona": "diablo"})
        said_at(NOON + 1, "user", "start Japanese practice", {"persona": "diablo"})
        self.assertIsNone(daily.done(NOON + 5))
        self.assertIn("not done yet", daily.told(NOON + 5))
        self.assertEqual(daily.log(), [])

    def test_a_finished_session_ticks_the_day(self):
        session(NOON)
        self.assertEqual(daily.done(NOON + 5), "session")
        self.assertIn("finished a session at 12:00", daily.told(NOON + 5))
        self.assertEqual(daily.log(), [{"day": TODAY, "source": "session", "at": NOON + 5}])

    def test_a_session_before_four_was_yesterdays(self):
        session(at(2026, 12, 10, 3, 50))
        self.assertIsNone(daily.done(NOON))
        self.assertEqual(daily.done(at(2026, 12, 10, 3, 55)), "session")
        self.assertEqual(daily.log()[0]["day"], "2026-12-09")

    def test_a_session_with_no_answer_or_left_open_is_not_finished(self):
        session(NOON, right=0, missed=0)
        session(NOON + 60, right=2, missed=0, left_open=True)
        self.assertIsNone(daily.done(NOON + 120))
        session(NOON + 180, right=4, missed=1, left_open=True)
        self.assertEqual(daily.done(NOON + 200), "session")

    def test_a_real_session_he_ends_himself(self):
        self.now = NOON
        practice.start("diablo", NOON)
        self.assertTrue(daily.going())
        _, state = practice._open()
        state["right"] = 1
        practicestore.coach_save(practice._open()[0], "diablo", state)
        practice.stop(NOON + 60)
        self.assertFalse(daily.going())
        self.assertEqual(daily.done(NOON + 61), "session")

    def test_a_real_session_that_closes_by_itself(self):
        practice.start("diablo", NOON)
        _, state = practice._open()
        state["right"] = 1
        practicestore.coach_save(practice._open()[0], "diablo", state)
        self.assertTrue(practice.tidy(NOON + practice.PAUSE_END_S + 60))
        self.assertIsNone(daily.done(NOON + practice.PAUSE_END_S + 61))

    def test_his_word_ticks_it_and_so_does_a_yes_to_either_persona(self):
        said_at(NOON, "user", "I did my Japanese practice", {"persona": "milim"})
        self.assertEqual(daily.done(NOON + 5), "said")
        self.assertIn("he said so himself", daily.told(NOON + 5))
        tomorrow = NOON + 86400
        self.assertIsNone(daily.done(tomorrow))
        said_at(tomorrow, "assistant", "Did you do your Japanese practice today?", {"persona": "milim"})
        said_at(tomorrow + 1, "assistant", "The build finished.", {"persona": "diablo"})
        said_at(tomorrow + 2, "user", "yes, on the train", {"persona": "milim"})
        self.assertEqual(daily.done(tomorrow + 5), "said")

    def test_a_scheduled_prompt_is_not_his_word(self):
        said_at(NOON, "user", "I practised my Japanese", None, source="schedule")
        self.assertIsNone(daily.done(NOON + 5))

    def test_reading_from_a_tool_keeps_nothing(self):
        session(NOON)
        self.assertEqual(daily.done(NOON + 5, keep=False), "session")
        self.assertEqual(daily.log(), [])

    def test_the_brains_read_it_with_the_status(self):
        self.assertIn("Practice today: not done yet", coach.tool({"action": "status"}, now=NOON))
        session(NOON)
        self.assertIn("Practice today: done", coach.tool({"action": "status"}, now=NOON + 5))
        self.assertIn("status tells if today's is done", parts.PARTS and
                      next(part for part in parts.PARTS if part.id == "practice").load(".charter:CHARTER")[0].text)

    def test_his_day_holds_both_ways(self):
        session(NOON)
        daily.tick("card", NOON + 60)
        self.assertEqual([row["what"] for row in records.since(NOON - HOUR, NOON + HOUR)],
                         ["finished a practice session, Japanese", "said that he had practised Japanese today"])


class AskCase(DayBase):
    def asks(self, start, count=4, step=MINUTE, loop=None, **more):
        return self.ticks([start + i * step for i in range(count)], loop=loop or self.loop(), **more)[0]

    def test_his_own_reminders_come_first(self):
        loop = self.loop()
        self.assertEqual(self.asks(NOON, 6, loop=loop), [None] * 6)
        self.assertEqual(loop.last["practice"], "his own reminders come first")
        self.assertEqual(self.asks(AFTERNOON, loop=loop).count("practice"), 1)
        self.assertEqual(self.said, [("say", checkins.LINES["practice"], personas.DIABLO)])
        self.assertEqual(proactive.pending_offer()["action"]["checkin"], "practice")

    def test_every_not_yet_is_asked_again_until_it_is_ticked(self):
        loop, now = self.loop(), AFTERNOON
        self.asks(now, loop=loop)
        for _ in range(3):
            now += 5 * MINUTE
            line, again = self.reply(1, now)
            self.assertEqual(line, "Very well. I will remind you in half an hour.")
            again.assert_called_once_with(checkins.LINES["practice_reminder"], 30.0)
            self.assertNotIn("practice", self.asks(now + MINUTE, 8, 10 * MINUTE, loop))
            now += 90 * MINUTE
            self.said.clear()
            self.assertEqual(self.asks(now, loop=loop).count("practice"), 1)
            self.assertEqual(self.said[0][1], checkins.LINES["practice_again"])
        line, _ = self.reply(0, now + 5 * MINUTE)
        self.assertEqual((line, daily.log()[0]["source"]), (checkins.LINES["practice_yes"], "card"))
        self.assertNotIn("practice", self.asks(now + 10 * MINUTE, 12, 10 * MINUTE, loop))

    def test_the_minutes_he_names(self):
        self.asks(AFTERNOON)
        self.assertEqual(checkins.reply_choice(proactive.pending_offer(), "not yet, remind me in ten minutes"), 1)
        line, again = self.reply(1, AFTERNOON + 5 * MINUTE)
        again.assert_called_once_with(checkins.LINES["practice_reminder"], 10)
        self.assertEqual(line, "Very well. I will remind you in 10 minutes.")
        self.assertEqual(self.record()["remind_at"], AFTERNOON + (5 + 10 + 60) * MINUTE)

    def test_a_reminder_that_could_not_be_set_is_asked_by_the_check_in(self):
        loop = self.loop()
        self.asks(AFTERNOON, loop=loop)
        self.reply(1, AFTERNOON + 5 * MINUTE, (None, "not set: the store is down"))
        self.assertEqual(self.asks(AFTERNOON + 35 * MINUTE, loop=loop).count("practice"), 1)

    def test_an_ask_he_left_unanswered_comes_again(self):
        loop = self.loop()
        self.asks(AFTERNOON, loop=loop)
        self.assertIsNotNone(proactive.withdraw())
        self.assertNotIn("practice", self.asks(AFTERNOON + 10 * MINUTE, 5, 10 * MINUTE, loop))
        self.assertEqual(self.asks(AFTERNOON + 75 * MINUTE, loop=loop).count("practice"), 1)

    def test_no_ask_once_he_practised(self):
        session(NOON)
        loop = self.loop()
        self.assertNotIn("practice", self.asks(AFTERNOON, 10, loop=loop))
        self.assertEqual(loop.last["practice"], checkins.PRACTISED_WHY)
        self.assertEqual(self.said, [])

    def test_practising_takes_the_open_card_back(self):
        loop = self.loop()
        self.asks(AFTERNOON, loop=loop)
        card = proactive.pending_offer()
        session(AFTERNOON + 4 * MINUTE)
        self.asks(AFTERNOON + 4 * MINUTE, loop=loop)
        self.assertEqual(questions.get(card["id"])["state"], "cancelled")
        self.assertEqual(self.record()["taken"], "session")

    def test_no_ask_while_he_is_practising(self):
        self.now = AFTERNOON
        practice.start("diablo", AFTERNOON)
        loop = self.loop()
        self.assertNotIn("practice", self.asks(AFTERNOON, loop=loop))
        self.assertEqual(loop.last["practice"], "he is practising")

    def test_away_asleep_and_switched_off(self):
        settings.set_setting("proactive.night", "21:00-09:00")
        loop = self.loop()
        self.assertNotIn("practice", self.asks(AFTERNOON, 5, loop=loop, screen="locked"))
        self.assertIn("the screen is locked", loop.last["held"]["practice"])
        self.assertNotIn("practice", self.asks(at(2026, 12, 10, 23, 30), 5, loop=loop))
        self.assertIn("it is night", loop.last["held"]["practice"])
        settings.set_setting("checkins.practice", "off")
        self.assertNotIn("practice", self.asks(AFTERNOON + 86400, 5, loop=self.loop()))

    def test_the_next_day_starts_over(self):
        loop = self.loop()
        self.asks(AFTERNOON, loop=loop)
        self.reply(1, AFTERNOON + 5 * MINUTE)
        self.assertEqual(checkins.practice_due(checkins.creatine_seen(self.record(), True, NOON + 86400), CFG, NOON + 86400), "his own reminders come first")

    def test_a_yes_after_four_is_for_the_day_he_was_asked_on(self):
        self.asks(at(2026, 12, 11, 3, 57), 2)
        self.reply(0, at(2026, 12, 11, 4, 1))
        self.assertEqual([row["day"] for row in daily.log()], [TODAY])
        self.assertIsNone(daily.done(at(2026, 12, 11, 4, 6)))

    def test_a_hub_without_practice_never_asks(self):
        with mock.patch.object(parts, "PARTS", tuple(part for part in parts.PARTS if part.id != "practice")):
            self.assertNotIn("practice", self.asks(AFTERNOON))


class ReminderCase(DayBase):
    def test_his_reminders_stay_until_the_day_is_ticked(self):
        for text in OURS:
            self.assertEqual(parts.ask("already done", text, NOON) or "", "")
        session(at(2026, 12, 10, 5, 0))
        for text in OURS:
            self.assertEqual(parts.ask("already done", text, at(2026, 12, 10, 14, 0)), daily.WHY)
        self.assertFalse(parts.ask("already done", "Buy the Japanese study book", NOON))
        self.assertFalse(parts.ask("already done", OURS[0], NOON + 86400))

    def test_done_on_one_ticks_the_day_it_came_due(self):
        duereminders.settle_practice("Order the Japanese study book", NOON, NOON)
        self.assertEqual(daily.log(), [])
        duereminders.settle_practice(OURS[0], at(2026, 12, 11, 4, 10), at(2026, 12, 11, 3, 55))
        self.assertEqual([(row["day"], row["source"]) for row in daily.log()], [(TODAY, "reminder")])

    def test_one_that_is_up_goes_once_he_practised(self):
        found = {"client_id": "remind-task-1-2-3", "text": OURS[1], "state": "waiting", "question": "q1", "at": NOON}
        with mock.patch.object(duereminders, "open_ones", return_value=[found]), mock.patch.object(duereminders, "close") as close:
            loop = duereminders.Loop()
            loop.drop_practised(NOON)
            close.assert_not_called()
            session(NOON + 60)
            loop.drop_practised(NOON + 120)
        self.assertEqual(close.call_args.args[:3], (found, "done", daily.WHY))

    def test_a_second_round_he_set_outlives_the_first(self):
        found = {"client_id": "remind-task-1-2-3", "text": OURS[1], "state": "waiting", "question": "q1", "at": NOON, "purposed": True}
        session(NOON - 7200)
        with mock.patch.object(duereminders, "open_ones", return_value=[found]), mock.patch.object(duereminders, "close") as close:
            loop = duereminders.Loop()
            loop.drop_practised(NOON + 60)
            close.assert_not_called()
            session(NOON + 600)
            loop.drop_practised(NOON + 660)
        self.assertEqual(close.call_args.args[:3], (found, "done", daily.WHY))

    def test_a_purposed_one_goes_by_any_tick_after_it_came_due(self):
        self.assertEqual(daily.needless(OURS[0], NOON, NOON - 60), "")
        daily.tick("card", NOON - 30)
        self.assertEqual(daily.needless(OURS[0], NOON, NOON - 60), daily.WHY)
        self.assertEqual(daily.needless(OURS[0], NOON, NOON - 10), "")

    def test_without_a_judgement_the_first_round_still_leaves_the_second(self):
        found = {"client_id": "x", "text": OURS[1], "due": NOON, "conditions": {"awake": True, "done": True, "home": False, "late": "auto"}, "purposed": True}
        session(NOON - 3 * 3600)
        with mock.patch.object(conditions, "he_said_so", return_value=False):
            self.assertEqual(conditions.done_already(found, NOON), "")
            self.assertEqual(conditions.done_already(dict(found, purposed=False), NOON), daily.WHY)
            session(NOON - 1200)
            self.assertEqual(conditions.done_already(found, NOON), daily.WHY)

    def test_one_that_comes_due_is_judged_when_its_purpose_is_known(self):
        session(NOON - 7200)
        self.now = NOON
        for purposed in (False, True):
            told = mock.Mock(kind="reminder", client_id=f"reminder-7-{int(NOON)}", text=OURS[1], passed=False, mirror=True, again=False, conditions=None, home_only=False)
            with mock.patch.object(duereminders.judging, "reads", return_value=purposed), mock.patch.object(duereminders, "parse_client", return_value=(7, NOON)), \
                    mock.patch.object(duereminders, "entry", return_value=None), mock.patch.object(duereminders, "arrive", return_value=None) as arrive, \
                    mock.patch.object(duereminders.time, "time", return_value=NOON):
                out = asyncio.run(duereminders.notice(told))
            self.assertEqual((out, arrive.called), (None, True) if purposed else ({"skipped": daily.WHY}, False))


if __name__ == "__main__":
    unittest.main()
