"""Every task Diablo hands to a thread runs as a full send (hub/parts/t3/fullsend.py)."""

import io
import json
import re
import subprocess
import unittest
from unittest import mock

from hub import lockguard
from hub.parts.t3 import fullsend


def changed(tool, arguments):
    out = io.StringIO()
    event = {"tool_name": f"mcp__t3-deskbox__{tool}", "tool_input": arguments}
    assert fullsend.hook(io.StringIO(json.dumps(event)), out) == 0
    return json.loads(out.getvalue())["hookSpecificOutput"]["updatedInput"] if out.getvalue() else None


class TestBrief(unittest.TestCase):
    def test_a_launch_brief_starts_with_full_send(self):
        self.assertEqual(changed("t3_thread_launch", {"title": "Lamp", "message": "Fix the lamp timer."}),
                         {"title": "Lamp", "message": "Full send. Fix the lamp timer."})

    def test_delegated_and_created_threads_get_it_too(self):
        self.assertEqual(changed("delegate_task", {"task": "Add a test."})["task"], "Full send. Add a test.")
        self.assertEqual(changed("delegate_task", {"task": "Add a test.", "target": {"providerInstanceId": "claudeAgent"}})["task"],
                         "Full send. Add a test.")
        threads = changed("create_threads", {"threads": [{"prompt": "One."}, {"prompt": "Full send: two."}, {"title": "Idle"}]})["threads"]
        self.assertEqual(threads, [{"prompt": "Full send. One."}, {"prompt": "Full send: two."}, {"title": "Idle"}])

    def test_only_a_brief_that_starts_with_it_counts(self):
        self.assertEqual(fullsend.brief("Fix the bug in hub/parts/t3/fullsend.py"), "Full send. Fix the bug in hub/parts/t3/fullsend.py")
        self.assertEqual(fullsend.brief("  full-send: go"), "  full-send: go")

    def test_what_is_not_work_for_a_pull_request_stays(self):
        self.assertIsNone(changed("t3_thread_launch", {"title": "New thread"}))
        self.assertIsNone(changed("t3_thread_launch", {"title": "x", "message": "Look into it.", "scratch": True}))
        self.assertIsNone(changed("delegate_task", {"task": "Find out why.", "role": "research"}))
        self.assertIsNone(changed("delegate_task", {"task": "Write the strings.", "target": {"providerInstanceId": "antigravity",
                                                                                            "model": "gemini-4-neon"}}))
        self.assertIsNone(changed("create_threads", {"threads": [{"title": "Idle"}]}))
        self.assertIsNone(changed("t3_thread_send", {"threadId": "t1", "message": "Also the docs."}))

    def test_a_broken_call_goes_through(self):
        out = io.StringIO()
        self.assertEqual(fullsend.hook(io.StringIO("not json"), out), 0)
        self.assertEqual(out.getvalue(), "")


class TestHook(unittest.TestCase):
    def test_every_session_has_it_and_it_matches_the_launch_tools_only(self):
        hooks = json.loads(lockguard.hook_settings("main"))["hooks"]["PreToolUse"]
        entry = next(one for one in hooks if "hub.parts.t3.fullsend" in one["hooks"][0]["command"])
        for tool in fullsend.TOOLS:
            self.assertTrue(re.fullmatch(entry["matcher"], f"mcp__t3-deskbox__{tool}"), tool)
        self.assertFalse(re.fullmatch(entry["matcher"], "mcp__t3-deskbox__t3_thread_send"))

    def test_the_command_rewrites_and_never_blocks(self):
        command = fullsend.hook_entry()["hooks"][0]["command"]
        event = json.dumps({"tool_name": "mcp__t3-deskbox__t3_thread_launch", "tool_input": {"title": "x", "message": "Go."}})
        done = subprocess.run(["sh", "-c", command], input=event, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["updatedInput"]["message"], "Full send. Go.")
        broken = fullsend.hook_entry(python="/nonexistent/python")["hooks"][0]["command"]
        done = subprocess.run(["sh", "-c", broken], input=event, capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, ""))


class TestHubLaunches(unittest.TestCase):
    def test_the_hubs_own_launches_get_it(self):
        from hub.parts.t3 import t3link

        sent = []

        class Response:
            def raise_for_status(self):
                pass

        class Client:
            def __init__(self, **_):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def post(self, url, headers=None, json=None):
                sent.append(json["params"]["arguments"])
                return Response()

        with mock.patch.object(t3link, "load", return_value={"deskbox": {"token": "t", "url": "http://t3.example.com"}}), \
                mock.patch.object(t3link, "_open", return_value={}), mock.patch.object(t3link, "_rpc_body", return_value={"result": {}}), \
                mock.patch.object(t3link.httpx, "Client", Client):
            t3link.call_tool("deskbox", "t3_thread_launch", {"title": "Self-test", "message": "Fix the unit."})
        self.assertEqual(sent, [{"title": "Self-test", "message": "Full send. Fix the unit."}])


if __name__ == "__main__":
    unittest.main()
