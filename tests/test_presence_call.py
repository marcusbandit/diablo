import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location("presence_call", ROOT / "presence" / "call.py")
call = importlib.util.module_from_spec(spec)
spec.loader.exec_module(call)

from hub import db, lockguard, mcp_server

AG = "/org/pipewire/Telephony/ag0"


def tree(*found):
    out = {AG: {call.GATEWAY: {"Address": {"type": "s", "data": "00:00:00:00:00:01"}}}}
    for i, (state, name, number) in enumerate(found, 1):
        out[f"{AG}/call{i}"] = {call.CALL: {
            "State": {"type": "s", "data": state},
            "Name": {"type": "s", "data": name},
            "LineIdentification": {"type": "s", "data": number},
        }}
    return {"type": "a{oa{sa{sv}}}", "data": [out]}


class Reading(unittest.TestCase):
    def test_calls_are_read_from_the_object_tree(self):
        got = call.calls(call.unwrap(tree(("incoming", "Alex Example", "+4500000000")))[0])
        self.assertEqual(got, [{"path": f"{AG}/call1", "state": "incoming", "name": "Alex Example", "number": "+4500000000"}])

    def test_a_ringing_call_comes_before_the_one_running(self):
        found = call.calls(call.unwrap(tree(("active", "", "+4511111111"), ("waiting", "", "+4522222222")))[0])
        self.assertEqual(call.pick(found)["number"], "+4522222222")

    def test_the_gateway_is_found_for_dialing(self):
        self.assertEqual(call.gateways(call.unwrap(tree())[0]), [AG])


class Timing(unittest.TestCase):
    def test_the_clock_starts_when_the_call_is_answered_and_stops_with_it(self):
        t = call.Tracker()
        ringing = [{"path": "c", "state": "incoming", "name": "", "number": "1"}]
        live = [{"path": "c", "state": "active", "name": "", "number": "1"}]
        self.assertEqual(t.step(ringing, False, 100)["since"], 0)
        self.assertEqual(t.step(live, False, 105)["since"], 105)
        self.assertEqual(t.step(live, True, 200), {"state": "active", "name": "", "number": "1", "since": 105, "muted": True})
        self.assertIsNone(t.step([], False, 300))
        self.assertEqual(t.step(live, False, 400)["since"], 400)

    def test_only_a_change_is_printed(self):
        t = call.Tracker()
        self.assertTrue(t.changed(None))
        self.assertFalse(t.changed(None))
        self.assertTrue(t.changed({"state": "incoming"}))
        self.assertFalse(t.changed({"state": "incoming"}))


class Verbs(unittest.TestCase):
    def setUp(self):
        self.seen = []

    def bus(self, found):
        def run(argv, timeout=5):
            self.seen.append(argv)
            if "GetManagedObjects" in argv:
                return json.dumps(tree(*found))
            return ""
        return mock.patch.object(call, "run", side_effect=run)

    def test_answer_answers_the_ringing_call(self):
        with self.bus([("incoming", "", "+4500000000")]):
            self.assertEqual(call.answer(), {"answered": "+4500000000"})
        self.assertEqual(self.seen[-1][-3:], [f"{AG}/call1", call.CALL, "Answer"])

    def test_answer_with_nothing_ringing_says_so(self):
        with self.bus([("active", "", "1")]), self.assertRaises(RuntimeError):
            call.answer()

    def test_decline_only_turns_down_a_ringing_call(self):
        with self.bus([("active", "", "1")]), self.assertRaises(RuntimeError):
            call.hangup(ringing_only=True)
        with self.bus([("incoming", "", "1")]):
            call.hangup(ringing_only=True)
        self.assertEqual(self.seen[-1][-1], "Hangup")

    def test_dial_cleans_the_number_and_asks_the_gateway(self):
        with self.bus([]):
            self.assertEqual(call.dial("+45 00 00-00 00"), {"dialing": "+4500000000"})
        self.assertEqual(self.seen[-1][-5:], [AG, call.GATEWAY, "Dial", "s", "+4500000000"])

    def test_dial_refuses_what_is_not_a_number(self):
        for bad in ("", "alex", "12; rm -rf"):
            with self.bus([]), self.assertRaises(RuntimeError):
                call.dial(bad)

    def test_mute_touches_only_the_call_sinks(self):
        sinks = [{"name": "bluez_output.x.1", "mute": False, "properties": {"api.bluez5.codec": "msbc"}},
                 {"name": "bluez_output.y.1", "mute": False, "properties": {"api.bluez5.codec": "sbc", "api.bluez5.profile": "a2dp-sink"}},
                 {"name": "alsa_output.desk", "mute": False, "properties": {}}]

        def run(argv, timeout=5):
            self.seen.append(argv)
            return json.dumps(sinks) if argv[:2] == ["pactl", "-f"] else ""
        with mock.patch.object(call, "run", side_effect=run):
            self.assertEqual(call.mute("on"), {"muted": True})
        self.assertEqual(self.seen[-1], ["pactl", "set-sink-mute", "bluez_output.x.1", "1"])

    def test_the_cli_prints_an_error_line_for_a_bad_verb(self):
        done = subprocess.run([sys.executable, "-I", str(ROOT / "presence" / "call.py"), "nonsense"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertFalse(json.loads(done.stdout)["ok"])


class HubTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        state = Path(self.tmp.name) / "state"
        for name, value in (("STATE", state), ("LOG", state / "locked.log")):
            patch = mock.patch.object(lockguard, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        lockguard._cache.update(at=0.0, screen="")
        patch = mock.patch.object(mcp_server.settings, "get", return_value="")
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.dict(os.environ, {"DIABLO_CONVERSATION": "main"})
        patch.start()
        self.addCleanup(patch.stop)
        self.seen = []

    def use(self, name, arguments, stdout):
        def run(argv, **kwargs):
            self.seen.append(argv)
            if argv[0] == "ssh" and "loginctl" in argv[-1]:
                return subprocess.CompletedProcess(argv, 0, stdout="Active=yes\nLockedHint=no\n", stderr="")
            return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")
        with mock.patch("subprocess.run", side_effect=run), \
                mock.patch.object(mcp_server.lockguard, "host", return_value="desk"):
            reply = mcp_server.handle({"method": "tools/call", "params": {"name": name, "arguments": arguments}})
        return reply["content"][0]["text"]

    def test_the_tool_is_listed(self):
        tools = {t["name"]: t for t in mcp_server.tools()}
        self.assertIn("desk_call", tools)
        self.assertIn("dial", tools["desk_call"]["inputSchema"]["properties"]["action"]["enum"])

    def test_answer_runs_call_py_on_the_desk(self):
        said = self.use("desk_call", {"action": "answer"}, '{"ok": true, "answered": "1"}\n')
        self.assertEqual(said, "answered")
        command = self.seen[-1][-1]
        self.assertIn("python3 -I presence/call.py answer", command)

    def test_unmute_and_dial_map_to_call_py(self):
        self.use("desk_call", {"action": "unmute"}, '{"ok": true, "muted": false}\n')
        self.assertIn("presence/call.py mute off", self.seen[-1][-1])
        said = self.use("desk_call", {"action": "dial", "number": "+45 00 00 00 00"}, '{"ok": true, "dialing": "+4500000000"}\n')
        self.assertEqual(said, "calling +4500000000")
        self.assertIn("presence/call.py dial +4500000000", self.seen[-1][-1])

    def test_a_failure_is_said(self):
        said = self.use("desk_call", {"action": "hangup"}, '{"ok": false, "error": "no call"}\n')
        self.assertEqual(said, "not done: no call")

    def test_status_names_the_caller(self):
        said = self.use("desk_call", {"action": "status"}, json.dumps({"ok": True, "call": {"state": "incoming", "name": "Alex Example", "number": "1", "muted": False}}))
        self.assertEqual(said, "incoming call with Alex Example")


if __name__ == "__main__":
    unittest.main()
