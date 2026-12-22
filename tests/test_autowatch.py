"""Threads a session launches or writes to are watched by themselves (hub/parts/t3/autowatch.py)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, db, mcp_server, tasks
from hub.parts.t3 import autowatch
from hub.parts.t3 import cards, store as t3store, watching

THREAD = "mcp:0000-1111"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        for target, name, value in ((autowatch, "begin", autowatch.watch), (cards, "kind_at_watch", lambda env, thread_id: ("self_improvement", "project"))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.session = brains.ClaudeSession("main")

    def call(self, tool="t3_thread_launch", arguments=None, use="u1", server="t3-deskbox"):
        self.session.note_system({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": use, "name": f"mcp__{server}__{tool}", "input": arguments or {"projectId": "p1", "title": "Warm light"}}]}})

    def result(self, data=None, use="u1", failed=None, blocks=True):
        text = json.dumps({"threadId": THREAD, "status": "running"} if data is None else data)
        event = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": use, "is_error": failed,
                                                          "content": [{"type": "text", "text": text}] if blocks else text}]}}
        self.session.note_system(event)
        return event

    def watched(self):
        return [(one["thread_id"], one["env"], one["title"]) for one in t3store.open_watches()]


class TestWatch(Case):
    def test_a_launch_is_watched_with_its_card(self):
        self.call()
        self.assertEqual(self.watched(), [])
        self.result()
        self.assertEqual(self.watched(), [(THREAD, "deskbox", "Warm light")])
        self.assertEqual((db.get_task(THREAD)["title"], db.get_task(THREAD)["state"]), ("Warm light", "working"))

    def test_a_message_is_watched_again_and_keeps_its_title(self):
        t3store.add_watch(THREAD, "deskbox", "Warm light", "main")
        db._conn.execute("UPDATE t3_watches SET state = 'done'")
        self.call("t3_thread_send", {"threadId": THREAD, "message": "go on"})
        self.result(blocks=False)
        self.assertEqual(self.watched(), [(THREAD, "deskbox", "Warm light")])

    def test_the_same_event_twice_watches_once(self):
        self.call()
        event = self.result()
        with mock.patch.object(t3store, "add_watch", side_effect=AssertionError("twice")):
            self.session.stray(event)

    def test_a_failed_call_or_another_tool_is_not_watched(self):
        self.call()
        self.result(failed=True)
        self.call("t3_thread_read", {"threadId": THREAD}, use="u2")
        self.result(use="u2")
        self.call(use="u3", server="other")
        self.result(use="u3")
        self.assertEqual(self.watched(), [])

    def test_an_explicit_watch_changes_the_card_and_never_doubles_it(self):
        self.call()
        self.result()
        with mock.patch.object(mcp_server, "save_task", tasks.save):
            watching.watch({"environment": "deskbox", "thread_id": THREAD, "title": "Lamp work", "kind": "partner"})
        self.assertEqual(self.watched(), [(THREAD, "deskbox", "Lamp work")])
        self.assertEqual(db._conn.execute("SELECT COUNT(*) FROM t3_watches").fetchone()[0], 1)
        self.call("t3_thread_send", {"threadId": THREAD, "message": "more"}, use="u4")
        self.result(use="u4")
        card = db.get_task(THREAD)
        self.assertEqual((card["title"], card["kind"], card["kind_source"]), ("Lamp work", "partner", "arg"))
        self.assertEqual(self.watched(), [(THREAD, "deskbox", "Lamp work")])

    def test_a_crash_is_logged_and_the_turn_goes_on(self):
        self.call()
        with mock.patch.object(t3store, "add_watch", side_effect=RuntimeError("boom")), mock.patch.object(autowatch.rules, "log") as log:
            self.result()
        self.assertEqual(log.call_args.args[:2], ("watch", "crashed"))
        self.session.note_system({"type": "user", "message": {"content": ["odd", None]}})

    def test_opencode_names_count_too(self):
        watcher = autowatch.Watcher("main")
        watcher.called("c1", "t3-deskbox_t3_thread_launch", {"title": "Lamp"})
        watcher.returned("c1", json.dumps({"threadId": THREAD}), False)
        self.assertEqual(self.watched(), [(THREAD, "deskbox", "Lamp")])


if __name__ == "__main__":
    unittest.main()
