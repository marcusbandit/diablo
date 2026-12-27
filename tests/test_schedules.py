"""Scheduled work on the hub: runs, retries, what a restart leaves, the mirror of the reminder service, and the routes."""

import asyncio
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from hub import agent, answering, brains, closing, db, deliver, devices, duty, gatekeeper, lockguard, questions, route, server
from hub.parts.telegram import bot
from hub.parts.desktop import deskcards
from hub.parts.reminders import reminders
from hub.parts.reminders import cards as schedulecards
from hub.parts.reminders import schedules, scheduling

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


def about(number=4, **more):
    return {"id": number, "kind": "task", "text": "Sort the notes", "recurrence": "daily", "due_at": time.time(),
            "missed": 0, "manual": False, "late": False, "source": "app", "options": {}, **more}


def turn(text="Sorted.", **more):
    return brains.Turn(backend="claude", text=text, **more)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        schedules.active.clear()
        schedules._tasks.clear()
        self.addCleanup(schedules.active.clear)
        schedules._read.update(at=0.0, ok=False, error="")
        self.asked = []
        self.answers = []
        for target, name, fake in ((brains, "ask", self.ask), (brains, "reset", self.reset), (gatekeeper, "phone", self.ping)):
            patch = mock.patch.object(target, name, new=fake)
            patch.start()
            self.addCleanup(patch.stop)
        self.closed = []
        self.pings = []

    async def ask(self, conv, text, **kwargs):
        self.asked.append({"conv": conv, "text": text, **kwargs})
        found = self.answers.pop(0) if self.answers else turn()
        if callable(found):
            found = await found()
        if isinstance(found, Exception):
            raise found
        return found

    async def reset(self, conv):
        self.closed.append(conv)

    async def ping(self, spec):
        self.pings.append(spec)
        return {"state": "done"}

    async def settle(self):
        while schedules._tasks:
            await asyncio.gather(*schedules._tasks)

    def due(self, client_id="task-4-100-100", **more):
        """An occurrence arrives and everything it starts runs to its end."""
        async def go():
            found = about(**more)
            words = found["text"] if found["kind"] == "message" else f"[scheduled task #4] Do this now:\n{found['text']}"
            took = schedules.arrive(words, client_id, found)
            await self.settle()
            return took

        return asyncio.run(go())

    def later(self, now=None):
        async def go():
            schedules.take_up(now)
            await self.settle()

        asyncio.run(go())

    def state(self, client_id="task-4-100-100"):
        return schedules.one_run(client_id)

    def room(self):
        return [(m["role"], m["text"]) for m in db.get_messages(20)]


class TestRuns(Case):
    def test_a_run_answers_in_his_room_with_his_own_words_above_it(self):
        self.assertTrue(self.due())
        self.assertEqual(self.room(), [("user", "Sort the notes"), ("assistant", "Sorted.")])
        self.assertEqual(self.asked[0]["conv"], brains.MAIN)
        self.assertEqual(self.asked[0]["text"], "Sort the notes")
        self.assertEqual(self.asked[0]["notes"], ["[scheduled task #4] Do this now:"])
        self.assertEqual(self.asked[0]["message_id"], db.get_messages(5)[0]["id"])
        self.assertNotIn("pick", self.asked[0])
        run = self.state()
        self.assertEqual((run["state"], run["reply"], run["attempt"]), ("done", "Sorted.", 1))
        self.assertEqual(run["message"], db.get_messages(5)[-1]["id"])

    def test_the_same_occurrence_runs_once(self):
        self.assertTrue(self.due())
        self.assertFalse(self.due())
        self.assertEqual(len(self.asked), 1)

    def test_a_message_he_wrote_ahead_is_his_own_line(self):
        self.due(kind="message", text="What is on tomorrow?")
        self.assertEqual(self.asked[0]["text"], "What is on tomorrow?")
        self.assertIn("wrote this message ahead", self.asked[0]["notes"][0])
        self.assertEqual(self.room()[0], ("user", "What is on tomorrow?"))

    def test_one_for_the_history_leaves_the_room_alone(self):
        self.due(options={"lands": "history"})
        self.assertEqual(self.room(), [])
        self.assertEqual(self.asked[0]["conv"], "schedule-4")
        self.assertNotIn("message_id", self.asked[0])
        self.assertEqual(self.closed, ["schedule-4"])
        self.assertEqual(self.state()["reply"], "Sorted.")

    def test_its_own_model_and_level(self):
        self.due(options={"model": "claude-opus-5-6", "effort": "high"})
        self.assertEqual(self.asked[0]["pick"], ("claude-opus-5-6", "high"))

    def test_the_phone_rings_only_when_he_asked_for_it(self):
        self.due()
        self.assertEqual(self.pings, [])
        self.due("task-4-200-200", options={"notify": True, "name": "Notes"})
        self.assertEqual(self.pings, [{"op": "notify", "title": "Notes", "text": "Sorted.", "label": "schedule"}])

    def test_a_ping_the_phone_never_takes_changes_nothing(self):
        with mock.patch.object(gatekeeper, "phone", new=mock.AsyncMock(side_effect=OSError("asleep"))):
            self.due(options={"notify": True})
        self.assertEqual(self.state()["state"], "done")

    def test_a_question_waits_for_him_and_is_always_in_the_room(self):
        async def asks():
            asked = questions.ask("schedule-4", {"header": "Notes", "question": "Which ones shall I keep?",
                                                 "options": [{"label": "Old"}, {"label": "New"}]})
            return turn("Which ones shall I keep?", objects=[questions.public(asked)])

        self.answers = [asks]
        self.due(options={"lands": "history"})
        self.assertEqual(self.state()["state"], "needs_input")
        self.assertEqual(self.room(), [("assistant", "Which ones shall I keep?")])
        questions.choose(questions.pending("schedule-4")[0], [0])
        self.assertEqual(self.state()["state"], "done")

    def test_a_turn_that_breaks_or_says_nothing_is_a_failed_run(self):
        self.answers = [RuntimeError("no such tool"), turn("")]
        self.due()
        self.assertEqual((self.state()["state"], self.state()["error"]), ("failed", "no such tool"))
        self.assertIn("no such tool", self.room()[-1][1])
        self.due("task-4-200-200")
        self.assertEqual(self.state("task-4-200-200")["state"], "failed")
        self.assertEqual(self.room()[-1][1], agent.FALLBACK)

    def test_it_runs_on_no_standby(self):
        with mock.patch.object(duty, "is_standby", return_value=True):
            schedules._add_run({"client_id": "task-4-1-1", "schedule": 4, "kind": "task", "title": "x", "text": "x",
                                "due": time.time(), "state": "retry", "next_try": 0, "hub": schedules.host()})
            self.later()
        self.assertEqual(self.asked, [])


class TestRetries(Case):
    DOWN = "API Error: 529 overloaded_error"

    def test_a_model_out_of_reach_is_tried_after_5_15_and_30_minutes(self):
        self.answers = [turn("", error=self.DOWN) for _ in range(4)]
        self.due()
        waits = []
        for _ in range(3):
            run = self.state()
            self.assertEqual((run["state"], run["error"]), ("retry", schedules.UNREACHED))
            waits.append(round((run["next_try"] - time.time()) / 60))
            before = len(self.asked)
            self.later(run["next_try"] - 1)
            self.assertEqual(len(self.asked), before)
            self.later(run["next_try"] + 1)
        self.assertEqual(waits, [5, 15, 30])
        self.assertEqual((self.state()["state"], self.state()["attempt"]), ("failed", 4))
        self.assertEqual([role for role, _ in self.room()], ["user", "assistant"])

    def test_the_second_try_answers_the_same_line(self):
        self.answers = [turn("", error=self.DOWN), turn("Sorted at last.")]
        self.due()
        self.later(time.time() + 301)
        self.assertEqual(self.room(), [("user", "Sort the notes"), ("assistant", "Sorted at last.")])
        self.assertEqual(self.asked[0]["message_id"], self.asked[1]["message_id"])

    def test_work_already_begun_is_never_done_twice(self):
        self.answers = [turn("", error=self.DOWN, steps=["mail_agent: Robin"])]
        self.due()
        self.assertEqual(self.state()["state"], "failed")

    def test_only_a_model_out_of_reach_is_tried_again(self):
        for error, again in (("usage limit reached", True), ("connection refused", True), ("stopped", False),
                             ("the request was refused", False)):
            self.assertEqual(schedules.unreached(turn("", error=error)), again, error)
        self.assertTrue(schedules.unreached(turn(brains.SIGN_IN_NOTE)))
        self.assertTrue(schedules.unreached(turn("", error="login", auth=True)))
        self.assertFalse(schedules.unreached(turn("The connection timed out, you said?")))

    def test_the_error_a_turn_ends_on_is_no_answer(self):
        self.answers = [turn(self.DOWN, error=self.DOWN), turn("I will not.", error="I will not.")]
        self.due()
        self.assertEqual(self.state()["state"], "retry")
        self.due("task-5-1-1", number=5)
        self.assertEqual((self.state("task-5-1-1")["state"], self.state("task-5-1-1")["error"]), ("failed", "I will not."))

    def test_a_fallback_that_reaches_nobody_is_tried_again_unless_work_was_done(self):
        self.answers = [turn(agent.FALLBACK, unreached="no route"), turn(agent.FALLBACK, unreached="no route", acted=True),
                        turn(agent.FALLBACK)]
        self.due()
        self.assertEqual(self.state()["state"], "retry")
        for number in (5, 6):
            self.due(f"task-{number}-1-1", number=number)
            self.assertEqual((self.state(f"task-{number}-1-1")["state"], self.state(f"task-{number}-1-1")["reply"]), ("failed", ""))

    def test_the_next_occurrence_takes_the_place_of_a_retry(self):
        self.answers = [turn("", error=self.DOWN)]
        self.due()
        self.due("task-4-200-200")
        self.assertEqual((self.state()["state"], self.state()["error"]), ("did_not_run", schedules.OVERTAKEN))
        self.assertEqual(self.state("task-4-200-200")["state"], "done")
        self.later(time.time() + 9999)
        self.assertEqual(len(self.asked), 2)


class TestOneAtATime(Case):
    def test_one_waits_for_the_run_before_it_and_a_third_does_not_run(self):
        async def go():
            gate, seen = asyncio.Event(), {}

            async def slow():
                await gate.wait()
                return turn("First.")

            self.answers = [slow, turn("Second.")]
            schedules.arrive("x", "task-4-1-1", about())
            await asyncio.sleep(0.01)
            schedules.arrive("x", "task-4-2-2", about())
            self.assertFalse(schedules.arrive("x", "task-4-3-3", about()))
            schedules.arrive("x", "task-5-1-1", about(5))
            seen.update({n: self.state(f"task-4-{n}-{n}")["state"] for n in (1, 2, 3)})
            schedules.take_up()
            gate.set()
            await self.settle()
            return seen

        self.assertEqual(asyncio.run(go()), {1: "running", 2: "waiting", 3: "did_not_run"})
        self.assertEqual([self.state(f"task-4-{n}-{n}")["state"] for n in (1, 2)], ["done", "done"])
        self.assertEqual(self.state("task-5-1-1")["state"], "done")
        self.assertEqual(len(self.asked), 3)

    def test_a_waiting_run_replaces_one_that_would_be_tried_again(self):
        async def go():
            gate = asyncio.Event()

            async def down():
                await gate.wait()
                return turn("", error="overloaded")

            self.answers = [down]
            schedules.arrive("x", "task-4-1-1", about())
            await asyncio.sleep(0.01)
            schedules.arrive("x", "task-4-2-2", about())
            gate.set()
            await self.settle()

        asyncio.run(go())
        self.assertEqual(self.state("task-4-1-1")["state"], "did_not_run")
        self.assertEqual(self.state("task-4-2-2")["state"], "done")


class TestRestart(Case):
    def left(self, client_id="task-4-1-1", **more):
        said = db.add_message("schedule", "user", "Sort the notes", {"section": "diablo", "client_id": client_id})
        schedules._add_run({"client_id": client_id, "schedule": 4, "kind": "task", "title": "Notes", "text": "Sort the notes",
                            "recurrence": "daily", "due": time.time() - 60, "state": "running", "attempt": 1, "said": said,
                            "hub": schedules.host(), **more})

    def test_a_run_a_stopped_hub_left_is_taken_up_once_and_told_so(self):
        self.left()
        self.later()
        self.assertEqual(self.asked[0]["notes"], [schedules.RESUMED])
        self.assertEqual(self.state("task-4-1-1")["state"], "done")
        self.assertEqual(self.room(), [("user", "Sort the notes"), ("assistant", "Sorted.")])

    def test_one_cut_off_twice_has_failed(self):
        self.left(resumed=1)
        self.later()
        self.assertEqual(self.asked, [])
        self.assertEqual((self.state("task-4-1-1")["state"], self.state("task-4-1-1")["error"]), ("failed", schedules.CUT_OFF))

    def test_one_from_two_days_ago_is_left_alone(self):
        self.left(started=time.time() - 2 * 86400)
        self.later()
        self.assertEqual(self.asked, [])

    def test_a_late_run_cut_off_moments_ago_is_taken_up(self):
        self.left(due=time.time() - 2 * 86400, started=time.time() - 20)
        self.later()
        self.assertEqual(self.state("task-4-1-1")["state"], "done")

    def test_a_hub_that_stops_leaves_its_runs_for_the_next_start(self):
        self.addCleanup(closing.reset)

        async def stopped(end):
            closing.begin()
            if isinstance(end, Exception):
                raise end
            return end

        for number, end in ((4, turn("", error="claude exited with code -15")), (5, RuntimeError("no process"))):
            closing.reset()
            client_id = f"task-{number}-1-1"
            self.answers = [lambda end=end: stopped(end)]
            self.due(client_id, number=number)
            self.assertEqual(self.state(client_id)["state"], "running")
            self.later()
            self.assertEqual(self.state(client_id)["state"], "running")
            closing.reset()
            self.later()
            self.assertEqual((self.state(client_id)["state"], self.asked[-1]["notes"][-1]), ("done", schedules.RESUMED))
        self.assertEqual([role for role, _ in self.room()], ["user", "assistant"] * 2)

    def test_his_line_is_never_said_twice(self):
        self.left(said=None)
        self.later()
        self.assertEqual(self.room(), [("user", "Sort the notes"), ("assistant", "Sorted.")])

    def test_one_already_answered_is_only_closed(self):
        self.left()
        deliver.store("Sorted.", "scheduled", client_id="task-4-1-1", source="schedule")
        self.later()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.state("task-4-1-1")["reply"], "Sorted.")

    def test_a_run_of_another_hub_never_starts_from_a_copy_of_its_database(self):
        self.left(hub="other-box")
        self.left("task-5-1-1", schedule=5, state="retry", next_try=0, hub="other-box")
        self.later()
        self.assertEqual(self.asked, [])
        self.assertEqual({self.state(each)["state"] for each in ("task-4-1-1", "task-5-1-1")}, {"failed"})

    def test_the_service_posting_it_again_starts_nothing(self):
        self.left()
        self.assertFalse(self.due("task-4-1-1"))
        self.assertEqual(self.asked, [])


class Service(Case):
    """The hub against the real remind CLI on a store of its own."""

    def setUp(self):
        super().setUp()
        self.env = {**os.environ, "PYTHONPATH": str(ROOT / "reminders"), "REMIND_DB": str(Path(self.tmp.name) / "reminders.db"),
                    "DIABLO_TIMEZONE": "Europe/Copenhagen"}
        for patch in (mock.patch.object(reminders, "run", side_effect=self.remind), mock.patch.object(schedules, "FRESH_S", 0)):
            patch.start()
            self.addCleanup(patch.stop)
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app, headers=HEADERS)
        his = mock.patch.object(devices, "his", return_value=True)
        his.start()
        self.addCleanup(his.stop)

    def test_the_hubs_token_writes_no_schedule(self):
        with mock.patch.object(devices, "his", return_value=False):
            self.assertEqual(self.client.post("/v1/schedules", json={"kind": "task", "text": "x", "due": "08:00", "repeat": "daily"}).status_code, 403)
            self.assertEqual(self.client.patch("/v1/schedules/1", json={"text": "x"}).status_code, 403)
        self.assertEqual(self.client.get("/v1/schedules").json()["schedules"], [])

    def remind(self, argv):
        done = subprocess.run([sys.executable, "-m", "diablo_reminders", "--json", *argv], capture_output=True, text=True, env=self.env)
        return json.loads(done.stdout.strip().splitlines()[-1]) if done.stdout.strip() else {"ok": False, "error": done.stderr}

    def python(self, code):
        done = subprocess.run([sys.executable, "-c", "from datetime import datetime, timezone, timedelta\n"
                               "from diablo_reminders import scheduler\nfrom diablo_reminders.store import Store\n"
                               "now = datetime.now(timezone.utc)\nstore = Store()\n" + code], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)

    def add(self, **more):
        reply = self.client.post("/v1/schedules", json={"kind": "task", "text": "Sort the notes", "due": "08:00", "repeat": "daily", **more})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()["schedule"]


class TestSchedules(Service):
    def test_add_list_change_and_delete(self):
        made = self.add(name="Notes", model="claude-opus-5-6", effort="high", lands="history", notify=True)
        self.assertEqual({key: made[key] for key in ("title", "kind", "recurrence", "status", "model", "effort", "lands", "notify")},
                         {"title": "Notes", "kind": "task", "recurrence": "daily", "status": "active", "model": "claude-opus-5-6",
                          "effort": "high", "lands": "history", "notify": True})
        self.assertTrue(made["time"].endswith("08:00"))
        url = f"/v1/schedules/{made['id']}"
        changed = self.client.patch(url, json={"due": "09:30", "repeat": "weekdays", "notify": False, "effort": ""}).json()["schedule"]
        self.assertEqual((changed["recurrence"], changed["notify"], changed["effort"], changed["model"], changed["title"]),
                         ("weekdays", False, "", "claude-opus-5-6", "Notes"))
        self.assertTrue(changed["time"].endswith("09:30"))
        self.assertEqual(self.client.post(f"{url}/pause").json()["schedule"]["status"], "paused")
        listed = self.client.get("/v1/schedules").json()
        self.assertEqual([(row["id"], row["status"]) for row in listed["schedules"]], [(made["id"], "paused")])
        self.assertTrue(listed["writable"])
        self.assertEqual(self.client.post(f"{url}/resume").json()["schedule"]["status"], "active")
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertEqual(self.client.get("/v1/schedules").json()["schedules"], [])

    def test_words_that_look_like_flags_and_every_shape_of_time(self):
        self.assertEqual(self.add(text="--all of it")["text"], "--all of it")
        self.assertEqual(self.add(repeat="cron 0 9 * * 1-5", due="")["recurrence"], "cron 0 9 * * 1-5")
        self.assertIsNone(self.add(repeat="manual", due="")["next"])
        self.assertEqual(self.add(repeat="every 3h")["recurrence"], "every 3h")
        self.assertEqual(self.add(kind="message", repeat="none", due="2099-01-02T09:00")["kind"], "message")

    def test_a_change_that_does_not_fit_says_why(self):
        for body, said in (({"text": " "}, "text"), ({"due": ""}, "time"), ({"repeat": "cron nope"}, ""), ({"effort": "huge"}, "effort"),
                           ({"model": "a b"}, "model"), ({"lands": "roof"}, "lands"), ({"due": "2001-01-01T08:00", "repeat": "none"}, "passed")):
            reply = self.client.post("/v1/schedules", json={"kind": "task", "text": "x", "due": "08:00", "repeat": "daily", **body})
            self.assertEqual(reply.status_code, 400, body)
            self.assertIn(said, reply.json()["detail"])
        self.assertEqual(self.client.patch("/v1/schedules/99", json={"text": "x"}).status_code, 404)
        self.assertEqual(self.client.post("/v1/schedules/99/run").status_code, 404)
        self.assertEqual(self.client.get("/v1/schedules", headers={"X-Diablo-Token": "no"}).status_code, 403)

    def test_a_retry_goes_with_the_schedule_he_pauses(self):
        made = self.add()
        client_id = f"task-{made['id']}-1-1"
        self.answers = [turn("", error="overloaded")]
        self.due(client_id, number=made["id"])
        self.assertEqual(self.state(client_id)["state"], "retry")
        self.client.post(f"/v1/schedules/{made['id']}/pause")
        self.assertEqual((self.state(client_id)["state"], self.state(client_id)["error"]), ("did_not_run", schedules.WHY["paused"]))

    def test_a_run_that_has_started_is_not_called_off_by_a_pause(self):
        made = self.add()
        client_id = f"task-{made['id']}-1-1"
        self.answers = [turn("", error="overloaded")]
        self.due(client_id, number=made["id"])
        held = schedules._runs("client_id = ?", (client_id,))
        schedules._set_run(client_id, state="running")
        with mock.patch.object(schedules, "_runs", return_value=held):
            schedules.act(made["id"], "pause")
        self.assertEqual(self.state(client_id)["state"], "running")

    def tried_by_the_service(self, number):
        """The service claimed an occurrence and could not hand it to the hub. Its client id."""
        self.python(f"""
store.conn.execute("UPDATE reminders SET next_due = ? WHERE id = {number}", ((now - timedelta(minutes=2)).timestamp(),))
each, = store.claim_due(now)
store.begin_attempt(each, now)
store.mark_retry(each, "the hub did not answer", now.timestamp() + 60)
""")
        schedules.sync()
        run, = [each for each in schedules.history() if each["schedule"] == number]
        self.assertEqual(run["state"], "retry")
        return run["id"]

    def test_what_the_service_could_not_hand_over_still_runs_when_it_comes(self):
        made = self.add()
        client_id = self.tried_by_the_service(made["id"])
        self.assertTrue(self.due(client_id, number=made["id"]))
        self.assertFalse(self.due(client_id, number=made["id"]))
        schedules.sync()
        self.assertEqual((self.state(client_id)["state"], self.state(client_id)["reply"], len(self.asked)), ("done", "Sorted.", 1))

    def test_what_the_service_still_tried_is_closed_with_its_schedule(self):
        made = self.add()
        client_id = self.tried_by_the_service(made["id"])
        self.client.delete(f"/v1/schedules/{made['id']}")
        self.assertEqual((self.state(client_id)["state"], self.state(client_id)["next_try"]), ("did_not_run", None))

    def test_two_changes_at_once_are_both_kept(self):
        made = self.add()
        changes = [threading.Thread(target=schedules.edit, args=(made["id"],), kwargs=each)
                   for each in ({"notify": True}, {"model": "claude-opus-5-6"})]
        for each in changes:
            each.start()
        for each in changes:
            each.join()
        now, = schedules.listing()["schedules"]
        self.assertEqual((now["notify"], now["model"]), (True, "claude-opus-5-6"))

    def test_an_old_read_never_lands_over_a_newer_change(self):
        made = self.add()
        reading, go_on = threading.Event(), threading.Event()
        tell = schedules._tell

        def slow(argv):
            found = tell(argv)
            if threading.current_thread() is late and argv[0] == "overview":
                reading.set()
                go_on.wait(0.5)
            return found

        late = threading.Thread(target=schedules.sync)
        with mock.patch.object(schedules, "_tell", side_effect=slow):
            late.start()
            reading.wait(10)
            schedules.act(made["id"], "pause")
            go_on.set()
            late.join()
        self.assertEqual(json.loads(schedules._rows("SELECT data FROM schedules")[0]["data"])["status"], "paused")

    def test_what_is_no_text_or_no_number_is_refused(self):
        made = self.add()
        for change in ({"text": "a\0b"}, {"name": "a\0b"}, {"due": "a\0b"}):
            self.assertEqual(self.client.patch(f"/v1/schedules/{made['id']}", json=change).status_code, 400, change)
        with self.assertRaises(schedules.Problem) as lone:
            schedules.create("task", "\ud800", "08:00")
        self.assertEqual(lone.exception.status, 400)
        self.assertEqual(self.client.post(f"/v1/schedules/{2 ** 70}/run").status_code, 422)
        self.assertEqual(self.client.get(f"/v1/schedules/runs?schedule={2 ** 70}").status_code, 422)

    def test_a_retry_goes_with_a_schedule_deleted_elsewhere(self):
        made = self.add()
        client_id = f"task-{made['id']}-1-1"
        self.answers = [turn("", error="overloaded")]
        self.due(client_id, number=made["id"])
        self.remind(["cancel", str(made["id"])])
        schedules.sync()
        self.later(time.time() + 301)
        self.assertEqual(self.state(client_id)["state"], "did_not_run")
        self.assertEqual(len(self.asked), 1)

    def test_run_now_goes_through_the_service_and_back(self):
        made = self.add()
        self.client.post(f"/v1/schedules/{made['id']}/run")
        posted = Path(self.tmp.name) / "posted.json"
        self.python("import json\nclass Sender:\n    def send(self, text, meta=None):\n"
                    f"        open({str(posted)!r}, 'w').write(json.dumps([text, meta]))\nscheduler.deliver_ready(store, Sender(), now)\n")
        text, meta = json.loads(posted.read_text())

        async def go():
            schedules.arrive(text, meta["client_id"], meta["schedule"])
            await self.settle()

        asyncio.run(go())
        listed = self.client.get("/v1/schedules").json()
        self.assertEqual([(run["state"], run["manual"], run["schedule"]) for run in listed["runs"]], [("done", True, made["id"])])
        self.assertEqual(listed["schedules"][0]["last"]["state"], "done")
        self.assertEqual(self.asked[0]["text"], "Sort the notes")
        self.assertIn("he asked for it now", self.asked[0]["notes"][0])
        whole = self.client.get(f"/v1/schedules/runs/{meta['client_id']}").json()["run"]
        self.assertEqual((whole["text"], whole["reply"]), ("Sort the notes", "Sorted."))
        self.assertEqual(self.client.get("/v1/schedules/runs/task-9-9-9").status_code, 404)

    def test_reminders_and_what_never_ran_are_in_the_history(self):
        self.python("class Sender:\n    def send(self, text, meta=None):\n        return None\n"
                    "from diablo_reminders import schedule\nearly = now - timedelta(hours=5)\n"
                    "due = schedule.parse_due('+1h', early)\n"
                    "store.add('Stretch', due, now=early)\nstore.add('Mail Robin', due, now=early, kind='task')\n"
                    "scheduler.tick(store, Sender(), now)\n")
        runs = {run["title"]: run for run in self.client.get("/v1/schedules").json()["runs"]}
        self.assertEqual((runs["Stretch"]["state"], runs["Stretch"]["kind"]), ("done", "remind"))
        self.assertEqual((runs["Mail Robin"]["state"], runs["Mail Robin"]["error"]), ("did_not_run", schedules.WHY["too_late"]))

    def test_nothing_is_written_when_nothing_changed(self):
        self.add()
        schedules.sync()
        before = db._conn.total_changes
        schedules.sync()
        self.assertEqual(db._conn.total_changes, before)

    def test_a_standby_shows_the_copy_and_changes_nothing(self):
        made = self.add()
        with mock.patch.object(duty, "is_standby", return_value=True), \
                mock.patch.object(duty, "now", {**duty.now, "state": "active"}):
            reminders.run.reset_mock()
            listed = self.client.get("/v1/schedules").json()
            self.assertEqual([row["id"] for row in listed["schedules"]], [made["id"]])
            self.assertFalse(listed["writable"])
            for call in (self.client.post("/v1/schedules", json={"kind": "task", "text": "x", "due": "+1h"}),
                         self.client.post(f"/v1/schedules/{made['id']}/run"), self.client.delete(f"/v1/schedules/{made['id']}"),
                         self.client.post("/v1/scheduled", json={"text": "x", "client_id": "task-4-1-1"})):
                self.assertEqual(call.status_code, 503)
            reminders.run.assert_not_called()

    def test_an_older_service_still_shows_the_list_it_left(self):
        with mock.patch.object(reminders, "run", return_value={"ok": False, "error": "remind failed: invalid choice: 'overview'"}):
            listed = self.client.get("/v1/schedules").json()
        self.assertEqual((listed["schedules"], listed["writable"], listed["error"]), ([], False, schedules.OUTDATED))

    def test_old_runs_are_let_go(self):
        for number, age in ((1, 1), (2, schedules.KEEP_DAYS + 1)):
            schedules._add_run({"client_id": f"task-{number}-1-1", "schedule": number, "kind": "task", "title": "x", "text": "x",
                                "due": time.time() - age * 86400, "state": "done"})
        schedules.prune()
        self.assertEqual([run["schedule"] for run in schedules.history()], [1])


class TestFromChat(Service):
    """schedule_work, list_schedules and change_schedule, over the hub's own routes."""

    def tool(self, tool, /, conv="main", **arguments):
        def request(method, url, json=None, headers=None, timeout=None):
            return self.client.request(method, "/v1" + url.split("/v1", 1)[1], json=json, headers=headers)

        with mock.patch.object(scheduling, "get_config", return_value={"hub_token": TOKEN}):
            return scheduling.call(tool, arguments, conv, "telegram", request=request)

    def tap(self, choice):
        asked, = schedulecards.waiting()
        reply = self.client.post(f"/v1/questions/{asked['id']}/answer", json={"choices": [choice], "client_id": f"tap-{asked['id']}"})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()["reply"]

    def shown(self):
        card, = schedulecards.waiting()
        return {field["label"]: field["value"] for field in card["approval"]["fields"]}

    def listed(self):
        return self.client.get("/v1/schedules").json()["schedules"]

    def test_nothing_is_set_until_he_confirms_the_card(self):
        said = self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00", repeat="weekdays", name="Notes", effort="high")
        self.assertIn("no new turn comes", said)
        self.assertEqual(self.listed(), [])
        self.assertEqual((self.shown()["Task"], self.shown()["When"]), ("Notes", "every weekday at 08:00"))
        self.assertNotIn("Phone", self.shown())
        self.assertEqual(schedulecards.waiting()[0]["approval"]["body"], "Sort the notes")
        posted = db.get_messages(1)[0]
        self.assertEqual([block["kind"] for block in posted["meta"]["objects"]], ["question"])
        self.assertIn("Notes", self.tap(0))
        row = self.listed()[0]
        self.assertEqual((row["title"], row["recurrence"], row["effort"], row["source"]), ("Notes", "weekdays", "high", "diablo"))

    def test_no_leaves_it(self):
        self.tool("schedule_work", kind="message", text="How did it go?", due="+2h")
        self.tap(1)
        self.assertEqual(self.listed(), [])

    def test_two_hours_from_now_counts_from_when_he_asked(self):
        self.tool("schedule_work", kind="message", text="How did it go?", due="+2h")
        self.assertRegex(schedulecards.waiting()[0]["action"]["draft"]["due"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")

    def test_a_time_that_does_not_fit_puts_up_no_card(self):
        self.assertIn("not done", self.tool("schedule_work", kind="task", text="x", due="2001-01-01T08:00"))
        self.assertIn("needs a time", self.tool("schedule_work", kind="task", text="x"))
        self.assertIn("not done", self.tool("schedule_work", kind="task", text="x", repeat="cron nope"))
        self.assertEqual(schedulecards.waiting(), [])

    def test_the_card_shows_all_that_his_yes_sets(self):
        tomorrow = (dt.datetime.now(schedules.owner.zone()) + dt.timedelta(days=1)).strftime("%Y-%m-%d")
        self.tool("schedule_work", kind="message", text="How did it go?", due=f"{tomorrow}T15:00", notify=True, lands="history")
        shown = self.shown()
        self.assertEqual((shown["Message"], shown["Phone"], shown["Answer"]), ("How did it go?", "Notify my phone", "History only"))
        self.assertTrue(shown["When"].endswith("at 15:00"))
        self.tap(0)
        self.assertEqual((self.listed()[0]["kind"], self.listed()[0]["time"]), ("message", f"{tomorrow}T15:00"))

    def test_a_clock_time_is_settled_when_the_card_goes_up(self):
        for repeat in ("none", "weekly", "daily"):
            self.tool("schedule_work", kind="task", text=f"Sort them, {repeat}", due="08:00", repeat=repeat)
        self.assertEqual(len(schedulecards.waiting()), 3)
        for card in schedulecards.waiting():
            self.assertRegex(card["action"]["draft"]["due"], r"^\d{4}-\d\d-\d\dT08:00$")

    def test_a_long_task_can_be_read_whole_before_his_yes(self):
        text = "\n".join(f"Line {n} of what to do" for n in range(30))
        self.tool("schedule_work", kind="task", text=text, due="08:00")
        card, whole = db.get_messages(1)[0]["meta"]["objects"]
        self.assertTrue(card["approval"]["cut"])
        self.assertEqual(whole["code"], text)

    def test_a_yes_in_the_chat_counts_as_a_tap(self):
        for line, count in (("yes", 1), ("Put it on the schedule", 2), ("no", 2)):
            self.tool("schedule_work", kind="task", text=f"Sort the notes {count} {line}", due="08:00", repeat="daily")
            reply = self.client.post("/v1/chat", json={"text": line, "source": "fleet"})
            self.assertEqual((reply.status_code, reply.json()["backend"]), (200, "schedule"), reply.text)
            self.assertEqual((len(self.listed()), schedulecards.waiting()), (count, []))
        self.assertEqual(self.asked, [])

    def test_a_yes_that_waited_in_line_sets_nothing(self):
        early = time.time()
        time.sleep(0.01)
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00", repeat="daily")
        for client_id, written in (("before", early), ("after", time.time())):
            line = {"text": "yes", "source": "web", "client_id": client_id}
            asyncio.run(server.run_queued(line, {"master": True}, written=written))
        self.assertEqual((self.listed(), len(schedulecards.waiting()), len(self.asked)), ([], 1, 2))
        self.tap(0)
        self.assertEqual(len(self.listed()), 1)

    def test_a_yes_that_can_mean_something_else_leaves_the_card(self):
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00")
        self.assertEqual(answering.card_said("yes and put the light on")[0], None)
        self.assertEqual(answering.card_said("yes", now=time.time() + answering.CARD_SAID_S + 60)[0], None)
        self.assertEqual(answering.card_said("yes")[1], 0)
        self.tool("schedule_work", kind="task", text="Sort the mail", due="08:00")
        self.assertEqual(answering.card_said("yes")[0], None)
        questions.cancel(question_id=schedulecards.waiting()[0]["id"])
        questions.ask("main", {"header": "Lamp", "question": "Shall I turn it off?", "options": ["Yes, turn it off", "No, leave it on"]}, now=time.time() + 1)
        self.assertEqual(answering.card_said("yes")[0], None)

    def test_a_yes_to_a_later_question_in_plain_words_is_not_for_the_card(self):
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00")
        self.assertEqual(answering.card_said("yes please")[1], 0)
        db.add_message("fleet", "user", "what is on the list?", {"section": "elsewhere"})
        self.assertEqual(answering.card_said("yes please")[1], 0)
        db.add_message("fleet", "user", "what is on the list?", {"section": "diablo"})
        db.add_message("fleet", "assistant", "Milk. Shall I clear the list?", {"section": "diablo"})
        self.assertEqual(answering.card_said("yes please"), (None, None))
        self.tap(0)
        self.assertEqual(len(self.listed()), 1)

    def test_a_yes_to_what_the_reply_asks_after_the_card_is_not_for_the_card(self):
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00")
        db.add_message("fleet", "assistant", "Milk. Shall I clear the list?", {"section": "elsewhere"})
        db.add_message("fleet", "assistant", "The card is up and waits for your yes.", {"section": "diablo"})
        self.assertEqual(answering.card_said("yes")[1], 0)
        db.add_message("fleet", "assistant", "The card is up. Shall I also clear the list?", {"section": "diablo"})
        self.assertEqual(answering.card_said("yes"), (None, None))
        self.client.post("/v1/chat", json={"text": "yes", "source": "fleet"})
        self.assertEqual((self.listed(), len(schedulecards.waiting()), len(self.asked)), ([], 1, 1))
        self.tap(0)
        self.assertEqual(len(self.listed()), 1)

    def test_a_command_question_counts_from_when_he_could_read_it(self):
        words = "Shall I restart the example service?"
        plain = questions.ask("main", {"header": "Command", "question": words, "options": ["Yes, restart it", "No, leave it running"]})
        questions._put(dict(plain, plain=True), expect="pending")
        time.sleep(0.01)
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00")
        self.assertLess(questions.stamp(plain), questions.stamp(schedulecards.waiting()[0]))
        self.assertEqual(answering.card_said("yes"), (None, None))
        reply = db.add_message("fleet", "assistant", words, {"section": "elsewhere"})
        questions._put(dict(questions.get(plain["id"]), message=reply), expect="pending")
        self.assertEqual(answering.card_said("yes"), (None, None))
        questions.cancel(question_id=plain["id"])
        self.assertEqual(answering.card_said("yes")[1], 0)

    def says_yes(self, reply, room, asks=None):
        """How many schedules are set after a turn in this room asks this, puts a card up and replies, and he then says yes."""
        for card in schedulecards.waiting():
            questions.cancel(question_id=card["id"])

        async def go():
            if asks:
                questions.ask("main", asks, turn="t1")
                time.sleep(0.01)
            schedulecards.propose({"kind": "task", "text": "Sort the notes", "due": "08:00"})
            return turn(reply, objects=questions.claim("main", 0, "t1") if asks else [])

        self.answers.append(go)
        for line in ("sort the notes at eight", "yes"):
            self.assertEqual(self.client.post("/v1/chat", json={"text": line, "source": "fleet", "section": room}).status_code, 200)
        return len(self.listed())

    def test_a_yes_in_any_room_is_for_what_was_asked_last_there(self):
        for room in ("diablo", "home"):
            self.assertEqual(self.says_yes("The card is up. Shall I also clear the list?", room), 0, room)
        self.assertEqual(self.says_yes("The card waits for your yes.", "home"), 1)
        self.assertEqual(self.says_yes("The card waits for your yes.", "diablo"), 2)

    def test_a_yes_in_a_room_that_never_heard_of_the_card_is_not_for_it(self):
        db.add_message("fleet", "assistant", "The lamp is on. Shall I dim it?", {"section": "home"})
        time.sleep(0.01)
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00")
        self.assertEqual(answering.card_said("yes", room="home"), (None, None))
        self.assertEqual(answering.card_said("yes")[1], 0)

    def test_a_question_that_hangs_under_the_reply_comes_after_the_card(self):
        asks = {"header": "List", "question": "Shall I clear the list?", "options": ["Yes, clear the list", "No, keep the list"]}
        self.assertEqual(self.says_yes("The card waits for your yes.", "diablo", asks), 0)

    def test_a_telegram_reply_to_an_older_message_is_not_for_the_card(self):
        def replies(number):
            # A voice note has no text.
            message = mock.AsyncMock(reply_to_message=mock.Mock(message_id=number, text=None, caption=None))
            return asyncio.run(bot.card_said(message, "yes"))

        for number in (7, 8):
            self.tool("schedule_work", kind="task", text=f"Sort the notes {number}", due="08:00")
            self.assertFalse(replies(number))
            questions._put(dict(schedulecards.waiting()[0], telegram={"message": 7}), expect="pending")
            self.assertFalse(replies(3))
            self.assertTrue(replies(number))
        self.assertEqual(len(self.listed()), 2)

    def test_a_yes_goes_to_what_he_was_asked_last(self):
        offer = questions.ask(deskcards.CONV, {"header": "Music", "question": "Shall I play some?", "options": ["Yes, play some music", "No, keep it quiet"]},
                              action={"kind": deskcards.KIND, "act": "none"}, now=time.time() - 5)
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00")
        self.assertTrue(answering.asked_since(offer))
        self.assertEqual(answering.card_said("yes")[1], 0)
        questions.cancel(question_id=offer["id"])
        questions.ask(deskcards.CONV, {"header": "Music", "question": "Shall I play some?", "options": ["Yes, play some music", "No, keep it quiet"]},
                      action={"kind": deskcards.KIND, "act": "none"}, now=time.time() + 1)
        self.assertEqual(answering.card_said("yes"), (None, None))

    def test_only_the_very_same_takes_the_place_of_its_card(self):
        for due in ("08:00", "08:00", "20:00"):
            self.tool("schedule_work", kind="task", text="Sort the notes", due=due, repeat="daily")
        self.assertEqual(len(schedulecards.waiting()), 2)

    def test_two_changes_to_one_schedule_come_on_one_card(self):
        number = self.add()["id"]
        self.tool("change_schedule", id=number, action="edit", text="Sort the mail")
        self.tool("change_schedule", id=number, action="edit", repeat="weekdays")
        self.assertEqual((self.shown()["When"], schedulecards.waiting()[0]["approval"]["body"]), ("every weekday at 08:00", "Sort the mail"))
        self.tap(0)
        self.assertEqual((self.listed()[0]["text"], self.listed()[0]["recurrence"]), ("Sort the mail", "weekdays"))

    def test_a_cron_one_starts_on_the_date_the_card_shows(self):
        start = (dt.date.today() + dt.timedelta(days=60)).isoformat()
        self.tool("schedule_work", kind="task", text="Sort the notes", due=f"{start}T00:00", repeat="cron 0 9 * * *")
        first = self.shown()["First run"]
        self.tap(0)
        self.assertEqual(schedulecards.local_words(self.listed()[0]["next"]), first)
        self.assertTrue(self.listed()[0]["next"].startswith(start))

    def test_telegram_gets_the_card_and_its_tap_counts(self):
        message = mock.AsyncMock(reply_to_message=None)
        app = mock.MagicMock(bot=mock.AsyncMock())
        app.bot.send_message.return_value = mock.MagicMock(message_id=7)
        with mock.patch.object(bot, "_app", app), mock.patch.object(bot, "owner", return_value="1"):
            for line in ("tap", "yes"):
                body = {"kind": "task", "text": f"Sort the notes, {line}", "due": "08:00", "repeat": "daily", "origin": "telegram"}
                self.assertEqual(self.client.post("/v1/schedules/propose", json=body).status_code, 200)
                card, = schedulecards.waiting()
                self.assertEqual(card["telegram"]["message"], 7)
                if line == "yes":
                    self.assertTrue(asyncio.run(bot.card_said(message, "yes")))
                    continue
                query = mock.AsyncMock(data=f"q:{card['id']}:0")
                with mock.patch.object(bot, "allowed", return_value=True):
                    asyncio.run(bot._on_question_tap(mock.MagicMock(callback_query=query), None))
                query.message.reply_text.assert_awaited_once()
        self.assertEqual(len(self.listed()), 2)
        self.assertFalse(asyncio.run(bot.card_said(message, "yes")))

    def test_an_edit_shows_the_time_it_will_get(self):
        saturday = self.add(due="2026-01-03T09:00", repeat="weekly")
        self.tool("change_schedule", id=saturday["id"], action="edit", due="08:00", text="Sort the mail")
        self.assertEqual(self.shown()["When"], "every Saturday at 08:00")
        self.tap(0)
        self.assertEqual(self.listed()[0]["repeats"], "every Saturday at 08:00")
        self.tool("change_schedule", id=saturday["id"], action="edit", repeat="none")
        self.assertTrue(self.shown()["When"].startswith("Saturday "))
        self.tap(0)
        self.assertEqual(self.listed()[0]["recurrence"], "none")
        cron = self.add(due="", repeat="cron 0 9 * * 1")
        self.assertIn("no clock time", self.tool("change_schedule", id=cron["id"], action="edit", due="08:00", text="Sort the mail"))

    def test_a_card_for_a_schedule_that_changed_since_sets_nothing(self):
        number = self.add()["id"]
        self.tool("change_schedule", id=number, action="edit", repeat="weekdays")
        self.client.patch(f"/v1/schedules/{number}", json={"due": "17:30"})
        self.assertIn("has changed since", self.tap(0))
        self.assertEqual((self.listed()[0]["recurrence"], self.listed()[0]["repeats"]), ("daily", "every day at 17:30"))

    def test_a_yes_while_the_service_is_away_keeps_the_card(self):
        self.tool("schedule_work", kind="task", text="Sort the notes", due="08:00")
        card, = schedulecards.waiting()
        with mock.patch.object(reminders, "run", return_value={"ok": False, "error": "remind failed: no such file"}):
            reply = self.client.post(f"/v1/questions/{card['id']}/answer", json={"choices": [0], "client_id": "first"})
        self.assertEqual(reply.status_code, 503)
        self.tap(0)
        self.assertEqual(len(self.listed()), 1)

    def test_a_model_can_be_left_to_the_hub_again(self):
        number = self.add(model="claude-opus-5-6", effort="high")["id"]
        self.tool("change_schedule", id=number, action="edit", model="", effort="")
        self.assertEqual((self.listed()[0]["model"], self.listed()[0]["effort"]), ("", ""))

    def test_pause_resume_move_and_delete_are_done_at_once(self):
        number = self.add(name="Brief")["id"]
        self.assertIn("paused", self.tool("change_schedule", id=number, action="pause"))
        self.assertIn('"active"', self.tool("change_schedule", id=number, action="resume"))
        self.assertIn("at 09:15", self.tool("change_schedule", id=number, action="edit", due="09:15"))
        self.assertIn("Brief", self.tool("list_schedules"))
        self.assertIn("nothing has run", self.tool("list_schedules", history=True))
        self.tool("change_schedule", id=number, action="delete")
        self.assertEqual(self.tool("list_schedules"), "nothing is scheduled")
        self.assertIn("no such schedule", self.tool("change_schedule", id=99, action="run"))

    def test_new_words_or_a_new_cadence_ask_first(self):
        number = self.add(name="Brief", effort="high")["id"]
        self.tool("change_schedule", id=number, action="edit", text="Sort the mail")
        self.assertEqual(self.listed()[0]["text"], "Sort the notes")
        self.tap(0)
        self.tool("change_schedule", id=number, action="edit", repeat="weekdays")
        self.tap(0)
        row = self.listed()[0]
        self.assertEqual((row["text"], row["recurrence"], row["title"], row["effort"]), ("Sort the mail", "weekdays", "Brief", "high"))

    def test_a_card_the_service_refuses_says_why(self):
        number = self.add()["id"]
        self.tool("change_schedule", id=number, action="edit", text="Sort the mail")
        self.remind(["cancel", str(number)])
        self.assertIn("no such schedule", self.tap(0))

    def test_a_mail_changes_nothing(self):
        self.assertIn("not done", self.tool("schedule_work", conv="mail-task-3", kind="task", text="x", due="+1h"))
        self.assertIn("not done", self.tool("change_schedule", conv="mail-task-3", id=1, action="delete"))

    def test_only_the_hub_itself_proposes(self):
        with mock.patch.object(devices, "authorized", return_value={"master": False, "device": {"name": "phone"}}):
            self.assertEqual(self.client.post("/v1/schedules/propose", json={"kind": "task", "text": "x", "due": "+1h"}).status_code, 403)

    def test_a_locked_desk_schedules_nothing(self):
        self.assertTrue(lockguard.allowed("mcp__diablo__list_schedules"))
        for name in ("schedule_work", "change_schedule"):
            self.assertFalse(lockguard.allowed(f"mcp__diablo__{name}"))

    def test_the_next_times_before_anything_is_set(self):
        found = self.client.get("/v1/schedules/when", params={"due": "08:00", "repeat": "daily", "count": 2}).json()
        self.assertEqual((found["repeats"], len(found["next"])), ("every day at 08:00", 2))
        later = self.add(due=f"{dt.date.today() + dt.timedelta(days=9)}T09:00", repeat="none")
        asked = {"due": "09:00", "repeat": "daily"}
        told = self.client.get("/v1/schedules/when", params={**asked, "id": later["id"]}).json()
        self.assertNotEqual(told["next"][0], self.client.get("/v1/schedules/when", params=asked).json()["next"][0])
        self.assertEqual(told["next"][0], self.client.patch(f"/v1/schedules/{later['id']}", json=asked).json()["schedule"]["next"])
        for repeat in ("cron nope", "daily", "none"):
            self.assertEqual(self.client.get("/v1/schedules/when", params={"due": "", "repeat": repeat}).status_code, 400, repeat)

    def test_ideas_come_from_what_is_on_and_go_as_he_adds_them(self):
        with mock.patch.object(schedules.components, "on", side_effect=lambda part: part in ("reminders", "mail")):
            ideas = self.client.get("/v1/schedules").json()["ideas"]
            self.assertEqual([idea["id"] for idea in ideas], ["brief", "mail", "week"])
            for idea in ideas:
                self.add(name=idea["title"], text=idea["text"], due=idea["due"], repeat=idea["repeat"])
            self.assertEqual(self.client.get("/v1/schedules").json()["ideas"], [])


class TestPick(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_the_model_of_a_schedule_holds_with_the_router_on_and_off(self):
        for on in (True, False):
            with mock.patch.object(route, "enabled", return_value=on):
                found = brains.pick_tier(brains.MAIN, "sort the notes", None, "scheduled task", pick=("claude-opus-5-6", "high"))
                self.assertEqual((found.model, found.effort), ("claude-opus-5-6", "high"))
                level = brains.pick_tier(brains.MAIN, "sort the notes", None, "scheduled task", pick=("", "xhigh"))
                self.assertEqual(level.effort, "xhigh")
                self.assertTrue(level.model)

    def test_a_picked_model_brings_no_hand_off_back_with_the_router_off(self):
        with mock.patch.object(route, "enabled", return_value=False):
            found = brains.pick_tier(brains.MAIN, "Fix the bug in the timer app and refactor the code", None, "scheduled task",
                                     pick=("claude-opus-5-6", ""))
        self.assertEqual((found.model, found.handoff, found.direct), ("claude-opus-5-6", None, None))


class TestFallback(unittest.TestCase):
    def test_a_fallback_says_when_it_reached_nobody(self):
        def run_agent(text, cfg, brain, ctx):
            ctx.update(unreached="no route", acted=True)
            return agent.FALLBACK, []

        with mock.patch.object(agent, "run_agent", side_effect=run_agent):
            found = asyncio.run(brains.run_api("main", "Sort the notes", "scheduled task"))
        self.assertEqual((found.unreached, found.acted), ("no route", True))


if __name__ == "__main__":
    unittest.main()
