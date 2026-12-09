"""Restarting the ears waits until nobody is talking to him, read from the control panel."""

import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from voice import ears_api

ROOT = Path(__file__).resolve().parent.parent


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def run_wait(answers, quiet_s=5.0, unreachable_s=60.0):
    """Feeds wait_idle one answer per poll; returns the clock when it let go, and what it said."""
    clock, said, seen = Clock(), [], []
    answers = iter(answers)

    def read():
        answer = next(answers)
        seen.append(clock.now)
        if isinstance(answer, Exception):
            raise answer
        return answer

    ears_api.wait_idle(read, quiet_s, say=said.append, clock=clock, sleep=clock.sleep, unreachable_s=unreachable_s)
    return clock.now, said, len(seen)


def idle():
    return {"busy": "", "state": "asleep"}


class WaitIdle(unittest.TestCase):
    def test_idle_ears_restart_after_the_quiet_stretch(self):
        at, said, _ = run_wait([idle()] * 20)
        self.assertEqual(at, 5.0)
        self.assertEqual(said, [])

    def test_a_call_holds_the_restart_until_it_ends_and_the_quiet_runs_again(self):
        busy = [{"busy": "listening"}] * 6 + [{"busy": "speaking"}] * 4
        at, said, _ = run_wait(busy + [idle()] * 4 + [{"busy": "waking"}] + [idle()] * 20)
        # Ten busy polls, four idle ones broken by a wake, then the full five seconds again.
        self.assertEqual(at, (10 + 4 + 1) * 0.5 + 5.0)
        self.assertEqual(said, ["waiting, the ears are busy: listening", "waiting, the ears are busy: speaking",
                                "waiting, the ears are busy: waking"])

    def test_the_same_reason_after_a_quiet_gap_is_said_again(self):
        _, said, _ = run_wait([{"busy": "listening"}] + [idle()] * 3 + [{"busy": "listening"}] + [idle()] * 20)
        self.assertEqual(said, ["waiting, the ears are busy: listening"] * 2)

    def test_an_answer_on_its_way_while_asleep_still_holds_it(self):
        at, said, _ = run_wait([{"busy": "an answer on its way", "state": "asleep"}] * 3 + [idle()] * 20)
        self.assertEqual(at, 1.5 + 5.0)
        self.assertIn("an answer on its way", said[0])

    def test_ears_that_are_not_running_restart_at_once(self):
        at, said, polls = run_wait([None])
        self.assertEqual((at, said, polls), (0.0, [], 1))

    def test_a_panel_that_does_not_answer_holds_it_only_for_a_while(self):
        at, said, _ = run_wait([OSError("refused")] * 200 + [idle()] * 20, unreachable_s=10.0)
        self.assertEqual(at, 10.0 + 5.0)
        self.assertEqual(len(said), 1)


class BusyOf(unittest.TestCase):
    def test_the_busy_field_wins(self):
        self.assertEqual(ears_api.busy_of({"busy": "dictation", "state": "asleep"}), "dictation")
        self.assertEqual(ears_api.busy_of({"busy": "", "state": "asleep"}), "")

    def test_an_older_service_is_read_from_its_state_and_setup(self):
        for state in ("waking", "listening", "thinking", "speaking", "training", "starting"):
            self.assertEqual(ears_api.busy_of({"state": state}), state)
        for state in ears_api.QUIET:
            self.assertEqual(ears_api.busy_of({"state": state}), "")
        self.assertEqual(ears_api.busy_of({"state": "asleep", "session": {"active": True}}), "a setup")
        self.assertEqual(ears_api.busy_of({}), "unknown")


class ControllerBusy(unittest.TestCase):
    def controller(self, state="asleep", loop=""):
        live = ears_api.Live()
        live.set_state(state)
        return ears_api.Controller(live, None, lambda: True, None, lambda: 0.0, lambda: 0.0, busy=lambda: loop)

    def test_quiet_states_are_idle(self):
        for state in ears_api.QUIET:
            self.assertEqual(self.controller(state).busy(), "")
        self.assertEqual(self.controller().levels()["busy"], "")

    def test_a_turn_is_busy(self):
        for state in ears_api.BUSY:
            self.assertEqual(self.controller(state).busy(), state)

    def test_the_loop_says_what_it_still_owes(self):
        self.assertEqual(self.controller(loop="an answer on its way").busy(), "an answer on its way")

    def test_a_setup_or_its_learning_is_busy(self):
        c = self.controller()
        c.session = mock.Mock(active=True, holds_mic=False)
        self.assertEqual(c.busy(), "learning")
        c.session = mock.Mock(active=True, holds_mic=True)
        self.assertEqual(c.busy(), "training")
        c.session = mock.Mock(active=False)
        c.waiting = {"fresh": False, "retrain": False, "word": "diablo"}
        self.assertEqual(c.busy(), "a setup waiting to start")


class RestartPaths(unittest.TestCase):
    def test_no_script_restarts_the_ears_bare(self):
        bare = re.compile(r"systemctl[^\n]*\brestart\b[^\n]*diablo-ears")
        looped = re.compile(r"for \w+ in [^\n]*diablo-ears[^\n]*;\s*do(?:(?!done).)*systemctl[^\n]*\brestart\b", re.S)
        for path in list((ROOT / "deploy").iterdir()) + [ROOT / "voice/healer.py"]:
            if path.is_file():
                text = path.read_text(errors="ignore")
                self.assertIsNone(bare.search(text), path.name)
                self.assertIsNone(looped.search(text), path.name)
        self.assertIn("deploy/diablo-ears restart", (ROOT / "deploy/rotate-hub-token.sh").read_text())
        self.assertIn('"$repo/deploy/diablo-ears" restart', (ROOT / "deploy/ears-install.sh").read_text())

    def test_restart_waits_then_restarts_the_unit(self):
        from voice import ears

        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return mock.Mock(returncode=0)

        answers = iter([{"busy": "speaking"}, {"busy": ""}, {"busy": ""}])
        slept = []
        with mock.patch("subprocess.run", run), mock.patch.object(ears, "_api", lambda path: next(answers)), \
                mock.patch.object(ears, "RESTART_QUIET_S", 0.0), mock.patch("time.sleep", slept.append):
            self.assertEqual(ears.main(["restart"]), 0)
        self.assertEqual(calls[-1], ["systemctl", "--user", "restart", "diablo-ears.service"])
        self.assertEqual(sum(argv[:3] == ["systemctl", "--user", "is-active"] for argv in calls), 2)
        self.assertEqual(slept, [0.5])

    def test_a_garbled_panel_and_no_state_file_count_as_not_answering(self):
        from voice import ears

        def garbled(path):
            raise ValueError("Expecting value")

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)), \
                mock.patch.object(ears, "_api", garbled), mock.patch.object(ears, "STATE_FILE", Path(tmp.name) / "ears.json"), \
                mock.patch.object(ears_api, "wait_idle", lambda read, *a, **k: self.assertRaises(OSError, read)):
            self.assertEqual(ears.main(["restart"]), 0)

    def test_a_silent_panel_falls_back_to_the_state_file(self):
        from voice import ears

        def refused(path):
            raise OSError("Connection refused")

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / "ears.json"
        seen = []
        no_learning = lambda argv, **kw: mock.Mock(returncode=1 if argv[0] == "pgrep" else 0)
        with mock.patch("subprocess.run", no_learning), \
                mock.patch.object(ears, "_api", refused), mock.patch.object(ears, "STATE_FILE", state), \
                mock.patch.object(ears_api, "wait_idle", lambda read, *a, **k: seen.extend(
                    [state.write_text(json.dumps(dict(s, at=time.time()))) and read() for s in (
                        {"state": "listening", "loop": False, "dictation": False, "thinking": 0},
                        {"state": "asleep", "loop": False, "dictation": False, "thinking": 0, "pending": 1},
                        {"state": "asleep", "loop": False, "dictation": False, "thinking": 0, "pending": 0})])):
            self.assertEqual(ears.main(["restart"]), 0)
        self.assertEqual([s["busy"].split(" (from")[0] for s in seen], ["listening", "an answer on its way", ""])
        self.assertIn("Connection refused", seen[0]["busy"])

    def test_a_silent_panel_and_a_quiet_file_still_wait_for_a_learning(self):
        from voice import ears

        def refused(path):
            raise OSError("Connection refused")

        def run(argv, **kw):
            return mock.Mock(returncode=0)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / "ears.json"
        state.write_text(json.dumps({"state": "asleep", "at": time.time()}))
        seen = []
        with mock.patch("subprocess.run", run), mock.patch.object(ears, "_api", refused), \
                mock.patch.object(ears, "STATE_FILE", state), \
                mock.patch.object(ears_api, "wait_idle", lambda read, *a, **k: seen.append(read())):
            ears.main(["restart"])
        self.assertTrue(seen[0]["busy"].startswith("learning"))

    def test_a_stale_busy_state_file_counts_as_not_answering(self):
        from voice import ears

        def refused(path):
            raise OSError("Connection refused")

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / "ears.json"
        state.write_text(json.dumps({"state": "speaking", "at": time.time() - 3600}))
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)), \
                mock.patch.object(ears, "_api", refused), mock.patch.object(ears, "STATE_FILE", state), \
                mock.patch.object(ears_api, "wait_idle", lambda read, *a, **k: self.assertRaises(OSError, read)):
            self.assertEqual(ears.main(["restart"]), 0)

    def test_the_state_file_reasons(self):
        quiet = {"state": "asleep", "at": 1000.0, "loop": False, "dictation": False, "thinking": 0, "pending": 0}
        busy = lambda **kw: ears_api.busy_of_state(dict(quiet, **kw), now=1010.0)
        self.assertEqual(busy(), "")
        self.assertEqual(busy(state="speaking"), "speaking")
        self.assertEqual(busy(state="training"), "training")
        self.assertEqual(busy(thinking=1), "an answer on its way")
        self.assertEqual(busy(pending=2), "an answer on its way")
        self.assertEqual(busy(loop=True), "speech control")
        self.assertEqual(busy(dictation=True), "dictation")
        self.assertEqual(ears_api.busy_of_state({"at": 1000.0}, now=1010.0), "unknown")
        self.assertEqual(ears_api.busy_of_state(dict(quiet, at=0.0), now=10 ** 9), "")
        with self.assertRaises(ValueError):
            ears_api.busy_of_state(dict(quiet, state="speaking"), now=1000.0 + ears_api.STATE_STALE_S + 1)

    def test_now_skips_the_wait(self):
        from voice import ears

        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)) as run, \
                mock.patch.object(ears_api, "wait_idle") as wait:
            self.assertEqual(ears.main(["restart", "--now"]), 0)
        wait.assert_not_called()
        run.assert_called_once_with(["systemctl", "--user", "restart", "diablo-ears.service"])

    def test_the_completions_offer_restart(self):
        self.assertIn("restart:", (ROOT / "voice/completions/_diablo-ears").read_text())
        self.assertIn(" restart ", (ROOT / "voice/completions/diablo-ears.bash").read_text())
