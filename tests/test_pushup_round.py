"""Every move on his list comes up once a day (#653): whole days at the desk, run through the real card loop
with only the clock, the screen and the lock faked."""

import contextlib
import datetime as dt
import io
import json
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pushup"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog
import rounds
import schedule
from test_pushup_rename import load_pushup

MINUTE, HOUR, DAY = 60, 3600, 86400
MOVES = ["push-ups", "wide push-ups", "diamond push-ups", "pike push-ups", "dips", "inverted rows", "wide inverted rows",
         "scapular rows", "squats", "lunges", "calf raises", "wall sit", "plank", "hollow hold", "v-ups", "dead bugs", "side plank"]
DAY_ONE = dt.datetime(2026, 3, 2)


def at(day, hour):
    return (DAY_ONE + dt.timedelta(days=day, hours=hour)).timestamp()


class Desk:
    """His desk for a while: cards come when the daemon would show them and he answers them."""

    def __init__(self, case, answer=None, **over):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.m = load_pushup(Path(tmp.name))
        self.m.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.m.STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.m.save_config({**self.m.load_config(), "split": dict.fromkeys(schedule.WEEKDAYS, "full"), "exercises": list(MOVES),
                            "gear": ["chair", "table", "parallettes"], "sound": False, "session_every_min": 45,
                            "session_every_max": 60, "interval_min": 35, "interval_max": 50, **over})
        self.now, self.away, self.cards, self.bubbles = at(0, 11), [], [], []
        self.answer = answer or (lambda offer, desk: {"result": "done", "did": offer[0]["goal"], "exercise": offer[0]["exercise"]})
        for name, fake in (("overlay", self.overlay), ("session_locked", self.locked), ("pause_all", lambda *_: []),
                           ("pause_videos", lambda *_: []), ("resume", lambda *_: None), ("hold_until_unlock", lambda *_: None),
                           ("play_sound", lambda *_: None), ("refresh_overview", lambda *_a, **_k: True)):
            patch = mock.patch.object(self.m, name, fake)
            patch.start()
            case.addCleanup(patch.stop)
        clock = mock.patch("time.time", lambda: self.now)
        clock.start()
        case.addCleanup(clock.stop)
        case.addCleanup(random.setstate, random.getstate())
        random.seed(7)

    def locked(self):
        return any(a <= self.now < b for a, b in self.away)

    def overlay(self, args, env=None, stop=None):
        if self.locked():
            return "stopped"
        if "--rest-for" in args:
            self.bubbles.append(args)
            self.now += float(args[args.index("--rest-for") + 1])
            return json.dumps({"result": "rested"})
        offer = json.loads(args[args.index("--options") + 1])
        said = self.answer(offer, self)
        self.cards.append((self.now, offer, said))
        self.now += MINUTE
        return json.dumps(said) if said else ""

    def day(self, day, start=11, end=25.5, away=(), restarts=(), logs=()):
        """One day at the desk. Returns the gaps he waited between coming free and the next card."""
        m, self.now = self.m, at(day, start)
        self.away = [(at(day, a), at(day, b)) for a, b in away]
        restarts, logs = [at(day, h) for h in restarts], [(at(day, h), name) for h, name in logs]
        due, free, gaps = m.due_after_start(m.load_config(), m.read_log(), self.now), None, []
        while due < at(day, end):
            if restarts and restarts[0] <= due:
                self.now = max(self.now, restarts.pop(0))
                m.write_text(m.NEXT_DUE, str(due))
                due = m.due_after_start(m.load_config(), m.read_log(), self.now)
                continue
            if logs and logs[0][0] <= due:
                when, name = logs.pop(0)
                with m.LOG.open("a") as log:
                    log.write("".join(json.dumps({"ts": when + i, "exercise": name, "did": 10, "result": "manual"}) + "\n" for i in range(3)))
                continue
            back = next((b for a, b in self.away if a <= due < b), None)
            if back:
                due, free = back + m.settle(m.load_config()), None
                continue
            self.now = due
            if free:
                gaps.append((due - free) / MINUTE)
            m.SESSION_RAN[0] = False
            said = m.remind(m.load_config())
            free = None if said == "locked" else self.now
            due = self.now + (m.settle(m.load_config()) if said == "locked" else m.next_interval(m.load_config(), session=m.SESSION_RAN[0]))
        self.now = at(day, end)
        return gaps

    def offers(self, day):
        return rounds.offers(self.m.read_log(), DAY_ONE.date() + dt.timedelta(days=day), self.m.day_of)

    def offered(self, day):
        return {name for name, _, _ in self.offers(day)}

    def done(self, day):
        return {name for name, did, _ in self.offers(day) if did}

    def sessions(self, day):
        """The moves of each session, in order."""
        out = {}
        for name, _, key in self.offers(day):
            if key is not None:
                out.setdefault(key, []).append(name)
        return [list(dict.fromkeys(names)) for names in out.values()]

    def left(self):
        cfg = self.m.load_config()
        return schedule.day_plan(cfg, self.m.read_log(), self.now - 1, self.m.day_of)["round"].owed


NORMAL = {"away": [(13, 14), (19, 20.25)]}


def areas(session):
    return {rounds.group(name) for name in session}


class RoundCase(unittest.TestCase):
    def assertAreasMove(self, desk, day):
        """No session repeats the area of the one before it while another area was still to come."""
        sessions = desk.sessions(day)
        for i in range(1, len(sessions)):
            still = set(MOVES) - {name for s in sessions[:i] for name in s}
            if {rounds.group(name) for name in still} - areas(sessions[i - 1]):
                self.assertFalse(areas(sessions[i - 1]) & areas(sessions[i]), (i, sessions))


class TestNormalDay(RoundCase):
    def test_the_whole_list_comes_up_and_every_day_starts_fresh(self):
        desk = Desk(self)
        for day in range(5):
            gaps = desk.day(day, **NORMAL)
            self.assertEqual(desk.done(day), set(MOVES), day)
            self.assertAreasMove(desk, day)
            self.assertTrue(all(45 <= gap <= 60 for gap in gaps), gaps)
            first = desk.sessions(day)[:4]
            self.assertIn("push-ups", first[0])
            self.assertTrue(any("dips" in s for s in first), first)

    def test_a_session_pairs_different_areas_and_shares_out_the_sets(self):
        desk = Desk(self)
        desk.day(0, **NORMAL)
        for names in desk.sessions(0):
            self.assertLessEqual(len(names), rounds.MOST_MOVES)
            self.assertEqual(len(areas(names)), len(names), names)
        self.assertEqual([rounds.sets_each(3, n) for n in (1, 2, 3)], [3, 2, 1])

    def test_paired_moves_take_turns_so_one_rests_while_the_other_works(self):
        desk = Desk(self)
        desk.day(0, end=12)
        names = [said["exercise"] for _, _, said in desk.cards[:4]]
        self.assertEqual(names, [names[0], names[1]] * 2)
        self.assertNotEqual(names[0], names[1])

    def test_a_day_of_skips_swaps_and_lost_cards_still_offers_everything(self):
        cards = iter(range(10000))

        def answer(offer, desk):
            turn, lead = next(cards) % 12, offer[0]
            if turn == 2 and len(offer) > 1:
                return {"result": "skip", "exercise": lead["exercise"]}
            if turn == 5 and len(offer) > 1:
                return {"result": "done", "did": offer[1]["goal"], "exercise": offer[1]["exercise"], "swapped": [lead["exercise"]]}
            if turn == 8:
                return None
            return {"result": "done", "did": lead["goal"], "exercise": lead["exercise"]}

        desk = Desk(self, answer)
        for day in range(6):
            desk.day(day, **NORMAL)
            self.assertEqual(desk.offered(day), set(MOVES), day)
            had = desk.offers(day)
            for i, (name, did, _) in enumerate(had[:len(had) * 2 // 3]):
                if not did:
                    self.assertTrue(any(n == name and d for n, d, _ in had), (day, name))

    def test_restarts_neither_repeat_a_move_nor_stretch_the_gap(self):
        desk = Desk(self)
        for day in range(3):
            desk.day(day, restarts=[11.5, 12.4, 15.1, 15.2, 18, 21.7, 23.3], **NORMAL)
            self.assertEqual(desk.done(day), set(MOVES), day)
            self.assertAreasMove(desk, day)
            self.assertLessEqual(min(when for when, _, _ in desk.cards if when >= at(day, 11)), at(day, 11) + 10 * MINUTE)

    def test_once_the_list_is_done_the_rest_is_extra_and_a_pass_is_free(self):
        desk = Desk(self)
        desk.day(0, start=8, end=26)
        self.assertEqual(desk.left(), [])
        extra = [offer[0] for _, offer, _ in desk.cards if offer[0].get("gentle_for") == "extra" and not offer[0].get("stretch")]
        self.assertTrue(extra)
        self.assertEqual(extra[0]["why"], desk.m.EXTRA_WHY)


class TestOtherDays(RoundCase):
    def test_a_short_day_fits_what_it_can_and_names_the_rest(self):
        desk = Desk(self)
        desk.day(0, start=21, end=25.5)
        done, left = desk.done(0), desk.left()
        self.assertGreaterEqual(len(done), 12)
        self.assertEqual({*done, *left}, set(MOVES))
        self.assertIn("push-ups", done)
        self.assertIn("dips", done)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(desk.m, "hypr_env", lambda: {}):
            desk.now -= 60
            desk.m.cmd_status(mock.Mock(json=False))
        self.assertIn(f"{len(done)} of {len(MOVES)} moves done", out.getvalue())
        for name in left:
            self.assertIn(name, out.getvalue())

    def test_what_a_short_day_left_out_leads_the_next_one(self):
        desk = Desk(self, first=[])
        desk.day(0, start=23, end=25.5)
        left = desk.left()
        self.assertTrue(left)
        desk.day(1, **NORMAL)
        self.assertEqual(desk.done(1), set(MOVES))
        self.assertIn(desk.sessions(1)[0][0], left)

    def test_sets_he_logs_himself_are_that_moves_turn(self):
        desk = Desk(self)
        desk.day(0, logs=[(11.01, "dips"), (11.02, "plank")], **NORMAL)
        self.assertEqual(desk.done(0), set(MOVES))
        before_extra = [offer[0]["exercise"] for _, offer, _ in desk.cards if offer[0].get("gentle_for") != "extra"]
        self.assertNotIn("dips", before_extra)
        self.assertNotIn("plank", before_extra)

    def test_a_part_he_said_hurts_stays_protected_and_the_rest_still_come(self):
        desk = Desk(self)
        desk.m.LOG.write_text(json.dumps({"ts": at(0, 10), "result": "hurt", "part": "legs"}) + "\n")
        desk.day(0, **NORMAL)
        self.assertNotIn("squats", desk.offered(0))
        safe = {name for name in MOVES if rounds.group(name) != "legs"}
        self.assertLessEqual(safe, desk.done(0))

    def test_a_day_away_from_midday_still_gets_the_whole_list_offered(self):
        desk = Desk(self)
        desk.day(0, away=[(12, 15), (18, 20)])
        self.assertEqual(desk.offered(0), set(MOVES))

    def test_one_move_left_on_the_list_still_makes_cards(self):
        desk = Desk(self, exercises=["squats"])
        desk.day(0, **NORMAL)
        self.assertEqual(desk.done(0), {"squats"})


class TestMidSession(RoundCase):
    """What he says or presses on a later card of a session counts the same as on the first."""

    def desk(self, answer, **over):
        desk = Desk(self, answer, **over)
        desk.m.log_answer({"result": "done", "did": 5, "exercise": "push-ups", "goal": 5}, None, {"session_id": "desk-1", "set_no": 1})
        return desk

    def session(self, desk, *others):
        return desk.m.run_session(desk.m.load_config(), None, "push-ups", "desk-1", None, others=others, circuit="day-1")[0]

    def test_a_part_that_starts_to_hurt_is_left_alone_for_the_rest_of_it(self):
        desk = self.desk(None)
        overlay = desk.m.overlay

        def hurting(args, env=None, stop=None):
            if not desk.bubbles:
                desk.now += 1
                desk.m.log_hurt("pull")
            return overlay(args, env, stop)

        desk.m.overlay = hurting
        self.session(desk, "inverted rows", "hollow hold")
        self.assertEqual({said["exercise"] for _, _, said in desk.cards}, {"hollow hold"})

    def test_a_swapped_move_is_not_next_in_the_same_session(self):
        desk = Desk(self, sets=3)
        cfg = desk.m.load_config()
        desk.now = at(0, 21)
        for i, o in enumerate(offer := desk.m.options(cfg, [], desk.now)):
            self.assertFalse(set(o["with"]) & {before["exercise"] for before in offer[:i]}, o)
        answers = iter([{"result": "done", "did": 5, "exercise": offer[1]["exercise"], "swapped": [offer[0]["exercise"]]}])
        desk.answer = lambda offer, _: next(answers, {"result": "done", "did": 5, "exercise": offer[0]["exercise"]})
        desk.m.remind(cfg)
        self.assertNotIn(offer[0]["exercise"], [said["exercise"] for _, _, said in desk.cards])

    def test_rest_day_and_trained_count_on_every_card(self):
        for said, kept in (({"result": "rest"}, "rest"), ({"result": "trained"}, "session")):
            desk = self.desk(lambda offer, _: said)
            overlay = desk.m.overlay
            logged = json.dumps({"result": "session", "activity": "climbing", "minutes": 60, "effort": "normal"})
            desk.m.overlay = lambda args, env=None, stop=None: logged if "--add" in args else overlay(args, env, stop)
            self.assertIn("ended at set 2", self.session(desk))
            self.assertEqual(desk.m.read_log()[-1]["result"], kept)
            desk.m.stretch_after(desk.m.load_config(), None, None, [])
            self.assertEqual([e["result"] for e in desk.m.read_log()[-2:]], [kept, kept])

    def test_removed_over_a_spoken_rest_ends_those_sets(self):
        desk = self.desk(None)
        cfg = desk.m.load_config()
        desk.m.edit_list(remove=["push-ups"])
        timer = {"id": "t", "ts": desk.now, "until": desk.now + 60, "exercise": "push-ups", "set_no": 2, "sets": 3}
        self.assertIn("off the list", desk.m.voice_session(cfg, None, timer)[0])
        self.assertEqual(desk.cards, [])


class TestStretches(RoundCase):
    def test_a_stretch_ends_a_session_and_never_takes_its_place(self):
        desk = Desk(self)
        desk.day(0, **NORMAL)
        kinds = ["stretch" if offer[0].get("stretch") else "move" for _, offer, _ in desk.cards]
        stretches = kinds.count("stretch")
        self.assertGreaterEqual(stretches, 2)
        self.assertLessEqual(stretches, len(desk.sessions(0)) // 2)
        for (a, _, _), (b, offer, _) in zip(desk.cards, desk.cards[1:]):
            if offer[0].get("stretch"):
                self.assertLess(b - a, 5 * MINUTE)

    def test_letting_the_stretch_go_is_a_pass(self):
        desk = Desk(self)
        desk.m.overlay = lambda args, env=None, stop=None: json.dumps({"result": "end"})
        self.assertEqual(desk.m.stretch_after(desk.m.load_config(), None, None, []), "passed")
        self.assertEqual(desk.m.read_log()[-1]["result"], "pass")


class TestTiming(RoundCase):
    def setUp(self):
        self.desk = Desk(self)
        self.m, self.cfg = self.desk.m, self.desk.m.load_config()

    def entry(self, ago):
        return [{"ts": self.desk.now - ago * MINUTE, "exercise": "squats", "did": 5, "reps": 5, "result": "done"}]

    def wait(self, entries):
        return (self.m.due_after_start(self.cfg, entries, self.desk.now) - self.desk.now) / MINUTE

    def test_a_restart_keeps_the_card_that_was_due(self):
        self.m.write_text(self.m.NEXT_DUE, str(self.desk.now + 20 * MINUTE))
        self.assertAlmostEqual(self.wait(self.entry(30)), 20)

    def test_a_restart_never_holds_back_a_card_already_due(self):
        self.m.write_text(self.m.NEXT_DUE, str(self.desk.now - MINUTE))
        self.assertAlmostEqual(self.wait(self.entry(55)), 5)

    def test_a_restart_counts_from_the_last_card(self):
        self.assertTrue(5 <= self.wait(self.entry(40)) <= 20)

    def test_a_start_after_a_long_break_asks_soon(self):
        self.assertLessEqual(self.wait(self.entry(600)), 10)
        self.assertLessEqual(self.wait([]), 10)

    def test_a_due_time_from_older_wider_spacing_is_not_kept(self):
        self.m.write_text(self.m.NEXT_DUE, str(self.desk.now + 170 * MINUTE))
        self.assertLessEqual(self.wait(self.entry(10)), 50)

    def test_the_pacing_notices_a_changed_config(self):
        self.assertNotEqual(self.m.pacing(self.cfg), self.m.pacing({**self.cfg, "session_every_max": 90}))
        self.assertEqual(self.m.pacing(self.cfg), self.m.pacing({**self.cfg, "spice": "mild"}))


class TestDaemon(RoundCase):
    """The loop itself: a lock holds the card, a config change moves it, with no restart."""

    class Enough(Exception):
        pass

    def run_daemon(self, desk, hours, events=()):
        m, start, shown, events = desk.m, desk.now, [], sorted(events, key=lambda e: e[0])
        here, real_sleep = threading.get_ident(), time.sleep
        for seen in (m.SEEN_EXERCISES, m.ONBOARDED):
            m.write_text(seen, "")

        def sleep(seconds):
            if threading.get_ident() != here:
                return real_sleep(seconds)
            desk.now += max(seconds, 5)
            while events and desk.now - start >= events[0][0] * MINUTE:
                events.pop(0)[1]()
            if desk.now - start > hours * HOUR:
                raise self.Enough

        def remind(cfg, *_a, **_k):
            shown.append((desk.now - start) / MINUTE)
            m.SESSION_RAN[0] = True
            desk.now += 5 * MINUTE
            m.log_event(reps=5, did=5, exercise="squats", result="done")
            return "done"

        fakes = {"remind": remind, "speaking": lambda *_: False, "hypr_env": lambda: {}, "busy_why": lambda *_a, **_k: "",
                 "pending_rest_timer": lambda *_: None, "run_intro": lambda *_a, **_k: None}
        with contextlib.ExitStack() as stack:
            for name, fake in fakes.items():
                if hasattr(m, name):
                    stack.enter_context(mock.patch.object(m, name, fake))
            stack.enter_context(mock.patch("time.sleep", sleep))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stack.enter_context(contextlib.suppress(self.Enough))
            m.cmd_daemon(None)
        return shown

    def test_the_spacing_is_the_configs(self):
        shown = self.run_daemon(Desk(self), 8)
        gaps = [b - a - 5 for a, b in zip(shown, shown[1:])]
        self.assertGreaterEqual(len(shown), 6)
        self.assertTrue(all(44 <= gap <= 62 for gap in gaps), gaps)

    def test_a_shorter_spacing_moves_the_next_card_without_a_restart(self):
        desk = Desk(self, session_every_min=170, session_every_max=180, interval_min=170, interval_max=180)
        desk.m.LOG.write_text(json.dumps({"ts": desk.now, "exercise": "squats", "did": 5, "reps": 5, "result": "done"}) + "\n")

        def shorten():
            desk.m.save_config({**desk.m.load_config(), "session_every_min": 45, "session_every_max": 60})

        shown = self.run_daemon(desk, 2, [(20, shorten)])
        self.assertTrue(shown and 44 <= shown[0] <= 62, shown)

    def test_a_lock_holds_the_card_and_adds_no_time(self):
        desk = Desk(self)
        desk.m.LOG.write_text(json.dumps({"ts": desk.now, "exercise": "squats", "did": 5, "reps": 5, "result": "done"}) + "\n")
        desk.away = [(desk.now + 10 * MINUTE, desk.now + 20 * MINUTE), (desk.now + 40 * MINUTE, desk.now + 90 * MINUTE)]
        shown = self.run_daemon(desk, 2)
        self.assertTrue(shown and 94 <= shown[0] <= 97, shown)


class TestList(RoundCase):
    def setUp(self):
        self.m = Desk(self).m

    def moves(self):
        return self.m.load_config()["exercises"]

    def test_a_removed_move_stops_and_an_added_one_starts(self):
        self.assertEqual(self.m.edit_list(remove=["dips"])["removed"], ["dips"])
        self.assertNotIn("dips", [o["exercise"] for o in self.m.options(self.m.load_config(), [], at(0, 12))])
        self.assertEqual(self.m.edit_list(add=["dips"])["added"], ["dips"])
        self.assertEqual(self.moves(), self.m.in_order(MOVES, catalog.EXERCISES))

    def test_stretches_have_their_own_list(self):
        before = self.m.load_config()["stretches"]
        self.assertEqual(self.m.edit_list(remove=["pigeon"])["removed"], ["pigeon"])
        self.assertEqual(self.m.load_config()["stretches"], [s for s in before if s != "pigeon"])
        self.assertEqual(len(self.moves()), len(MOVES))

    def test_the_last_move_stays_and_a_name_nobody_knows_changes_nothing(self):
        self.m.edit_list(remove=MOVES[1:])
        self.assertEqual(self.m.edit_list(remove=["push-ups"])["removed"], [])
        self.assertEqual(self.m.edit_list(add=["no such move"])["added"], [])
        self.assertEqual(self.moves(), ["push-ups"])

    def test_every_change_from_the_inbox_lands_in_order_and_once(self):
        lines = [{"result": "config", "ts": 10, "remove": ["dips", "squats"]}, {"result": "config", "ts": 20, "add": ["dips"]},
                 {"result": "config", "ts": 30, "gear": ["table", "parallettes"]}]
        self.m.apply_inbox_config(lines)
        self.assertIn("dips", self.moves())
        self.assertNotIn("squats", self.moves())
        self.assertEqual(self.m.load_config()["gear"], ["table", "parallettes"])
        self.m.edit_list(add=["squats"])
        self.m.apply_inbox_config(lines)
        self.assertIn("squats", self.moves())

    def test_a_broken_inbox_line_is_ignored(self):
        self.m.apply_inbox_config([{"result": "config", "ts": 10, "add": "dips", "remove": [7, None]}])
        self.assertEqual(set(self.moves()), set(MOVES))

    def test_a_move_taken_off_mid_session_gets_no_more_sets(self):
        desk = Desk(self)
        cfg = desk.m.load_config()
        desk.m.log_answer({"result": "done", "did": 5, "exercise": "squats", "goal": 5}, None, {"session_id": "desk-1", "set_no": 1})
        desk.m.edit_list(remove=["squats"])
        desk.m.run_session(cfg, None, "squats", "desk-1", None, others=("plank",), circuit="day-1")
        self.assertEqual({said["exercise"] for _, _, said in desk.cards}, {"plank"})

    def test_a_card_back_from_a_snooze_leaves_out_what_he_took_off(self):
        cfg = self.m.load_config()
        self.m.edit_list(remove=["squats"])
        args = ["--options", json.dumps([{"exercise": "squats"}, {"exercise": "plank"}]), "--calm"]
        kept = self.m.still_listed(args, cfg)
        self.assertEqual([o["exercise"] for o in json.loads(kept[1])], ["plank"])
        self.assertEqual(kept[2:], ["--calm"])
        self.m.edit_list(remove=["pigeon"])
        stretches = ["--options", json.dumps([{"exercise": "pigeon"}, {"exercise": "butterfly"}])]
        self.assertEqual([o["exercise"] for o in json.loads(self.m.still_listed(stretches, cfg)[1])], ["butterfly"])

    def test_a_card_back_from_a_game_is_on_the_move_he_left_it_on(self):
        desk = Desk(self)
        m, cfg = desk.m, desk.m.load_config()
        offer = [{"exercise": name, "goal": 5, "top": 9} for name in ("squats", "plank", "dips")]
        shown = []

        def overlay(args, env=None, stop=None):
            if "--rest-for" in args:
                m.edit_list(remove=["squats"])
                return json.dumps({"result": "rested"})
            shown.append(args)
            return json.dumps({"result": "aside", "way": "pause", "exercise": "plank", "at": 1} if len(shown) == 1 else
                              {"result": "done", "did": 5, "exercise": "plank"})

        m.overlay = overlay
        with mock.patch.object(m, "wake_game", lambda *_: None):
            m.through_snoozes(["--options", json.dumps(offer)], None, None, cfg, "squats", [])
        self.assertEqual([o["exercise"] for o in json.loads(shown[1][1])], ["plank", "dips"])
        self.assertEqual(shown[1][shown[1].index("--swap") + 1], "0")


if __name__ == "__main__":
    unittest.main()
