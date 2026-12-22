import json
import threading
import time
import unittest
from unittest import mock

import pytest

from voice import hands, reading, reflex
from voice.reflex import Element, HandBack, Screen

np = pytest.importorskip("numpy")

CLIENT = {"address": "0xa", "mapped": True, "class": "demo", "title": "Demo", "pid": 1, "at": [100, 50], "size": [800, 600],
          "workspace": {"id": 1, "name": "1"}, "monitor": 0, "focusHistoryID": 0}
MONITORS = [{"id": 0, "name": "DP-1", "x": 0, "y": 0, "width": 2560, "height": 1440, "scale": 1.0, "transform": 0,
             "focused": True, "activeWorkspace": {"id": 1}, "specialWorkspace": {"id": 0}}]


def click(words="Display", expect="Brightness", want="open the page"):
    return {"do": "click", "want": want, "words": [words], "expect": expect}


def thing(text, kind="text", box=(120, 80, 60, 20), source="pixels", **more):
    return Element("t", kind, text, list(box) if box else None, source, **more)


def sure(pick="e1", confidence=0.95, safe="safe", done="yes", done_confidence=0.95):
    return {"pick": pick, "pick_confidence": confidence, "safe": safe, "safe_confidence": 0.99, "done": done, "done_confidence": done_confidence}


class World(reflex.Reflex):
    """A reflex whose window is a list of screens: each click moves to the next one."""

    def __init__(self, screens, answers, live=True):
        self.asked = []

        def ask(state, questions, **_):
            self.asked.append((state, questions))
            return answers.pop(0) if len(answers) > 1 else answers[0]

        super().__init__(jev=reflex.Jev(ask=ask), live=live)
        self.screens, self.clicked, self.address = screens, [], "0xa"

    def look(self, pixels=False):
        return Screen(CLIENT, MONITORS, self.screens[min(len(self.clicked), len(self.screens) - 1)], "pixels",
                      frame=np.zeros((600, 800, 3), np.uint8), region=(100, 50, 800, 600), ms={"capture": 1, "read": 1})

    def act(self, screen, step, element):
        self.clicked.append(element.text)


class Case(unittest.TestCase):
    def setUp(self):
        self.locked, self.cursor, self.clients, self.layers = False, (5, 5), [CLIENT], {}
        for patch in (
            mock.patch.object(hands, "locked", lambda: self.locked),
            mock.patch.object(hands, "cursor", lambda: self.cursor),
            mock.patch.object(hands, "hypr", lambda *a: self.clients if a == ("clients",) else MONITORS if a == ("monitors",) else
                              self.layers if a == ("layers",) else CLIENT),
            mock.patch.object(hands, "move", mock.Mock()),
            mock.patch.object(reflex, "grab", lambda region: np.zeros((region[3], region[2], 3), np.uint8)),
            mock.patch.object(reflex, "SETTLE_S", 0.05),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_world(self, screens, answers, plan, **more):
        world = World(screens, answers, **more)
        return world, world.run({"steps": plan})


class Plans(unittest.TestCase):
    def refused(self, step):
        with self.assertRaises(HandBack) as why:
            reflex.validate({"steps": [step]})
        return str(why.exception)

    def test_a_good_plan_comes_back_normalised(self):
        steps = reflex.validate(json.dumps({"steps": [{**click(), "words": "Display"}]}))
        self.assertEqual(steps[0]["words"], ["Display"])

    def test_what_the_reflex_never_does_is_refused_before_anything_is_looked_at(self):
        for word in ("Send", "Delete", "Buy now", "Publish", "Close", "Sign in password", "Slet", "Udgiv", "Discard", "Install", "Log in",
                     "Submit", "Unsubscribe", "Cancel subscription", "Clear history", "Move to trash", "Don\u2019t save"):
            self.assertIn("never does that", self.refused(click(words=word)), word)

    def test_typing_enter_is_refused(self):
        self.assertIn("no Enter", self.refused({"do": "type", "want": "search", "words": ["Search"], "text": "cats\n"}))

    def test_a_click_needs_something_to_check(self):
        self.assertIn("expect", self.refused({**click(), "expect": ""}))

    def test_other_kinds_of_step_do_not_exist(self):
        self.assertIn("do is one of", self.refused({**click(), "do": "key"}))

    def test_too_long_or_empty(self):
        for steps in ([], [click()] * 13):
            with self.assertRaises(HandBack):
                reflex.validate({"steps": steps})


class Choosing(unittest.TestCase):
    def test_only_what_fits_the_step_is_offered(self):
        offered = reflex.candidates([thing("Display"), thing("Letter from the bank"), thing("Sound")], click())
        self.assertEqual([e.text for e in offered], ["Display"])

    def test_a_letter_read_wrong_still_fits(self):
        self.assertGreater(reflex.fit("Settinqs", ["Settings"]), reflex.FITS)

    def test_passwords_secrets_and_disabled_things_are_never_offered(self):
        rows = [thing("Display", kind="password"), thing("Display", states=["disabled"]), thing("display4f9a8b7c6d5e4f3a2b1c0d")]
        self.assertEqual(reflex.candidates(rows, click()), [])

    def test_typing_needs_a_field_the_app_names_itself(self):
        step = {"do": "type", "want": "x", "words": ["Nickname"]}
        field = thing("Nickname", kind="field", source="atspi")
        self.assertEqual(reflex.candidates([thing("Nickname"), field], step), [field])

    def test_nothing_else_on_screen_reaches_jev(self):
        offered = [thing("Display", place="left top")]
        state, questions = reflex.question(click(), offered)
        self.assertIn('text "Display", left top', json.dumps(questions, ensure_ascii=False).replace('\\"', '"'))
        self.assertEqual(set(questions), {"pick", "safe"})
        self.assertEqual(set(questions["pick"]["criteria"]), {"e1", "none"})
        self.assertNotIn("120", state + json.dumps(questions))

    def test_the_step_before_rides_in_the_same_request(self):
        _, questions = reflex.question(click(), [thing("Display")], {"want": "open it", "evidence": "It showed."})
        self.assertEqual(set(questions), {"pick", "safe", "done"})

    def test_expected_words_are_whole_words(self):
        seen = Screen(CLIENT, MONITORS, [thing("Start menu"), thing("Modern art")], "pixels")
        self.assertEqual(seen.shows("art"), (1, 0))

    def test_places_in_one_corner_are_no_places(self):
        self.assertTrue(reflex.Reflex.piled([thing(str(n), box=(0, 0, 10 + n, 10)) for n in range(6)]))
        self.assertFalse(reflex.Reflex.piled([thing(str(n), box=(0, n * 20, 10, 10)) for n in range(6)]))


class Running(Case):
    before, after = [thing("Display")], [thing("Display"), thing("Brightness")]

    def test_a_click_that_works(self):
        world, out = self.run_world([self.before, self.after], [sure()], [click()])
        self.assertTrue(out["ok"], out)
        self.assertEqual(world.clicked, ["Display"])
        self.assertEqual(len(world.asked), 1)

    def test_a_dry_run_clicks_nothing(self):
        world, out = self.run_world([self.before], [sure()], [click()], live=False)
        self.assertTrue(out["ok"])
        self.assertEqual(world.clicked, [])
        self.assertEqual(out["steps"][0]["picked"]["text"], "Display")

    def handed_back(self, reason, screens, answers, plan=None, clicks=0):
        world, out = self.run_world(screens, answers, plan or [click()])
        self.assertFalse(out["ok"])
        self.assertIn(reason, out["reason"])
        self.assertEqual(len(world.clicked), clicks)
        return out

    def test_unsure_is_never_a_click(self):
        self.handed_back("only 0.50 sure", [self.before], [sure(confidence=0.5)])
        self.handed_back("finds nothing", [self.before], [sure(pick="none")])
        self.handed_back("not sure the step is harmless", [self.before], [sure(safe="risky")])
        self.handed_back("nothing on screen fits", [[thing("Sound")]], [sure()])

    def test_a_pick_that_jev_never_had_is_not_clicked(self):
        self.handed_back("finds nothing", [self.before], [sure(pick="e7")])

    def test_the_code_has_the_last_word_on_a_risky_button(self):
        self.handed_back("may send, delete", [[thing("Delete account")]], [sure()], [click(words="account")])

    def test_a_plain_yes_under_a_risky_sentence_is_risky(self):
        self.handed_back("may agree to", [[thing("OK"), thing("Delete 5 files?")]], [sure()], [click(words="OK")])

    def test_a_click_that_changed_nothing_stops_the_plan(self):
        self.handed_back("did not show", [self.before], [sure()], [click(), click()], clicks=1)

    def test_words_that_were_there_before_need_jevs_word_for_it(self):
        self.handed_back("may not have worked", [self.after], [sure(), {"done": "no", "done_confidence": 0.5}], clicks=1)
        _, out = self.run_world([self.after], [sure(), {"done": "yes", "done_confidence": 0.9}], [click()])
        self.assertTrue(out["ok"])

    def test_the_lock_fails_closed(self):
        for state in (True, None):
            self.locked = state
            self.handed_back("locked", [self.before], [sure()])

    def test_a_lock_that_comes_on_after_jev_answered_still_stops_the_click(self):
        world = World([self.before], [sure()])
        real = world.choose

        def choose(*args):
            self.locked = True
            return real(*args)

        world.choose = choose
        self.assertIn("locked", world.run({"steps": [click()]})["reason"])
        self.assertEqual(world.clicked, [])

    def test_a_hand_on_the_mouse_stops_it(self):
        world = World([self.before], [sure()])
        real = world.choose

        def choose(*args):
            self.cursor = (400, 400)
            return real(*args)

        world.choose = choose
        self.assertIn("using the mouse", world.run({"steps": [click()]})["reason"])
        self.assertEqual(world.clicked, [])
        hands.move.assert_not_called()

    def test_a_window_over_the_target_stops_it(self):
        self.clients = [CLIENT, {**CLIENT, "address": "0xb", "floating": True}]
        self.handed_back("another window", [self.before], [sure()])

    def test_a_notification_over_the_target_stops_it(self):
        def at(x, y, w, h):
            return {"DP-1": {"levels": {"0": [], "3": [{"x": x, "y": y, "w": w, "h": h}]}}}

        self.layers = at(100, 60, 300, 80)
        self.handed_back("a notification", [self.before], [sure()])
        for elsewhere in (at(900, 60, 300, 80), at(0, 0, 2560, 1440)):
            self.layers = elsewhere
            self.assertTrue(self.run_world([self.before, self.after], [sure()], [click()])[1]["ok"])

    def test_an_error_half_way_keeps_what_was_done(self):
        world = World([self.before, self.after], [sure()])
        real = world.choose
        world.choose = lambda screen, step, last: real(screen, step, last) if not last else 1 / 0
        out = world.run({"steps": [click(), click()]})
        self.assertEqual((out["ok"], out["step"], world.clicked), (False, 2, ["Display"]))
        self.assertIn("ZeroDivisionError", out["reason"])
        self.assertEqual(out["steps"][0]["found"], "new")

    def test_words_an_app_gives_only_as_text_are_not_a_moved_target(self):
        node = mock.Mock(kind="text")
        node.acc.get_name.return_value = ""
        tree = mock.Mock(_text=lambda acc: "Display", map=lambda box: [120, 80, 60, 20])
        world = World([self.before], [sure()])
        world.pointer = (5, 5)
        self.assertIsNone(world.guard(Screen(CLIENT, MONITORS, [], "atspi", tree=tree), thing("Display", source="atspi", node=node)))

    def test_a_step_that_fits_nothing_in_one_source_is_tried_in_the_other(self):
        world = World([self.before], [sure()])
        looks = []
        world.look = lambda pixels=False: looks.append(pixels) or Screen(CLIENT, MONITORS, self.before, "atspi")
        for source, other in (("atspi", True), ("pixels", False)):
            picked, _, _ = world.choose(Screen(CLIENT, MONITORS, [thing("Sound")], source), click(), None)
            self.assertEqual((picked.text, looks.pop()), ("Display", other))

    def test_a_target_that_changed_is_looked_at_again_then_given_up(self):
        with mock.patch.object(reflex, "grab", lambda region: np.full((region[3], region[2], 3), 9, np.uint8)):
            world, out = self.run_world([self.before], [sure()], [click()])
        self.assertIn("keeps moving", out["reason"])
        self.assertEqual((world.clicked, len(world.asked)), ([], reflex.TRIES))


class Typing(Case):
    """One field in a made-up tree, as enter() and evidence() see it."""

    def setUp(self):
        super().setUp()
        self.typed, self.focus, self.clicks, self.reads = [], [False], [], ""
        for patch in (mock.patch.object(hands, "type_text", self.typed.append), mock.patch.object(reflex, "FOCUS_S", 0.03),
                      mock.patch.object(hands, "click_point", lambda *at: self.clicks.append(at))):
            patch.start()
            self.addCleanup(patch.stop)
        self.node = mock.Mock(kind="field")
        self.node.acc.get_state_set.return_value.contains = lambda _: self.focus[0]
        self.screen = Screen(CLIENT, MONITORS, [], "atspi", tree=mock.Mock(
            _text=lambda acc: self.reads, has_focus=lambda acc: acc.get_state_set().contains("focused")))
        self.world = reflex.Reflex(jev=reflex.Jev(ask=lambda *a, **k: None), live=True)
        self.world.address = "0xa"
        self.step = reflex.validate({"steps": [{"do": "type", "want": "x", "words": ["Nickname"], "text": "Example fox"}]})[0]

    def enter(self, value="", box=(120, 80, 60, 20)):
        self.world.act(self.screen, self.step, thing("Nickname", kind="field", source="atspi", box=box, value=value, node=self.node))

    def test_a_field_with_the_keyboard_is_typed_into(self):
        self.focus[0] = True
        self.enter()
        self.assertEqual((self.typed, self.clicks), (["Example fox"], []))

    def test_nothing_is_typed_until_that_very_field_has_the_keyboard(self):
        with self.assertRaisesRegex(HandBack, "did not take the keyboard"):
            self.enter()
        self.assertEqual((self.typed, len(self.clicks)), ([], 1))
        with self.assertRaisesRegex(HandBack, "no visible position"):
            self.enter(box=None)
        self.assertEqual(self.typed, [])

    def test_the_fields_own_action_is_never_pressed(self):
        self.focus[0] = True
        self.enter()
        self.node.acc.do_action.assert_not_called()

    def test_a_field_that_holds_something_or_cannot_be_read_is_left_alone(self):
        self.focus[0] = True
        for value, why in (("0", "already holds"), ("old", "already holds"), (None, "cannot be read")):
            with self.assertRaisesRegex(HandBack, why):
                self.enter(value=value)
        self.assertEqual(self.typed, [])

    def test_the_same_words_in_another_field_are_no_proof(self):
        self.focus[0] = True
        self.enter()
        now = Screen(CLIENT, MONITORS, [thing("Search", kind="field", value="Example fox")], "atspi")
        self.assertEqual(self.world.evidence(self.step, self.screen, now), "missing")
        self.reads = "Example fox"
        self.assertEqual(self.world.evidence(self.step, self.screen, now), "new")

    def test_what_was_typed_never_goes_to_jev(self):
        world = World([[thing("Nickname", kind="field", source="atspi")], [thing("Display")], [thing("Display"), thing("Brightness")]], [sure()])
        world.evidence = lambda *_: "new"
        world.run({"steps": [{"do": "type", "want": "fill it", "words": ["Nickname"], "text": "Example fox"}, click()]})
        self.assertEqual(len(world.asked), 2)
        self.assertNotIn("Example fox", json.dumps(world.asked))


class Asking(unittest.TestCase):
    def test_a_slow_request_gets_a_second_copy_and_the_first_answer_wins(self):
        calls, lock = [], threading.Lock()

        def ask(state, questions, **_):
            with lock:
                calls.append(1)
                mine = len(calls)
            time.sleep(0.6 if mine == 1 else 0.01)
            return {"from": mine}

        with mock.patch.object(reflex, "HEDGE_S", 0.05):
            jev = reflex.Jev(ask=ask)
            self.assertEqual(jev.ask("", {})["from"], 2)
        self.assertEqual((jev.calls, jev.hedged), (2, 1))

    def test_no_answer_goes_back(self):
        with self.assertRaises(HandBack):
            reflex.Jev(ask=lambda *a, **k: None).ask("", {})


class Switch(unittest.TestCase):
    def test_live_is_off_by_default(self):
        from voice import config

        self.assertIs(config.DEFAULTS["reflex_enabled"], False)
        with mock.patch.object(config, "load_config", lambda: {"reflex_enabled": False}), mock.patch.object(hands, "prepare_env"), \
                mock.patch.object(reflex, "Reflex") as made, self.assertRaises(HandBack):
            reflex.run(["run", "--live", "--plan", "{}"])
        made.assert_not_called()


class Reading(unittest.TestCase):
    def test_only_what_changed_is_read_again(self):
        pytest.importorskip("scipy")
        frame = np.zeros((400, 600, 3), np.uint8)
        self.assertIsNone(reading.changed_regions(None, frame))
        self.assertEqual(reading.changed_regions(frame, frame.copy()), [])
        other = frame.copy()
        other[100:110, 200:240] = 255
        (left, top, right, bottom), = reading.changed_regions(frame, other)
        self.assertTrue(left <= 200 and top <= 100 and right >= 240 and bottom >= 110)
        self.assertLess((right - left) * (bottom - top), 0.2 * 400 * 600)

    def test_a_region_never_cuts_a_line_in_two(self):
        (box,) = reading.grown([(100, 100, 150, 130)], [{"box": (20, 105, 300, 125)}], (600, 400))
        self.assertTrue(box[0] <= 20 and box[2] >= 300)

    def test_growing_reaches_a_line_passed_earlier(self):
        lines = [{"box": (10, 100, 200, 118)}, {"box": (10, 122, 200, 140)}, {"box": (10, 144, 200, 162)}]
        (box,) = reading.grown([(20, 124, 60, 138)], lines, (600, 400))
        self.assertTrue(box[1] <= 100 and box[3] >= 162, box)

    def test_a_broken_reader_falls_back_to_tesseract(self):
        world = reflex.Reflex(reader=mock.Mock(read=mock.Mock(side_effect=RuntimeError("out of memory"))))
        with mock.patch.object(reflex.Tesseract, "read", lambda self, image: ([{"text": "Display", "box": (0, 0, 10, 10)}], {})):
            found = world.read(np.zeros((20, 20, 3), np.uint8), (0, 0, 20, 20))
        self.assertEqual(found[0].text, "Display")

    def test_decoding_drops_repeats_and_blanks(self):
        steps = np.zeros((1, 6, 4), np.float32)
        for at, letter in enumerate((1, 1, 0, 1, 2, 0)):
            steps[0, at, letter] = 1
        self.assertEqual(reading.decode(steps, ["", "a", "b", " "])[0][0], "aab")


class NoPlace(Case):
    """GTK 4: the row is listed, but takes no press and says nothing about where it is."""

    def test_the_same_step_is_chosen_again_from_the_pixels(self):
        class Listed(World):
            def look(self, pixels=False):
                screen = super().look()
                screen.source = "pixels" if pixels or self.clicked else "atspi"
                return screen

            def act(self, screen, step, element):
                if screen.source == "atspi":
                    raise reflex.Placeless("no place")
                super().act(screen, step, element)

        world = Listed([[thing("Display", kind="list item")], [thing("Brightness")]], [sure()])
        self.assertTrue(world.run({"steps": [click()]})["ok"])
        self.assertEqual(world.clicked, ["Display"])


    def test_one_the_pixels_do_not_show_either_is_handed_back(self):
        class Unread(World):
            def look(self, pixels=False):
                screen = super().look()
                if pixels:
                    screen.source, screen.elements = "pixels", [thing("Something else")]
                return screen

            def act(self, screen, step, element):
                raise reflex.Placeless("no place")

        world = Unread([[thing("Display", kind="list item")]], [sure()] * 9)
        self.assertEqual(world.run({"steps": [click()]})["reason"], "no place")


class Scrolling(Case):
    def test_a_scroll_comes_before_its_click_and_is_never_part_of_a_dry_run(self):
        from voice import rolling

        rolled = []

        class Rolls:
            def __init__(self, hand, may):
                self.hand = hand

            def to(self, words, way):
                rolled.append((words, way))
                return rolling.Rolled(ok=words != ["Moon"], why="not there", screen=self.hand.look(), turns=4)

        with mock.patch.object(rolling, "Roll", Rolls):
            steps = [{"do": "scroll", "words": ["Display"]}, click()]
            world, out = self.run_world([[thing("Display")], [thing("Brightness")]], [sure()], steps)
            self.assertTrue(out["ok"])
            self.assertEqual((rolled, world.clicked), ([(["Display"], None)], ["Display"]))
            _, out = self.run_world([[thing("Display")]], [sure()], steps, live=False)
            self.assertEqual((out["status"], len(rolled)), ("dry run, nothing was clicked", 1))
            _, out = self.run_world([[thing("Display")]], [sure()], [{"do": "scroll", "words": ["Moon"]}])
            self.assertIn("did not come into view", out["reason"])


if __name__ == "__main__":
    unittest.main()
