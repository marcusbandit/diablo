import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, db, devices, followup, server
from voice import state

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
CAUGHT = "the left speaker crackles when the bass comes in and the right one is fine"


class TestCaughtBeside(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def chat(self, text, **body):
        ask = mock.AsyncMock(return_value=brains.Turn(text="Here.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": "phone", **body})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), ask

    def test_his_line_is_his_own_message_and_the_caught_one_rides_beside_it(self):
        said = "What was the last thing you heard?"
        out, ask = self.chat(said, client_id="c1", cut_off=CAUGHT)
        self.assertEqual(ask.call_args.args[1], said)
        self.assertEqual(db.get_message(out["user_id"])["text"], said)
        note = next(n for n in ask.call_args.kwargs["notes"] if "crashed" in n)
        self.assertIn(CAUGHT, note)
        self.assertIn("answer it on its own", note)
        self.assertIn("tell him from this", note)

    def test_without_a_crash_there_is_no_such_note(self):
        _, ask = self.chat("What time is it?", client_id="c2")
        self.assertFalse(any("crashed" in n for n in ask.call_args.kwargs.get("notes") or []))

    def test_a_long_caught_line_is_clipped(self):
        note = followup.caught_note("word " * 5000)
        self.assertLess(len(note), followup.CAUGHT_CHARS + 1000)


class TestGiveWay(unittest.TestCase):
    def test_a_helper_asks_to_be_killed_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "oom_score_adj"
            path.write_text("0")
            self.assertTrue(state.give_way(path))
            self.assertEqual(path.read_text(), str(state.GIVE_WAY))

    def test_no_proc_file_is_no_crash(self):
        self.assertFalse(state.give_way(Path("/nonexistent/oom_score_adj")))

    def test_the_unit_keeps_the_ears_when_a_helper_is_killed(self):
        unit = (Path(__file__).resolve().parent.parent / "deploy" / "diablo-ears.service").read_text()
        self.assertIn("OOMPolicy=continue", unit)


class TestOwnScope(unittest.TestCase):
    def cgroup(self, text):
        tmp = tempfile.NamedTemporaryFile("w", delete=False)
        tmp.write(text)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return Path(tmp.name)

    def test_a_helper_the_ears_start_gets_a_cap_of_its_own(self):
        inside = self.cgroup("0::/user.slice/user-1000.slice/user@1000.service/app.slice/diablo-ears.service\n")
        with mock.patch.object(state.shutil, "which", return_value="/usr/bin/systemd-run"):
            command = state.own_scope(["python", "-m", "voice.mouth", "--worker"], "diablo-mouth", "1800M", cgroup=inside)
        self.assertEqual(command[:3], ["systemd-run", "--user", "--scope"])
        self.assertIn("MemoryMax=1800M", command)
        self.assertIn("MemorySwapMax=0", command)
        self.assertEqual(command[-5:], ["--", "python", "-m", "voice.mouth", "--worker"])

    def test_anywhere_else_the_command_is_unchanged(self):
        outside = self.cgroup("0::/user.slice/user-1000.slice/session-2.scope\n")
        self.assertEqual(state.own_scope(["python", "x"], "diablo-mouth", "1800M", cgroup=outside), ["python", "x"])
        self.assertEqual(state.own_scope(["python", "x"], "diablo-mouth", "1800M", cgroup=Path("/nonexistent")), ["python", "x"])

    def test_without_systemd_run_it_runs_as_before(self):
        inside = self.cgroup("0::/app.slice/diablo-ears.service\n")
        with mock.patch.object(state.shutil, "which", return_value=None):
            self.assertEqual(state.own_scope(["python", "x"], "diablo-live", "1500M", cgroup=inside), ["python", "x"])
