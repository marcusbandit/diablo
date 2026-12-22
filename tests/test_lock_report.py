"""The desk says itself whether its screen is locked, and the hub asks over ssh only when it may not trust that."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient

from hub import character, db, devices, duty, lockguard, selfrestart, server, streamer

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "lock-report-token"
HEADERS = {"X-Diablo-Token": TOKEN}
VOICE = devices.KINDS["voice"]
OPEN = "false\n" + lockguard.MARK + "\nActive=yes\nLockedHint=no\n"
SHUT = "true\n" + lockguard.MARK + "\nActive=yes\nLockedHint=yes\n"


class Case(unittest.TestCase):
    """A hub on hubbox whose desk is deskbox. `self.now` is the hub's own clock, `self.asked` who was asked over ssh."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.state = Path(self.tmp.name) / "state"
        self.now, self.asked, self.answer = 5000.0, [], OPEN
        for patch in (mock.patch.object(lockguard, "STATE", self.state), mock.patch.object(lockguard, "host", return_value="deskbox"),
                      mock.patch("socket.gethostname", return_value="hubbox"), mock.patch.object(lockguard, "boot", return_value="boot-1"),
                      mock.patch.object(lockguard.time, "monotonic", side_effect=lambda: self.now)):
            patch.start()
            self.addCleanup(patch.stop)
        self.forget()

    def forget(self):
        lockguard._cache.update(at=0.0, screen="")
        lockguard._elsewhere.clear()

    def run_(self, argv, **_):
        self.asked.append(argv[-2])
        return SimpleNamespace(returncode=0, stdout=self.answer)

    def screen(self, target=None):
        return lockguard.screen(run=self.run_, target=target)

    def hear(self, said, where="deskbox", after=0.0):
        """A report read right after the hub's last answer, which was `after` seconds ago."""
        self.now -= after
        stamp = lockguard.stamp()
        self.now += after
        lockguard.hear(where, said, stamp)


class TestAges(Case):
    def test_a_fresh_report_saves_the_call(self):
        for said in ("locked", "unlocked"):
            self.hear(said)
            self.assertEqual(self.screen(), said)
            self.assertEqual(lockguard.for_turn(VOICE, look=self.screen).restricted, said == "locked")
        self.assertEqual(self.asked, [])

    def test_unlocked_is_trusted_no_longer_than_an_answer_over_ssh(self):
        self.answer = SHUT
        self.hear("unlocked")
        self.now += lockguard.CACHE_SECONDS
        self.assertEqual(self.screen(), "unlocked")
        self.now += 0.01
        self.assertEqual(self.screen(), "locked")
        self.assertEqual(self.asked, ["deskbox"])

    def test_locked_is_trusted_until_the_next_report_is_late(self):
        self.hear("locked")
        self.now += lockguard.LOCKED_SECONDS
        self.assertEqual(self.screen(), "locked")
        self.assertEqual(self.asked, [])
        self.now += 0.01
        self.assertEqual(self.screen(), "unlocked")
        self.assertEqual(self.asked, ["deskbox"])

    def test_an_unlocked_that_was_long_on_its_way_is_not_believed(self):
        self.answer = SHUT
        self.hear("unlocked", after=2.0)
        self.assertEqual(self.screen(), "unlocked")
        self.now += 1.5
        self.assertEqual(self.screen(), "locked")
        self.forget()
        self.hear("unlocked", after=3600.0)
        self.assertEqual(self.screen(), "locked")
        self.assertEqual(self.asked, ["deskbox"] * 2)

    def test_unlocked_needs_a_stamp_of_this_hub(self):
        self.answer = SHUT
        for stamp in (None, "", "5000.0", f"{lockguard.RUN}:", f"{lockguard.RUN}:nan", f"{lockguard.RUN}:inf", "another-run:5000.0",
                      f"{lockguard.RUN}:9000.0", 5000.0, [], {"at": 5000}):
            with self.subTest(stamp=stamp):
                self.forget()
                lockguard.hear("deskbox", "unlocked", stamp)
                self.assertIsNone(lockguard.reported("deskbox"))
                self.assertEqual(self.screen(), "locked")


class TestFallbacks(Case):
    def test_anything_else_is_asked_over_ssh(self):
        for said in (None, "", "unknown", "Locked", "open", True, False, 1, ["locked"], {"locked": False}):
            with self.subTest(said=said):
                self.forget()
                self.hear("locked")
                self.hear(said)
                self.asked.clear()
                self.assertEqual(self.screen(), "unlocked")
                self.assertEqual(self.asked, ["deskbox"])

    def test_a_file_nobody_can_read_is_no_report(self):
        good = {"screen": "unlocked", "at": self.now, "boot": "boot-1"}
        path = lockguard.report_path("deskbox")
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(good))
        self.assertEqual(lockguard.reported("deskbox"), ("unlocked", self.now))
        for text in ("", "{", "[]", "null", '"unlocked"', *(json.dumps({**good, **change}) for change in (
                {"screen": "unknown"}, {"screen": None}, {"screen": []}, {"at": None}, {"at": "soon"}, {"at": self.now + 5},
                {"at": float("nan")}, {"boot": "boot-0"}, {"boot": ""})), json.dumps({"screen": "unlocked", "at": self.now})):
            with self.subTest(text=text):
                path.write_text(text)
                self.assertIsNone(lockguard.reported("deskbox"))

    def test_a_machine_that_cannot_say_when_it_started_keeps_no_report(self):
        with mock.patch.object(lockguard, "boot", return_value=""):
            self.hear("unlocked")
            self.until(lambda: lockguard.reported("deskbox") is None)

    def test_a_hub_on_the_desk_itself_looks_for_itself(self):
        self.hear("locked")
        with mock.patch("socket.gethostname", return_value="deskbox"):
            self.assertEqual(self.screen(), "unlocked")
        self.assertEqual(self.asked, ["-c"])


class TestTwoBoxes(Case):
    def test_a_report_speaks_for_its_own_box_only(self):
        self.answer = SHUT
        self.hear("unlocked", where="lapbox")
        self.assertEqual(self.screen("lapbox"), "unlocked")
        self.assertEqual(self.screen(), "locked")
        self.assertEqual(self.screen("sparebox"), "locked")
        self.assertEqual(self.asked, ["deskbox", "sparebox"])
        self.assertEqual(self.screen("LapBox.example.com"), "unlocked")

    def test_a_report_without_a_name_speaks_for_nobody(self):
        self.answer = SHUT
        for where in ("", None, "../..", " "):
            self.hear("unlocked", where=where)
        self.assertFalse(self.state.exists())
        self.assertEqual(self.screen(), "locked")


class TestNewestWins(Case):
    def test_a_lock_told_after_the_last_look_counts_at_once(self):
        self.assertEqual(self.screen(), "unlocked")
        self.now += 1
        self.hear("locked")
        self.assertEqual(self.screen(), "locked")

    def test_a_look_after_the_report_counts(self):
        self.hear("unlocked", after=1.0)
        lockguard._cache.update(at=self.now - 0.5, screen="locked")
        self.assertEqual(self.screen(), "locked")

    def test_the_line_he_sent_takes_the_report_too(self):
        self.assertEqual(lockguard.last_seen(VOICE, self.now - 3), "")
        self.hear("locked")
        self.now += 10
        self.assertEqual(lockguard.last_seen(VOICE, self.now - 3), "locked")
        self.assertEqual(lockguard.last_seen("phone app", self.now - 3), "")


class Hub(Case):
    """The endpoint, on the real clock."""

    def setUp(self):
        super().setUp()
        for patch in (*(mock.patch.object(module, "get_config", return_value={"hub_token": TOKEN}) for module in (server, devices, duty)),
                      mock.patch.object(lockguard.time, "monotonic", time.perf_counter),
                      mock.patch.object(character, "guests", return_value=False), mock.patch.object(streamer, "on", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(selfrestart._elsewhere.clear)
        self.client = TestClient(server.app)

    def post(self, headers=HEADERS, **body):
        return self.client.post("/v1/ears/report", headers=headers, json={"state": "asleep", "host": "deskbox", **body})


class TestEndpoint(Hub):
    def test_the_stamp_of_one_answer_makes_the_next_unlocked_count(self):
        first = self.post(lock="unlocked").json()
        self.assertIsNone(lockguard.reported("deskbox"))
        self.post(lock="unlocked", stamp=first["stamp"])
        self.assertEqual(self.screen(), "unlocked")
        self.assertEqual(self.asked, [])

    def test_an_older_desk_says_nothing_of_its_lock(self):
        self.post(lock="locked")
        self.assertEqual(self.screen(), "locked")
        self.assertEqual(self.post().json(), {"ok": True, "guests": False, "streamer": False, "stamp": mock.ANY})
        self.assertEqual(self.screen(), "unlocked")
        self.assertEqual(self.asked, ["deskbox"])

    def test_garbage_never_costs_the_ears_their_report(self):
        for lock in (5, [], {"a": 1}, True, None):
            self.assertEqual(self.post(state="speaking", lock=lock, stamp={"x": []}).status_code, 200)
            self.until(lambda: lockguard.reported("deskbox") is None)
        self.assertEqual(selfrestart.ears_view()["state"], "speaking")

    def test_only_the_hub_token_may_say_so(self):
        self.assertEqual(self.post(headers={}, lock="locked").status_code, 403)
        with mock.patch.object(devices, "authorized", return_value={"master": False, "device": {"id": 1}}):
            self.assertEqual(self.post(lock="locked").status_code, 403)
        self.assertIsNone(lockguard.reported("deskbox"))


class TestAnotherProcess(unittest.TestCase):
    def test_it_reads_what_the_server_stored_and_asks_nobody(self):
        """As the hook runs: a bare python -S, beside the hub that heard the report."""
        with tempfile.TemporaryDirectory() as folder:
            ssh = Path(folder) / "ssh"
            ssh.write_text(f"#!/bin/sh\necho asked >> {folder}/asked\nprintf '{SHUT}'\n")
            ssh.chmod(0o755)
            env = {**os.environ, "PYTHONPATH": str(ROOT), "DIABLO_LOCK_STATE": folder, "PATH": f"{folder}:{os.environ['PATH']}"}

            def screen():
                return subprocess.run([sys.executable, "-S", "-m", "hub.lockguard"], env=env, capture_output=True, text=True).stdout.strip()

            with mock.patch.object(lockguard, "STATE", Path(folder)), mock.patch.object(lockguard, "CACHE_SECONDS", 60):
                lockguard.hear("deskbox", "locked")
                self.assertEqual(screen(), "locked")
                self.assertFalse((Path(folder) / "asked").exists())
                lockguard.hear("deskbox", "unlocked", f"{lockguard.RUN}:{time.monotonic() - 10}")
                self.assertEqual(screen(), "locked")
                self.assertTrue((Path(folder) / "asked").exists())


class TestTheEars(Hub):
    """The reports of the ears against the real endpoint."""

    def setUp(self):
        super().setUp()
        try:
            from voice import ears
        except ImportError as missing:
            self.skipTest(str(missing))
        self.ears, self.sent, self.lock = ears, [], "unlocked"

        def report(cfg, state, detail="", **more):
            self.sent.append((state, more.get("lock")))
            return self.take(state=state, **more)

        self.take = lambda **body: self.post(**body).json()
        for patch in (mock.patch.object(ears.hubclient, "report_ears", report), mock.patch.object(ears, "_last_state", "thinking"),
                      mock.patch.object(ears, "screen_lock", lambda: self.lock), mock.patch.object(ears, "still_locked", lambda: self.lock == "locked"),
                      mock.patch.object(ears.HubReport, "LOOK_S", 0.02)):
            patch.start()
            self.addCleanup(patch.stop)

    def begin(self):
        report = self.ears.HubReport({"hub_url": "http://hub"})
        self.addCleanup(report.stop)
        report.poke()
        return report

    def until(self, wanted):
        for _ in range(200):
            if wanted():
                return
            time.sleep(0.01)
        self.fail(f"never came: {self.sent}")

    def test_a_turn_finds_the_unlocked_screen_told(self):
        self.begin()
        self.until(lambda: lockguard.reported("deskbox"))
        self.assertEqual(self.screen(), "unlocked")
        self.assertEqual(self.sent, [("thinking", "unlocked")] * 2)
        self.assertEqual(self.asked, [])

    def test_an_unlock_is_told_at_once(self):
        self.lock = "locked"
        self.begin()
        self.until(lambda: self.sent)
        time.sleep(0.1)
        self.assertEqual(self.sent, [("thinking", "locked")])
        self.assertEqual(self.screen(), "locked")
        self.lock = "unlocked"
        self.until(lambda: len(self.sent) == 3)
        self.assertEqual(self.screen(), "unlocked")

    def test_an_older_hub_gets_one_report(self):
        self.take = lambda **body: {"ok": True, "guests": False}
        report = self.begin()
        self.until(lambda: self.sent)
        time.sleep(0.05)
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(report.alone())

    def test_a_lock_nobody_can_read_is_left_out(self):
        self.lock = ""
        self.begin()
        self.until(lambda: self.sent)
        self.assertEqual(self.sent[0], ("thinking", None))

    def test_a_look_that_hangs_never_holds_the_state_back(self):
        self.lock = "locked"
        report, hung = self.begin(), threading.Event()
        self.addCleanup(hung.set)
        self.until(lambda: self.sent)
        with mock.patch.object(self.ears.HubReport, "LATE_S", 0.02), mock.patch.object(self.ears, "still_locked", hung.wait), \
                mock.patch.object(self.ears, "screen_lock", hung.wait), mock.patch.object(self.ears, "_last_state", "listening"):
            report.poke()
            self.until(lambda: ("listening", None) in self.sent)
            self.until(lambda: lockguard.reported("deskbox") is None)

    def test_off_says_nothing_of_the_lock(self):
        self.lock = "locked"
        report = self.begin()
        self.until(lambda: lockguard.reported("deskbox"))
        report.stop()
        self.assertEqual(self.sent[-1], ("off", None))
        self.assertIsNone(lockguard.reported("deskbox"))


if __name__ == "__main__":
    unittest.main()
