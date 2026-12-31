"""What waits on him is asked aloud at his desk (hub/parts/desktop/waiting.py), with a fake desk and a clock of its own."""

import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import deskbox, answering, brains, db, devices, duty, events, needs, personas, questions, server, settings, tasks
from hub.parts.desktop import checkins, choices, deskcards, interview, proactive, waiting
from hub.parts.t3 import t3settle
from hub.parts.reminders import duereminders, ledger
from hub.parts.t3 import cards, store as t3store

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
T0 = time.time() - 3600
DESK = {"client": "ears"}
VENUE = {"question": "Where should the team demo happen?", "header": "Venue", "options": ["Hall A", "Online"], "recommended": 1}
LUNCH = {"question": "Which colour suits the new logo?", "header": "Logo", "options": ["Teal", "Amber"], "recommended": 2}
CARD_ASK = {"question": "Keep the old parser beside the new one?", "options": ["Keep it beside the new one", "Drop it"], "recommended": 1}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.now = T0
        self.screen, self.ears, self.guests, self.busy = "unlocked", "asleep", False, False
        self.fullscreen, self.present, self.moves, self.accepts = False, True, 0, True
        self.said, self.drawn, self.events = [], [], []
        clock = types.SimpleNamespace(**{name: getattr(time, name) for name in dir(time) if not name.startswith("_")})
        clock.time = lambda: self.now
        patches = [
            mock.patch.object(events, "publish", self.events.append),
            mock.patch.object(proactive, "STATE", Path(self.tmp.name) / "proactive.json"),
            mock.patch.object(ledger, "STATE", Path(self.tmp.name) / "due.json"),
            mock.patch.object(deskbox, "call", side_effect=self.desk),
            mock.patch.object(interview, "asking", return_value=None),
            mock.patch.object(choices, "show", side_effect=lambda q, *a: self.drawn.append(q["id"])),
            mock.patch("hub.lockguard.screen", side_effect=lambda: self.screen),
            mock.patch("hub.selfrestart.ears_view", side_effect=lambda: {"state": self.ears, "age": 3}),
            mock.patch("hub.character.guests", side_effect=lambda: self.guests),
            mock.patch("hub.brains.any_busy", side_effect=lambda: self.busy),
            *(mock.patch.object(module, "time", clock) for module in
              (db, deskbox, needs, questions, proactive, checkins, tasks, waiting, duereminders, t3settle, answering)),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        for key in ("checkins.github", "checkins.creatine", "checkins.practice", "checkins.meal", "proactive.night"):
            settings.set_setting(key, "off")
        self.loop = checkins.Loop(get=lambda *a: None)

    def desk(self, args, timeout=0, persona=None, key=None):
        if args[0] == "probe":
            self.moves += self.present
            return {"cursor": f"{self.moves}, 0", "window": "w", "fullscreen": self.fullscreen, "call": None, "dictating": False,
                    "sound": []}
        if not self.accepts:
            return {"ok": False, "why": "busy (thinking)"}
        self.said.append(args[1])
        return {"ok": True}

    def run_for(self, seconds, step=15):
        """Looks every step seconds, the way the hub's loop does. What was said meanwhile."""
        before, end = len(self.said), self.now + seconds
        while self.now < end:
            self.now += step
            self.loop.tick(self.now)
        return self.said[before:]

    def settle_in(self):
        """He is at the desk and the loop has seen him move."""
        self.loop.tick(self.now)
        self.now += 61
        self.loop.probed_at = 0.0
        self.loop.context(self.now, True)

    def line(self, text="Good evening.", origin=DESK, source="voice"):
        return db.add_message(source, "user", text, {"origin": origin})

    def ask(self, body=VENUE, **fields):
        return questions.ask("main", dict(body), **fields)

    def card(self, task_id="task-1", title="Parser rewrite", ask=CARD_ASK, **fields):
        return tasks.save(task_id, {"title": title, "state": "waiting", "ask": ask, **fields})

    def thread(self, thread_id="mcp:a", title="Timer app", state="held", ask=None):
        t3store.add_watch(thread_id, "box-a", title, "main")
        t3store.set_watch(thread_id, state)
        ask = ask or {"id": "finish-1", "question": t3settle.WORDS["failed"].format(title=title), "options": ["Resume it", questions.LET_GO]}
        return tasks.save(thread_id, {"title": title, "state": "waiting", "ask": ask, "source": f"t3:{thread_id}", "machine": "box-a"})

    def answer(self, label):
        """He picks an option of the question asked last, as the chat path would record it."""
        question = questions.get(self.drawn[-1])
        index = [o["label"] for o in question["options"]].index(label)
        self.line(label)
        answered = questions.choose(question, [index], "", "voice")
        return checkins.answer(answered, self.now) if answered.get("action") else answered


class AskingCase(Base):
    def test_each_kind_of_waiting_thing_is_asked_by_itself(self):
        cases = {
            "question": (self.ask, "Where should the team demo happen?"),
            "card": (self.card, "Parser rewrite is waiting on you. Keep the old parser beside the new one?"),
            "held": (self.thread, "Timer app failed before it finished. Resume it or let it go?"),
        }
        for kind, (make, words) in cases.items():
            with self.subTest(kind=kind):
                made = make()
                said = self.run_for(180)
                self.assertEqual(len(said), 1)
                self.assertTrue(said[0].startswith(words), said[0])
                self.assertEqual(len(self.drawn), len(self.said), "the cards come up with the line")
                if kind == "question":
                    questions.cancel(question_id=made["id"])
                else:
                    tasks.save(made["id"], {"state": "done"})
                self.line()
                self.now += 400

    def test_a_card_with_no_question_says_its_step_and_can_be_let_go(self):
        self.card(ask=None, step="needs the licence text")
        self.assertIn("Parser rewrite is waiting on you: needs the licence text.", self.run_for(90)[0])
        self.answer(waiting.LABELS["let_go"])
        self.run_for(60)
        self.assertEqual(db.get_task("task-1")["state"], "done")

    def test_a_thread_question_is_read_with_its_options_and_answered_in_t3(self):
        self.thread(state="asking", ask={"id": "req-1", "question": "Shall I ship the lamp fix?", "options": ["Ship it now", "Ship it later"]})
        sent = []

        def call_tool(env, name, args, timeout=0):
            if args["action"] == "list":
                return {"requestIds": ["req-1"]}
            if args["action"] == "respond":
                sent.append(args["answers"])
            return {"questions": [{"id": "q", "question": "Shall I ship the lamp fix?", "options": [{"label": "Ship it now"}, {"label": "Ship it later"}]}]}

        with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=call_tool):
            said = self.run_for(120)
            self.assertEqual(said, ["Timer app in T3 asks: Shall I ship the lamp fix? Option one, Ship it now. Option two, Ship it later. Which shall it be?"])
            self.assertIn("Ship it now", self.answer("Ship it now"))
            self.assertEqual(sent, [{"q": "Ship it now"}])
            self.assertEqual(self.run_for(3600), [])

    def test_an_approval_is_named_but_never_given_by_voice(self):
        self.thread(state="asking", ask=cards.APPROVAL_ASK)
        with mock.patch("hub.parts.t3.t3link.call_tool", return_value={"requestIds": []}):
            self.assertEqual(self.run_for(120), [waiting.LINES["t3_approval"].format(title="Timer app")])
            question = questions.get(self.drawn[-1])
            self.assertEqual([waiting.reply_choice(question, text) for text in ("I will look", "ask me later", "approve it")],
                             [0, 1, None])
            self.assertEqual(self.answer(waiting.LABELS["look"]), waiting.LINES["look"])
            self.assertEqual(self.run_for(1800), [])

    def test_a_refused_line_is_tried_again_and_costs_nothing(self):
        self.card()
        self.accepts = False
        self.assertEqual(self.run_for(60), [])
        self.assertEqual(questions.pending("card-task-1"), [])
        self.accepts = True
        self.assertEqual(len(self.run_for(checkins.RETRY_S + 30)), 1)

    def test_a_question_that_cannot_be_read_never_holds_up_the_next(self):
        self.thread("mcp:a", "Timer app", "asking", {"id": "req-1", "question": "Shall I ship the lamp fix?", "options": ["Ship it now", "Ship it later"]})
        self.now += 5
        self.thread("mcp:b", "Garden lights")
        with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=OSError("off")):
            said = self.run_for(90)
        self.assertEqual(len(said), 1)
        self.assertIn("Garden lights", said[0])

    def test_more_options_than_a_card_holds_are_left_for_t3(self):
        self.thread(state="asking", ask={"id": "req-1", "question": "Which one shall I build?", "options": ["A1", "B2", "C3", "D4"]})
        options = [{"label": f"Plan {n}"} for n in range(5)]

        def call_tool(env, name, args, timeout=0):
            return {"requestIds": ["req-1"]} if args["action"] == "list" else {"questions": [{"question": "Which one shall I build?", "options": options}]}

        with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=call_tool):
            self.assertEqual(self.run_for(90), [waiting.LINES["t3_many"].format(title="Timer app")])

    def test_switched_off_nothing_is_said_and_it_still_counts(self):
        waiting.change(False)
        settings.set_setting("checkins.t3", "off")
        self.card()
        self.thread()
        self.assertEqual(self.run_for(600), [])
        self.assertEqual(len(needs.listed(self.now)), 2)


class HeldBackCase(Base):
    def test_every_reason_defers_and_loses_nothing(self):
        self.card()
        for name, held, free in (("screen", "locked", "unlocked"), ("ears", "listening", "asleep"), ("guests", True, False),
                                 ("busy", True, False)):
            with self.subTest(name=name):
                setattr(self, name, held)
                self.assertEqual(self.run_for(300), [])
                setattr(self, name, free)
        self.assertEqual(len(self.run_for(120)), 1)

    def test_night_waits_for_the_morning(self):
        self.card()
        with mock.patch.object(deskbox, "at_night", return_value=True):
            self.settle_in()
            self.present = False
            self.now += 200
            self.assertEqual(self.run_for(600), [])
        self.present = True
        self.assertEqual(len(self.run_for(120)), 1)

    def test_nothing_is_asked_seconds_after_a_turn_on_the_same_topic(self):
        self.card()
        self.settle_in()
        self.line("How is the parser rewrite going?")
        self.assertEqual(self.run_for(needs.TOPIC_S - 60), [])
        self.assertEqual(len(self.run_for(120)), 1)

    def test_a_turn_about_something_else_does_not_hold_it(self):
        self.card()
        self.settle_in()
        self.line("What is the weather?")
        self.assertEqual(len(self.run_for(45)), 1)

    def test_an_open_offer_goes_first(self):
        offer = questions.ask(deskcards.CONV, {"question": "Shall I put some music on?", "options": ["Yes, play some music", "No, keep it quiet"]}, ttl_s=600,
                              action={"kind": deskcards.KIND, "goal": "music"})
        self.card()
        self.assertEqual(self.run_for(300), [])
        questions.cancel(question_id=offer["id"])
        self.assertEqual(len(self.run_for(90)), 1)


class AwayCase(Base):
    def unanswered(self):
        self.card()
        self.assertEqual(len(self.run_for(90)), 1)
        self.present = False

    def test_away_from_the_start_he_is_asked_when_he_moves(self):
        self.present = False
        self.card()
        self.assertEqual(self.run_for(4 * 3600, step=60), [])
        self.present = True
        self.assertEqual(len(self.run_for(180)), 1)

    def test_no_answer_means_away_and_no_timer_repeats_it(self):
        self.unanswered()
        self.assertEqual(self.run_for(6 * 3600, step=60), [])
        self.assertEqual(len(needs.listed(self.now)), 1, "the question is still open")

    def test_speaking_to_him_brings_it_back_after_the_reply(self):
        self.unanswered()
        self.run_for(1800)
        self.present = True
        self.busy = True
        self.line("What is the weather?")
        self.assertEqual(self.run_for(60), [], "never over the reply")
        self.busy, self.ears = False, "speaking"
        self.assertEqual(self.run_for(60), [])
        self.ears = "asleep"
        again = self.run_for(45)
        self.assertEqual(len(again), 1)
        self.assertTrue(again[0].startswith(waiting.LINES["again"]))

    def test_the_desk_waking_after_idle_brings_it_back(self):
        self.unanswered()
        self.assertEqual(self.run_for(waiting.IDLE_S + 300), [])
        self.present = True
        self.assertEqual(len(self.run_for(120)), 1)

    def test_moving_on_without_a_word_is_no_return(self):
        self.card()
        self.run_for(90)
        self.assertEqual(self.run_for(3600), [], "he never left the desk and did not answer, so it waits")

    def test_a_long_turn_nobody_looked_through_is_no_return(self):
        self.card()
        self.run_for(300)
        self.busy = True
        self.assertEqual(self.run_for(waiting.IDLE_S + 300), [])
        self.busy = False
        self.assertEqual(self.run_for(900), [], "he sat there the whole time")

    def test_a_line_spoken_on_another_computer_is_no_return_to_the_desk(self):
        self.unanswered()
        self.run_for(600)
        self.line("What is the weather?", {"client": "ears", "device": "box-b"})
        self.assertEqual(self.run_for(900), [])
        self.line("What is the weather?", {"client": "ears", "device": devices.desk_host()})
        self.assertEqual(len(self.run_for(60)), 1)

    def test_unlocking_the_screen_brings_it_back(self):
        self.unanswered()
        self.run_for(300)
        self.screen = "locked"
        self.assertEqual(self.run_for(300), [])
        self.screen, self.present = "unlocked", True
        self.assertEqual(len(self.run_for(120)), 1)

    def test_a_line_from_the_phone_is_no_return_to_the_desk(self):
        self.unanswered()
        self.run_for(600)
        self.line("What is the weather?", {"client": "android"}, "api")
        self.assertEqual(self.run_for(900), [])

    def test_the_second_thing_is_not_asked_of_an_empty_room(self):
        self.unanswered()
        self.card("task-2", "Garden lights", {"question": "Order the long cable?", "options": ["Yes, order the cable", "No, skip the cable"]})
        self.assertEqual(self.run_for(3600), [])
        self.present = True
        self.assertEqual(len(self.run_for(90)), 1)


class NoNaggingCase(Base):
    def put_off(self, text):
        noted = waiting.put_off(text, self.now)
        self.line(text)
        return noted and noted[0]

    def test_later_is_respected(self):
        self.card()
        self.run_for(90)
        self.assertEqual(self.put_off("Ask me later, please."), waiting.LINES["later"])
        for _ in range(6):
            self.line("What is the weather?")
            self.assertEqual(self.run_for(1500), [])
        self.now += waiting.LATER_S[0]
        self.line("Good evening.")
        self.assertEqual(len(self.run_for(60)), 1)

    def test_a_named_time_is_kept(self):
        self.ask()
        self.run_for(90)
        self.assertEqual(self.put_off("Ask me in an hour."), waiting.LINES["later_at"].format(when="an hour"))
        self.assertEqual(self.run_for(1800), [])
        self.now += 2000
        self.line()
        self.assertEqual(len(self.run_for(60)), 1)

    def test_an_answer_ends_it(self):
        self.card()
        self.run_for(90)
        self.answer("Drop it")
        self.assertEqual(self.run_for(7200, step=60), [])
        card = db.get_task("task-1")
        self.assertEqual((card["state"], card["step"]), ("working", "You answered: Drop it"))
        self.assertEqual(needs.listed(self.now), [])

    def test_talking_about_something_else_lets_it_rest(self):
        self.ask()
        self.run_for(90)
        self.line("What is the weather?")
        self.assertEqual(self.run_for(1800), [])

    def test_only_a_line_that_means_later_puts_it_off(self):
        self.ask()
        self.run_for(90)
        for text in ("Hall A", "What does Online mean?", "Tomorrow we fly", "No"):
            self.assertIsNone(waiting.put_off(text, self.now), text)
        self.assertIsNone(waiting.put_off("Not now.", self.now, to=personas.MILIM), "said to her, his stays")
        self.assertEqual(waiting.put_off("Not now.", self.now, to=personas.DIABLO), (waiting.LINES["later"], personas.DIABLO))
        self.assertIsNone(waiting.put_off("Not now.", self.now), "nothing is being asked any more")


    def test_a_time_may_be_the_answer_itself(self):
        self.ask({"question": "When should I restart the server?", "options": ["Restart it now", "Restart it tonight"]}, persona=personas.MILIM)
        self.run_for(90)
        for text in ("In an hour.", "Later tonight", "Later today"):
            self.assertIsNone(waiting.put_off(text, self.now), text)
        self.assertEqual(waiting.put_off("Ask me in an hour.", self.now)[1], personas.MILIM)

    def test_not_now_to_something_else_puts_nothing_off(self):
        self.card()
        self.run_for(90)
        self.now += 10
        self.line("What is the weather?")
        self.assertIsNone(waiting.put_off("Not now.", self.now))

    def test_an_answer_whose_turn_failed_leaves_the_card_waiting(self):
        self.card()
        self.run_for(90)
        answered = self.answer("Drop it")
        self.assertEqual(needs.listed(self.now), [], "off the count at once")
        self.busy = True
        self.run_for(60)
        self.assertEqual(db.get_task("task-1")["state"], "waiting")
        questions.reopen(answered)
        self.busy = False
        self.assertEqual(len(needs.listed(self.now)), 1)
        self.run_for(60)
        self.assertEqual(db.get_task("task-1")["state"], "waiting")


class QueueCase(Base):
    def test_several_are_asked_one_after_another(self):
        self.ask()
        self.now += 5
        self.card()
        self.now += 5
        self.thread()
        self.assertEqual(len(self.run_for(120)), 1)
        self.answer("Hall A")
        second = self.run_for(60)
        self.assertEqual(len(second), 1)
        self.assertIn("Parser rewrite", second[0])
        self.answer("Keep it beside the new one")
        third = self.run_for(60)
        self.assertEqual(len(third), 1)
        self.assertIn("Timer app", third[0])

    def test_a_newer_question_never_drops_the_older(self):
        first = self.ask(origin="spoken aloud")
        self.now += 60
        with mock.patch.object(choices, "from_desk", return_value=True):
            self.run_for(30)
            second = self.ask(LUNCH)
            self.assertEqual(questions.get(first["id"])["state"], "superseded")
            self.assertEqual({n["id"] for n in needs.listed(self.now)}, {first["id"], second["id"]})
            self.run_for(30)
            self.line("Teal")
            questions.choose(questions.get(second["id"]), [0], "", "voice")
            said = self.run_for(60)
        self.assertEqual(len(said), 1)
        self.assertIn("team demo", said[0])
        self.assertEqual(questions.get(first["id"])["state"], "pending")
        self.assertEqual(self.drawn[-1], first["id"])

    def test_a_rephrased_question_replaces_the_older_for_good(self):
        self.ask()
        second = self.ask(dict(VENUE, question="So, where should the team demo happen then?"))
        self.assertEqual([q["id"] for q in questions.unanswered()], [second["id"]])

    def test_another_number_name_or_choice_is_another_question(self):
        yes = {"header": "Merge", "options": ["Merge it", "Wait for a review"]}
        cases = ((dict(yes, question="Merge pull request 12 into main?"), dict(yes, question="Merge pull request 14 into main?")),
                 (dict(yes, question="Send the monthly invoice mail to Alex today?"),
                  dict(yes, question="Send the monthly invoice mail to Robin today?")),
                 (VENUE, dict(VENUE, options=["Hall B", "Online"])),
                 (dict(yes, question="Shall I merge the lamp fix?", approval={"fields": [{"label": "Pull request", "value": "12"}]}),
                  dict(yes, question="Shall I merge the lamp fix?", approval={"fields": [{"label": "Pull request", "value": "14"}]})))
        for one, other in cases:
            with self.subTest(one=one["question"]):
                first, second = self.ask(one), self.ask(other)
                self.assertEqual({q["id"] for q in questions.unanswered()}, {first["id"], second["id"]})
                for question in (first, second):
                    questions.cancel(question_id=question["id"])

    def test_a_withdrawn_one_is_gone_even_while_it_waits_its_turn(self):
        first = self.ask()
        self.ask(LUNCH)
        self.assertEqual(questions.cancel("main", first["id"])["state"], "cancelled")
        self.assertEqual(len(needs.listed()), 1)

    def test_a_question_outlives_its_hour_but_a_plain_yes_no_longer_answers_it(self):
        question = self.ask()
        self.loop.tick(self.now)
        self.present = False
        self.run_for(2 * 3600, step=60)
        self.assertEqual(questions.get(question["id"])["state"], "pending")
        self.assertEqual(questions.live("main"), [])
        self.now = T0 + waiting.KEEP_S + 60
        self.assertEqual(questions.get(question["id"])["state"], "expired")

    def test_one_with_a_time_of_its_own_keeps_it(self):
        question = self.ask(ttl_s=300)
        self.loop.tick(self.now)
        self.now += 301
        self.assertEqual(questions.get(question["id"])["state"], "expired")


class CountCase(Base):
    def test_the_count_is_what_he_will_be_asked(self):
        self.ask()
        self.card()
        self.thread()
        questions.ask("reminder-1", {"question": "Water the plants", "options": ["I watered them", "Snooze the reminder"]}, action={"kind": "reminder"})
        questions.ask("web-1", dict(LUNCH))
        self.assertEqual(sorted(n["kind"] for n in needs.listed()), ["question", "question", "task", "task"])
        self.assertEqual(len(waiting.items()), 3, "a reminder says itself, so it is not asked again from here")
        self.run_for(90)
        self.assertEqual(len(needs.listed()), 4, "asking one does not count it twice")

    def test_a_card_that_repeats_an_open_question_counts_once(self):
        self.ask()
        self.card(ask={"question": VENUE["question"], "options": VENUE["options"]})
        self.assertEqual(len(needs.listed()), 1)

    def test_a_change_is_published_once(self):
        self.card()
        tasks.save("task-1", {"step": "Same question"})
        tasks.save("task-1", {"state": "done"})
        sent = [e["needs"] for e in self.events if e["kind"] == "needs"]
        self.assertEqual([len(n) for n in sent], [1, 0])

    def test_a_card_still_to_be_asked_does_not_expire(self):
        self.present = False
        self.card()
        self.loop.tick(self.now)
        self.now += tasks.ASKED_KEPT_S + 60
        self.assertEqual(tasks.sweep(self.now), [])
        self.now = T0 + waiting.KEEP_S + 60
        self.assertEqual([c["id"] for c in tasks.sweep(self.now)], ["task-1"])


class NeedsCase(Base):
    def ids(self):
        return [need["id"] for need in needs.listed()]

    def test_news_is_never_counted(self):
        questions.ask("offers-1", {"question": "Shall I put some music on?", "options": ["Yes, play some music", "No, keep it quiet"]},
                      action={"kind": "proactive", "goal": "music"})
        questions.ask("offers-2", {"question": "Did you water the fern?", "options": ["Yes, I watered it", "No, I haven't watered it"]},
                      action={"kind": "proactive", "checkin": "creatine"})
        tasks.save("task-done", {"title": "Index rebuilt", "state": "done", "step": "All files"})
        tasks.save("task-run", {"title": "Hub restarted", "state": "running"})
        self.assertEqual(needs.listed(), [])
        self.assertTrue(tasks.spoken_listing().startswith("nothing waiting on Alex"))

    def test_each_open_decision_is_counted_and_carries_its_question(self):
        made = [questions.ask(f"{kind}-1", {"question": f"Decide the {kind.replace('_', ' ')}?", "options": ["Yes, send it", "No, throw it away"]},
                              action={"kind": kind}) for kind in ("reminder", "mail", "pair_ask")]
        self.assertEqual(sorted(self.ids()), sorted(question["id"] for question in made))
        for need in needs.listed():
            self.assertEqual((need["kind"], need["question"]["id"], need["question"]["state"]), ("question", need["id"], "pending"))

    def test_an_item_leaves_once_it_is_dealt_with_anywhere(self):
        answered, withdrawn = self.ask(), self.ask(LUNCH)
        self.card()
        self.thread()
        self.assertEqual(len(self.ids()), 4)
        questions.choose(questions.put_again(questions.get(answered["id"])) or answered, [0], source="voice")
        self.assertNotIn(answered["id"], self.ids())
        questions.cancel(question_id=withdrawn["id"])
        self.assertNotIn(withdrawn["id"], self.ids())
        tasks.save("task-1", {"state": "done"})
        tasks.save("mcp:a", {"state": "done"})
        self.assertEqual(self.ids(), [])

    def test_a_question_that_stopped_mattering_leaves_by_itself(self):
        self.ask(dict(LUNCH, moot_after_min=30))
        self.loop.tick(self.now)
        self.now += 29 * 60
        self.assertEqual(len(self.ids()), 1)
        self.now += 2 * 60
        self.assertEqual(self.ids(), [])

    def test_a_card_that_repeats_a_question_is_still_waiting_on_him(self):
        question = self.ask()
        self.card(ask={"question": VENUE["question"], "options": VENUE["options"]})
        need, = needs.listed()
        self.assertEqual((need["id"], need["cards"]), (question["id"], ["task-1"]))
        listing = tasks.spoken_listing()
        self.assertIn("waiting: Parser rewrite", listing)
        self.assertNotIn("paused", listing)

    def test_only_a_let_go_the_hub_offers_itself_clears_a_card(self):
        self.card(ask={"question": "Retry the upload?", "options": ["Retry the upload", questions.LET_GO]})
        self.assertNotIn("dismiss", tasks.public(db.get_task("task-1"))["ask"]["options"][1])
        self.run_for(90)
        self.assertEqual(questions.quiet_options(questions.get(self.drawn[-1])), [])
        held = tasks.clean_ask({"id": "finish-1-1", "question": "Resume it?", "options": ["Resume it", "Let it go"]})
        self.assertEqual([o.get("dismiss", False) for o in held["options"]], [False, True])

    def test_the_list_is_the_same_after_a_restart(self):
        self.ask()
        self.card()
        questions.ask("reminder-1", {"question": "Water the plants", "options": ["I watered them", "Snooze the reminder"]}, action={"kind": "reminder"})
        before = needs.listed()
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.assertEqual(needs.listed(), before)

    def test_list_tasks_names_what_the_count_counts(self):
        self.ask()
        self.card()
        questions.ask("reminder-1", {"question": "Water the plants", "options": ["I watered them", "Snooze the reminder"]}, action={"kind": "reminder"})
        listing = tasks.spoken_listing()
        self.assertTrue(listing.startswith(f"{len(needs.listed())} waiting on Alex"), listing)
        for words in ("Where should the team demo happen?", "Water the plants", "Parser rewrite"):
            self.assertIn(words, listing)


class ServerCase(Base):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        for patch in (mock.patch.object(server, "publish"),
                      mock.patch.object(server.lockguard, "for_turn", return_value=mock.Mock(restricted=False))):
            patch.start()
            self.addCleanup(patch.stop)
        self.brain = mock.AsyncMock(return_value=brains.Turn(text="Done.", backend="claude"))
        patch = mock.patch.object(server.brains, "ask", self.brain)
        patch.start()
        self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def say(self, text):
        return self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": "voice"}).json()

    def lines(self):
        return [(m["role"], m["text"]) for m in db.messages_since(0)]

    def test_a_tap_lets_a_card_go_without_a_word(self):
        self.card(ask=None, step="needs the licence text")
        reply = self.client.post("/v1/tasks/task-1/dismiss", headers=HEADERS)
        self.assertEqual((reply.status_code, reply.json()["task"]["state"]), (200, "done"))
        self.assertEqual((needs.listed(), self.lines()), ([], []))
        self.brain.assert_not_called()
        self.assertEqual(self.client.post("/v1/tasks/task-1/dismiss", headers=HEADERS).status_code, 409)

    def test_a_locked_desk_cannot_clear_a_card(self):
        self.card(ask=None, step="needs the licence text")
        with mock.patch.object(server.lockguard, "for_turn", return_value=mock.Mock(restricted=True)):
            reply = self.client.post("/v1/tasks/task-1/dismiss", headers=HEADERS)
        self.assertEqual(reply.status_code, 423)
        self.assertEqual(db.get_task("task-1")["state"], "waiting")

    def test_a_thread_that_asks_stays_until_t3_answers_it(self):
        self.thread(state="asking", ask={"id": "req-1", "question": "Shall I ship the lamp fix?", "options": ["Ship it now", "Ship it later"]})
        reply = self.client.post("/v1/tasks/mcp:a/dismiss", headers=HEADERS)
        self.assertEqual(reply.status_code, 409)
        self.assertEqual([need["id"] for need in needs.listed()], ["mcp:a"])

    def test_let_it_go_on_a_card_stays_out_of_the_chat(self):
        self.card(ask=None, step="needs the licence text")
        self.run_for(90)
        question = questions.get(self.drawn[-1])
        index = [o["label"] for o in question["options"]].index(waiting.LABELS["let_go"])
        before = self.lines()
        reply = self.client.post(f"/v1/questions/{question['id']}/answer", headers=HEADERS,
                                 json={"choices": [index], "source": "desktop"})
        self.assertEqual((reply.status_code, reply.json()["quiet"], reply.json()["reply"]), (200, True, ""))
        self.assertEqual(db.get_task("task-1")["state"], "done")
        self.assertEqual((needs.listed(), self.lines()), ([], before))
        self.brain.assert_not_called()

    def test_a_refused_tap_leaves_a_pushed_aside_question_parked(self):
        first = self.ask()
        self.ask(LUNCH)
        self.assertEqual(questions.get(first["id"])["state"], "superseded")
        url = f"/v1/questions/{first['id']}/answer"
        with mock.patch.object(server.lockguard, "for_turn", return_value=mock.Mock(restricted=True)):
            locked = self.client.post(url, headers=HEADERS, json={"choices": [0], "source": "desktop"})
        wrong = self.client.post(url, headers=HEADERS, json={"choices": [7], "source": "desktop"})
        self.assertEqual((locked.status_code, wrong.status_code), (423, 400))
        self.assertEqual(questions.get(first["id"])["state"], "superseded")
        self.assertEqual(self.client.post(url, headers=HEADERS, json={"choices": [0], "source": "desktop"}).status_code, 200)
        self.assertEqual(questions.get(first["id"])["state"], "answered")

    def test_needs_are_served_with_the_clock(self):
        self.card()
        body = self.client.get("/v1/needs", headers=HEADERS).json()
        self.assertEqual([n["title"] for n in body["needs"]], ["Parser rewrite"])
        self.assertIn("now", body)

    def test_the_switch_round_trips(self):
        self.assertTrue(self.client.get("/v1/proactive", headers=HEADERS).json()["asks"])
        self.assertFalse(self.client.post("/v1/proactive", headers=HEADERS, json={"asks": False}).json()["asks"])
        self.assertFalse(waiting.enabled())

    def test_a_spoken_later_needs_no_brain(self):
        self.card()
        self.run_for(90)
        self.assertEqual(self.say("not now")["reply"], waiting.LINES["later"])
        self.brain.assert_not_called()

    def test_a_spoken_pick_on_a_card_reaches_the_brain_with_the_card_named(self):
        self.card()
        self.run_for(90)
        self.say("drop it")
        told = self.brain.call_args.args[1]
        self.assertIn("Drop it", told)
        self.assertIn("task-1", told)

    def test_a_spoken_let_go_settles_the_thread(self):
        self.thread()
        self.run_for(90)
        with mock.patch.object(t3settle, "settle", return_value=True):
            self.assertEqual(self.say("just let it go")["reply"], t3settle.WORDS["reply_let_go"])
        self.brain.assert_not_called()
        self.assertEqual((t3store.get_watch("mcp:a")["state"], db.get_task("mcp:a")["state"]), ("settled", "done"))

    def test_a_yes_to_something_else_never_answers_the_thread(self):
        ask = {"id": "finish-1", "question": "Timer app is finished, but pull request 7 is still open. Should this be merged?",
               "options": ["Merge it", "Leave it open"]}
        self.thread(ask=ask)
        self.run_for(90)
        question = questions.get(self.drawn[-1])
        self.assertEqual(checkins.reply_choice(question, "yes"), 0)
        self.now += 5
        with mock.patch.object(t3settle, "answer") as told:
            self.say("what is the weather like")
            self.now += 5
            self.say("yes")
            told.assert_not_called()
        self.assertEqual(checkins.reply_choice(question, "merge it"), 0)

    def test_another_line_leaves_the_thread_question_open(self):
        self.thread()
        self.run_for(90)
        self.say("what is the weather like")
        self.assertEqual(questions.get(self.drawn[-1])["state"], "pending")

    def test_the_question_asked_last_takes_the_yes(self):
        self.ask(dict(VENUE, options=["Yes, in Hall A", "No, online"]))
        self.now += 30
        self.card(ask={"question": "Order the long cable?", "options": ["Yes, order the cable", "No, skip the cable"]})
        self.run_for(90)
        self.answer("Yes, in Hall A")
        self.run_for(60)
        self.assertEqual(answering.open_in("main")[0]["about"]["task"], "task-1")


class WordsCase(unittest.TestCase):
    def test_later(self):
        for text in ("later", "Maybe later.", "not now, thanks", "ask me again later", "another time", "no, not right now"):
            self.assertTrue(waiting.is_later(text)[0], text)
        for text in ("no", "the later one", "tomorrow", "later is better than now for the launch"):
            self.assertFalse(waiting.is_later(text)[0], text)

    def test_let_go(self):
        for text in ("let it go", "Just let it go, please.", "never mind", "forget it"):
            self.assertTrue(needs.is_let_go(text), text)
        for text in ("don't let it go", "let it run", "go"):
            self.assertFalse(needs.is_let_go(text), text)

    def test_every_line_keeps_the_house_style(self):
        for text in (*waiting.LINES.values(), *waiting.LABELS.values()):
            self.assertNotRegex(text, "[\u2013\u2014]")
            self.assertIsNone(personas.valid(text))


class DueReminderCase(Base):
    def away(self, text):
        client = f"remind-task-7-{int(self.now)}-{int(self.now)}"
        with mock.patch.object(duereminders, "own_row", return_value={"text": text, "kind": "remind"}):
            duereminders.arrive(client, text, now=self.now)
        duereminders.note(client, state="away", why="he was away from the desk")
        return client

    def test_one_that_came_while_he_was_away_is_brought_up_at_the_desk_once(self):
        client = self.away("Water the plants.")
        self.assertEqual([n["text"] for n in needs.listed(self.now)], ["Water the plants."])
        self.settle_in()
        said = self.run_for(600)
        self.assertEqual(said, ["From earlier: Water the plants."])
        self.assertEqual(self.run_for(3 * 3600, step=60), [])
        found = duereminders.entry(client)
        self.assertEqual(questions.get(found["question"])["state"], "pending")
        self.assertEqual([n["text"] for n in needs.listed(self.now)], ["Water the plants."])

    def test_a_meeting_hours_ago_is_asked_about_once_and_never_announced(self):
        self.away("Meeting with Alex and Robin, in 30 minutes. Have your notes ready.")
        self.now += 8 * 3600
        duereminders.Loop().drop_passed(self.now)
        self.assertEqual([item["text"] for item in waiting.items(self.now)], ["How was the meeting with Alex and Robin?"])
        self.assertEqual(needs.listed(self.now), [])
        self.settle_in()
        self.assertEqual(self.run_for(900), ["How was the meeting with Alex and Robin?"])
        self.assertEqual(needs.listed(self.now), [])
        self.assertEqual(self.run_for(3 * 3600, step=60), [])

    def test_a_wake_up_hours_ago_is_not_mentioned(self):
        self.away("Time to get ready and head out.")
        self.now += 5 * 3600
        self.settle_in()
        self.assertEqual(self.run_for(1800), [])

    def test_it_waits_for_a_fitting_moment(self):
        self.away("Water the plants.")
        self.busy = True
        self.settle_in()
        self.assertEqual(self.run_for(600), [])
        self.busy = False
        settings.set_setting("reminders.speak", "off")
        self.assertEqual(self.run_for(600), [])
        settings.set_setting("reminders.speak", "on")
        self.assertEqual(len(self.run_for(600)), 1)


if __name__ == "__main__":
    unittest.main()
