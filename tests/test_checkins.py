import datetime as dt
import json
import random
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, clock, db, deskbox, devices, duty, events, localenv, personas, questions, server, settings
from hub.parts.desktop import checkins, deskcards, proactive, t3ask
from hub.parts.meals import meals
from hub.parts.meals import store as mealstore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
NOON = dt.datetime(2026, 12, 7, 14, 0).timestamp()
EVENING = dt.datetime(2026, 12, 7, 20, 30).timestamp()
NIGHT = dt.datetime(2026, 12, 8, 2, 0).timestamp()
T0 = time.time()
CFG = {"meal": True, "github": True, "github_builds": True, "t3": True, "creatine": True, "meal_usual": "19:00", "meal_grace_min": 60,
       "meal_gap_h": 12, "meal_long_h": 16, "meal_wake": "12:00", "meal_wake_h": 4, "meal_settle_h": 2, "meal_rest_h": 3,
       "meal_two_by": "13:00", "meal_second_h": 6, "meal_again_min": 120, "meal_daily_cap": 3, "github_poll_min": 5, "active_min": 5, "night": "23:00-09:00", "creatine_buffer_min": 4,
       "creatine_remind_min": 30, "practice": True}


def ctx(**extra):
    desk = {"call": None, "dictating": False, "fullscreen": False, "idle_s": 30}
    desk.update(extra.pop("desk", {}))
    out = {"guests": False, "ears": "asleep", "ears_age": 3, "screen": "unlocked", "busy": False, "waiting": False,
           "desk": desk}
    out.update(extra)
    return out


def setUpModule():
    """The tests start their clock, not the import: the suite runs for longer than a question stays open."""
    global T0
    T0 = time.time()


class BlockerCase(unittest.TestCase):
    def test_a_clear_moment(self):
        for kind in checkins.KINDS:
            self.assertEqual(checkins.blockers(kind, ctx(), CFG, NOON), [], kind)

    def test_switched_off_per_kind(self):
        cfg = dict(CFG, meal=False)
        self.assertEqual(checkins.blockers("meal", ctx(), cfg, NOON), ["meal check-ins are off"])
        self.assertEqual(checkins.blockers("github", ctx(), cfg, NOON), [])

    def test_away_or_busy_holds_everything(self):
        cases = {
            "the screen is locked": ctx(screen="locked"),
            "the ears are not reporting": ctx(ears_age=None),
            "the ears are off": ctx(ears="off"),
            "the ears are listening": ctx(ears="listening"),
            "a turn is running": ctx(busy=True),
            "a question already waits on him": ctx(waiting=True),
            "guests are over": ctx(guests=True),
            "he is in a call (vesktop)": ctx(desk={"call": "vesktop"}),
            "he is dictating": ctx(desk={"dictating": True}),
        }
        for why, context in cases.items():
            for kind in checkins.KINDS:
                with self.subTest(why=why, kind=kind):
                    self.assertIn(why, checkins.blockers(kind, context, CFG, NOON))

    def test_t3_speaks_over_a_video_but_nudges_do_not(self):
        video = ctx(desk={"fullscreen": True, "idle_s": 1800})
        self.assertEqual(checkins.blockers("t3", video, CFG, NOON), [])
        self.assertIn("a window is fullscreen", checkins.blockers("meal", video, CFG, NOON))
        self.assertIn("he has not touched the desk lately", checkins.blockers("github", video, CFG, NOON))

    def test_nights_are_quiet_unless_he_is_plainly_working_on_t3(self):
        self.assertIn("it is night", checkins.blockers("meal", ctx(), CFG, NIGHT))
        self.assertIn("it is night", checkins.blockers("github", ctx(), CFG, NIGHT))
        self.assertEqual(checkins.blockers("t3", ctx(desk={"idle_s": 30}), CFG, NIGHT), [])
        self.assertIn("it is night", checkins.blockers("t3", ctx(desk={"idle_s": 600}), CFG, NIGHT))


    def test_a_recent_turn_holds_nudges_but_not_a_t3_wait(self):
        talked = ctx(talk={"last_turn_s": 30.0, "topics": set()})
        self.assertIn("he spoke with us 30 s ago", checkins.blockers("meal", talked, dict(CFG, after_turn_min=5), NOON))
        self.assertIn("he spoke with us 30 s ago", checkins.blockers("github", talked, dict(CFG, after_turn_min=5), NOON))
        self.assertEqual(checkins.blockers("t3", talked, dict(CFG, after_turn_min=5), NOON), [])
        quiet = ctx(talk={"last_turn_s": 900.0, "topics": set()})
        self.assertEqual(checkins.blockers("meal", quiet, dict(CFG, after_turn_min=5), NOON), [])

    def test_food_talk_holds_only_the_meal_line(self):
        fed = ctx(talk={"last_turn_s": 3600.0, "topics": {"meal"}})
        cfg = dict(CFG, after_turn_min=5)
        self.assertEqual(checkins.blockers("meal", fed, cfg, NOON), ["meals came up in the conversation lately"])
        self.assertEqual(checkins.blockers("github", fed, cfg, NOON), [])


def said_at(ts, role, text, meta=None, source="voice"):
    message_id = db.add_message(source, role, text, meta)
    with db._lock:
        db._conn.execute("UPDATE messages SET ts = ? WHERE id = ?", (ts, message_id))
        db._conn.commit()
    return message_id


class TalkCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_turns_from_every_client_and_persona_count_but_lines_said_on_her_own_do_not(self):
        said_at(NOON - 3000, "assistant", "Hey, have you eaten anything today?", {"kind": "proactive", "persona": "milim"})
        said_at(NOON - 2000, "assistant", "alex-example opened an issue", {"kind": "github"})
        found = proactive.talk(NOON, 5400, ("meal",))
        self.assertEqual((found["last_turn_s"], found["topics"]), (None, set()))
        said_at(NOON - 1200, "user", "Did the build pass?", {"persona": "diablo"}, source="telegram")
        found = proactive.talk(NOON, 5400, ("meal",))
        self.assertEqual((found["last_turn_s"], found["topics"]), (1200.0, set()))

    def test_a_meal_tool_marks_the_topic(self):
        said_at(NOON - 600, "assistant", "Thirteen hours, go have something now.",
                {"persona": "milim", "steps": [{"step": "meal_status", "tool": "meal_status"}]})
        self.assertEqual(proactive.talk(NOON, 5400, ("meal",))["topics"], {"meal"})

    def test_his_food_words_mark_the_topic_within_the_window(self):
        said_at(NOON - 600, "user", "I should go eat my porridge", {"persona": "milim"})
        self.assertEqual(proactive.talk(NOON, 5400, ("meal",))["topics"], {"meal"})
        self.assertEqual(proactive.talk(NOON, 300, ("meal",))["topics"], set())

    def test_diablos_coding_words_are_not_food_talk(self):
        said_at(NOON - 600, "assistant", "The build ate all the memory before lunch.", {"persona": "diablo"})
        self.assertEqual(proactive.talk(NOON, 5400, ("meal",))["topics"], set())

    def test_scheduled_prompts_and_t3_events_are_not_turns(self):
        said_at(NOON - 60, "user", "Check whether lunch was logged", {"section": "main"}, source="schedule")
        said_at(NOON - 30, "assistant", "The parser thread finished.", {"chat": "c1", "t3_event": "thread-1"}, source="api")
        self.assertEqual(proactive.talk(NOON, 5400, ("meal",)), {"last_turn_s": None, "topics": set()})


class MealDueCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_quiet_until_a_long_time_or_the_usual_one(self):
        yesterday = EVENING - 25 * 3600
        self.assertEqual(checkins.meal_due(yesterday, {}, CFG, NOON), "no ask before Mon 16:00")
        self.assertEqual(checkins.meal_due(None, {}, CFG, NOON), "no ask before Mon 16:00")
        self.assertEqual(checkins.meal_due(NOON - 8 * 3600, {}, CFG, NOON), "no ask before Mon 20:00")
        self.assertIsNone(checkins.meal_due(yesterday, {}, CFG, EVENING))
        self.assertIsNone(checkins.meal_due(None, {}, CFG, EVENING))
        self.assertEqual(checkins.meal_due(EVENING - 3600, {}, CFG, EVENING), "no ask before Tue 16:00")

    def test_cooldown_cap_and_open_ask(self):
        self.assertEqual(checkins.meal_due(None, {"asked_at": EVENING - 600}, CFG, EVENING), "asked a short while ago")
        self.assertIsNone(checkins.meal_due(None, {"asked_at": EVENING - 3 * 3600}, CFG, EVENING))
        capped = {"day": checkins.meal_day(EVENING), "count": 3}
        self.assertEqual(checkins.meal_due(None, capped, CFG, EVENING), "today's asks are used up")
        self.assertIsNone(checkins.meal_due(None, dict(capped, day="2026-12-06"), CFG, EVENING))
        self.assertEqual(checkins.meal_due(None, {"question": "q1"}, CFG, EVENING), "an ask is still open")

    def test_the_line_says_how_long(self):
        rng = random.Random(1)
        self.assertIn("about five hours", checkins.meal_line(NOON - 5 * 3600, NOON, rng))
        self.assertIn("more than a day", checkins.meal_line(NOON - 26 * 3600, NOON, rng))
        self.assertIn(checkins.meal_line(None, NOON, rng), checkins.LINES["meal_first"])
        self.assertIn(checkins.meal_line(NOON - 50 * 3600, NOON, rng), checkins.LINES["meal_first"])


class ReplyCase(unittest.TestCase):
    def test_picks(self):
        labels = ["Ship it now", "Wait for CI", "Cancel"]
        for text, want in (("option one", 0), ("pick option one", 0), ("the second one", 1), ("two", 1),
                           ("number 3", 2), ("the last one", 2), ("the recommended one", 1), ("wait for CI", 1)):
            with self.subTest(text=text):
                self.assertEqual(deskcards.pick_choice(text, labels, recommended=1), want)
        self.assertIsNone(deskcards.pick_choice("option five", labels))
        self.assertIsNone(deskcards.pick_choice("hmm what does it mean", labels))

    def test_meal_cards_take_a_plain_yes_or_no(self):
        card = {"action": {"checkin": "meal"}}
        for text in ("not yet", "no", "I haven't", "nope, nothing yet", "I haven't eaten yet", "I have not eaten",
                     "I haven't eaten anything today"):
            self.assertEqual(checkins.reply_choice(card, text), 1, text)
        for text in ("yes", "yeah I have", "I already ate"):
            self.assertEqual(checkins.reply_choice(card, text), 0, text)
        self.assertIsNone(checkins.reply_choice(card, "yes, a sandwich"))
        self.assertIsNone(checkins.reply_choice(card, "I had a big bowl of rice pudding an hour ago"))


ME = "someone-example"


def fake_github(now, reviews=(), issues=(), runs=None, repos=(f"{ME}/hub",)):
    def get(path, params=None):
        if path == "/user":
            return {"login": ME}
        if path == "/search/issues":
            items = reviews if "review-requested" in params["q"] else issues
            return {"items": list(items)}
        if path == "/user/repos":
            pushed = dt.datetime.fromtimestamp(now - 600, dt.timezone.utc).isoformat()
            return [*({"full_name": name, "default_branch": "main", "pushed_at": pushed} for name in repos),
                    {"full_name": f"{ME}/old-fork", "fork": True, "default_branch": "main", "pushed_at": pushed}]
        if path.endswith("/actions/runs"):
            return {"workflow_runs": list(runs or [])}
        raise AssertionError(path)
    return get


def item(login, title, kind="issue", bot=False):
    return {"user": {"login": login, "type": "Bot" if bot else "User"}, "title": title,
            "html_url": f"https://github.com/{ME}/hub/{kind}s/{title.replace(' ', '-')}",
            "repository_url": f"https://api.github.com/repos/{ME}/hub"}


def run(run_id, conclusion, workflow=1, name="CI", age_s=600, now=NOON, of=f"{ME}/hub"):
    at = dt.datetime.fromtimestamp(now - age_s, dt.timezone.utc).isoformat()
    return {"id": run_id, "status": "completed", "conclusion": conclusion, "workflow_id": workflow, "name": name,
            "updated_at": at, "head_repository": {"full_name": of}}


class GitHubCase(unittest.TestCase):
    def test_what_counts(self):
        get = fake_github(NOON,
                          reviews=[item("alex-example", "Fix the parser", "pull"), item("dependabot[bot]", "Bump x", "pull", bot=True),
                                   item(ME, "My own", "pull")],
                          issues=[item("sam-example", "Crash on start"), item("renovate", "Update", bot=True)],
                          runs=[run(3, "failure"), run(2, "success"), run(5, "success", workflow=2), run(4, "failure", workflow=2)])
        lines = [e["line"] for e in checkins.github_events(ME, get, NOON)]
        self.assertEqual(lines, ["alex-example requested your review on hub, Fix the parser.",
                                 "sam-example opened an issue on hub, Crash on start.",
                                 "CI failed on main in hub."])

    def test_an_old_or_fixed_failure_is_quiet(self):
        get = fake_github(NOON, runs=[run(9, "success"), run(8, "failure"), run(7, "failure", workflow=2, age_s=8 * 3600)])
        self.assertEqual(checkins.github_events(ME, get, NOON), [])


    def test_a_failed_run_in_diablos_own_repo_is_never_news(self):
        own = f"{ME}/Own-Repo"
        get = fake_github(NOON, runs=[run(3, "failure")], repos=(own, f"{ME}/hub"))
        with mock.patch.object(localenv, "own_repo", return_value=own.lower()):
            self.assertEqual([e["line"] for e in checkins.github_events(ME, get, NOON)], ["CI failed on main in hub."])

    def test_other_news_from_diablos_own_repo_still_counts(self):
        get = fake_github(NOON, issues=[item("sam-example", "Crash on start")], runs=[run(3, "failure")])
        with mock.patch.object(localenv, "own_repo", return_value=f"{ME}/hub"):
            self.assertEqual([e["line"] for e in checkins.github_events(ME, get, NOON)],
                             ["sam-example opened an issue on hub, Crash on start."])


class LoopBase(unittest.TestCase):
    """A desk and a hub for the loop. His usual time counts as having just passed at every tick, whatever
    hour it is; a case about when he usually eats turns USUAL_IS_NOW off."""
    USUAL_IS_NOW = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.state = Path(self.tmp.name) / "checkins.json"
        for patch in (mock.patch.object(events, "publish"),
                      mock.patch.object(proactive, "STATE", Path(self.tmp.name) / "proactive.json")):
            patch.start()
            self.addCleanup(patch.stop)
        settings.set_setting("checkins.github", "off")
        settings.set_setting("checkins.creatine", "off")
        settings.set_setting("checkins.practice", "off")
        settings.set_setting("proactive.night", "off")
        settings.set_setting("checkins.meal_gap_h", "4")
        if self.USUAL_IS_NOW:
            patch = mock.patch.object(checkins, "usual_minutes",
                                      side_effect=lambda cfg, now: (now - clock.day_start(now)) / 60 - 61)
            patch.start()
            self.addCleanup(patch.stop)
        self.said = []
        self.moves = 0

    def desk(self, args, timeout=0, persona=None):
        if args[0] == "probe":
            self.moves += 1
            return {"cursor": f"{self.moves}, 0", "window": "w", "fullscreen": self.fullscreen, "call": None,
                    "dictating": False, "sound": []}
        self.said.append((args[0], args[1], persona))
        return {"ok": True}

    def ticks(self, times, loop=None, fullscreen=False, screen="unlocked"):
        self.fullscreen = fullscreen
        loop = loop or checkins.Loop(path=self.state, get=self.github, rng=random.Random(2))
        out = []
        with mock.patch.object(deskbox, "call", side_effect=self.desk), \
                mock.patch("hub.lockguard.screen", return_value=screen), \
                mock.patch("hub.selfrestart.ears_view", return_value={"state": "asleep", "age": 3}), \
                mock.patch("hub.character.guests", return_value=False), \
                mock.patch("hub.brains.any_busy", return_value=False):
            for at in times:
                out.append(loop.tick(at))
        return out, loop

    def github(self, path, params=None):
        return fake_github(T0)(path, params)


class ClockBase(LoopBase):
    """The loop on a made-up clock: every tick sets the time the hub's modules read."""
    USUAL_IS_NOW = False

    def setUp(self):
        super().setUp()
        self.now = NOON
        clock = types.SimpleNamespace(**{name: getattr(time, name) for name in dir(time) if not name.startswith("_")})
        clock.time = lambda: self.now
        for module in (questions, proactive, checkins):
            patch = mock.patch.object(module, "time", clock)
            patch.start()
            self.addCleanup(patch.stop)

    def loop(self):
        return checkins.Loop(path=self.state, get=self.github, rng=random.Random(2))

    def ticks(self, times, loop=None, **kwargs):
        loop = loop or self.loop()
        tick = loop.tick

        def timed(at):
            self.now = at
            return tick(at)

        loop.tick = timed
        try:
            return super().ticks(times, loop=loop, **kwargs)
        finally:
            loop.tick = tick


class MealLoopCase(ClockBase):
    def test_milim_asks_aloud_once_then_waits(self):
        mealstore.add_meal(EVENING - 6 * 3600, "toast", 300, {}, "app")
        out, loop = self.ticks([EVENING + i * 60 for i in range(5)])
        self.assertEqual(out.count("meal"), 1)
        self.assertEqual(out.index("meal"), 1)
        verb, line, persona = self.said[0]
        self.assertEqual((verb, persona), ("say", personas.MILIM))
        self.assertIn("six hours", line)
        card = proactive.pending_offer()
        self.assertEqual(card["action"]["checkin"], "meal")
        self.assertEqual(checkins.meal_asked_at(self.state), EVENING + 60)
        stored = db.get_messages(5)[-1]
        self.assertEqual((stored["text"], stored["meta"]["persona"]), (line, personas.MILIM))

    def test_no_ask_when_he_ate_or_is_away(self):
        mealstore.add_meal(EVENING - 3600, "lunch", 600, {}, "app")
        out, _ = self.ticks([EVENING + i * 60 for i in range(3)])
        self.assertEqual(out, [None, None, None])
        mealstore.add_meal(EVENING - 9 * 3600, "old", 600, {}, "app")
        with self.subTest("locked"):
            out, _ = self.ticks([EVENING + 6 * 3600 + i * 60 for i in range(3)], screen="locked")
            self.assertEqual(self.said, [])

    def test_a_no_ends_the_card_and_a_yes_asks_what_he_had(self):
        mealstore.add_meal(EVENING - 6 * 3600, "toast", 300, {}, "app")
        self.ticks([EVENING, EVENING + 60])
        card = proactive.pending_offer()
        answered = questions.choose(card, [1], "", "voice")
        with mock.patch.object(checkins, "STATE", self.state):
            self.assertEqual(checkins.answer(answered, path=self.state), checkins.LINES["meal_no"])
        self.assertNotIn("question", json.loads(self.state.read_text())["meal"])


class MealTalkLoopCase(ClockBase):
    def test_no_meal_nudge_right_after_a_food_conversation(self):
        mealstore.add_meal(EVENING - 13 * 3600, "toast", 300, {}, "app")
        said_at(EVENING - 120, "user", "Milim, when did I last eat?", {"persona": "milim"})
        said_at(EVENING - 10, "assistant", "It has been 13 hours, go eat your porridge!",
                {"persona": "milim", "steps": [{"step": "meal_status", "tool": "meal_status"}]})
        out, loop = self.ticks([EVENING + i * 60 for i in range(0, 80, 5)])
        self.assertEqual(out, [None] * 16)
        self.assertEqual(self.said, [])
        self.assertIn("meals came up in the conversation lately", loop.last["held"]["meal"])

    def test_no_meal_nudge_within_minutes_of_any_turn(self):
        mealstore.add_meal(EVENING - 6 * 3600, "toast", 300, {}, "app")
        said_at(EVENING - 30, "user", "Turn the desk lamp on", {"persona": "diablo"}, source="api")
        out, loop = self.ticks([EVENING, EVENING + 60, EVENING + 120])
        self.assertEqual(out, [None, None, None])
        self.assertTrue(any(why.startswith("he spoke with us") for why in loop.last["held"]["meal"]))

    def test_the_meal_nudge_still_comes_after_a_long_quiet_gap(self):
        mealstore.add_meal(EVENING - 13 * 3600, "toast", 300, {}, "app")
        said_at(EVENING - 2 * 3600, "user", "When did I last eat?", {"persona": "milim"})
        said_at(EVENING - 2 * 3600 + 5, "assistant", "Hours ago, go eat.",
                {"persona": "milim", "steps": [{"step": "meal_status", "tool": "meal_status"}]})
        out, _ = self.ticks([EVENING, EVENING + 60])
        self.assertIn("meal", out)
        self.assertEqual(self.said[0][2], personas.MILIM)


class T3LoopCase(LoopBase):
    def test_read_out_then_pick_answers_in_t3(self):
        calls = []
        request = {"requestId": "req-1", "questions": [
            {"id": "Ship it?", "header": "Release", "question": "Ship it?",
             "options": [{"label": "Ship now"}, {"label": "Wait for CI (recommended)"}]}]}

        def call_tool(env, name, args, timeout):
            calls.append((name, args))
            if args["action"] == "list":
                return {"requestIds": ["req-1"]}
            if args["action"] == "read":
                return request
            return {"sequence": 1}

        with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=call_tool):
            request_id, found = t3ask.read_request("box", "thread-1")
            line, block = t3ask.pick_block({"env": "box", "thread_id": "thread-1", "title": "Fix", "request_id": request_id,
                                               "questions": found, "answers": {}}, 0)
            self.assertEqual(line, "Fix in T3 asks: Ship it? Option one, Ship now. Option two, Wait for CI, recommended. Which shall it be?")
            pick = questions.get(block["id"])
            self.assertEqual(checkins.reply_choice(pick, "option two"), 1)
            self.assertEqual(checkins.reply_choice(pick, "the recommended one"), 1)
            done = checkins.answer(questions.choose(pick, [1], "", "voice"))
        self.assertEqual(done, "All settled; I answered Wait for CI.")
        self.assertEqual(calls[-1], ("t3_pending_request", {"action": "respond", "threadId": "thread-1", "requestId": "req-1",
                                                            "answers": {"Ship it?": "Wait for CI (recommended)"}}))


class MoreT3Case(LoopBase):
    def tool(self, question):
        def call_tool(env, name, args, timeout):
            self.calls.append(args)
            if args["action"] == "list":
                return {"requestIds": ["req-1"]}
            if args["action"] == "read":
                return {"questions": [question]}
            return {}
        self.calls = []
        return call_tool

    def test_the_full_label_goes_back_to_t3(self):
        long = "Use the existing worker pool and add a retry queue for the jobs that time out (Recommended)"
        question = {"id": "q", "question": "How?", "options": [{"label": "Start over"}, {"label": long}]}
        with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=self.tool(question)):
            request_id, found = t3ask.read_request("box", "thread-1")
            line, block = t3ask.pick_block({"env": "box", "thread_id": "thread-1", "title": "Fix", "request_id": request_id,
                                               "questions": found, "answers": {}}, 0)
            self.assertIn("recommended", line)
            self.assertNotIn("(Recommended)", line)
            checkins.answer(questions.choose(questions.get(block["id"]), [1], "", "voice"))
        self.assertEqual(self.calls[-1]["answers"], {"q": long})

    def test_a_multi_pick_question_stays_in_t3(self):
        question = {"id": "q", "question": "Which?", "multiSelect": True, "options": [{"label": "A"}, {"label": "B"}]}
        with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=self.tool(question)):
            self.assertEqual(t3ask.read_request("box", "thread-1"), (None, "multi"))


class MealYesCase(ClockBase):
    def test_a_bare_yes_counts_as_a_meal(self):
        mealstore.add_meal(EVENING - 6 * 3600, "toast", 300, {}, "app")
        self.ticks([EVENING, EVENING + 60])
        card = proactive.pending_offer()
        checkins.answer(questions.choose(card, [0], "", "voice"), now=EVENING + 90, path=self.state)
        record = json.loads(self.state.read_text())["meal"]
        self.assertEqual(checkins.meal_last(record, EVENING + 3 * 3600), EVENING + 90)
        self.assertEqual(checkins.meal_said_at(self.state), EVENING + 90)
        self.assertGreater(checkins.meal_ask_from(EVENING + 3 * 3600, self.state), EVENING + 12 * 3600)


class GitHubLoopCase(LoopBase):
    def test_the_first_look_seeds_and_later_news_is_told(self):
        settings.set_setting("checkins.github", "on")
        settings.set_setting("checkins.meal", "off")
        seen = [item("sam-example", "Old issue")]
        state = {"issues": seen}

        def get(path, params=None):
            return fake_github(T0, issues=state["issues"])(path, params)

        self.github = get
        out, loop = self.ticks([T0, T0 + 60])
        self.assertEqual(out, [None, None])
        state["issues"] = seen + [item("alex-example", "New crash")]
        out, _ = self.ticks([T0 + 400, T0 + 460], loop=loop)
        self.assertEqual(out, [None, "github"])
        self.assertEqual(self.said, [("tell", "alex-example opened an issue on hub, New crash.", personas.DIABLO)])


    def build_and_issue(self):
        """A loop past its first look, with a failed run and a stranger's issue new on GitHub."""
        settings.set_setting("checkins.meal", "off")
        found = {}
        self.github = lambda path, params=None: fake_github(T0, **found)(path, params)
        _, loop = self.ticks([T0, T0 + 60])
        found.update(runs=[run(7, "failure", now=T0)], issues=[item("alex-example", "New crash")])
        return loop

    def test_a_failed_build_is_never_told_by_default_and_not_later_either(self):
        settings.set_setting("checkins.github", "on")
        loop = self.build_and_issue()
        with mock.patch.object(checkins.happened, "waited_for", return_value=True):
            self.ticks([T0 + 400 + 60 * i for i in range(8)], loop=loop)
        self.assertEqual([line for _, line, _ in self.said], ["alex-example opened an issue on hub, New crash."])
        self.assertEqual(json.loads(self.state.read_text())["github"]["queue"], [])
        self.assertEqual([event.kind for event in loop.untold], ["github.issue", "github.build"])
        self.assertNotIn("failed", " ".join(message["text"] for message in db.get_messages(20)))
        settings.set_setting("checkins.github_builds", "on")
        self.ticks([T0 + 1400 + 60 * i for i in range(8)], loop=loop)
        self.assertEqual(len(self.said), 1)

    def test_failed_builds_alone_can_be_on(self):
        settings.set_setting("checkins.github_builds", "on")
        loop = self.build_and_issue()
        out, _ = self.ticks([T0 + 400 + 60 * i for i in range(4)], loop=loop)
        self.assertEqual([line for _, line, _ in self.said], ["CI failed on main in hub."])
        self.assertIn("github_builds", out)

    def test_failed_builds_already_queued_are_dropped_and_an_issue_is_kept(self):
        settings.set_setting("checkins.github", "on")
        settings.set_setting("checkins.meal", "off")
        issue = {"key": "issue:x", "line": "alex-example opened an issue on hub, New crash.", "at": T0 - 60}
        queue = [{"key": f"ci:{n}", "line": f"CI {n} failed on main in kettle.", "at": T0 - 60} for n in range(6)]
        self.state.write_text(json.dumps({"github": {"queue": [*queue, issue], "seen": [], "seeded": True, "polled_at": T0}}))
        self.ticks([T0])
        self.assertEqual(json.loads(self.state.read_text())["github"]["queue"], [issue])
        self.ticks([T0 + 60, T0 + 200])
        self.assertEqual([line for _, line, _ in self.said], [issue["line"]])

    def test_a_line_the_ears_refuse_does_not_take_the_next_one_with_it(self):
        settings.set_setting("checkins.github", "on")
        settings.set_setting("checkins.github_builds", "on")
        settings.set_setting("checkins.meal", "off")
        build = {"key": "ci:1", "line": "CI failed on main in kettle.", "at": T0 - 60}
        issue = {"key": "issue:x", "line": "alex-example opened an issue on hub, New crash.", "at": T0 - 60}
        self.state.write_text(json.dumps({"github": {"queue": [build, issue], "seen": [], "seeded": True, "polled_at": T0}}))
        with mock.patch.object(checkins, "say", return_value={"ok": False, "why": "no voice"}) as say:
            self.ticks([T0, T0 + 60])
        self.assertEqual(say.call_count, 1)
        self.assertEqual(json.loads(self.state.read_text())["github"]["queue"], [issue])

    def test_the_switches_show_and_change_apart(self):
        self.assertFalse(checkins.view()["github_builds"])
        self.assertTrue(checkins.change({"github_builds": True})["github_builds"])
        self.assertFalse(checkins.view()["github"])

    def test_a_notice_queued_by_an_older_hub_is_dropped_and_another_repos_is_told(self):
        settings.set_setting("checkins.github_builds", "on")
        settings.set_setting("checkins.meal", "off")
        patch = mock.patch.object(localenv, "own_repo", return_value=f"{ME}/hub")
        patch.start()
        self.addCleanup(patch.stop)
        own = "hub"
        queue = [{"key": "ci:1", "line": f"ci failed on main in {own}.", "at": T0 - 60},
                 {"key": "ci:2", "line": f"ci failed on main in not-{own}.", "at": T0 - 60}]
        self.state.write_text(json.dumps({"github": {"queue": queue, "seen": ["ci:1", "ci:2"], "seeded": True, "polled_at": T0}}))
        self.ticks([T0, T0 + 60, T0 + 200, T0 + 400])
        self.assertEqual(self.said, [("tell", f"ci failed on main in not-{own}.", personas.DIABLO)])
        self.assertEqual(json.loads(self.state.read_text())["github"]["queue"], [])


class DayRollCase(LoopBase):
    def asked(self, *times):
        roll = dt.datetime(2026, 12, 8, clock.DAY_ROLL_H).timestamp()
        mealstore.add_meal(roll - 6 * 3600, "toast", 300, {}, "app")
        self.ticks([roll + at for at in times])
        return checkins.meal_asked_at(self.state) - roll

    def test_the_usual_time_has_just_passed_before_the_day_rolls(self):
        self.assertEqual(self.asked(-90, -30), -30)

    def test_the_usual_time_has_just_passed_when_the_day_rolls_between_two_looks(self):
        self.assertEqual(self.asked(-30, 30), 30)


class ServerCase(LoopBase):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        patch = mock.patch.object(checkins, "STATE", self.state)
        patch.start()
        self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def test_a_spoken_not_yet_is_answered_in_milims_voice(self):
        mealstore.add_meal(T0 - 6 * 3600, "toast", 300, {}, "app")
        self.ticks([T0, T0 + 60])
        ask = mock.AsyncMock()
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            body = self.client.post("/v1/chat", headers=HEADERS, json={"text": "not yet", "source": "voice"}).json()
        ask.assert_not_called()
        self.assertEqual((body["reply"], body["persona"]), (checkins.LINES["meal_no"], personas.MILIM))

    def test_what_he_ate_goes_to_the_brain(self):
        mealstore.add_meal(T0 - 6 * 3600, "toast", 300, {}, "app")
        self.ticks([T0, T0 + 60])
        ask = mock.AsyncMock(return_value=brains.Turn(text="Logged.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            self.client.post("/v1/chat", headers=HEADERS, json={"text": "yes, I had a big bowl of noodles an hour ago",
                                                                "source": "voice"})
        ask.assert_called_once()

    def test_a_spoken_pick_waits_while_the_desk_is_locked(self):
        questions.ask(deskcards.CONV, {"question": "Shall I ship the lamp fix?", "options": [{"label": "Ship it now"}, {"label": "Ship it later"}]},
                      action={"kind": deskcards.KIND, "checkin": "t3_pick", "env": "box", "thread_id": "t", "index": 0,
                              "request_id": "r", "questions": [{"id": "q", "question": "Ship?", "labels": ["Ship it now", "Ship it later"]}]})
        turn = brains.Turn(text="It is locked.", backend="claude")
        with mock.patch.object(server.brains, "ask", mock.AsyncMock(return_value=turn)) as ask, \
                mock.patch.object(server, "publish"), \
                mock.patch.object(server.lockguard, "for_turn", return_value=mock.Mock(restricted=True)), \
                mock.patch("hub.parts.t3.t3link.call_tool") as tool:
            self.client.post("/v1/chat", headers=HEADERS, json={"text": "option two", "source": "voice"})
        tool.assert_not_called()
        ask.assert_called_once()

    def test_switches_round_trip(self):
        view = self.client.get("/v1/proactive", headers=HEADERS).json()
        self.assertEqual(view["checkins"], {"meal": True, "github": False, "github_builds": False, "t3": True, "creatine": False, "practice": False})
        changed = self.client.post("/v1/proactive", headers=HEADERS, json={"checkins": {"t3": False, "github": True}}).json()
        self.assertEqual(changed["checkins"], {"meal": True, "github": True, "github_builds": False, "t3": False, "creatine": False, "practice": False})
        self.assertEqual(settings.get("checkins.t3"), "off")

    def test_the_meal_card_sees_the_spoken_ask(self):
        mealstore.add_meal(T0 - 6 * 3600, "toast", 300, {}, "app")
        self.ticks([T0, T0 + 60])
        self.assertEqual(self.client.get("/v1/meals", headers=HEADERS).json()["asked_at"], T0 + 60)


class StreamPersonaCase(ServerCase):
    def test_the_stream_names_the_persona_before_the_first_line(self):
        ask = mock.AsyncMock(return_value=brains.Turn(text="Lights off.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={
                "text": "check the CI on the hub", "source": "voice", "persona": "milim", "stream": True})
        lines = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        self.assertEqual(lines[0]["persona"], personas.MILIM)
        self.assertEqual(lines[0]["voice"]["id"], personas.FISH_DEFAULTS[personas.MILIM])
        self.assertEqual(lines[-1]["done"]["persona"], personas.MILIM)
        self.assertEqual(lines[-1]["done"]["voice"]["persona"], personas.MILIM)

    def test_a_voice_picked_in_the_turn_goes_out_before_the_next_line(self):
        from hub.parts.voices import voicebook
        calm = "4ded85577e3243dcae310903d0ae75cc"
        path = str(Path(self.tmp.name) / "voices.json")
        voicebook.save([{"id": calm, "name": "British butler", "gender": "male", "moods": ["calm"], "speed": 0.98}], path)

        async def answer(*args, on_say=None, **kwargs):
            voicebook.choose({"mood": "calm"}, personas.DIABLO)
            await on_say("Very good.")
            return brains.Turn(text="Very good.", backend="claude", said=["Very good."])

        with mock.patch.dict("os.environ", {"DIABLO_VOICES": path}), \
                mock.patch.object(server.brains, "ask", mock.AsyncMock(side_effect=answer)), \
                mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={
                "text": "Diablo, check the CI", "source": "voice", "persona": "diablo", "stream": True})
            after = voicebook.speaking(personas.DIABLO)["id"]
        lines = [json.loads(line) for line in response.text.splitlines() if line.strip()]
        kinds = [next(iter(line)) for line in lines]
        self.assertEqual(lines[0]["voice"]["id"], personas.FISH_DEFAULTS[personas.DIABLO])
        self.assertEqual(lines[kinds.index("say") - 1], {"voice": {"persona": "diablo", "id": calm,
                                                                    "name": "British butler", "speed": "0.98",
                                                                    "once": True}})
        self.assertEqual(lines[-1]["done"]["voice"]["id"], calm)
        self.assertEqual(after, personas.FISH_DEFAULTS[personas.DIABLO])


if __name__ == "__main__":
    unittest.main()
