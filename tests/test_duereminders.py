import asyncio
import datetime as dt
import importlib.util
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anyio.from_thread import start_blocking_portal
from fastapi.testclient import TestClient

from hub import brains, db, deskbox, devices, duty, events, questions, server, settings, snooze
from hub.parts.desktop import onscreen, proactive
from hub.parts.reminders import duereminders, ledger
from hub.parts.desktop import screentools
from hub.parts.phone import phone
from hub.parts.reminders import reminders

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
NOON = float(int(time.time()))
DAY = dt.datetime(2026, 12, 7, 14, 0).timestamp()
NIGHT = dt.datetime(2026, 12, 8, 2, 0).timestamp()
CLIENT = f"remind-task-31-{int(NOON)}-{int(NOON)}"
SAID = "A word, as promised. Stretch your legs."


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.state = Path(self.tmp.name) / "due.json"
        self.published = []
        self.row = {"text": "Stretch your legs.", "kind": "remind"}
        self.keys = []
        for patch in (mock.patch.object(ledger, "STATE", self.state),
                      mock.patch.object(events, "publish", side_effect=self.published.append),
                      mock.patch.object(duereminders, "own_row", side_effect=lambda found: self.row),
                      mock.patch.object(duereminders, "own_rows", side_effect=lambda: {31: self.row})):
            patch.start()
            self.addCleanup(patch.stop)
        settings.set_setting("proactive.night", "off")
        self.said = []
        self.moves = 0
        self.ears = "asleep"
        self.ears_age = 3
        self.screen = "unlocked"
        self.guests = False
        self.still = False
        self.refuse = None
        self.desk_extra = {}

    def desk(self, args, timeout=0, persona=None, key=None):
        if args[0] == "probe":
            if not self.still:
                self.moves += 1
            return {"cursor": f"{self.moves}, 0", "window": "w", "fullscreen": False, "call": None,
                    "dictating": False, "sound": [], **self.desk_extra}
        if self.refuse:
            return {"ok": False, "why": self.refuse}
        self.said.append((args[0], args[1], persona))
        self.keys.append(key)
        return {"ok": True}

    def arrive(self, client=CLIENT, at=NOON):
        return duereminders.arrive(client, SAID, now=at)

    def ticks(self, times, loop=None):
        loop = loop or duereminders.Loop(path=self.state)
        out = []
        with mock.patch.object(deskbox, "call", side_effect=self.desk), \
                mock.patch("hub.lockguard.screen", side_effect=lambda: self.screen), \
                mock.patch("hub.selfrestart.ears_view", side_effect=lambda: {"state": self.ears, "age": self.ears_age}), \
                mock.patch("hub.character.guests", side_effect=lambda: self.guests), \
                mock.patch.object(duereminders, "last_spoken_s", return_value=None):
            for at in times:
                out.append(loop.tick(at))
        return out, loop

    def entry(self, client=CLIENT):
        return duereminders.entry(client, self.state)

    def cards(self, kind="card"):
        return [e for e in self.published if e.get("kind") == "screen" and kind in e]


class ParseCase(unittest.TestCase):
    def test_minutes_in_his_words(self):
        cases = {"in ten minutes": 10, "remind me again in 10 minutes": 10, "give me twenty five minutes": 25,
                 "in half an hour": 30, "an hour": 60, "in 2 hours": 120, "a couple of minutes": 2,
                 "a quarter of an hour": 15, "an hour and a half": 90, "five more minutes": 5, "done": None,
                 "snooze": None}
        for text, minutes in cases.items():
            with self.subTest(text=text):
                self.assertEqual(snooze.snooze_minutes(text), minutes)

    def test_replies(self):
        S, D, X = snooze.SNOOZE, snooze.DONE, snooze.DISMISS
        cases = {"done": (D, None), "I did it": (D, None), "yes, already done": (D, None), "snooze": (S, None),
                 "not yet": (S, None), "later": (S, None), "in ten minutes": (S, 10),
                 "Not yet, I am still making tea. Could you remind me again in 10 minutes?": (S, 10),
                 "Diablo, snooze it for half an hour": (S, 30), "I took it ten minutes ago": (None, None), "got it": (X, None), "thanks": (X, None),
                 "never mind": (X, None), "what is the weather like tomorrow in the city": (None, None),
                 "the pasta takes ten minutes to cook and then we eat": (None, None), "": (None, None),
                 "did I already do it?": (None, None), "stop the music": (None, None), "skip this song": (None, None),
                 "got any new mail": (None, None), "Remind me to water the plants in two hours": (None, None),
                 "stop the music and remind me again in ten minutes": (None, None), "cancel that reminder": (X, None),
                 "Can you remind me again in an hour and a half?": (S, 90), "what is on in two hours": (None, None),
                 "remind me later please": (S, None), "thank you": (X, None), "again?": (None, None),
                 "not yet I am still cooking remind me again in ten minutes": (S, 10)}
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(snooze.reply_choice(text), expected)

    def test_only_the_reminder_services_client_ids_count(self):
        self.assertEqual(duereminders.parse_client(CLIENT), (31, int(NOON)))
        self.assertEqual(duereminders.parse_client(f"{CLIENT}-now"), (31, int(NOON)))
        for other in ("remind-7", "task-31-1-1", "notify-abc", None, ""):
            self.assertIsNone(duereminders.parse_client(other))


class NextTimeCase(Base):
    EVENING = dt.datetime(2026, 12, 14, 23, 30, tzinfo=duereminders.ZONE).timestamp()
    CLOSED = SAID + "\n\nI shall remind you again tomorrow."

    def words(self, later, said=CLOSED):
        return duereminders.words({"reminder": 31, "at": self.EVENING, "said": said}, self.EVENING + later)

    def test_the_same_day_keeps_the_line_as_it_came(self):
        self.row["next_words"] = "later today"
        self.assertEqual(self.words(20 * 60), self.CLOSED)

    def test_after_midnight_the_line_is_worded_again(self):
        self.row["next_words"] = "tonight"
        self.assertEqual(self.words(40 * 60), SAID + "\n\nI shall remind you again tonight.")

    def test_after_midnight_with_no_known_next_time_the_line_goes(self):
        self.assertEqual(self.words(40 * 60), SAID)

    def test_a_single_reminder_is_never_touched(self):
        self.row["next_words"] = "tonight"
        self.assertEqual(self.words(40 * 60, SAID), SAID)

    def test_the_desk_and_the_phone_get_the_line_of_the_day_they_hear_it(self):
        self.row["next_words"] = "tonight"
        sent = []

        async def send(command):
            sent.append(command["text"])
            return {"state": "done"}

        duereminders.arrive(CLIENT, self.CLOSED, now=self.EVENING)
        found = self.entry()
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            self.assertTrue(duereminders.Loop(path=self.state).speak(found, self.EVENING + 3600))
        asyncio.run(duereminders.ping(found, send, self.state, self.EVENING + 3600))
        self.assertEqual(self.said[0][1], SAID + "\n\nI shall remind you again tonight.")
        self.assertEqual(sent, [SAID + " I shall remind you again tonight."])


class DeskCase(Base):
    def test_due_at_the_desk_is_shown_and_said_once(self):
        self.arrive()
        out, _ = self.ticks([NOON + i * 10 for i in range(6)])
        self.assertEqual([x for x in out if x], [CLIENT])
        self.assertEqual(self.said, [("say", SAID, "diablo")])
        card = self.cards()[0]["card"]
        self.assertEqual((card["kind"], card["lines"]), ("reminder", ["Stretch your legs."]))
        self.assertGreaterEqual(card["ttl"], 3600)
        found = self.entry()
        self.assertEqual(found["state"], "spoken")
        self.assertTrue(found["shown_at"] and found["spoken_at"])
        self.assertEqual(questions.get(found["question"])["state"], "pending")

    def test_away_from_the_desk_is_left_to_the_phone(self):
        self.arrive()
        self.ears = "off"
        out, _ = self.ticks([NOON + i * 30 for i in range(10)])
        self.assertEqual(self.said, [])
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.entry()["state"], "away")
        self.ears = "asleep"
        self.ticks([NOON + 400 + i * 10 for i in range(4)])
        self.assertEqual(self.said, [])

    def test_a_still_pointer_with_no_talk_counts_as_away(self):
        self.arrive()
        self.still = True
        _, loop = self.ticks([NOON + i * 20 for i in range(60)])
        self.assertEqual(self.said, [])
        self.assertEqual(self.entry()["state"], "away")

    def test_one_dropout_of_the_ears_after_typing_gives_nothing_up(self):
        self.arrive()
        self.still = True
        _, loop = self.ticks([NOON + i * 20 for i in range(12)])
        self.ears = "off"
        self.ticks([NOON + 250], loop=loop)
        self.assertEqual(self.entry()["state"], "waiting")

    def test_typing_with_a_still_pointer_is_said_on_the_next_touch(self):
        self.arrive()
        self.still = True
        _, loop = self.ticks([NOON + i * 20 for i in range(20)])
        self.assertEqual(self.entry()["state"], "waiting")
        self.still = False
        self.ticks([NOON + 400, NOON + 420], loop=loop)
        self.assertEqual(len(self.said), 1)

    def test_a_locked_screen_is_away(self):
        self.arrive()
        self.screen = "locked"
        self.ticks([NOON + i * 30 for i in range(8)])
        self.assertEqual((self.said, self.entry()["state"]), ([], "away"))

    def test_mid_conversation_it_waits_for_the_gap_then_speaks(self):
        self.arrive()
        self.ears = "thinking"
        self.ticks([NOON + i * 10 for i in range(30)])
        self.assertEqual(self.said, [])
        self.assertEqual(len(self.cards()), 1)
        self.assertIn("the ears are thinking", self.entry()["why"])
        self.ears = "asleep"
        self.refuse = "busy (speaking)"
        self.ticks([NOON + 300 + i * 10 for i in range(3)])
        self.assertEqual(self.said, [])
        self.assertIn("busy (speaking)", self.entry()["why"])
        self.refuse = None
        out, _ = self.ticks([NOON + 400 + i * 10 for i in range(3)])
        self.assertEqual(self.said, [("say", SAID, "diablo")])
        self.assertEqual(len(self.cards()), 1)

    def test_nudge_limits_do_not_hold_his_own_reminder(self):
        db.add_message("voice", "user", "what is on today", {"section": "diablo"})
        self.desk_extra = {"fullscreen": True}
        self.arrive()
        self.ticks([NOON + i * 10 for i in range(3)])
        self.assertEqual(len(self.said), 1)

    def test_guests_hold_the_card_and_the_line(self):
        self.arrive()
        self.guests = True
        self.ticks([NOON + i * 10 for i in range(5)])
        self.assertEqual((self.said, self.cards()), ([], []))
        self.assertEqual(self.entry()["why"], "guests are over")
        self.guests = False
        self.ticks([NOON + 60 + i * 10 for i in range(4)])
        self.assertEqual(len(self.said), 1)

    def test_answered_on_the_phone_before_it_was_said(self):
        found = self.arrive()
        self.ears = "thinking"
        self.ticks([NOON, NOON + 10])
        questions.choose(questions.get(found["question"]), [0], "", "phone")
        self.ears = "asleep"
        self.ticks([NOON + 30, NOON + 40])
        self.assertEqual(self.said, [])
        self.assertEqual(self.entry()["state"], "settled")
        self.assertEqual([e["drop"] for e in self.cards("drop")], [f"reminder-{found['question']}"])

    def test_a_call_of_hours_never_drops_it(self):
        self.arrive()
        self.ears = "listening"
        self.ticks([NOON + i * 600 for i in range(30)])
        self.assertEqual(self.entry()["state"], "waiting")
        self.ears = "asleep"
        self.ticks([NOON + 18100 + i * 10 for i in range(4)])
        self.assertEqual(len(self.said), 1)

    def test_an_expired_card_ends_it_with_the_reason(self):
        self.arrive()
        self.ears = "listening"
        self.ticks([NOON, NOON + 10])
        self.ticks([NOON + duereminders.QUESTION_TTL_S + 10])
        self.assertEqual(self.entry()["state"], "settled")
        self.assertIn("the ears are listening", self.entry()["why"])

    def test_spoken_reminders_switched_off(self):
        settings.set_setting("reminders.speak", "off")
        self.arrive()
        self.ticks([NOON + i * 10 for i in range(4)])
        self.assertEqual(self.said, [])
        self.assertIn("spoken reminders are off", self.entry()["why"])


class HoldsCase(unittest.TestCase):
    CFG = {"speak": True, "active_min": 5, "night": "23:00-09:00"}

    def ctx(self, **desk):
        return {"guests": False, "ears": "asleep", "ears_age": 3, "screen": "unlocked",
                "desk": {"call": None, "dictating": False, "fullscreen": True, "idle_s": 30, **desk}}

    def test_only_the_house_rules_hold_it(self):
        self.assertEqual(duereminders.holds(self.ctx(), self.CFG, DAY), [])
        self.assertEqual(duereminders.holds(self.ctx(call="vesktop"), self.CFG, DAY), ["he is in a call (vesktop)"])
        self.assertEqual(duereminders.holds(self.ctx(dictating=True), self.CFG, DAY), ["he is dictating"])

    def test_at_night_only_while_he_is_plainly_working(self):
        self.assertEqual(duereminders.holds(self.ctx(idle_s=30), self.CFG, NIGHT), [])
        self.assertEqual(duereminders.holds(self.ctx(idle_s=200), self.CFG, NIGHT), ["it is night"])

    def test_presence(self):
        ctx = self.ctx(idle_s=None)
        self.assertEqual(duereminders.presence(ctx, self.CFG, DAY), "still")
        self.assertEqual(duereminders.presence(ctx, self.CFG, DAY, last_spoken_s=60), "desk")
        self.assertEqual(duereminders.presence(dict(ctx, ears="speaking"), self.CFG, DAY), "desk")
        self.assertEqual(duereminders.presence(self.ctx(idle_s=900), self.CFG, DAY), "still")
        self.assertEqual(duereminders.presence(dict(ctx, ears_age=600), self.CFG, DAY), "away")


class RestartCase(Base):
    def test_a_retry_makes_no_second_entry_or_question(self):
        first = self.arrive()
        again = self.arrive()
        self.assertEqual(first["question"], again["question"])
        self.assertEqual(len(questions.pending()), 1)

    def test_a_restart_never_says_it_twice(self):
        self.arrive()
        self.ticks([NOON + i * 10 for i in range(3)])
        self.ticks([NOON + 60 + i * 10 for i in range(3)], loop=duereminders.Loop(path=self.state))
        self.assertEqual(len(self.said), 1)

    def test_the_ears_get_the_same_key_again_after_an_answer_that_was_lost(self):
        self.arrive()
        self.refuse = "could not reach the desk: timed out"
        self.ticks([NOON + i * 10 for i in range(4)])
        self.refuse = None
        self.ticks([NOON + 50 + i * 10 for i in range(4)], loop=duereminders.Loop(path=self.state))
        self.assertEqual(self.keys, [CLIENT])

    def test_a_task_that_came_too_late_is_no_reminder(self):
        self.row = {"text": "Mail the landlord", "kind": "task"}
        self.assertIsNone(self.arrive())
        self.assertEqual(questions.pending(), [])

    def test_a_repeating_reminder_keeps_one_card(self):
        first = self.arrive()
        self.ticks([NOON + i * 10 for i in range(3)])
        later = f"remind-task-31-{int(NOON) + 3600}-{int(NOON) + 3600}"
        self.arrive(later, NOON + 3600)
        self.assertEqual([q["id"] for q in questions.pending()], [self.entry(later)["question"]])
        self.assertEqual(self.entry()["answer"], "unanswered")
        self.assertIn(f"reminder-{first['question']}", [e.get("drop") for e in self.published])

    def test_two_reminders_at_once_are_both_said_and_both_stay_open(self):
        self.arrive()
        other = f"remind-task-32-{int(NOON)}-{int(NOON)}"
        self.arrive(other)
        self.ticks([NOON + i * 10 for i in range(30)])
        self.assertEqual(sorted(self.keys), sorted([CLIENT, other]))
        self.assertEqual(len(questions.pending()), 2)

    def test_a_waiting_reminder_survives_a_restart(self):
        self.arrive()
        self.ears = "thinking"
        self.ticks([NOON, NOON + 10])
        self.ears = "asleep"
        self.ticks([NOON + 30 + i * 10 for i in range(4)], loop=duereminders.Loop(path=self.state))
        self.assertEqual(len(self.said), 1)
        self.assertEqual(len(self.cards()), 1)


class PushCase(Base):
    def test_the_phone_is_pinged_once(self):
        self.arrive()
        send = mock.AsyncMock(return_value={"state": "done", "claimed": True})
        asyncio.run(duereminders.push(CLIENT, send, self.state))
        asyncio.run(duereminders.push(CLIENT, send, self.state))
        send.assert_awaited_once()
        spec = send.await_args.args[0]
        self.assertEqual((spec["op"], spec["text"]), ("notify", SAID))
        self.assertEqual(self.entry()["pushed"]["state"], "shown")

    def test_a_phone_out_of_reach_is_pinged_again_until_it_takes_one(self):
        from hub.parts.phone import phone

        self.arrive()
        sent = []

        async def send(spec):
            record = phone.queue.add(spec)
            sent.append(record)
            return phone.queue.answer(record)

        asyncio.run(duereminders.push(CLIENT, send, self.state))
        at = self.entry()["pushed"]["at"]
        self.assertEqual(self.entry()["pushed"]["state"], "queued")
        asyncio.run(duereminders.ping_again(send, at + 10, self.state))
        self.assertEqual(len(sent), 1)
        asyncio.run(duereminders.ping_again(send, at + 40, self.state))
        self.assertEqual(len(sent), 2)
        phone.queue.claim(sent[1]["id"])
        asyncio.run(duereminders.ping_again(send, at + 500, self.state))
        self.assertEqual(len(sent), 2)
        self.assertEqual(self.entry()["pushed"]["state"], "shown")

    def test_an_answered_reminder_is_not_pinged_again(self):
        self.arrive()
        send = mock.AsyncMock(return_value={"state": "pending", "claimed": False})
        asyncio.run(duereminders.push(CLIENT, send, self.state))
        duereminders.note(CLIENT, self.state, answer="done")
        asyncio.run(duereminders.ping_again(send, NOON + 4000, self.state))
        send.assert_awaited_once()

    def test_a_phone_that_refuses_is_recorded(self):
        self.arrive()
        send = mock.AsyncMock(return_value={"state": "failed", "detail": "notifications are off for the app"})
        asyncio.run(duereminders.push(CLIENT, send, self.state))
        self.assertEqual(self.entry()["pushed"], {"state": "failed", "at": mock.ANY, "tries": 1, "detail": "notifications are off for the app"})


class ClearedCase(Base):
    def test_a_cancelled_reminder_takes_its_card(self):
        made = self.arrive()
        _, loop = self.ticks([NOON + 10])
        self.row = dict(self.row, status="cancelled")
        self.ticks([NOON + 10 + duereminders.CANCELLED_LOOK_S + 1], loop)
        self.assertEqual(self.entry()["answer"], "cancelled")
        self.assertEqual(questions.get(made["question"])["state"], "cancelled")

    def test_a_withdrawn_card_is_recorded_as_cleared(self):
        made = self.arrive()
        duereminders.on_question(questions.cancel("main", made["question"]), self.state)
        found = self.entry()
        self.assertEqual((found["answer"], found["state"]), ("cleared", "settled"))


MORNING = dt.datetime(2030, 1, 7, 9, 0, tzinfo=duereminders.ZONE).timestamp()


class SettledCase(Base):
    def stored(self, text, at=NOON):
        self.row = {"text": text, "kind": "remind"}
        return self.arrive(f"remind-task-31-{int(at)}-{int(at)}", at)

    def woke(self, at=MORNING):
        return duereminders.entry(f"remind-task-31-{int(at)}-{int(at)}", self.state)

    def he_says(self, at, text="morning, what is the weather", source="telegram"):
        with mock.patch.object(db.time, "time", return_value=at):
            db.add_message(source, "user", text, {})

    def test_the_note_lists_what_is_open_with_its_id(self):
        self.assertEqual(duereminders.open_note(NOON), "")
        made = self.stored("Do ten squats and say when you are done.")
        told = duereminders.open_note(NOON + 3600)
        self.assertIn(f"{made['question']} (came due ", told)
        self.assertIn('"Do ten squats and say when you are done."', told)
        self.assertIn("cancel_question", told)

    def test_done_long_after_is_settled_by_withdrawing_it(self):
        made = self.stored("Do ten squats and say when you are done.")
        self.ticks([NOON + i * 10 for i in range(3)])
        self.assertIsNone(duereminders.awaiting_reply(NOON + 600, self.state, "done"))
        duereminders.on_question(questions.cancel("main", made["question"]), self.state)
        self.assertEqual(self.entry()["answer"], "cleared")
        self.assertEqual(duereminders.open_note(NOON + 600), "")
        self.assertTrue([e for e in self.published if e.get("drop") == f"reminder-{made['question']}"])

    def test_every_turn_that_is_his_carries_the_note(self):
        made = self.stored("Do ten squats and say when you are done.")
        db.set_setting("brain.backend", "api")
        seen = []

        async def run_api(conv, text, origin, **kwargs):
            seen.append(text)
            return brains.Turn(backend="api", text="Noted.")

        with mock.patch.object(brains, "run_api", new=run_api), \
                mock.patch("hub.lockguard.screen", return_value="unlocked"):
            asyncio.run(brains.ask(brains.MAIN, "the squats are done", origin="telegram"))
            asyncio.run(brains.ask(brains.MAIN, "a job finished", origin="t3 watcher", machine=True))
            asyncio.run(brains.ask(brains.MAIN, "the squats are done", origin="approved mail task"))
            asyncio.run(brains.ask(brains.MAIN, "say the squats are done", origin="scheduled task"))
            with mock.patch("hub.character.guests", return_value=True):
                asyncio.run(brains.ask(brains.MAIN, "that is done", origin="desk, spoken aloud"))
        self.assertIn(made["question"], seen[0])
        for text in seen[1:]:
            self.assertNotIn(made["question"], text)

    def test_a_wake_up_clears_itself_once_he_is_clearly_up(self):
        made = self.stored("Time to get up.", MORNING)
        self.he_says(MORNING + 120)
        _, loop = self.ticks([MORNING + duereminders.AWAKE_S + 10])
        self.assertEqual(questions.get(made["question"])["state"], "pending")
        self.he_says(MORNING + duereminders.AWAKE_S + 15, "not yet, ten more minutes")
        self.ticks([MORNING + duereminders.AWAKE_S + 20], loop)
        self.assertEqual(questions.get(made["question"])["state"], "pending")
        self.he_says(MORNING + duereminders.AWAKE_S + 30)
        self.ticks([MORNING + duereminders.AWAKE_S + 40], loop)
        self.assertEqual(self.woke()["answer"], "up")
        self.assertEqual(questions.get(made["question"])["state"], "cancelled")
        self.assertIn("cleared, he was already up", ledger.outcome(self.woke()))

    def test_a_wake_up_is_never_read_to_him_at_the_desk(self):
        self.stored("Time to get up.", MORNING)
        duereminders.note(self.woke()["client_id"], self.state, state="away")
        self.assertEqual(duereminders.bring_back(MORNING + 60), [])
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            self.assertIsNone(duereminders.say_again(self.woke()["client_id"], MORNING + 3600))
        self.assertEqual((self.said, self.woke()["answer"]), ([], "up"))

    def test_a_get_up_break_in_the_afternoon_stays(self):
        afternoon = MORNING + 6 * 3600
        made = self.stored("Get up!", afternoon)
        self.he_says(afternoon + duereminders.AWAKE_S + 30)
        self.ticks([afternoon + duereminders.AWAKE_S + 40])
        self.assertEqual(questions.get(made["question"])["state"], "pending")

    def test_a_wake_up_with_an_errand_is_kept(self):
        made = self.stored("Time to get up, and ring Alex Example about the boat.", MORNING)
        self.he_says(MORNING + duereminders.AWAKE_S + 20)
        self.ticks([MORNING + duereminders.AWAKE_S + 30])
        self.assertEqual(questions.get(made["question"])["state"], "pending")
        self.assertIn("ring Alex Example about the boat", duereminders.open_note(MORNING + 3600))

    def test_what_counts_as_only_getting_up(self):
        for text in ("Time to get up.", "Wake up, sir!", "Good morning, time to get out of bed now.",
                     "Time to get up, it’s morning."):
            self.assertTrue(duereminders.only_up(text), text)
        for text in ("Get up and stretch.", "Wake up Alex Example.", "Time to get up, the plumber comes at nine.",
                     "Water the plants."):
            self.assertFalse(duereminders.only_up(text), text)

    def test_only_a_late_or_missed_one_is_brought_back_and_once(self):
        self.stored("Water the plants.")
        self.ticks([NOON + i * 10 for i in range(3)])
        spoken = self.entry()["spoken_at"]
        self.assertEqual(duereminders.bring_back(spoken + duereminders.LATE_S - 1), [])
        later = spoken + duereminders.LATE_S
        self.assertEqual([f["client_id"] for f in duereminders.bring_back(later)], [CLIENT])
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            self.assertTrue(duereminders.say_again(CLIENT, later))
            self.assertIsNone(duereminders.say_again(CLIENT, later + 10))
        self.assertEqual(self.said[-1], ("say", "Still open from earlier: Water the plants.", "diablo"))
        self.assertEqual(self.keys[-1], f"{CLIENT}-again")
        self.assertEqual(duereminders.bring_back(later + 9 * 3600), [])
        self.assertTrue(duereminders.awaiting_reply(later + 30, self.state, "done"))

    def test_a_creatine_one_is_left_to_its_own_check_in(self):
        self.stored("Take your creatine.")
        duereminders.note(CLIENT, self.state, state="away")
        self.assertEqual(duereminders.bring_back(NOON + 3600), [])


HALF_PAST_TWELVE = dt.datetime(2030, 1, 7, 12, 30, tzinfo=duereminders.ZONE).timestamp()
MEETING = "Meeting with Alex and Robin at 13:00 at the office, in 30 minutes. Have your notes ready."
AFTER = "How was the meeting with Alex and Robin?"
CHORE = "Hop time, sir. Two or three minutes, and tell me when you are done."
MINUTE, HOUR = 60, 3600


class PassedCase(Base):
    """A reminder raised again hours after it came due."""

    def stored(self, text=MEETING, at=HALF_PAST_TWELVE, number=31, said=None, **row):
        self.row = {"text": text, "kind": "remind", **row}
        client = f"remind-task-{number}-{int(at)}-{int(at)}"
        with mock.patch.object(duereminders, "own_rows", return_value={}):
            duereminders.arrive(client, said or f"A word, as promised. {text}", now=at)
        return client

    def again(self, client, at):
        with mock.patch.object(deskbox, "call", side_effect=self.desk):
            return duereminders.say_again(client, at)

    def lines(self):
        return [line for _, line, _ in self.said]

    def looks(self, start, loop=None):
        return self.ticks([start + i * 10 for i in range(4)], loop)[1]

    def test_eight_hours_later_the_meeting_is_asked_about_and_never_announced(self):
        client = self.stored()
        duereminders.note(client, self.state, state="away")
        evening = HALF_PAST_TWELVE + 8 * HOUR
        self.ticks([evening])
        self.assertTrue(self.again(client, evening))
        self.assertEqual(self.lines(), [AFTER])
        self.assertIsNone(self.again(client, evening + HOUR))
        self.assertEqual(duereminders.bring_back(evening + HOUR), [])
        self.assertEqual([m["text"] for m in db.messages_since(0)], [AFTER])

    def test_nothing_of_it_is_left_open_once_the_meeting_has_begun(self):
        client = self.stored()
        made = self.entry(client)
        self.looks(HALF_PAST_TWELVE + 10)
        self.assertTrue(self.cards())
        self.assertIn("in 20 minutes", duereminders.open_note(HALF_PAST_TWELVE + 10 * MINUTE))
        self.assertEqual(duereminders.open_note(HALF_PAST_TWELVE + 31 * MINUTE), "")
        self.ticks([HALF_PAST_TWELVE + 31 * MINUTE])
        self.assertEqual(self.entry(client)["answer"], "passed")
        self.assertEqual(questions.get(made["question"])["state"], "cancelled")
        self.assertTrue(self.cards("drop"))
        self.assertEqual(duereminders.bring_back(HALF_PAST_TWELVE + 31 * MINUTE), [])
        self.assertIn("its moment had passed", ledger.outcome(self.entry(client)))

    def test_without_a_tick_between_it_is_still_never_said(self):
        client = self.stored()
        duereminders.note(client, self.state, state="away")
        self.assertIsNone(self.again(client, HALF_PAST_TWELVE + 8 * HOUR))
        self.assertEqual(self.lines(), [])

    def test_one_that_waited_for_a_gap_past_its_moment_is_not_said(self):
        client = self.stored()
        self.ears = "conversation"
        loop = self.looks(HALF_PAST_TWELVE + 10)
        self.ears = "asleep"
        self.looks(HALF_PAST_TWELVE + 45 * MINUTE, loop)
        self.assertEqual(self.lines(), [])
        self.assertEqual(self.entry(client)["answer"], "passed")

    def test_said_late_but_in_time_it_counts_from_now(self):
        client = self.stored()
        self.ears = "conversation"
        loop = self.looks(HALF_PAST_TWELVE + 10)
        self.ears = "asleep"
        self.looks(HALF_PAST_TWELVE + 18 * MINUTE, loop)
        self.assertEqual(self.lines(), ["A word, as promised. Meeting with Alex and Robin at 13:00 at the office, in 12 minutes. Have your notes ready."])
        self.assertTrue(self.entry(client)["spoken_at"])

    def test_brought_up_again_before_the_event_it_counts_from_now(self):
        client = self.stored("Meeting with Alex at 14:30, in 2 hours.")
        duereminders.note(client, self.state, state="away")
        self.assertTrue(self.again(client, HALF_PAST_TWELVE + 75 * MINUTE))
        self.assertEqual(self.lines(), ["Still open from earlier: Meeting with Alex at 14:30, in 45 minutes."])
        self.assertEqual(self.cards()[-1]["card"]["lines"], ["Meeting with Alex at 14:30."])

    def test_the_card_and_the_question_hold_no_time_that_runs_out(self):
        client = self.stored()
        self.looks(HALF_PAST_TWELVE + 10)
        steady = "Meeting with Alex and Robin at 13:00 at the office. Have your notes ready."
        self.assertEqual(self.cards()[0]["card"]["lines"], [steady])
        self.assertEqual(questions.get(self.entry(client)["question"])["question"], steady)

    def test_a_wake_up_or_a_bedtime_goes_in_silence(self):
        for number, text in enumerate(("Good morning! It's 12:30, time to get up. Open the curtains.",
                                       "Lights out. Put the phone down, so you wake fresh by 11:00.",
                                       "Get ready to head out."), 50):
            with self.subTest(text=text):
                client = self.stored(text, number=number)
                duereminders.note(client, self.state, state="away")
                self.ticks([HALF_PAST_TWELVE + 4 * HOUR])
                self.assertEqual(self.entry(client)["answer"], "passed")
                self.assertNotIn("follow", self.entry(client))
        self.assertEqual(duereminders.bring_back(HALF_PAST_TWELVE + 4 * HOUR), [])

    def test_two_reminders_of_one_meeting_ask_once(self):
        first = self.stored("Good morning. It's 11:30, time to get up. The meeting with Alex and Robin is at 13:00, so you have "
                            "an hour and a half.", HALF_PAST_TWELVE - HOUR, number=30)
        second = self.stored()
        for client in (first, second):
            duereminders.note(client, self.state, state="away")
        evening = HALF_PAST_TWELVE + 8 * HOUR
        self.ticks([evening])
        self.assertEqual(len(duereminders.bring_back(evening)), 1)

    def test_what_he_already_told_is_not_asked(self):
        client = self.stored()
        duereminders.note(client, self.state, state="away")
        evening = HALF_PAST_TWELVE + 8 * HOUR
        self.ticks([evening])
        with mock.patch.object(db.time, "time", return_value=evening - 2 * HOUR):
            db.add_message("voice", "user", "The meeting with Alex and Robin went well", {})
        self.assertIsNone(self.again(client, evening))
        self.assertEqual((self.lines(), duereminders.bring_back(evening)), ([], []))

    def test_the_question_waits_until_the_event_has_had_its_time_and_dies_with_the_day(self):
        client = self.stored()
        self.ticks([HALF_PAST_TWELVE + 40 * MINUTE])
        self.assertEqual(duereminders.bring_back(HALF_PAST_TWELVE + 80 * MINUTE), [])
        self.assertEqual([f["client_id"] for f in duereminders.bring_back(HALF_PAST_TWELVE + 91 * MINUTE)], [client])
        self.assertEqual(duereminders.bring_back(HALF_PAST_TWELVE + 14 * HOUR), [])

    def test_one_he_answered_leaves_no_question(self):
        client = self.stored()
        duereminders.note(client, self.state, answer="done")
        questions.cancel(question_id=self.entry(client)["question"])
        self.ticks([HALF_PAST_TWELVE + 8 * HOUR])
        self.assertEqual(duereminders.bring_back(HALF_PAST_TWELVE + 8 * HOUR), [])

    def test_a_daily_chore_is_offered_the_same_day_and_not_the_next(self):
        client = self.stored(CHORE, repeats="every day at 12:30")
        duereminders.note(client, self.state, state="away")
        evening = HALF_PAST_TWELVE + 8 * HOUR
        self.ticks([evening])
        self.assertTrue(self.again(client, evening))
        self.assertEqual(self.lines(), [f"Still open from earlier: {CHORE}"])
        late = self.stored(CHORE, HALF_PAST_TWELVE + 10 * HOUR, repeats="every day at 22:30")
        duereminders.note(late, self.state, state="away")
        morning = HALF_PAST_TWELVE + 20 * HOUR
        self.assertEqual(duereminders.bring_back(morning), [])
        self.ticks([morning])
        self.assertEqual((self.entry(late)["answer"], "follow" in self.entry(late)), ("passed", False))

    def test_a_chore_said_hours_late_does_not_claim_its_hour_has_come(self):
        client = self.stored("Good morning! Water the plants now.", said="The hour you named has arrived. Good morning! Water the plants now.")
        self.guests = True
        loop = self.looks(HALF_PAST_TWELVE + 10)
        self.guests = False
        self.looks(HALF_PAST_TWELVE + 3 * HOUR, loop)
        self.assertEqual(self.lines(), ["Water the plants."])
        self.assertTrue(self.entry(client)["spoken_at"])

    def test_a_phone_that_comes_back_too_late_gets_no_ping(self):
        client = self.stored()
        sent = []

        async def send(command):
            sent.append(command["text"])
            return {"state": "expired"}

        with mock.patch.object(duereminders.time, "time", return_value=HALF_PAST_TWELVE):
            asyncio.run(duereminders.push(client, send, self.state))
        asyncio.run(duereminders.ping_again(send, HALF_PAST_TWELVE + 10 * MINUTE, self.state))
        asyncio.run(duereminders.ping_again(send, HALF_PAST_TWELVE + 5 * HOUR, self.state))
        self.assertEqual(len(sent), 2)
        self.assertIn("in 30 minutes", sent[0])
        self.assertTrue("in 20 minutes" in sent[1] and "in 30" not in sent[1], sent[1])

    def test_a_snooze_counts_from_the_new_time(self):
        client = self.stored()
        asked = []

        def again(text, minutes, **kwargs):
            asked.append((text, minutes))
            return 40, "Reminder #40 set"

        question = dict(questions.get(self.entry(client)["question"]), answer={"choices": [snooze.SNOOZE]})
        duereminders.answer(question, HALF_PAST_TWELVE + MINUTE, self.state, again)
        self.assertEqual(asked, [("Meeting with Alex and Robin at 13:00 at the office, in 19 minutes. Have your notes ready.", 10)])

    def test_a_lost_moment_on_arrival_is_only_noted(self):
        self.row = {"text": MEETING, "kind": "remind"}
        client = f"remind-task-31-{int(HALF_PAST_TWELVE)}-{int(HALF_PAST_TWELVE)}"
        found = duereminders.arrive(client, "My apologies, this reminder arrives late. " + MEETING, now=HALF_PAST_TWELVE + 8 * HOUR)
        self.assertTrue(duereminders.skipped(found))
        self.assertIsNone(duereminders.question_block(found))
        self.assertEqual(duereminders.open_note(HALF_PAST_TWELVE + 8 * HOUR), "")
        self.ticks([HALF_PAST_TWELVE + 8 * HOUR + 10])
        self.assertTrue(self.again(client, HALF_PAST_TWELVE + 8 * HOUR + 20))
        self.assertEqual(self.lines(), [AFTER])


class ServerCase(Base):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)
        portal = start_blocking_portal()
        self.client.portal = portal.__enter__()
        self.addCleanup(portal.__exit__, None, None, None)
        self.sends = []

        async def phone_send(spec, wait=0, checked=False):
            self.sends.append(spec)
            return {"state": "done", "claimed": True}

        patch = mock.patch.object(phone, "send", side_effect=phone_send)
        patch.start()
        self.addCleanup(patch.stop)

    def notify(self, client=CLIENT):
        with mock.patch.object(server, "publish"):
            found = self.client.post("/v1/notify", headers=HEADERS,
                                     json={"text": SAID, "kind": "reminder", "client_id": client}).json()
            self.client.portal.call(self.pushed)
        return found

    async def pushed(self):
        """The phone ping goes out beside the answer, so a slow box may still be at it."""
        await asyncio.gather(*(task for task in duereminders._pushes if task.get_loop() is asyncio.get_running_loop()))

    def lines(self):
        return [(m["role"], m["text"]) for m in db.messages_since(0)]

    def tap(self, client, choice, source, client_id=None):
        body = {"choices": [choice], "source": source, **({"client_id": client_id} if client_id else {})}
        return self.client.post(f"/v1/questions/{self.entry(client)['question']}/answer", headers=HEADERS, json=body)

    def test_notify_stores_the_card_and_pings_the_phone_once(self):
        first = self.notify()
        again = self.notify()
        self.assertTrue(again["repeat"])
        stored = db.get_message(first["id"])
        block = stored["meta"]["objects"][0]
        self.assertEqual((block["kind"], [o["label"] for o in block["options"]]), ("question", list(duereminders.LABELS)))
        self.assertEqual(len(self.sends), 1)
        self.assertEqual((self.sends[0]["question"], self.sends[0]["choices"]),
                         (self.entry()["question"], list(duereminders.LABELS)))
        self.assertEqual(self.entry()["pushed"]["state"], "shown")

    def test_hiding_its_card_says_the_reminder_is_still_open(self):
        self.notify()
        question_id = self.entry()["question"]
        onscreen.observe({"kind": "screen", "card": duereminders.card(self.entry())})
        item_id = onscreen.items()[0]["id"]
        hidden = self.client.post(f"/v1/screen/items/{item_id}", headers=HEADERS, json={"action": "hide"}).json()
        self.assertEqual((hidden["visible"], hidden["open_question"]), (False, question_id))
        onscreen.show(item_id, publish=onscreen.observe)
        cleared = self.client.post("/v1/screen/clear", headers=HEADERS, json={}).json()
        self.assertEqual(cleared["open_questions"], [question_id])
        questions.cancel(question_id=question_id)
        gone = self.client.post(f"/v1/screen/items/{item_id}", headers=HEADERS, json={"action": "hide"}).json()
        self.assertNotIn("open_question", gone)
        for reply in (hidden, cleared):
            with mock.patch.object(screentools, "screen_call", return_value=(None, reply)):
                told = screentools.on_screen({"action": "hide", "id": item_id} if "id" in reply else {"action": "clear"})
            self.assertIn(f"still open as question {question_id}", told)

    def late(self, minutes, text):
        """A reminder that reaches the hub this long after it came due, the way the service sends it after an outage."""
        due = int(NOON) - minutes * 60
        self.row = {"text": text, "kind": "remind"}
        client = f"remind-task-31-{due}-{int(NOON)}"
        with mock.patch.object(server, "publish"), mock.patch.object(duereminders.time, "time", return_value=NOON):
            reply = self.client.post("/v1/notify", headers=HEADERS, json={
                "text": f"My apologies, this reminder arrives late.\n\n{text}", "kind": "reminder", "client_id": client}).json()
            self.client.portal.call(self.pushed)
        return client, reply

    def test_after_an_outage_a_passed_moment_is_neither_stored_nor_pinged(self):
        client, reply = self.late(8 * 60, "Meeting with Alex, in 30 minutes. Have your notes ready.")
        self.assertEqual((reply["ok"], reply["skipped"]), (True, duereminders.PASSED_WHY))
        self.assertEqual((self.lines(), self.sends), ([], []))
        self.assertEqual(self.entry(client)["follow"]["text"], "How was the meeting with Alex?")
        self.assertIn("skipped", self.late(8 * 60, "Meeting with Alex, in 30 minutes. Have your notes ready.")[1])

    def test_the_services_question_is_never_a_live_reminder(self):
        self.row = {}
        client = f"remind-task-31-{int(NOON) - 8 * 3600}-{int(NOON)}"
        reply = self.client.post("/v1/notify", headers=HEADERS, json={
            "text": "How was the meeting with Alex?", "kind": "reminder", "client_id": client, "passed": True}).json()
        self.assertIn("skipped", reply)
        self.assertEqual((self.lines(), self.sends), ([], []))
        self.assertEqual(self.entry(client)["follow"]["text"], "How was the meeting with Alex?")
        self.assertFalse(self.entry(client)["question"])

    def test_after_an_outage_one_still_ahead_counts_from_now(self):
        _, reply = self.late(20, "Meeting with Alex, in 2 hours.")
        self.assertIn("in an hour and 40 minutes", db.get_message(reply["id"])["text"])
        self.assertIn("in an hour and 40 minutes", self.sends[0]["text"])

    def test_after_an_outage_a_chore_still_comes(self):
        _, reply = self.late(5 * 60, "Water the plants.")
        self.assertIn("Water the plants.", db.get_message(reply["id"])["text"])
        self.assertEqual(len(self.sends), 1)

    def test_a_plain_notify_is_untouched(self):
        with mock.patch.object(server, "publish"):
            self.client.post("/v1/notify", headers=HEADERS, json={"text": "Built.", "kind": "report", "client_id": "notify-1"})
        self.assertEqual((self.sends, duereminders.load(self.state)["entries"]), ([], {}))

    def spoken(self):
        self.notify()
        self.ticks([NOON + i * 10 for i in range(3)])
        self.assertEqual(len(self.said), 1)

    def chat(self, text, at):
        ask = mock.AsyncMock(return_value=brains.Turn(text="Brain.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"), \
                mock.patch.object(server.lockguard, "for_turn", return_value=mock.Mock(restricted=False)), \
                mock.patch("hub.parts.reminders.duereminders.time.time", return_value=at):
            body = self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": "voice"}).json()
        return body, ask

    def test_a_spoken_snooze_sets_a_real_reminder(self):
        self.spoken()
        with mock.patch.object(reminders, "run", return_value={"ok": True, "message": "Reminder #40 set for 14:12"}) as run:
            body, ask = self.chat("remind me again in ten minutes", NOON + 40)
        ask.assert_not_called()
        self.assertEqual(body["reply"], "I will remind you again in 10 minutes.")
        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ["add", "--repeat"])
        self.assertEqual(argv[-2:], ["+10m", "Stretch your legs."])
        found = self.entry()
        self.assertEqual((found["answer"], found["snoozed_to"], found["snoozed_min"]), ("snoozed", 40, 10))
        drops = [e for e in self.published if e.get("drop") == f"reminder-{found['question']}"]
        self.assertEqual(len(drops), 1)

    def test_a_yes_to_a_newer_question_is_not_the_reminders(self):
        self.spoken()
        questions.ask("main", {"question": "Shall I merge it?", "options": [{"label": "Yes, merge it"}, {"label": "No, leave it open"}]}, now=NOON + 30)
        self.assertIsNone(duereminders.awaiting_reply(NOON + 40, self.state, "yes"))
        self.assertIsNone(duereminders.awaiting_reply(NOON + 40, self.state, "done"))

    def test_an_older_question_leaves_done_to_the_reminder(self):
        questions.ask("main", {"question": "Shall I merge it?", "options": [{"label": "Yes, merge it"}, {"label": "No, leave it open"}]}, now=NOON - 30)
        self.spoken()
        self.assertIsNone(duereminders.awaiting_reply(NOON + 40, self.state, "yes"))
        self.assertIsNotNone(duereminders.awaiting_reply(NOON + 40, self.state, "done"))

    def answer(self, body):
        with mock.patch.object(server, "publish"):
            return self.client.post(f"/v1/questions/{self.entry()['question']}/answer", headers=HEADERS, json=dict(body, source="phone"))

    def test_a_snooze_that_could_not_be_stored_keeps_the_card(self):
        self.spoken()
        with mock.patch.object(reminders, "run", return_value={"ok": False, "error": "the store is down"}):
            reply = self.answer({"choices": [1]})
        self.assertEqual(reply.status_code, 503)
        self.assertIn("the store is down", reply.json()["detail"])
        self.assertFalse(self.entry().get("answer"))
        self.assertEqual(questions.get(self.entry()["question"])["state"], "pending")
        self.assertNotIn("user", [role for role, _ in self.lines()])

    def test_words_that_are_no_answer_keep_the_card(self):
        self.spoken()
        self.assertEqual(self.answer({"text": "call them tomorrow instead"}).status_code, 422)
        self.assertEqual(questions.get(self.entry()["question"])["state"], "pending")

    def test_creatine_taken_after_it_came_due_settles_the_reminder(self):
        self.row = {"text": "Time to take your creatine.", "kind": "remind"}
        self.arrive()
        self.ears = "conversation"
        with mock.patch("hub.parts.desktop.checkins.creatine_done", return_value=None):
            _, loop = self.ticks([NOON + 10])
        self.assertTrue(self.cards())
        self.ears = "asleep"
        with mock.patch("hub.parts.desktop.checkins.creatine_done", return_value="said"):
            self.ticks([NOON + 20, NOON + 30], loop=loop)
        found = self.entry()
        self.assertEqual((self.said, found["state"], found["answer"]), ([], "settled", "done"))
        self.assertEqual(questions.get(found["question"])["state"], "cancelled")
        self.assertTrue(self.cards("drop"))

    def test_a_creatine_card_already_said_goes_once_he_took_it(self):
        self.row = {"text": "Time to take your creatine.", "kind": "remind"}
        self.arrive()
        with mock.patch("hub.parts.desktop.checkins.creatine_done", return_value=None):
            _, loop = self.ticks([NOON + i * 10 for i in range(6)])
        self.assertEqual(len(self.said), 1)
        with mock.patch("hub.parts.desktop.checkins.creatine_done", return_value="meal"):
            self.ticks([NOON + 50 + duereminders.CREATINE_LOOK_S], loop=loop)
        self.assertEqual((self.entry()["state"], self.entry()["answer"]), ("spoken", "done"))
        self.assertTrue(self.cards("drop"))

    def test_creatine_taken_leaves_other_reminders_alone(self):
        for text in ("Stretch your legs.", "Order more creatine"):
            with self.subTest(text=text):
                self.row = {"text": text, "kind": "remind"}
                client = f"remind-task-{len(text)}-{int(NOON)}-{int(NOON)}"
                self.arrive(client)
                with mock.patch("hub.parts.desktop.checkins.creatine_done", return_value="said"):
                    out, _ = self.ticks([NOON + i * 10 for i in range(6)])
                self.assertEqual([x for x in out if x], [client])

    def test_only_a_reminder_to_take_creatine_settles_the_day(self):
        for text, counts in (("Time to take your creatine.", True), ("Order more creatine", False), ("Creatine", True)):
            with self.subTest(text=text), mock.patch("hub.parts.desktop.checkins.creatine_tick") as done:
                duereminders.settle_creatine(text, NOON, NOON)
                self.assertEqual(done.called, counts)

    def test_a_spoken_done_closes_it(self):
        self.spoken()
        body, ask = self.chat("done", NOON + 40)
        ask.assert_not_called()
        self.assertEqual(body["reply"], duereminders.LINES["done"])
        self.assertEqual(self.entry()["answer"], "done")
        self.assertEqual(questions.get(self.entry()["question"])["state"], "answered")

    def test_a_bare_snooze_is_ten_minutes(self):
        self.spoken()
        with mock.patch.object(reminders, "run", return_value={"ok": True, "message": "Reminder #41 set"}) as run:
            self.chat("snooze", NOON + 40)
        self.assertEqual(run.call_args.args[0][-2], "+10m")

    def test_after_the_window_a_line_goes_to_the_brain(self):
        self.spoken()
        body, ask = self.chat("done", NOON + 40 + duereminders.REPLY_S + 60)
        ask.assert_called_once()
        self.assertFalse(self.entry().get("answer"))

    def test_another_subject_goes_to_the_brain_and_the_card_stays(self):
        self.spoken()
        body, ask = self.chat("what is the weather like tomorrow in the city", NOON + 40)
        ask.assert_called_once()
        self.assertEqual(questions.get(self.entry()["question"])["state"], "pending")

    def test_a_tap_from_any_client_is_carried_out_and_stays_out_of_the_chat(self):
        brain = mock.AsyncMock()
        number = 100
        for source in ("phone", "desktop", "fleet"):
            for choice, kept in ((0, "done"), (1, "snoozed"), (2, "dismissed")):
                with self.subTest(source=source, kept=kept):
                    number += 1
                    client = f"remind-task-{number}-{int(NOON)}-{int(NOON)}"
                    self.notify(client)
                    before = self.lines()
                    with mock.patch.object(reminders, "run", return_value={"ok": True, "message": "Reminder #42 set"}) as run, \
                            mock.patch.object(server, "publish") as publish, mock.patch.object(server.brains, "ask", brain):
                        reply = self.tap(client, choice, source)
                    self.assertEqual((reply.status_code, reply.json()["reply"], reply.json()["quiet"]), (200, "", True))
                    self.assertEqual(self.lines(), before)
                    publish.assert_not_called()
                    found = self.entry(client)
                    self.assertEqual((found["answer"], found["state"]), (kept, "settled"))
                    self.assertEqual(questions.get(found["question"])["state"], "answered")
                    if kept == "snoozed":
                        self.assertEqual(run.call_args.args[0][-2:], ["+10m", "Stretch your legs."])
                        self.assertEqual(found["snoozed_to"], 42)
                    else:
                        run.assert_not_called()
        brain.assert_not_called()

    def test_a_retried_tap_snoozes_once(self):
        self.notify()
        with mock.patch.object(reminders, "run", return_value={"ok": True, "message": "Reminder #42 set"}) as run:
            first, again = self.tap(CLIENT, 1, "phone", "tap-1"), self.tap(CLIENT, 1, "phone", "tap-1")
        self.assertEqual((first.json()["quiet"], again.json()["quiet"]), (True, True))
        run.assert_called_once()

    def test_list_reminders_shows_what_happened(self):
        self.spoken()
        listing = {"ok": True, "message": "#31 done, last delivery sent: Stretch your legs.\n#5 cancelled: Old one."}
        with mock.patch.object(reminders, "run", return_value=listing):
            said = reminders.call("list_reminders", {"include_past": True})
        first, second = said.splitlines()
        self.assertIn("spoken at the desk", first)
        self.assertIn("shown on the desktop", first)
        self.assertIn("pushed to the phone", first)
        self.assertTrue(first.endswith(": Stretch your legs."))
        self.assertEqual(second, "#5 cancelled: Old one.")
        with mock.patch.object(reminders, "run", return_value=listing):
            self.assertEqual(reminders.call("list_reminders", {}), listing["message"])


class PinnedCardCase(unittest.TestCase):
    def test_a_reminder_card_outlives_the_three_card_cap(self):
        spec = importlib.util.spec_from_file_location("presence_feed_pins", Path(__file__).resolve().parents[1] / "presence" / "busy.py")
        busy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(busy)
        cards = [{"id": "r", "kind": "reminder"}] + [{"id": str(i), "kind": "reply"} for i in range(5)]
        self.assertEqual([c["id"] for c in busy.kept_cards(cards)], ["r", "2", "3", "4"])

    def test_the_ears_keep_it_too(self):
        from voice import presence

        cards = [{"id": "r", "kind": "reminder"}] + [{"id": str(i), "kind": "reply"} for i in range(5)]
        self.assertEqual([c["id"] for c in presence.kept(cards)], ["r", "2", "3", "4"])


if __name__ == "__main__":
    unittest.main()
