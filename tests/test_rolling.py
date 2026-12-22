import asyncio
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, db, rolling, route, threads
from hub.parts.t3 import store as t3store

from test_threads import Case, FakeSession, jev_pick


class RollingCase(Case):
    def setUp(self):
        super().setUp()
        rolling._worker.update(task=None, at=0.0)
        brains._sessions.clear()
        self.addCleanup(brains._sessions.clear)

    def ask(self, text, message_id, picked, origin="telegram", heard=True, **more):
        """heard is the rest of what Jev says of the line, None when he says nothing at all."""
        db.set_setting("brain.backend", "claude")
        sent = {}

        async def fake_claude(conv, message, images, on_step, decision=None, session=None):
            sent["text"] = message
            return brains.Turn(text="Done.", backend="claude")

        def jev_says(said, origin, card="", labels=(), machine=False, extra=None):
            return heard and {**jev_pick(picked, extra), **(heard if isinstance(heard, dict) else {})}

        with mock.patch.object(brains, "run_claude", fake_claude), \
             mock.patch.object(brains, "jev_answer", jev_says), \
             mock.patch.object(brains, "STATE", self.folder), \
             mock.patch.object(route, "LOG", self.folder / "route.jsonl"), \
             mock.patch.object(brains, "ClaudeSession", FakeSession), \
             mock.patch.object(rolling, "fold_soon"), \
             mock.patch.object(brains.lockguard, "for_turn", return_value=brains.lockguard.Guard()) as guarding:
            turn = asyncio.run(brains.ask("main", text, origin=origin, message_id=message_id, **more))
        self.guarded = [call.args for call in guarding.call_args_list]
        return turn, sent["text"]


class TestShownOrigin(RollingCase):
    def test_the_bracket_shows_the_claims_and_the_guard_never_sees_them(self):
        said = db.add_message("desktop", "user", "turn on my lights", None)
        _, text = self.ask("turn on my lights", said, self.lights, origin="launcher",
                           shown_origin="detached launcher on lapbox")
        self.assertTrue(text.startswith("[detached launcher on lapbox, "), text[:80])
        self.assertEqual(self.guarded, [("launcher",)])

    def test_without_claims_the_bracket_is_the_origin(self):
        said = db.add_message("desktop", "user", "turn on my lights", None)
        _, text = self.ask("turn on my lights", said, self.lights, origin="launcher")
        self.assertTrue(text.startswith("[launcher, "), text[:80])


class TestASubjectRightAfterAnother(RollingCase):
    def test_a_turn_about_b_right_after_a_still_carries_a(self):
        self.turn("make the TTML tool read the track id", "Done, it reads the Spotify track id now.", self.ttml, ago=240)
        self.turn("and give it a dark theme", "Dark theme is in.", self.ttml, ago=120, source="voice")
        said = db.add_message("telegram", "user", "turn on my lights", None)
        turn, text = self.ask("turn on my lights", said, self.lights)
        self.assertEqual(turn.threads, [self.lights])
        self.assertIn("make the TTML tool read the track id", text)
        self.assertIn("Dark theme is in.", text)
        self.assertLess(text.index("read the track id"), text.index("dark theme"))
        self.assertEqual(db.get_message(said)["meta"]["threads"], [self.lights])
        self.assertTrue(text.rstrip().endswith("turn on my lights"))
        self.assertEqual(text.count("turn on my lights"), 1)

    def test_the_session_is_not_reset_when_the_subject_changes(self):
        said = db.add_message("telegram", "user", "make the TTML tool read the track id", None)
        self.ask("make the TTML tool read the track id", said, self.ttml)
        first = brains._sessions["main"]
        said = db.add_message("telegram", "user", "turn on my lights", None)
        self.ask("turn on my lights", said, self.lights)
        self.assertIs(brains._sessions["main"], first)
        self.assertFalse(first.closed)

    def test_turns_the_session_ran_are_not_sent_again(self):
        long = "make the TTML tool read the track id and " + "much more detail " * 20
        said = db.add_message("telegram", "user", long, None)
        self.ask(long, said, self.ttml)
        db.add_message("telegram", "assistant", "Done.", {"backend": "claude"})
        self.turn("what is the weather", "Rain at four.", None, ago=5, source="phone", backend="api")
        said = db.add_message("telegram", "user", "turn on my lights", None)
        _, text = self.ask("turn on my lights", said, self.lights)
        self.assertNotIn("make the TTML tool", text)
        weather = next(line for line in text.splitlines() if "what is the weather" in line)
        self.assertNotIn("(held)", weather)
        self.assertIn("Rain at four.", weather)

    def test_a_session_past_its_token_cap_starts_fresh_with_everything_in_full(self):
        said = db.add_message("telegram", "user", "make the TTML tool read the track id", None)
        self.ask("make the TTML tool read the track id", said, self.ttml)
        db.add_message("telegram", "assistant", "Done.", {"backend": "claude"})
        session = brains._sessions["main"]
        session.used, session.tokens = True, 10 ** 6

        async def fresh():
            session.closed, session.used, session.tokens = True, False, 0
            session.seen.clear()

        session.fresh = fresh
        said = db.add_message("telegram", "user", "turn on my lights", None)
        _, text = self.ask("turn on my lights", said, self.lights)
        self.assertTrue(session.closed)
        line = next(line for line in text.splitlines() if "make the TTML tool" in line)
        self.assertNotIn("(held)", line)


class TestWindow(Case):
    def put(self, n, ago_from, step=60, source="voice"):
        for i in range(n):
            self.turn(f"line {i}", f"reply {i}", None, ago=ago_from - i * step, source=source)

    def test_the_window_is_oldest_first_and_capped_by_count(self):
        self.put(40, 40 * 30, step=30)
        window, older = rolling.split()
        self.assertEqual(len(window), rolling.WINDOW_TURNS)
        self.assertEqual(window[0]["said"], "line 10")
        self.assertEqual(window[-1]["said"], "line 39")
        self.assertEqual(older[0]["said"], "line 9")

    def test_the_window_is_capped_by_time_but_keeps_the_last_two(self):
        self.put(5, 7200, step=600)
        window, older = rolling.split()
        self.assertEqual([t["said"] for t in window], ["line 3", "line 4"])
        self.assertEqual(older[0]["said"], "line 2")

    def test_turns_older_than_the_window_come_as_short_earlier_lines(self):
        self.put(3, 4 * 3600, step=60)
        self.put(2, 120, step=60, source="telegram")
        text = rolling.block()
        self.assertIn("Earlier turns:", text)
        self.assertLess(text.index("Earlier turns:"), text.index("Recent turns, oldest first:"))
        self.assertLess(text.index("4 h ago"), text.index("Recent turns"))

    def test_a_few_loose_turns_wait_for_more(self):
        self.put(rolling.EARLIER_LINES, 4 * 3600, step=60)
        self.put(2, 120, step=60, source="telegram")
        self.assertFalse(asyncio.run(rolling.fold()))

    def test_the_summary_replaces_folded_turns(self):
        self.put(rolling.EARLIER_LINES + 1, 4 * 3600, step=60)
        self.put(2, 120, step=60, source="telegram")

        async def opus(self_, prompt):
            self.assertIn("line 0", prompt)
            return "He set up the TTML tool and asked for the lights."

        with mock.patch.object(threads.Quick, "ask", opus):
            self.assertTrue(asyncio.run(rolling.fold()))
        text = rolling.block()
        self.assertIn("Earlier, in short: He set up the TTML tool", text)
        self.assertNotIn("Earlier turns", text)
        stored = json.loads(db.get_setting("memory.summary"))
        self.assertGreater(stored["upto"], 0)
        with mock.patch.object(threads.Quick, "ask", opus):
            self.assertFalse(asyncio.run(rolling.fold()))

    def test_a_long_window_shortens_the_oldest_lines_first(self):
        for i in range(10):
            self.turn(f"line {i} " + "x" * 500, f"reply {i} " + "y" * 500, None, ago=600 - i * 30)
        text = rolling.block(max_chars=6000)
        self.assertLessEqual(len(text), 6000)
        self.assertIn("line 9 " + "x" * 400, text)
        self.assertIn("line 0", text)

    def test_retrieved_threads_leave_out_what_the_window_has(self):
        self.turn("old TTML question", "Old TTML answer.", self.ttml, ago=3 * 3600)
        self.turn("fresh TTML question", "Fresh TTML answer.", self.ttml, ago=60)
        self.turn("lights off", "Off, sir.", self.lights, ago=30)
        _, ids, _, _ = rolling.for_turn()
        picked = threads.Pick(relevant=[self.ttml], attach=[self.ttml], source="jev")
        text = threads.assemble(picked, said="more on that", recent_ids=ids)
        self.assertIn("old TTML question", text)
        self.assertNotIn("fresh TTML question", text)
        self.assertNotIn("Just before", text)

    def test_nothing_said_yet_is_no_block(self):
        self.assertIsNone(rolling.block())

    def test_held_needs_the_same_line_close_in_time(self):
        seen = {}
        rolling.mark(seen, None, "yes", now=time.time())
        turn = {"said": "Yes.", "ids": [5], "ts": time.time() - 30, "backend": "claude"}
        self.assertTrue(rolling.held(turn, seen))
        turn["ts"] = time.time() - 3 * 3600
        self.assertFalse(rolling.held(turn, seen))

    def test_the_same_words_answered_by_another_brain_are_not_held(self):
        seen = {}
        rolling.mark(seen, None, "yes", now=time.time())
        self.assertFalse(rolling.held({"said": "yes", "ids": [5], "ts": time.time() - 30, "backend": "api"}, seen))

    def test_a_turn_a_bracket_carried_in_full_is_held_next_time(self):
        self.turn("what is the weather", "Rain at four.", None, ago=60, source="phone", backend="api")
        seen = {}
        text, ids, in_full, given = rolling.for_turn(seen=seen)
        self.assertIn("Rain at four.", text)
        rolling.carried(seen, in_full, given)
        text, again, in_full, _ = rolling.for_turn(seen=seen)
        self.assertIsNone(text)
        self.assertEqual(in_full, [])
        self.assertEqual(again, ids, "retrieval still leaves out a turn the session holds")

    def test_the_summary_and_the_earlier_turns_come_once_a_session(self):
        self.put(3, 4 * 3600, step=60)
        self.put(2, 120, step=60, source="telegram")
        db.set_setting("memory.summary", json.dumps({"text": "He fixed the shed.", "upto": time.time() - 5 * 3600, "at": time.time()}))
        seen = {}
        text, _, in_full, given = rolling.for_turn(seen=seen)
        self.assertIn("He fixed the shed.", text)
        self.assertIn("Earlier turns", text)
        rolling.carried(seen, in_full, given)
        self.turn("and the fence", "Also done.", None, ago=5, source="phone", backend="api")
        text, _, _, _ = rolling.for_turn(seen=seen)
        self.assertIn("and the fence", text)
        self.assertNotIn("He fixed the shed.", text)
        self.assertNotIn("Earlier turns", text)
        seen.clear()
        text, _, _, _ = rolling.for_turn(seen=seen)
        self.assertIn("He fixed the shed.", text, "a fresh session gets everything again")

    def test_a_turn_folded_before_the_session_heard_of_it_still_comes(self):
        self.turn("start of the day", "Good morning.", None, ago=5 * 3600, backend="api")
        seen = {}
        _, _, in_full, given = rolling.for_turn(seen=seen, now=time.time() - 4.9 * 3600)
        rolling.carried(seen, in_full, given)
        self.turn("water the ferns", "Reminder set.", None, ago=3 * 3600, backend="api")
        self.put(2, 120, step=60, source="telegram")
        db.set_setting("memory.summary", json.dumps({"text": "Ferns came up.", "upto": time.time() - 2 * 3600, "at": time.time()}))
        text, _, in_full, given = rolling.for_turn(seen=seen)
        self.assertIn("water the ferns", text)
        rolling.carried(seen, in_full, given)
        text, _, _, _ = rolling.for_turn(seen=seen)
        self.assertNotIn("water the ferns", text or "")

    def test_a_full_session_waits_a_while_for_a_background_command(self):
        session = mock.Mock(used=True, busy=False, tokens=rolling.SESSION_TOKENS, tasks=[])
        self.assertTrue(rolling.full(session))
        session.tasks = ["b1"]
        self.assertFalse(rolling.full(session))
        session.tokens = 2 * rolling.SESSION_TOKENS
        self.assertTrue(rolling.full(session))

    def test_what_did_not_fit_comes_again_until_it_did(self):
        for i in range(6):
            self.turn(f"step {i} " + "x" * 400, f"reply {i} " + "y" * 400, None, ago=600 - i * 60, backend="api")
        seen = {}
        with mock.patch.object(rolling, "WINDOW_CHARS", 1500):
            text, _, in_full, given = rolling.for_turn(seen=seen)
            rolling.carried(seen, in_full, given)
            self.assertNotIn("step 0", text)
        text, _, _, _ = rolling.for_turn(seen=seen)
        self.assertIn("step 0 " + "x" * 300, text)

    def test_a_retrieved_thread_comes_once_a_session(self):
        self.turn("old TTML question", "Old TTML answer.", self.ttml, ago=3 * 3600)
        picked = threads.Pick(relevant=[self.ttml], attach=[self.ttml], source="jev")
        seen, given = {}, []
        text = threads.assemble(picked, said="more on that", recent_ids=set(), seen=seen, given=given)
        self.assertIn("old TTML question", text)
        rolling.carried(seen, [], given)
        text = threads.assemble(picked, said="more on that", recent_ids=set(), seen=seen, given=[])
        self.assertNotIn("old TTML question", text or "")

    def test_a_thread_line_cut_for_length_is_not_called_given(self):
        for i in range(3):
            self.turn(f"TTML question {i} " + "x" * 300, f"answer {i} " + "y" * 300, self.ttml, ago=(5 - i) * 3600)
        picked = threads.Pick(relevant=[self.ttml], attach=[self.ttml], source="jev")
        given = []
        text = threads.assemble(picked, said="more on that", recent_ids=set(), given=given, max_chars=900)
        self.assertEqual(sum(key[0] == "older" for key in given), text.count("TTML question"))

    def test_the_watched_threads_are_said_when_they_change(self):
        watch = {"title": "Fix the bus app", "env": "lapbox", "state": "open"}
        seen = {}
        with mock.patch.object(t3store, "watches_in", return_value=[watch]) as watches:
            given = []
            self.assertIn("Fix the bus app", threads.assemble(threads.Pick(), recent_ids=set(), seen=seen, given=given))
            rolling.carried(seen, [], given)
            self.assertIsNone(threads.assemble(threads.Pick(), recent_ids=set(), seen=seen, given=[]))
            watches.return_value = []
            given = []
            self.assertIn("watch: none", threads.assemble(threads.Pick(), recent_ids=set(), seen=seen, given=given))
            rolling.carried(seen, [], given)
            self.assertIsNone(threads.assemble(threads.Pick(), recent_ids=set(), seen=seen, given=[]))
            watches.return_value = [watch]
            self.assertIn("Fix the bus app", threads.assemble(threads.Pick(), recent_ids=set(), seen=seen, given=[]))

    def test_a_grown_session_rolls_over_only_while_he_is_away(self):
        session = mock.Mock(used=True, busy=False, tokens=rolling.ROLL_TOKENS, tasks=[])
        session.tasks = ["b1"]
        self.assertFalse(rolling.rolls_over(session, 3600), "closing it would end his background command")
        session.tasks = []
        self.assertTrue(rolling.rolls_over(session, rolling.ROLL_IDLE_S))
        self.assertFalse(rolling.rolls_over(session, 20))
        session.busy = True
        self.assertFalse(rolling.rolls_over(session, 3600))
        session.busy, session.tokens = False, 30000
        self.assertFalse(rolling.rolls_over(session, 3600))

    def test_turns_left_out_for_length_are_not_hidden_from_retrieval(self):
        for i in range(6):
            self.turn(f"TTML step {i} " + "x" * 400, f"reply {i} " + "y" * 400, self.ttml, ago=600 - i * 60)
        with mock.patch.object(rolling, "WINDOW_CHARS", 1500):
            text, ids, _, _ = rolling.for_turn()
        self.assertIn("left out for length", text)
        self.assertIn("TTML step 5", text)
        self.assertNotIn("TTML step 0", text)
        picked = threads.Pick(relevant=[self.ttml], attach=[self.ttml], source="jev")
        retrieved = threads.assemble(picked, said="more on that", recent_ids=ids)
        self.assertIn("TTML step", retrieved)
        self.assertNotIn("TTML step 5", retrieved)

    def test_the_newest_turn_outlasts_the_summary_and_earlier_turns(self):
        self.put(3, 4 * 3600, step=60)
        self.turn("the line he answers", "the reply", None, ago=30)
        db.set_setting("memory.summary", json.dumps({"text": "s" * 600, "upto": time.time() - 5 * 3600, "at": time.time()}))
        text = rolling.block(max_chars=700)
        self.assertLessEqual(len(text), 700)
        self.assertIn("the line he answers", text)
        self.assertNotIn("Earlier turns", text)

    def test_a_fold_takes_the_oldest_turns_first(self):
        self.put(50, 6 * 3600, step=60)
        self.put(2, 120, step=60, source="telegram")
        prompts = []

        async def opus(self_, prompt):
            prompts.append(prompt)
            return "Summary so far."

        with mock.patch.object(threads.Quick, "ask", opus):
            self.assertTrue(asyncio.run(rolling.fold()))
            self.assertIn("line 0", prompts[0])
            self.assertNotIn("line 49", prompts[0])
            self.assertTrue(asyncio.run(rolling.fold()))
            self.assertIn("line 49", prompts[1])


if __name__ == "__main__":
    unittest.main()
