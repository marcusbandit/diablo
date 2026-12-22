"""What each move works: the abs as two muscles, hip flexors where they belong, and no guess shown as known (#698)."""

import datetime as dt
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pushup"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog
import figure
import musclemap
import rounds
import schedule
from hub.parts.workout import exercises, workout
from test_modules import ModuleCase
from test_pushup_rename import load_pushup

NOW = dt.datetime(2026, 3, 4, 21, 0).timestamp()
BARS_AND_TABLE = ["table", "parallettes"]


def muscles(name):
    return catalog.info(name)["muscles"]


def order(name):
    return [m for m, _, _ in catalog.hits(name)]


class TestAbsSplit(unittest.TestCase):
    def test_no_move_or_activity_says_just_abs(self):
        for name, entry in {**catalog.EXERCISES, **catalog.LOGGED, **catalog.ACTIVITIES}.items():
            with self.subTest(name=name):
                self.assertNotIn("abs", entry["muscles"])
                self.assertEqual("upper abs" in entry["muscles"], "lower abs" in entry["muscles"])
                self.assertTrue(all(catalog.base_of(m) for m in entry["muscles"]))

    def test_lying_leg_raises_are_a_hip_flexor_move(self):
        m = muscles("lying leg raises")
        self.assertEqual(order("lying leg raises")[:3], ["hip flexors", "lower abs", "upper abs"])
        self.assertLessEqual(m["lower abs"], 0.6 * m["hip flexors"])
        self.assertGreater(m["lower abs"], m["upper abs"])

    def test_the_hip_curl_moves_are_lower_abs_first(self):
        for name in ("dip bar knee raises", "reverse crunches"):
            with self.subTest(name=name):
                self.assertEqual(order(name)[:2], ["lower abs", "upper abs"])
        knees, curl = muscles("dip bar knee raises"), muscles("reverse crunches")
        self.assertGreaterEqual(knees["hip flexors"], 0.6)
        self.assertLess(curl["hip flexors"], 0.5)
        self.assertTrue({"obliques", "triceps", "shoulders"} <= set(knees))

    def test_holding_straight_legs_up_is_hip_flexors_first(self):
        for name in ("flutter kicks", "seated pike ups", "compression hold", "L-sit", "mountain climbers", "hanging leg raises"):
            with self.subTest(name=name):
                self.assertEqual(order(name)[0], "hip flexors")

    def test_a_crunch_is_the_one_for_the_upper_abs(self):
        for name in ("sit-ups", "crunches"):
            self.assertEqual(order(name)[0], "upper abs")

    def test_old_names_land_on_both_halves(self):
        mine = catalog.infer_exercise("my own move", muscles={"abs": 0.8, "nonsense": 1})
        self.assertEqual(mine["muscles"], {"upper abs": 0.8, "lower abs": 0.8})
        self.assertEqual(mine["parts"], {"core": 0.8})
        self.assertEqual(catalog.spread({"abs": 0.5, "lower abs": 1}), {"upper abs": 0.5, "lower abs": 1})
        line = {"ts": NOW - 60, "result": "done", "exercise": "a move from back then", "did": 10, "muscles": {"abs": 1}}
        self.assertEqual(catalog.work_of(line), {"upper abs": 10, "lower abs": 10})
        work, _, _, _ = catalog.muscle_week([line], NOW)
        self.assertGreater(work["upper abs"], 0)
        self.assertNotIn("abs", work)

    def test_sore_abs_from_an_old_line_still_ease_core_moves(self):
        self.assertEqual(catalog.spot_info("abs")["part"], "core")
        self.assertEqual(catalog.leans_on("sit-ups", "abs"), 1)
        hurt = [{"name": "abs", "part": "core"}]
        self.assertIsNotNone(schedule.muscle_blocks("sit-ups", hurt))
        self.assertIsNone(schedule.muscle_blocks("push-ups", hurt))
        self.assertIsNone(schedule.muscle_blocks("lying leg raises", [{"name": "upper abs", "part": "core"}]))

    def test_two_parts_of_a_muscle_are_not_worked_twice(self):
        self.assertEqual(catalog.on_map({"upper chest": 0.9, "mid chest": 0.7}), {"chest": 0.9})


class TestDefaults(unittest.TestCase):
    def test_lying_leg_raises_and_reverse_crunches_never_arrive_by_default(self):
        for name in ("lying leg raises", "reverse crunches"):
            self.assertNotIn(name, catalog.DEFAULT_EXERCISES)
            self.assertNotIn(name, exercises.DEFAULTS)
            self.assertIn(name, catalog.EXERCISES)
        self.assertEqual(workout.PLAN_DEFAULT["core"], "dip bar knee raises")
        self.assertIn("dip bar knee raises", exercises.DEFAULTS)

    def test_dip_bars_are_enough_for_the_knee_raise(self):
        self.assertTrue(catalog.can_do("dip bar knee raises", BARS_AND_TABLE))
        self.assertFalse(catalog.can_do("dip bar knee raises", ["chair", "table"]))
        self.assertEqual(catalog.place("dip bar knee raises"), catalog.place("dips"))

    def test_it_takes_its_turn_in_the_core_family(self):
        self.assertEqual(rounds.family("dip bar knee raises"), "core")
        self.assertEqual(rounds.DAILY["core"][0], "dip bar knee raises")
        self.assertTrue(schedule.exercise_fits_focus("dip bar knee raises", "core"))

    def test_the_other_names_for_them(self):
        for said in ("knee raises", "captain's chair knee raises", "support knee raises", "Dip bar knee raise"):
            with self.subTest(said=said):
                self.assertEqual(exercises.resolve(said), "dip bar knee raises")
        for said in ("knee raises", "captains chair knee raises", "support knee raises"):
            self.assertEqual(catalog.find(said), "dip bar knee raises")
        self.assertEqual(exercises.resolve("hanging knee raises"), "hanging knee raises")
        for said in ("reverse crunch", "lying hip curl"):
            self.assertEqual(exercises.resolve(said), "reverse crunches")
            self.assertEqual(catalog.find(said), "reverse crunches")


class TestUnknownMoves(ModuleCase):
    def test_a_name_that_says_nothing_gets_no_muscles(self):
        entry = catalog.infer_exercise("wobble board thing")
        self.assertEqual((entry["muscles"], entry["tendons"], entry["parts"], entry["point"]), ({}, {}, {}, ""))
        self.assertEqual(exercises.infer_group("wobble board thing"), "")
        self.assertEqual(catalog.infer_exercise("wobble board thing", group="legs")["parts"], {"legs": 1})

    def test_a_set_of_it_still_counts_as_a_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            pushup = load_pushup(Path(tmp))
            entry = pushup.inbox_entry({"ts": NOW, "result": "manual", "exercise": "wobble board thing", "did": 10}, NOW)
            self.addCleanup(catalog.CUSTOM.pop, "wobble board thing", None)
            self.assertEqual(entry["did"], 10)
            self.assertEqual(catalog.work_of(entry), {})
            self.assertTrue(rounds.group("wobble board thing"))
            pushup.overview([entry], NOW)

    def test_the_hub_says_it_does_not_know_and_learns_it_later(self):
        said = workout.call("workout_log", {"kind": "set", "exercise": "wobble board thing", "did": 10})
        self.assertIn("counts for no muscle", said)
        workout.log({"kind": "set", "exercise": "wobble board thing", "did": 10, "group": "legs", "muscles": {"calves": 1}})
        line = workout.inbox_lines()[-1]
        self.assertEqual((line["group"], line["muscles"]), ("legs", {"calves": 1}))

    def test_a_pull_up_with_a_jump_in_it_is_still_a_pull_up(self):
        for name, first in (("jumping pull-ups", "lats"), ("l-sit chin ups", "lats"), ("clap push ups jump", "chest"),
                            ("captain's chair leg raises", "hip flexors"), ("box jumps over", "quads")):
            with self.subTest(name=name):
                made = catalog.infer_exercise(name)["muscles"]
                self.assertEqual(max(made, key=made.get), first)

    def test_the_hub_and_the_desktop_know_the_same_names(self):
        for name in ("single leg skips", "overhead carry", "hamstring slides", "jumping pull-ups", "knuckle push ups", "dip bar leg raises",
                     "broad jumps", "finger rolls", "wobble board thing", "toe bounces", "knee tucks", "captain's chair twists"):
            with self.subTest(name=name):
                self.assertEqual(bool(exercises.infer_group(name)), bool(catalog.infer_exercise(name)["muscles"]))

    def test_only_the_knee_raise_is_the_knee_raise(self):
        self.assertIsNone(exercises.resolve("captain's chair leg raises"))
        self.assertEqual(catalog.find("captain's chair knee raises"), "dip bar knee raises")
        self.assertEqual(catalog.find("dip bar"), "dips")

    def test_a_guess_saved_before_is_let_go(self):
        with tempfile.TemporaryDirectory() as tmp:
            desk, hub = Path(tmp) / "desk.json", Path(tmp) / "hub.json"
            self.addCleanup(catalog.CUSTOM.clear)
            self.addCleanup(exercises.swap_custom)
            desk.write_text(json.dumps({"knee tucks": {"muscles": catalog.OLD_GUESS, "point": "Targets chest, shoulders, triceps."}}))
            hub.write_text(json.dumps({"knee tucks": {"group": "push", "timed": False}}))
            made = catalog.load_custom(desk)["knee tucks"]
            self.assertEqual((made["muscles"], made["point"]), ({}, ""))
            self.assertEqual(exercises.read_custom(hub)["knee tucks"]["group"], "")
            catalog.register_custom("board slams", desk, group="push")
            exercises.register_custom("board slams", hub, group="push")
            self.assertEqual(catalog.load_custom(desk)["board slams"]["muscles"], catalog.OLD_GUESS)
            self.assertEqual(exercises.read_custom(hub)["board slams"]["group"], "push")

    def test_pogo_hops_are_calves_first(self):
        self.assertEqual([name for _, name, _ in catalog.hits("pogo hops")][:2], ["Calves", "Foot muscles"])
        self.assertGreaterEqual(catalog.info("pogo hops")["tendons"]["achilles tendon"], 0.7)
        self.assertFalse({"chest", "shoulders", "triceps"} & set(muscles("pogo hops")))
        self.assertEqual(catalog.infer_exercise("one-leg hops")["muscles"]["calves"], 1)

    def test_a_stored_guess_gives_way_to_the_catalog(self):
        wrong = {"barefoot pogo hops": {"muscles": {"chest": 0.8, "shoulders": 0.6, "triceps": 0.6}, "timed": True}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom.json"
            path.write_text(json.dumps(wrong))
            self.assertEqual(catalog.load_custom(path), {})
            self.assertEqual(exercises.read_custom(path), {})
            catalog.register_custom("barefoot pogo hops", path)
            self.assertEqual(json.loads(path.read_text()), wrong)
        self.assertEqual(exercises.resolve("barefoot pogo hops"), "pogo hops")
        line = {"ts": NOW, "result": "manual", "exercise": "barefoot pogo hops", "did": 30}
        self.assertEqual(catalog.exercise_of(line), "pogo hops")
        self.assertEqual(max(catalog.work_of(line), key=catalog.work_of(line).get), "calves")


class TestHubBodyPanel(unittest.TestCase):
    def core(self, work):
        groups = {g["name"]: g["items"] for g in workout.muscles({"week": {"work": work}})["groups"]}
        return {item["label"]: item["work"] for item in groups["Core"]}

    def test_both_halves_show_and_an_older_overview_still_reads(self):
        now = self.core({"upper abs": 0.2, "lower abs": 0.6})
        self.assertEqual((now["Upper abs"], now["Lower abs"]), (0.2, 0.6))
        old = self.core({"abs": 0.4})
        self.assertEqual((old["Upper abs"], old["Lower abs"]), (0.4, 0.4))


class TestBodyMap(unittest.TestCase):
    def test_the_abs_are_two_regions_under_the_pointer(self):
        self.assertEqual(musclemap.hit(18, 26), ("upper abs", "right"))
        self.assertEqual(musclemap.hit(18, 35), ("lower abs", "right"))
        self.assertEqual(musclemap.hit(22, 35), ("lower abs", "left"))

    def test_every_muscle_has_a_region_and_every_region_is_a_muscle(self):
        drawn = {name for name, _ in (*musclemap.FRONT, *musclemap.BACK)}
        self.assertEqual(drawn, set(catalog.MUSCLES))
        self.assertEqual(set(musclemap.REGION_OF_MUSCLE), set(catalog.MUSCLES))

    def test_the_hits_line_and_the_chart_read_the_same_numbers(self):
        for name in catalog.EXERCISES:
            with self.subTest(name=name):
                rows = catalog.hits(name)
                self.assertEqual([w for _, _, w in rows], sorted((w for _, _, w in rows), reverse=True))
                self.assertEqual(catalog.muscle_summary(name), ", ".join(label.lower() for _, label, _ in rows[:4]))


class TestArms(unittest.TestCase):
    """The instruction says where hands and elbows go, and the figure does the same."""

    def arms(self, name):
        p = figure.MOVES[name].frames[1][0]
        sk = figure.skeleton_3d(p)
        shoulder, elbow, hand = sk["limbs"][0]["arm"]
        down = figure.vnorm(figure.vsub(sk["hip"], sk["shoulder"]))
        arm = figure.vsub(elbow, shoulder)
        return math.degrees(math.atan2(arm[2], figure.vdot(arm, down))), hand[2] / figure.SHOULDER_HALF

    def test_elbows_and_hands_tell_the_push_ups_apart(self):
        for name, angle, width in (("push-ups", 45, (1.2, 2)), ("incline push-ups", 45, (1.2, 2)), ("decline push-ups", 45, (1.2, 2)),
                                   ("wide push-ups", 70, (2.5, 4)), ("diamond push-ups", 5, (0, 0.5)),
                                   ("pseudo planche push-ups", 10, (0.8, 1.5))):
            with self.subTest(name=name):
                got, hands = self.arms(name)
                self.assertAlmostEqual(got, angle, delta=8)
                self.assertTrue(width[0] <= hands <= width[1], hands)

    def test_the_instruction_says_it(self):
        for name in (*catalog.PUSH_UPS, "pike push-ups", "chair dips", "assisted dips", "dips", "inverted rows", "wide inverted rows"):
            with self.subTest(name=name):
                self.assertIn("elbows", catalog.how(name).lower())
        self.assertIn("45 degrees", catalog.how("push-ups"))
        self.assertIn("tucked", catalog.how("diamond push-ups"))

    def test_the_knee_raise_curls_the_hips_at_the_top_on_the_dip_bars(self):
        move, dips = figure.MOVES["dip bar knee raises"], figure.MOVES["dips"]
        self.assertEqual((move.props, move.yaw), (dips.props, dips.yaw))
        hang, _, top = (figure.skeleton_3d(p) for p, _, _ in move.frames)
        self.assertGreater(top["limbs"][0]["leg"][1][1], top["hip"][1] + 8)
        self.assertGreater(top["hip"][0], hang["hip"][0] + 4)
        self.assertAlmostEqual(top["shoulder"][1], hang["shoulder"][1], delta=1)


if __name__ == "__main__":
    unittest.main()
