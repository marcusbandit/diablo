"""The workout card is hands-free: spoken commands, the card's remote, snoozes, the hub's direct route."""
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
sys.path.insert(0, str(ROOT / "pushup"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cardctl  # noqa: E402
from hub.parts.workout import cardwords  # noqa: E402
from test_modules import ModuleCase  # noqa: E402
from test_pushup_rename import load_pushup  # noqa: E402


class TestSpokenCommands(unittest.TestCase):
    def test_what_he_says_on_the_floor(self):
        cases = {
            "Diablo, start the timer.": ("start", None),
            "start": ("start", None),
            "Diablo start": ("start", None),
            "okay diablo, go": ("start", None),
            "I'm ready": ("start", None),
            "start the countdown please": ("countdown", None),
            "count me in": ("countdown", None),
            "Diablo, pause.": ("pause", None),
            "pause the timer": ("pause", None),
            "hold on": ("pause", None),
            "resume": ("resume", None),
            "keep going": ("resume", None),
            "Diablo, stop": ("stop", None),
            "I'm done": ("stop", None),
            "Diablo, can I snooze this for five minutes?": ("snooze", 5),
            "snooze this for 10 minutes": ("snooze", 10),
            "snooze it": ("snooze", 5),
            "snooze for half an hour": ("snooze", 30),
            "not now": ("snooze", 5),
            "remind me later": ("snooze", 5),
            "Diablo, remove this exercise.": ("remove", None),
            "can you remove this exercise from my list please": ("remove", None),
            "take this off my list": ("remove", None),
            "take this exercise out of the rotation": ("remove", None),
            "get rid of that move": ("remove", None),
            "I don't want to do this exercise anymore": ("remove", None),
            "stop giving me this one": ("remove", None),
            "undo": ("undo", None),
            "undo that": ("undo", None),
            "put it back on the list": ("undo", None),
        }
        for line, want in cases.items():
            with self.subTest(line=line):
                self.assertEqual(cardwords.command(line), want)

    def test_everything_else_goes_on_as_before(self):
        for line in ("pause the music", "start a new thread in diablo", "what time is it", "stop the music",
                     "start the dishwasher", "I did 10 of these", "snooze my alarm for five minutes",
                     "remind me to call mum tomorrow", "go to sleep", "that's it", "later", "not", "",
                     "remove it", "remove that", "take that off the list", "remove that from my list", "take it off the list", "remove the milk from the list", "remove dips from my list", "take it off",
                     "put it back in the fridge", "undo the last commit"):
            with self.subTest(line=line):
                self.assertIsNone(cardwords.command(line))

    def test_the_spoken_answers_fill_in_their_numbers(self):
        self.assertIn("40", cardwords.spoken({"said": "stopped", "n": 40}))
        self.assertIn("10", cardwords.spoken({"said": "snoozed", "m": 10}))
        self.assertEqual(cardwords.spoken({}), cardwords.SAY["no_card"])
        for line in cardwords.SAY.values():
            self.assertNotIn("\u2014", line)
            self.assertNotIn("\u2013", line)


class TestCardRemote(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name in ("CARD", "CONTROL"):
            patch = mock.patch.object(cardctl, name, Path(self.tmp.name) / name.lower())
            patch.start()
            self.addCleanup(patch.stop)

    def test_no_card_means_no_card(self):
        self.assertIsNone(cardctl.read_state())
        self.assertEqual(cardctl.run("start"), {"said": "no_card"})

    def test_a_dead_cards_state_is_not_a_card(self):
        cardctl.CARD.write_text(json.dumps({"pid": 2 ** 22 + 12345, "phase": "ready"}))
        self.assertIsNone(cardctl.read_state())
        cardctl.clear_state(os.getpid())
        self.assertFalse(cardctl.CARD.exists())

    def test_a_command_is_taken_once_and_only_by_a_card_born_before_it(self):
        order = cardctl.send("snooze", 300)
        self.assertEqual(order["minutes"], cardctl.SNOOZE_MAX)
        self.assertIsNone(cardctl.take(None, born=order["ts"] + 5))
        self.assertEqual(cardctl.take(None, born=order["ts"] - 5)["id"], order["id"])
        self.assertIsNone(cardctl.take(order["id"], born=order["ts"] - 5))
        self.assertIsNone(cardctl.take(None, born=order["ts"] - 60, now=order["ts"] + 60))

    def test_the_card_answers_and_the_sender_hears_it(self):
        cardctl.write_state({"kind": "card", "phase": "ready"})
        born = time.time() - 1
        stop = threading.Event()

        def card():
            seen = None
            while not stop.is_set():
                order = cardctl.take(seen, born)
                if order:
                    seen = order["id"]
                    cardctl.write_state({"kind": "card", "phase": "countdown", "ack": order["id"], "said": "countdown", "n": 10})
                time.sleep(0.02)

        thread = threading.Thread(target=card, daemon=True)
        thread.start()
        self.addCleanup(lambda: (stop.set(), thread.join()))
        self.assertEqual(cardctl.run("countdown"), {"said": "countdown", "n": 10})
        self.assertEqual(cardwords.spoken(cardctl.run("countdown")), "Take your position. 10 seconds.")

    def test_a_card_that_never_answers_is_unreachable(self):
        cardctl.write_state({"kind": "card", "phase": "ready"})
        self.assertEqual(cardctl.run("pause", wait=0.2), {"said": "unreachable"})


class TestSnoozes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = load_pushup(Path(self.tmp.name))
        self.cfg = {**self.m.load_config(), "sound": False, "earliest": "00:00"}
        self.media = []
        for name, fn in (("pause_videos", lambda: (self.media.append("pause"), [{"name": "mpv"}])[1]),
                         ("resume", lambda ps: self.media.append(("play", len(ps))))):
            patch = mock.patch.object(self.m, name, side_effect=fn)
            patch.start()
            self.addCleanup(patch.stop)

    def run_through(self, *replies):
        calls, it = [], iter(replies)

        def fake(args, env=None, stop=None):
            calls.append(args)
            reply = next(it)
            return reply if isinstance(reply, str) else json.dumps(reply)

        paused = [{"name": "mpv"}]
        with mock.patch.object(self.m, "overlay", side_effect=fake):
            text = self.m.through_snoozes(["--options", "[]"], None, None, self.cfg, "hip flexor stretch", paused)
        return text, calls, paused

    def test_a_snoozed_card_waits_in_the_corner_then_comes_back(self):
        text, calls, paused = self.run_through({"result": "snooze", "minutes": 5}, {"result": "rested"},
                                               {"result": "done", "did": 40, "exercise": "hip flexor stretch"})
        self.assertEqual(json.loads(text)["did"], 40)
        bubble = calls[1]
        self.assertEqual(bubble[bubble.index("--rest-for") + 1], "300")
        self.assertIn("--snoozed", bubble)
        self.assertIn("Hip flexor stretch", bubble[bubble.index("--next") + 1])
        self.assertEqual(calls[2], calls[0])
        self.assertEqual(self.media, [("play", 1), "pause"])
        self.assertEqual(paused, [{"name": "mpv"}])

    def test_letting_a_snoozed_card_go_is_a_pass(self):
        text, _, _ = self.run_through({"result": "snooze", "minutes": 10}, {"result": "end"})
        self.assertEqual(json.loads(text), {"result": "pass", "exercise": "hip flexor stretch"})

    def test_a_snooze_can_be_snoozed_again(self):
        _, calls, _ = self.run_through({"result": "snooze", "minutes": 5}, {"result": "snooze", "minutes": 15},
                                       {"result": "rested"}, {"result": "skip"})
        self.assertEqual([c[c.index("--rest-for") + 1] for c in calls[1:3]], ["300", "900"])

    def test_a_lock_while_snoozed_closes_it(self):
        text, _, _ = self.run_through({"result": "snooze", "minutes": 5}, "stopped")
        self.assertEqual(text, "stopped")

    def test_a_snoozed_rest_rests_longer(self):
        replies = iter([json.dumps({"result": "snooze", "minutes": 3}), json.dumps({"result": "rested"})])
        calls = []
        with mock.patch.object(self.m, "overlay", side_effect=lambda a, env=None, stop=None: (calls.append(a), next(replies))[1]):
            text = self.m.rest_through_snoozes(90, ["--next", "Next"], None, None)
        self.assertEqual(json.loads(text)["result"], "rested")
        self.assertEqual([c[1] for c in calls], ["90", "180"])

    def test_the_get_ready_countdown_is_ten_seconds_by_default(self):
        self.assertEqual(self.m.load_config()["get_ready"], 10)


class TestHubRoute(ModuleCase):
    def runner(self, state, answer):
        calls = []

        def run(argv, **_):
            calls.append(argv[-1])
            out = answer if any(f" card {c}" in argv[-1] for c in cardwords.COMMANDS) else state
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(out) + "\n", stderr="")

        return run, calls

    def test_a_command_with_a_card_up_runs_with_no_brain_turn(self):
        from hub.parts.workout import workout

        run, calls = self.runner({"kind": "card", "phase": "ready"}, {"said": "started"})
        self.assertEqual(workout.card_turn("Diablo, start the timer", run=run), cardwords.SAY["started"])
        self.assertIn("pushup/pushup card start --json", calls[-1])

    def test_no_card_up_leaves_the_line_to_the_brain(self):
        from hub.parts.workout import workout

        run, calls = self.runner({"phase": "none"}, {"said": "no_card"})
        self.assertIsNone(workout.card_turn("stop", run=run))
        self.assertIsNone(workout.card_turn("how is my training going", run=run))
        self.assertEqual(len(calls), 1)

    def test_one_ssh_call_a_command(self):
        from hub.parts.workout import workout

        run, calls = self.runner({"kind": "card", "phase": "holding"}, {"said": "paused"})
        self.assertEqual(workout.card_turn("pause", run=run), cardwords.SAY["paused"])
        self.assertEqual(len(calls), 1)

    def test_a_card_that_already_answered_is_still_a_card(self):
        from hub.parts.workout import workout

        run, _ = self.runner({"kind": "card", "phase": "countdown", "ack": "abc", "said": "countdown", "n": 10}, {})
        self.assertEqual(workout.desk_card(run=run)["phase"], "countdown")

    def test_snooze_minutes_reach_the_card(self):
        from hub.parts.workout import workout

        run, calls = self.runner({"kind": "card", "phase": "ready"}, {"said": "snoozed", "m": 10})
        self.assertEqual(workout.card_turn("snooze this for ten minutes", run=run), "Snoozed. Back in 10 minutes.")
        self.assertIn("card snooze 10 --json", calls[-1])

    def test_an_unreachable_desk_says_so(self):
        from hub.parts.workout import workout

        def run(argv, **_):
            raise subprocess.TimeoutExpired(argv, 8)

        self.assertEqual(workout.card_command("pause", run=run)["said"], "unreachable")


class TestTestsLeaveHisCardAlone(unittest.TestCase):
    def test_a_stop_in_a_test_never_reaches_the_card_at_his_desk(self):
        from voice import workcard

        ctl = workcard.ctl()
        self.assertNotIn(ctl.STATE_DIR, (ctl.CARD.parent, ctl.CONTROL.parent))
        self.assertIsNone(workcard.handle("Stop."))

    def test_without_the_workout_part_a_line_goes_on_as_usual(self):
        from hub import parts
        from voice import workcard

        left = [part for part in parts.PARTS if part.id != "workout"]
        with mock.patch.object(parts, "PARTS", left), mock.patch.object(workcard, "card_up", return_value=True):
            self.assertIsNone(workcard.handle("start the timer"))


if __name__ == "__main__":
    unittest.main()
