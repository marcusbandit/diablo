import datetime as dt
import json
import random
import sys
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import checkins, personas, proactive, questions, settings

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


class CreatineLoopCase(LoopBase):
    def setUp(self):
        super().setUp()
        settings.set_setting("checkins.meal", "off")
        settings.set_setting("checkins.creatine", "on")
        self.log = Path(self.tmp.name) / "creatine.jsonl"
        patch = mock.patch.object(checkins, "CREATINE_LOG", self.log)
        patch.start()
        self.addCleanup(patch.stop)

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

    def test_a_no_brings_one_reminder_and_every_answer_is_logged(self):
        loop = self.loop()
        self.ticks([NOON + i * MINUTE for i in range(6)], loop=loop)
        card = proactive.pending_offer()
        line = checkins.answer(questions.choose(card, [1], "", "voice"), now=NOON + 6 * MINUTE, path=self.state)
        self.assertEqual(line, "Then I shall remind you in half an hour.")
        self.said.clear()
        out, _ = self.ticks([NOON + (7 + i) * MINUTE for i in range(28)], loop=loop)
        self.assertEqual(self.said, [])
        out, _ = self.ticks([NOON + (36 + i) * MINUTE for i in range(4)], loop=loop)
        self.assertEqual(out.count("creatine"), 1)
        self.assertEqual(self.said[0][1], checkins.LINES["creatine_again"])
        card = proactive.pending_offer()
        line = checkins.answer(questions.choose(card, [1], "", "voice"), now=NOON + 40 * MINUTE, path=self.state)
        self.assertEqual(line, checkins.LINES["creatine_no_again"])
        out, _ = self.ticks([NOON + (41 + i * 10) * MINUTE for i in range(12)], loop=loop)
        self.assertNotIn("creatine", out)
        self.assertEqual([(a["day"], a["answer"], a["reminder"]) for a in self.answers()],
                         [("2026-12-10", "no", False), ("2026-12-10", "no", True)])
        self.assertEqual(len(checkins.creatine_log(now=NOON + 3600)), 2)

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
        questions.cancel(question_id=proactive.pending_offer()["id"])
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
