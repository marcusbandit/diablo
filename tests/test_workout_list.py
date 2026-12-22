"""His list by voice (#653): Diablo's workout_config, and the spoken remove and undo."""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pushup"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog
import rounds
from hub import modules, toolcall
from hub.parts.workout import cardwords
from hub.parts.workout import workout
from test_modules import ModuleCase

LIST = ["push-ups", "dips", "squats", "L-sit"]


class TestHubList(ModuleCase):
    def setUp(self):
        super().setUp()
        self.put(LIST)
        self.card, self.sent = None, []

        def card_run(argv, run=None):
            self.sent.append(list(argv))
            if not argv:
                return self.card or {"phase": "none"}
            return {"said": "removed", "name": self.card["exercise"]}

        patch = mock.patch.object(workout, "card_run", card_run)
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, listed, **plan):
        (self.state / "overview.json").write_text(json.dumps({"schema": 1, "generated": 1, "plan": {
            "list": [{"id": name, "group": "push", "family": rounds.family(name), "daily": True, "needs": ""} for name in listed],
            "families": {name: rounds.family(name) for name in catalog.EXERCISES}, "daily_families": list(rounds.DAILY), "stretches": ["pigeon", "butterfly"],
            "needs": {"pull-ups": "a pull-up bar"}, "goals": ["core"], "gear": ["table"], **plan}}))

    def config(self, **args):
        return toolcall.run("workout_config", args)

    def written(self):
        return [{k: e[k] for k in ("add", "remove", "goals") if k in e} for e in workout.inbox_lines() if e.get("result") == "config"]

    def test_it_reads_the_list(self):
        said = self.config()
        self.assertIn("4 exercises on the list, one from each family on its day:\npush-ups, every day: Push-ups", said)
        self.assertIn("Pigeon", said)
        self.assertEqual(self.written(), [])

    def test_add_and_remove_by_name_go_to_the_desktop(self):
        said = self.config(add=["wall sit"], remove=["dips"])
        self.assertIn("added Wall sit", said)
        self.assertIn("removed Dips", said)
        self.assertEqual(self.written(), [{"add": ["wall sit"], "remove": ["dips"]}])

    def test_an_added_move_is_said_to_join_its_family(self):
        self.assertIn("Wall sit takes turns with Squats, one of them every day", self.config(add=["wall sit"]))
        self.assertIn("Calf raises comes up about every other day", self.config(add=["calf raises"]))
        self.assertIn("Wall sit comes up every day", self.config(add=["wall sit"], remove=["squats"]))
        both = self.config(add=["wall sit", "lunges"], remove=["squats"])
        self.assertIn("Wall sit takes turns with Lunges", both)
        self.put(LIST, split={"mon": "push", "tue": "full"})
        self.assertIn("one of them on the days his split has it", self.config(add=["wall sit"]))

    def test_the_move_on_the_card_is_taken_off_there_and_only_there(self):
        self.card = {"phase": "ready", "exercise": "dips"}
        for names in (["this"], ["dips"]):
            self.sent.clear()
            self.assertEqual(self.config(remove=names), "I have removed dips from your list.")
            self.assertIn(["remove"], self.sent)
        self.assertEqual(self.written(), [])

    def test_another_move_leaves_the_card_alone(self):
        self.card = {"phase": "ready", "exercise": "dips"}
        self.config(remove=["squats"])
        self.assertNotIn(["remove"], self.sent)
        self.assertEqual(self.written(), [{"remove": ["squats"]}])

    def test_this_needs_a_card(self):
        self.assertIn("no card is up", self.config(remove=["this"]))
        self.assertEqual(self.written(), [])

    def test_a_name_it_does_not_know_changes_nothing(self):
        self.assertIn("no exercise called", self.config(add=["zzyzx"], remove=["dips"]))
        self.assertEqual(self.written(), [])

    def test_what_looks_like_no_change_is_said(self):
        self.assertIn("already on the list at the last sync: Dips", self.config(add=["dips"]))
        self.assertIn("not on the list at the last sync: Plank", self.config(remove=["plank"]))

    def test_a_change_of_mind_before_the_list_syncs_is_still_written(self):
        self.config(remove=["dips"])
        self.config(add=["dips"])
        self.assertEqual(self.written(), [{"remove": ["dips"]}, {"add": ["dips"]}])

    def test_stretches_go_by_name_too(self):
        self.put(LIST, stretch_names=["pigeon", "butterfly", "couch stretch", "half split"])
        self.config(add=["half split", "Couch stretch"], remove=["pigeon stretch"])
        self.assertEqual(self.written(), [{"add": ["half split", "couch stretch"], "remove": ["pigeon"]}])

    def test_the_last_one_stays(self):
        self.put(["dips"])
        self.assertIn("at least one", self.config(remove=["dips"]))
        self.assertEqual(self.written(), [])

    def test_missing_gear_is_named(self):
        self.assertIn("needs a pull-up bar", self.config(add=["pull-ups"]))

    def test_a_list_change_and_a_setting_go_in_one_line(self):
        self.config(remove=["dips"], goals=["legs"])
        self.assertEqual(self.written(), [{"remove": ["dips"], "goals": ["legs"]}])

    def test_the_stats_say_how_far_the_day_is(self):
        self.put(LIST, round={"done": ["dips"], "left": ["squats", "L-sit"], "next": ["squats"]}, moves=LIST)
        data = workout.overview()
        data["day"] = workout.day_of(workout.time.time())
        self.assertIn("Today's exercises done: 1 of 3, still to come: Squats, L-sit", workout.stats_text(data, []))


class TestSpoken(unittest.TestCase):
    def test_the_answers_name_the_move(self):
        self.assertEqual(cardwords.spoken({"said": "removed", "name": "dips"}), "I have removed dips from your list.")
        self.assertEqual(cardwords.spoken({"said": "undone", "name": "dips"}), "I have restored dips to your list.")

    def test_an_undo_with_nothing_to_undo_is_left_to_diablo(self):
        from voice import workcard
        ctl = SimpleNamespace(read_state=lambda: {"phase": "ready"}, run=lambda cmd, minutes: {"said": "nothing_undo"})
        with mock.patch.object(workcard, "ctl", lambda: ctl):
            self.assertIsNone(workcard.handle("undo that"))
        with mock.patch.object(workout, "card_run", lambda argv, run=None: {"said": "nothing_undo"}):
            self.assertIsNone(workout.card_turn("undo that"))


if __name__ == "__main__":
    unittest.main()
