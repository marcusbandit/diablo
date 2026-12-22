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

import catalog
import figure
import musclemap
import schedule
from hub import modules, toolcall
from hub.parts.workout import exercises, workout
from test_modules import ModuleCase


def day_of(ts):
    return (dt.datetime.fromtimestamp(ts) - dt.timedelta(hours=7)).date()


class TestAnatomyAndCatalog(unittest.TestCase):
    def test_pushup_variants_and_skills_have_distinct_muscles_tendons_and_points(self):
        for name in (
            "push-ups", "wide push-ups", "diamond push-ups", "incline push-ups", "decline push-ups",
            "planche lean", "pseudo planche push-ups", "frog stand", "tuck planche",
            "tuck front lever", "inverted rows", "wide inverted rows", "scapular rows",
            "lying leg raises", "hollow hold", "hollow rocks", "dragon flag negatives", "dead bugs",
        ):
            self.assertIn(name, catalog.EXERCISES, name)
            info = catalog.info(name)
            self.assertTrue(info["muscles"], name)
            self.assertTrue(info.get("point"), name)
        self.assertGreater(catalog.EXERCISES["wide push-ups"]["muscles"]["chest"], catalog.EXERCISES["wide push-ups"]["muscles"]["triceps"])
        self.assertGreater(catalog.EXERCISES["diamond push-ups"]["muscles"]["triceps"], catalog.EXERCISES["wide push-ups"]["muscles"]["triceps"])

    def test_home_gear_blocks_pullup_bar_moves_when_no_bar(self):
        home_gear = ["chair", "table"]
        self.assertFalse(catalog.can_do("assisted pull-ups", home_gear))
        self.assertFalse(catalog.can_do("pull-ups", home_gear))
        self.assertTrue(catalog.can_do("wide inverted rows", home_gear))
        self.assertTrue(catalog.can_do("tuck front lever", home_gear))
        self.assertTrue(catalog.can_do("planche lean", home_gear))
        self.assertTrue(catalog.can_do("lying leg raises", home_gear))
        self.assertTrue(catalog.can_do("incline push-ups", home_gear))

    def test_inverted_rows_need_the_dip_bars_and_say_so(self):
        self.assertFalse(catalog.can_do("inverted rows", ["chair", "table"]))
        self.assertTrue(catalog.can_do("inverted rows", ["parallettes"]))
        self.assertEqual(catalog.GEAR["inverted rows"], catalog.GEAR["dips"])
        for text in (catalog.how("inverted rows"), catalog.point_of("inverted rows"), " ".join(catalog.place("inverted rows")),
                     exercises.POINTS["inverted rows"]):
            self.assertNotIn("table", text.lower())
        how = catalog.how("inverted rows").lower()
        for said in ("between your dip bars", "palms in", "hips up", "elbows close", "hands beside your chest"):
            self.assertIn(said, how)

    def test_natural_language_phrase_resolution(self):
        self.assertEqual(exercises.resolve("laying on my back raising straight legs up and down"), "lying leg raises")
        self.assertEqual(exercises.resolve("hand lever"), "tuck planche")
        self.assertEqual(exercises.resolve("hanging lever"), "tuck front lever")
        self.assertEqual(exercises.resolve("close push-ups"), "diamond push-ups")
        self.assertEqual(exercises.resolve("inclines"), "incline push-ups")

    def test_tendon_spot_lookup_and_zoom_regions(self):
        for word, expected in (
            ("finger pulley", "finger pulleys"),
            ("a2 pulley", "finger pulleys"),
            ("golfer's elbow", "medial elbow"),
            ("tennis elbow", "lateral elbow"),
            ("rotator cuff", "shoulder tendon"),
            ("achilles", "achilles tendon"),
            ("wrist tendon", "wrist tendons"),
        ):
            inf = catalog.spot_info(word)
            self.assertIsNotNone(inf, word)
            self.assertEqual(inf["name"], expected, word)
            self.assertEqual(inf["kind"], "tendon", word)
        self.assertEqual(musclemap.region_at(11.0, 41.0)[0], "hand")
        self.assertIn(("finger pulleys", "Finger pulleys (A2/A4)", "tendon"), musclemap.region_items("hand"))
        self.assertIn(("medial elbow", "Inner elbow (golfer's elbow)", "tendon"), musclemap.region_items("arm"))

    def test_custom_exercise_registers_and_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom.json"
            entry = catalog.register_custom("weighted ring dips", path=path)
            self.assertIn("chest", entry["muscles"])
            self.assertTrue(path.exists())
            catalog.CUSTOM.clear()
            loaded = catalog.load_custom(path)
            self.assertIn("weighted ring dips", loaded)


class TestDayScheduleAndRecovery(unittest.TestCase):
    def cfg(self, **over):
        base = {
            "gear": ["chair", "table", "parallettes"],
            "goals": ["planche", "front_lever", "core", "climbing", "physique"],
            "split": dict(schedule.DEFAULT_SPLIT),
            "exercises": [*catalog.DEFAULT_EXERCISES, "inverted rows"],
        }
        base.update(over)
        return base

    def test_day_split_selects_focus_moves_and_respects_home_gear(self):
        mon = dt.datetime(2026, 3, 2, 14, 0).timestamp()
        dp = schedule.day_plan(self.cfg(), [], now=mon, day_of=day_of)
        self.assertEqual(dp["focus"], "push")
        self.assertFalse(dp["rest"])
        self.assertIn("planche lean", dp["exercises"])
        self.assertNotIn("assisted pull-ups", dp["exercises"])

        tue = dt.datetime(2026, 3, 3, 14, 0).timestamp()
        dp_core = schedule.day_plan(self.cfg(), [], now=tue, day_of=day_of)
        self.assertEqual(dp_core["focus"], "core")
        self.assertIn("hollow hold", dp_core["exercises"])

        wed = dt.datetime(2026, 3, 4, 14, 0).timestamp()
        dp_pull = schedule.day_plan(self.cfg(), [], now=wed, day_of=day_of)
        self.assertEqual(dp_pull["focus"], "pull")
        self.assertIn("inverted rows", dp_pull["exercises"])
        self.assertNotIn("assisted pull-ups", dp_pull["exercises"])

        sun = dt.datetime(2026, 3, 8, 14, 0).timestamp()
        dp_sun = schedule.day_plan(self.cfg(), [], now=sun, day_of=day_of)
        self.assertTrue(dp_sun["rest"])

    def test_day_after_hard_bouldering_never_demands_pull_and_is_gentle_or_rest(self):
        tue_evening = dt.datetime(2026, 3, 3, 19, 0).timestamp()
        wed_noon = dt.datetime(2026, 3, 4, 12, 0).timestamp()
        heavy_boulder = [{"ts": tue_evening, "result": "session", "activity": "bouldering", "minutes": 120, "effort": "hard"}]
        dp = schedule.day_plan(self.cfg(recovery="estimated"), heavy_boulder, now=wed_noon, day_of=day_of)
        self.assertTrue(dp["rest"] or dp["gentle"])
        self.assertNotIn("inverted rows", dp["exercises"])
        self.assertNotIn("tuck front lever", dp["exercises"])

        moderate_boulder = [{"ts": tue_evening, "result": "session", "activity": "bouldering", "minutes": 75, "effort": "normal"}]
        dp2 = schedule.day_plan(self.cfg(recovery="estimated"), moderate_boulder, now=wed_noon, day_of=day_of)
        self.assertTrue(dp2["gentle"])
        self.assertNotEqual(dp2["focus"], "pull")
        self.assertNotIn("inverted rows", dp2["exercises"])

    def test_weighted_sets_load_recovery_harder_than_light_bodyweight(self):
        now = dt.datetime(2026, 3, 4, 14, 0).timestamp()
        yesterday = now - 20 * 3600
        bw = [{"ts": yesterday, "result": "manual", "exercise": "push-ups", "did": 12}] * 3
        weighted = [{"ts": yesterday, "result": "manual", "exercise": "bench press", "did": 10, "weight_kg": 70}] * 4
        self.assertGreater(catalog.loads(weighted, now)["push"], catalog.loads(bw, now)["push"] * 2)

    def test_tendon_pain_strictly_blocks_loading_moves_for_multi_day_recovery(self):
        mon = dt.datetime(2026, 3, 2, 10, 0).timestamp()
        wed = dt.datetime(2026, 3, 4, 14, 0).timestamp()
        entries = [{"ts": mon, "result": "hurt", "part": "pull", "spots": [["finger pulleys", "left", "tendon"]]}]
        dp = schedule.day_plan(self.cfg(), entries, now=wed, day_of=day_of)
        self.assertTrue(dp["hurting_tendons"])
        self.assertNotIn("tuck front lever", dp["exercises"])
        self.assertNotIn("inverted rows", dp["exercises"])

        healed = entries + [{"ts": wed - 3600, "result": "healed", "part": "pull", "spots": [["finger pulleys", "left", "tendon"]]}]
        dp_healed = schedule.day_plan(self.cfg(), healed, now=wed, day_of=day_of)
        self.assertEqual(dp_healed["hurting_tendons"], [])
        self.assertIn("inverted rows", dp_healed["exercises"])

    def test_rest_day_flag_turns_day_into_calm_rest(self):
        mon = dt.datetime(2026, 3, 2, 14, 0).timestamp()
        entries = [{"ts": mon - 600, "result": "rest"}]
        dp = schedule.day_plan(self.cfg(), entries, now=mon, day_of=day_of)
        self.assertTrue(dp["rest"])


class TestIsometricFigures(unittest.TestCase):
    def test_all_moves_pass_ik_and_slide_checks(self):
        self.assertEqual(figure.check(), [])

    def test_dips_hang_between_two_separate_bars(self):
        for name in ("dips", "assisted dips"):
            move = figure.MOVES[name]
            (x0, x1, top, z), = [a for kind, *a in move.props if kind == "rails"]
            self.assertFalse([b for b in figure.solids(move.props) if b[3] == top and b[4] < 0 < b[5]], name)
            for i in range(24):
                sk = figure.skeleton_3d(move.at(move.period * i / 24))
                for side, bar in ((0, z), (1, -z)):
                    hand = sk["limbs"][side]["arm"][2]
                    self.assertTrue(x0 < hand[0] < x1 and abs(hand[1] - top) <= 1 and abs(hand[2] - bar) <= 1, (name, i))
                    elbow, shoulder = sk["limbs"][side]["arm"][1], sk["limbs"][side]["arm"][0]
                    self.assertLess(elbow[0], max(hand[0], shoulder[0]) + 0.5, (name, i))
                    for joint in sk["limbs"][side]["leg"]:
                        self.assertLess(abs(joint[2]), z - 1, (name, i))
                        if name == "dips":
                            self.assertGreater(joint[1], 1.5, i)

    def test_inverted_rows_hang_between_the_dip_bars(self):
        move = figure.MOVES["inverted rows"]
        (x0, x1, top, z), = [a for kind, *a in move.props if kind == "rails"]
        self.assertEqual((top, z), next((a[2], a[3]) for kind, *a in figure.MOVES["dips"].props if kind == "rails"))
        low, up = move.phases[:2]
        bottom, pulled = (figure.skeleton_3d(move.at(t)) for t in (0, low + up))
        feet = [bottom["limbs"][side]["leg"][2:] for side in (0, 1)]
        hands = [bottom["limbs"][side]["arm"][2] for side in (0, 1)]
        for i in range(48):
            sk = figure.skeleton_3d(move.at(move.period * i / 48))
            for side, bar in ((0, z), (1, -z)):
                (shoulder, _, hand), (_, knee, ankle, toe) = (sk["limbs"][side][limb] for limb in ("arm", "leg"))
                self.assertTrue(x0 < hand[0] < x1 and abs(hand[1] - top) <= 1 and abs(hand[2] - bar) <= 1, i)
                self.assertLess(figure.vlen(figure.vsub(hand, hands[side])), 0.1, i)
                for joint, planted in zip((ankle, toe), feet[side]):
                    self.assertLess(figure.vlen(figure.vsub(joint, planted)), 0.1, i)
                    self.assertLess(joint[1], 2, i)
                for joint in (shoulder, knee, ankle, toe):
                    self.assertLess(abs(joint[2]), z - 1, i)
                thigh, back = (math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in ((knee, sk["hip"]), (sk["hip"], sk["shoulder"])))
                self.assertAlmostEqual(math.degrees(thigh - back), 0, delta=3, msg=i)
                shin = math.atan2(ankle[1] - knee[1], ankle[0] - knee[0])
                self.assertTrue(80 <= math.degrees((thigh - shin) % (2 * math.pi)) <= 120, i)
        shoulder, _, hand = bottom["limbs"][0]["arm"]
        self.assertGreater(figure.vlen(figure.vsub(hand, shoulder)), figure.ARM - 0.5)
        self.assertLess(shoulder[1], top - 12)
        shoulder, elbow, hand = pulled["limbs"][0]["arm"]
        self.assertAlmostEqual(shoulder[1], top, delta=3)
        along = figure.vnorm(figure.vsub(pulled["shoulder"], pulled["hip"]))
        reach = figure.vdot(figure.vsub(hand, pulled["hip"]), along) / figure.TORSO
        self.assertTrue(0.5 < reach < 0.85, reach)
        behind = figure.vsub(elbow, pulled["hip"])
        self.assertLess(along[0] * behind[1] - along[1] * behind[0], -3)
        self.assertLess(abs(elbow[2]), z)

    def test_a_body_through_a_table_is_caught(self):
        dips = figure.MOVES["dips"]
        table = figure.Move(dips.frames, props=(("table", 36, 60, 26),))
        parts = {part for part, what in figure.clips(table) if what == "the equipment"}
        self.assertLessEqual({"near thigh", "far thigh", "back"}, parts)

    def test_a_hand_holding_on_to_nothing_is_caught(self):
        dips = figure.MOVES["dips"]
        self.assertEqual(figure.loose(figure.Move(dips.frames, props=(("box", 70, 80, 10),))), ["near hand", "far hand"])

    def test_a_planted_hand_out_of_reach_is_caught(self):
        dips = figure.MOVES["dips"]
        self.assertEqual(figure.short(dips), {})
        raised = [({**p, "hip": (p["hip"][0], p["hip"][1] + 4)}, hold, move) for p, hold, move in dips.frames]
        self.assertLessEqual({"near hand", "far hand"}, set(figure.short(figure.Move(raised, props=dips.props))))

    def test_climbs_stay_on_their_holds_and_loop_without_a_jump(self):
        for name in ("climbing", "bouldering"):
            move = figure.TRAINING[name]
            self.assertEqual(figure.off_route(move), [], name)
            spots = {spot for spot, used in move.holds(0)}
            self.assertGreater(len(spots), 8, name)
        self.assertTrue(figure.TRAINING["climbing"].rope)
        self.assertFalse(figure.TRAINING["bouldering"].rope)

    def test_the_deep_squat_pushes_the_knees_out_with_the_elbows(self):
        move = figure.STRETCHES["deep squat"]
        start, pushed = move.body(0), move.body(move.frames[0][1] + move.frames[0][2] + 0.1)

        def spread(sk, limb, joint):
            return abs(sk["limbs"][0][limb][joint][2] - sk["limbs"][1][limb][joint][2])

        self.assertGreater(spread(pushed, "leg", 1), spread(start, "leg", 1) + 4)
        self.assertGreater(spread(pushed, "leg", 1), spread(pushed, "leg", 2))
        for sk in (start, pushed):
            self.assertLess(spread(sk, "arm", 2), 2)
            for limbs in sk["limbs"].values():
                self.assertLess(abs(limbs["arm"][1][2]), abs(limbs["leg"][1][2]))
                self.assertLess(figure.vlen(figure.vsub(limbs["arm"][1], limbs["leg"][1])), 2 * figure.LIMB + 1)
                self.assertLess(limbs["leg"][2][1], 1.5)

    def test_sideways_moves_are_seen_from_the_front(self):
        for name in ("deep squat", "butterfly", "pancake", "pigeon", "side plank"):
            move = figure.every()[name]
            self.assertIsInstance(move, figure.Posed, name)
            self.assertGreater(math.sin(move.yaw), 0.8, name)

    def test_a_posed_hand_out_of_reach_is_caught(self):
        move = figure.STRETCHES["deep squat"]
        frames = [({**p, "hands": figure.both(80, 18, 1)}, hold, turn) for p, hold, turn in move.frames]
        self.assertTrue(any("short of its place" in what for what in figure.off_pose(figure.Posed(frames))))

    def test_the_frog_stand_rests_its_knees_on_the_arms(self):
        move = figure.MOVES["frog stand"]
        for limbs in move.body(move.frames[0][1] + move.frames[0][2] + 0.1)["limbs"].values():
            shoulder, elbow, _ = limbs["arm"]
            gap = min(figure.vlen(figure.vsub(limbs["leg"][1], figure.lerp(shoulder, elbow, i / 20))) for i in range(21))
            self.assertLess(gap, 2 * figure.LIMB)

    def test_a_posed_figure_floating_or_bent_backwards_is_caught(self):
        def spoiled(move, change):
            frames = [({**p, **change(p)}, hold, turn) for p, hold, turn in move.frames]
            return figure.off_pose(figure.Posed(frames, props=move.props), ("hand",))

        floating = spoiled(figure.STRETCHES["pigeon"], lambda p: {
            "hip": figure.vadd(p["hip"], (0, 6, 0)), "ankles": tuple(figure.vadd(q, (0, 6, 0)) for q in p["ankles"])})
        self.assertIn("right foot holds on to nothing", floating)
        elbows = spoiled(figure.MOVES["frog stand"], lambda p: {"elbows": tuple(figure.vscale(q, -1) for q in p["elbows"])})
        self.assertIn("right elbow bends backwards", elbows)
        knees = spoiled(figure.STRETCHES["pancake"], lambda p: {"knees": tuple(figure.vscale(q, -1) for q in p["knees"])})
        self.assertIn("right knee bends backwards", knees)

    def test_a_boulderer_missing_the_top_is_caught(self):
        route = figure.TRAINING["bouldering"]
        frames = [({**frame, "hands": ((50, 45, 5), (50, 45, -5))} if "top right" in frame["hands"] else frame, hold, move)
                  for frame, hold, move in route.frames]
        missed = figure.Route(frames, figure.BOULDER_WALL, figure.BOULDER_HOLDS, props=route.props)
        self.assertLessEqual({"right hand holds on to nothing", "left hand holds on to nothing"}, set(figure.off_route(missed)))

    def test_a_climber_off_the_holds_is_caught(self):
        climb = figure.TRAINING["climbing"]

        def spoiled(**change):
            frames = [({**frame, **change}, hold, move) for frame, hold, move in climb.frames]
            return figure.off_route(figure.Route(frames, climb.wall, climb.spots, rise=climb.rise, floor=False))

        self.assertIn("right hand holds on to nothing", spoiled(hands=((54, 30, 3), (54, 30, -3))))
        self.assertIn("back goes into the wall", spoiled(hip=(56, 14, 0)))
        self.assertIn("right hand cannot reach its hold", spoiled(hip=(30, 14, 0)))

    @unittest.skipUnless(figure.cairo, "needs cairo")
    def test_equipment_in_front_hides_the_body_and_behind_does_not(self):
        box = figure.prop_layer((("box", 40, 56, 20),), figure.ISO_YAW, figure.ISO_PITCH)[1]

        def hidden(x, y, z):
            (px, py), _ = figure.project((x, y, z))
            near = box[int(py) * figure.W + int(px)]
            return near is not None and near > figure.nearness((x, y, z), figure.ISO_YAW, figure.ISO_PITCH) + figure.LIMB

        self.assertTrue(hidden(48, 8, -14))
        self.assertFalse(hidden(48, 8, 14))
        self.assertFalse(hidden(48, 22, 0))

    def test_wide_and_diamond_pushups_have_distinct_3d_hand_width(self):
        w_sk = figure.skeleton_3d(figure.MOVES["wide push-ups"].at(0))
        d_sk = figure.skeleton_3d(figure.MOVES["diamond push-ups"].at(0))
        wide_span = abs(w_sk["limbs"][0]["arm"][2][2] - w_sk["limbs"][1]["arm"][2][2])
        diam_span = abs(d_sk["limbs"][0]["arm"][2][2] - d_sk["limbs"][1]["arm"][2][2])
        self.assertGreater(wide_span, diam_span * 5)


class TestHubWorkoutRework(ModuleCase):
    def test_log_custom_exercise_with_weight_and_tendon_pain_and_config(self):
        said = toolcall.run("workout_log", {
            "kind": "sets",
            "exercise": "incline dumbbell flyes",
            "reps": [12, 12, 10],
            "weight_kg": 16,
            "muscles": {"chest": 1, "shoulders": 0.5},
        })
        self.assertIn("logged 3 sets of incline dumbbell flyes", said)
        self.assertIn("16 kg", said)
        self.assertIn("added to your exercise library", said)

        hurt_said = toolcall.run("workout_log", {"kind": "hurt", "where": "left finger pulley"})
        self.assertIn("finger pulleys", hurt_said)
        self.assertIn("(tendon)", hurt_said)

        rest_said = toolcall.run("workout_log", {"kind": "rest"})
        self.assertIn("rest day", rest_said)

        cfg_said = toolcall.run("workout_config", {
            "split": {"tue": "climbing", "fri": "climbing"},
            "goals": ["planche", "front_lever", "core", "climbing"],
            "gear": ["chair", "table"],
        })
        self.assertIn("tue=climbing", cfg_said)
        self.assertIn("planche", cfg_said)

        lines = workout.inbox_lines()
        kinds = [e.get("result") for e in lines]
        self.assertIn("manual", kinds)
        self.assertIn("hurt", kinds)
        self.assertIn("rest", kinds)
        self.assertIn("config", kinds)


if __name__ == "__main__":
    unittest.main()
