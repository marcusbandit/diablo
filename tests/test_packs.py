"""The packs: rules and tools that load when a line needs them, with Jev as the gate (#600)."""

import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, charter, db, jev, lockguard, mcp_server, packs, personas, tools
from hub.parts.practice import japanese
from hub.parts.t3 import t3link
from hub.parts.practice import coach
from hub.parts.workout import workout
from hub.parts.t3 import packs as t3_packs

from test_rolling import RollingCase

LIVE = {tool: "" for tools in t3_packs.GROUPS.values() for tool in tools} | {tool: "" for tool in t3_packs.ALWAYS}


def yes(*names, group=t3_packs.NONE, sure=0.9):
    answer = {packs.PREFIX + name: packs.YES if name in names else "no" for name in packs.WHEN}
    answer.update({f"{packs.PREFIX}{name}_confidence": sure for name in packs.WHEN})
    return {**answer, t3_packs.QUESTION: group, f"{t3_packs.QUESTION}_confidence": sure}


class TestThePick(unittest.TestCase):
    def test_none_one_two_and_a_part_of_t3(self):
        self.assertEqual(packs.picked(yes()), [])
        self.assertEqual(packs.picked(yes("food")), ["food"])
        self.assertEqual(packs.picked(yes("mail", "phone")), ["mail", "phone"])
        self.assertEqual(packs.picked(yes("t3", group="t3-pulls")), ["t3", "t3-pulls"])
        self.assertEqual(packs.picked(yes(group="t3-pulls")), ["t3", "t3-pulls"])

    def test_no_answer_and_an_unsure_one_pick_nothing(self):
        self.assertEqual(packs.picked(None), [])
        self.assertEqual(packs.picked({}), [])
        self.assertEqual(packs.picked(yes("food", group="t3-issues", sure=0.3)), [])

    def test_it_is_asked_in_the_call_jev_already_gets(self):
        asked = {}

        def ask(state, questions, key, timeout=None, origin="jev", again=None):
            asked.update(questions)
            return {"ms": 1, **{name: "" for name in questions}, "tier": "fast"}

        with mock.patch.object(jev, "_key", return_value="k"), mock.patch.object(jev, "ask", side_effect=ask) as calls:
            jev.decide("order me a pizza", extra=packs.questions())
        self.assertEqual(calls.call_count, 1)
        self.assertIn("tier", asked)
        self.assertIn("pack_food", asked)


class TestWhatAPackHolds(unittest.TestCase):
    def test_every_rule_left_out_of_the_charter_is_in_a_pack(self):
        self.assertEqual(set(charter.PACKED), set(packs.WHEN))
        for name, text in charter.PACKED.items():
            self.assertTrue(text.strip(), name)
            self.assertNotIn(text, charter.CHARTER)
            self.assertIn(text, packs.render(name, LIVE))
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            for mark in ("@pack", "@end", "@index", "@always"):
                self.assertNotIn(mark, text)

    def test_its_tools_exist_and_are_named_for_one_search(self):
        listed = {f"mcp__diablo__{tool['name']}" for tool in mcp_server.tools()}
        for name, patterns in ((name, pack.tools) for name, pack in packs.PACKS.items() if pack.tools):
            named = packs.house_tools(name)
            self.assertTrue(named, name)
            self.assertLessEqual(set(named), listed)
            for pattern in patterns:
                self.assertTrue(packs.fnmatch.filter([tool["name"] for tool in mcp_server.tools()], pattern), pattern)
            self.assertEqual(packs.render(name, LIVE).count("select:"), 1)

    def test_the_index_is_always_there(self):
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            for name, what in packs.INDEX.items():
                self.assertIn(f"- {name}: {what}", text)

    def test_what_is_never_gated(self):
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            for piece in ("is locked\n", "# Buying things for him", "Only a yes to that card", "guests", "# Asking him",
                          "sending mail or changing his calendar needs his say-so", "# Manner", "deleting a T3 project, thread or worktree need his yes",
                          "Leave a thread's pull request to the thread to merge"):
                self.assertIn(piece, text)

    def test_a_brain_without_a_gate_gets_everything(self):
        for text in charter.PACKED.values():
            self.assertIn(text, charter.whole(personas.MILIM))


class TestT3(unittest.TestCase):
    def test_the_ten_he_needs_most_are_always_named(self):
        self.assertEqual(len(t3_packs.ALWAYS), 10)
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            for name in t3_packs.ALWAYS:
                self.assertIn(name, text)

    def test_a_tool_t3_adds_later_shows_up_by_itself(self):
        live = {**LIVE, "t3_dream_weave": "Weave a dream into a thread."}
        groups = t3_packs.grouped(live)
        self.assertEqual(groups[t3_packs.OTHER], ["t3_dream_weave"])
        self.assertIn("Weave a dream into a thread.", packs.render(t3_packs.OTHER, live))
        self.assertIn("mcp__t3-<machine>__t3_dream_weave", packs.render(t3_packs.OTHER, live))
        self.assertIn("t3_dream_weave: Weave a dream", packs.questions(live)[t3_packs.QUESTION]["criteria"][t3_packs.OTHER])
        self.assertNotIn(t3_packs.OTHER, packs.questions(LIVE)[t3_packs.QUESTION]["criteria"])
        self.assertEqual(packs.picked(yes(group=t3_packs.OTHER)), [t3_packs.OTHER])

    def test_no_live_tool_is_without_a_place(self):
        live = {**LIVE, "t3_dream_weave": ""}
        placed = {tool for tools in t3_packs.grouped(live).values() for tool in tools} | set(t3_packs.ALWAYS)
        self.assertEqual(placed, set(live))

    def test_a_tool_t3_dropped_is_not_offered(self):
        live = {name: "" for name in LIVE if name != "ci_rerun"}
        self.assertNotIn("ci_rerun", packs.render("t3-pulls", live))

    def test_with_no_list_the_known_ones_stand(self):
        self.assertIn("ci_rerun", packs.render("t3-pulls", {}))
        self.assertIn("no such tool", packs.render(t3_packs.OTHER, {}))

    def test_the_list_is_read_from_every_server_that_is_up(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(t3link, "tools_path", return_value=Path(folder) / "tools.json"), \
                mock.patch.object(t3link, "environments", return_value=["one", "two", "three"]), \
                mock.patch.object(t3link, "is_up", side_effect=lambda env: env != "three"), \
                mock.patch.object(t3link, "list_tools", side_effect=[{"a": "A"}, {"b": "B"}]) as read:
            self.assertEqual(t3link.known_tools(), {})
            t3link.refresh_tools(force=True)
            self.assertEqual(t3link.known_tools(), {"a": "A", "b": "B"})
            self.assertEqual([call.args[0] for call in read.call_args_list], ["one", "two"])
            with mock.patch.object(t3link, "is_up", return_value=False):
                t3link.refresh_tools(force=True)
            self.assertEqual(t3link.known_tools(), {"a": "A", "b": "B"}, "an outage keeps the last list")
            with mock.patch.object(t3link, "is_up", side_effect=lambda env: env == "two"), \
                    mock.patch.object(t3link, "list_tools", return_value={"c": "C"}):
                t3link.refresh_tools(force=True)
            self.assertEqual(t3link.known_tools(), {"a": "A", "c": "C"}, "one server off keeps its own tools")


class TestHisOwnPull(unittest.TestCase):
    def test_load_pack_is_loaded_and_works_on_a_locked_desk(self):
        self.assertIn("load_pack", tools.always_loaded())
        self.assertTrue(lockguard.allowed("load_pack"))

    def test_it_reads_one_or_more(self):
        text = packs.tool({"names": ["food", "health"]})
        self.assertIn(charter.PACKED["food"], text)
        self.assertIn(charter.PACKED["health"], text)
        self.assertIn(charter.PACKED["food"], packs.tool({"names": " Food"}))
        turn = brains.Turn()
        brains.collect_object(turn, "mcp__diablo__load_pack", {"names": " Food"})
        self.assertEqual(turn.packs, ["food"])

    def test_a_wrong_name_says_which_there_are(self):
        self.assertIn("t3-pulls", packs.tool({"names": ["gardening"]}))
        self.assertIn("t3-pulls", packs.tool({}))


class TestInTheTurn(RollingCase):
    def said(self, text, answer=None, **more):
        message_id = db.add_message("telegram", "user", text, None)
        with mock.patch.object(brains, "pick_tier", return_value=None):
            _, sent = self.ask(text, message_id, self.lights, heard=answer, **more)
        db.add_message("telegram", "assistant", "Done.", {"backend": "claude"})
        return sent

    def setUp(self):
        super().setUp()
        for target, name, value in ((coach, "coaching", False), (workout, "training", False)):
            patch = mock.patch.object(target, name, return_value=value)
            setattr(self, name, patch.start())
            self.addCleanup(patch.stop)

    def test_a_pack_comes_once_a_session_and_again_after_a_compaction(self):
        self.assertIn("(Pack food", self.said("what should I eat", yes("food")))
        self.assertNotIn("(Pack food", self.said("something cheaper", yes("food")))
        session = brains._sessions["main"]
        session.seen.clear()
        self.assertIn("(Pack food", self.said("and tomorrow", yes("food")))

    def test_the_cli_compacting_forgets_what_was_given(self):
        with mock.patch.object(brains, "STATE", self.folder):
            session = REAL_SESSION("main")
        session.seen[("pack", "food")] = 1.0
        session.note_system({"type": "system", "subtype": "compact_boundary"})
        self.assertEqual(session.seen, {})
        self.assertTrue(session.compacted)

    def test_a_turn_the_cli_compacted_in_is_not_held(self):
        self.assertIn("(Pack food", self.said("what should I eat", yes("food")))
        session = brains._sessions["main"]
        session.seen.clear()
        session.compacted = True
        self.said("something cheaper", yes("food"))
        self.assertEqual(session.seen, {})

    def test_a_lost_session_gets_the_packs_it_held_again(self):
        class Lost:
            used, seen, said, needed, stderr = True, {("pack", "food"): 1.0}, "and tomorrow", ["food"], []
            sent = []

            async def close(self):
                pass

            async def turn(self, content, *rest):
                self.sent.append(json.dumps(content))
                return brains.Turn(error="" if self.sent[1:] else "No conversation found", text="Soup." if self.sent[1:] else "")

        session = Lost()
        turn = asyncio.run(brains.run_claude("main", "and tomorrow", None, None, session=session))
        self.assertNotIn("(Pack food", session.sent[0])
        self.assertIn("(Pack food", session.sent[1])
        self.assertEqual(turn.packs, ["food"])

    def test_a_background_run_gets_its_packs(self):
        sent = []

        async def side(conv, text, *rest, **more):
            sent.append(text)
            return brains.Turn(text="Done.")

        async def delivered(*rest, **more):
            return None

        guard = lockguard.Guard()
        from hub import deliver
        with mock.patch.object(brains, "run_side", side), mock.patch.object(deliver, "deliver", delivered), \
                mock.patch.object(lockguard, "for_turn", return_value=guard):
            asyncio.run(brains.run_deep("main", "build the bus app", None, None, guard, needed=["t3"]))
        self.assertIn("(Pack t3", sent[0])
        self.assertTrue(sent[0].endswith("build the bus app"))

    def test_with_jev_silent_the_turn_goes_ahead_with_the_index_only(self):
        sent = self.said("what should I eat", None)
        self.assertNotIn("(Pack ", sent)
        self.assertTrue(sent.rstrip().endswith("what should I eat"))

    def test_coach_mode_brings_japanese_whatever_jev_says(self):
        self.coaching.return_value = True
        self.assertIn("(Pack japanese", self.said("what time is it", yes()))

    def test_a_japanese_note_brings_it_too(self):
        with mock.patch.object(japanese, "note", return_value="[japanese, level 2 of 10: a little]"), \
                mock.patch.object(brains, "his_turn", return_value=True):
            self.assertIn("(Pack japanese", self.said("good evening", yes()))

    def test_an_open_workout_brings_training_whatever_jev_says(self):
        self.training.return_value = True
        self.assertIn("(Pack health", self.said("ten more", yes()))

    def test_a_reported_meal_drink_or_set_brings_its_pack_whatever_jev_says(self):
        for text, name in (("I just had two slices of toast", "food"), ("drank a cola", "food"), ("I did 10 of these", "health"),
                           ("twelve push ups done", "health")):
            brains._sessions.clear()
            self.assertIn(f"(Pack {name}", self.said(text, yes()), text)
        for text in ("turn the lamps off", "I had a meeting", "I had to run", "did you get my two emails", "is that one done",
                     "remind me when the laundry is done at 6", "did my two parcels arrive", "I had forgotten about that"):
            self.assertEqual(packs.forced(text), [], text)
        self.assertEqual(packs.forced("sixteen push-ups"), ["health"])
        self.assertEqual(packs.forced("[t3 event] finished 2 pull requests, he had lunch", machine=True), ["t3"])

    def test_a_t3_event_brings_t3(self):
        self.assertIn("(Pack t3", self.said("[t3 event] The thread \"Fix the bus app\" waits on him.", None))

    def test_a_wake_event_brings_t3(self):
        self.assertEqual(packs.forced("[wake event] The desktop is awake. Carry on with this order.", machine=True), ["t3"])

    def test_his_answer_to_a_question_keeps_the_packs_of_the_turn_that_asked(self):
        self.said("build the bus app", yes("t3"))
        brains._sessions["main"].seen.clear()
        self.assertIn("(Pack t3", self.said("the second one", None, answers=["Which server"]))

    def test_a_brain_that_steps_in_for_claude_gets_no_pack(self):
        handed = []

        async def fallback(conv, text, *rest, **more):
            handed.append(text)
            return REAL_TURN(text="Logged.", backend="api")

        with mock.patch.object(brains, "run_fallback", fallback), \
                mock.patch.object(brains, "Turn", lambda **known: REAL_TURN(error="login expired")):
            self.said("what should I eat", yes("food"))
        self.assertNotIn("(Pack ", handed[0])
        self.assertTrue(handed[0].endswith("what should I eat"))

    def test_off_sends_none(self):
        db.set_setting("packs.enabled", "off")
        self.coaching.return_value = True
        self.assertNotIn("(Pack ", self.said("what should I eat", yes("food")))

    def test_the_system_prompt_never_changes_with_a_pick(self):
        before = brains.footprint.arguments("main")
        self.said("what should I eat", yes("food"))
        self.assertEqual(brains.footprint.arguments("main"), before)


class TestOpenWorkout(unittest.TestCase):
    def test_training_follows_the_open_session(self):
        now = time.time()
        line = {"id": "a", "ts": now - 60, "result": "manual", "exercise": "pushup", "did": 10, "session_id": "s1", "set_no": 1}
        with mock.patch.object(workout, "inbox_lines", return_value=[line]):
            self.assertTrue(workout.training(now))
            self.assertFalse(workout.training(now + 6 * 3600))
        with mock.patch.object(workout, "inbox_lines", return_value=[]):
            self.assertFalse(workout.training(now))


class TestWithNoPackAtAll(unittest.TestCase):
    """Logging and the coach switch stand on what is always loaded."""

    def test_the_charter_names_the_tool_for_each(self):
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            for piece in ("workout_log kind set with did 10", "log it with meal_log in that same turn", "japanese_coach turns his practice on or off",
                          "your reply has no Japanese"):
                self.assertIn(piece, text)

    def test_their_tools_are_offered_and_the_coach_is_loaded(self):
        names = {tool["name"] for tool in mcp_server.tools()}
        self.assertLessEqual({"workout_log", "meal_log", "grocery_add", "japanese_coach"}, names)
        self.assertIn("japanese_coach", tools.always_loaded())


REAL_SESSION = brains.ClaudeSession
REAL_TURN = brains.Turn

if __name__ == "__main__":
    unittest.main()
