"""The live session's rules, with a made-up window and judges that answer when the test says so (voice/modules/live/live.py)."""

import io
import json
import os
import threading

import pytest

from voice.modules.live import live, livelog
from voice import reflex


@pytest.fixture(autouse=True)
def judged(monkeypatch):
    """These are about the judges, so the code that knows an exact name by itself is away (tests/test_live_names.py)."""
    monkeypatch.setattr(live, "named", lambda *a: None)


def thing(text, kind="button", box=(10, 10, 80, 20), **more):
    return reflex.Element(text, kind, text, list(box) if box else None, "atspi", node=object(), **more)


def window(*things, app="settings"):
    rows = [t if isinstance(t, reflex.Element) else thing(t, box=(10, 10 + 30 * n, 80, 20)) for n, t in enumerate(things)]
    return live.View(app, rows)


class Eye:
    def __init__(self, view):
        self.view, self.pressed, self.scrolled, self.held, self.locked_now, self.hold = view, [], [], [], False, False
        self.then, self.boxes, self.sought = {}, [], []
        self.finds = lambda words, way: {"ok": True, "element": thing(words[0]) if words else None, "turns": 6, "ms": 5}

    def look(self, back):
        back(self.view)

    def halt(self):
        pass

    def cursor(self):
        return None

    def press(self, target, view, may, back):
        def go():
            if not may():
                back({"ok": False, "why": "halted", "at": self.clock()})
                return
            self.pressed.append(target.text)
            self.boxes.append(target.box)
            self.view = self.then.get(target.text, self.view)
            back({"ok": True, "at": self.clock(), "ms": 5})
        if self.hold:
            self.held.append(go)
        else:
            go()

    def write(self, target, view, text, holds, erase, may, back):
        def go():
            if not may():
                back({"ok": False, "why": "halted", "at": self.clock()})
                return
            now = next(e for e in self.view.rows if (e.kind, e.text) == (target.kind, target.text))
            if now.value != (holds + text if erase else holds):
                back({"ok": False, "why": "the field already holds text", "at": self.clock()})
                return
            now.value = holds if erase else holds + text
            back({"ok": True, "at": self.clock(), "ms": 5})
        self.held.append(go) if self.hold else go()

    def scroll(self, way, notches, may):
        if may():
            self.scrolled.append(way)

    def seek(self, words, way, may, back):
        self.sought.append((words, way))
        go = lambda: back({"ok": False, "why": "halted"} if not may() else self.finds(words, way))
        self.held.append(go) if self.hold else go()

    def lock(self, locked):
        if self.locked_now:
            locked()


class Guess:
    def __init__(self):
        self.asked, self.risky, self.silent, self.say = [], set(), False, None

    def pick(self, asked, near, recent, back):
        self.asked.append((asked, near, back))
        if self.say:
            back(self.say(asked, near))

    def safe(self, target, app, back):
        if not self.silent:
            back(target.text not in self.risky)


class Mind:
    def __init__(self):
        self.asked, self.safes = [], []

    def ask(self, asked, done, acted, recent, back):
        self.asked.append((asked, done, acted, recent, back))

    def safe(self, target, back):
        self.safes.append(target.text)
        back(True)

    @property
    def words(self):
        return self.asked[-1][0].words if self.asked else None


class Ring:
    def __init__(self):
        self.now = None

    def guess(self, target):
        self.now = ("guess", target.text)

    def pressed(self, target):
        self.now = ("pressed", target.text)

    def hold(self, target):
        self.now = ("hold", target.text)

    def ties(self, targets):
        self.now = ("ties", [tuple(t.box[:2]) for t in targets])

    def stuck(self):
        self.now = ("stuck", None)

    def seeking(self, words):
        self.now = ("seek", words)

    def found(self, target):
        self.now = ("found", target.text)

    def lost(self):
        self.now = ("lost", None)

    def shut(self):
        self.now = ("shut", None)

    def clear(self):
        self.now = None

    def tick(self):
        pass


class Talk:
    """A session on a clock the test turns."""

    def __init__(self, *things, **more):
        self.now, self.told = 100.0, []
        self.eye, self.jev, self.mind, self.ring = Eye(window(*things)), Guess(), Mind(), Ring()
        self.eye.clock = lambda: self.now
        self.log = livelog.Log(None, clock=lambda: self.now)
        self.s = live.Session(self.eye, self.jev, self.mind, self.ring, self.told.append, self.log, clock=lambda: self.now, **more)
        self.s.look()
        self.s.drain()

    def say(self, text, line="a", over=False, after=0.3):
        self.wait(after)
        self.s.post("words", line, text, over)
        self.s.drain()
        return self

    def wait(self, seconds):
        for _ in range(round(seconds / 0.05)):
            self.now += 0.05
            self.s.tick()
            self.s.drain()
        return self

    def answer(self, said, which=-1):
        asked, _, _, _, back = self.mind.asked[which]
        back(str(next((n for n, e in enumerate(asked.view.rows, 1) if e.text == said), said)))
        self.s.drain()
        return self

    @property
    def pressed(self):
        return self.eye.pressed


def test_a_control_is_pressed_while_he_is_still_talking():
    talk = Talk("Display", "Sound").say("open the display").answer("Display")
    assert talk.pressed == ["Display"]
    assert talk.ring.now == ("pressed", "Display")
    talk.say("open the display page and then")
    assert talk.mind.words == "page and then"
    assert talk.mind.asked[-1][1:3] == ("open the display", ['pressed "Display"'])
    assert talk.log.rows[0]["more"] is True


def test_the_same_word_never_presses_twice():
    talk = Talk("Display").say("open the display").answer("Display").say("open the display page").answer("Display")
    assert talk.pressed == ["Display"]
    talk.say("open the display page open display again").answer("Display")
    assert talk.pressed == ["Display", "Display"]


def test_a_no_drops_what_is_on_its_way_and_the_late_answer_with_it():
    talk = Talk("Display", "Account")
    talk.say("open the display").say("open the display no wait")
    talk.answer("Display", 0)
    assert talk.pressed == []
    talk.say("open the display no wait the account page").answer("Account")
    assert talk.pressed == ["Account"]


def test_a_press_already_on_its_way_to_the_window_is_stopped_at_the_last_moment():
    talk = Talk("Display")
    talk.eye.hold = True
    talk.say("open the display").answer("Display").say("open the display stop")
    talk.eye.held[0]()
    talk.s.drain()
    assert talk.pressed == []


@pytest.mark.parametrize("label", ["Delete account", "Send", "Buy now", "Close", "Publish", "Sign out", "Uninstall", "Accept", "Slet"])
def test_what_cannot_be_taken_back_is_only_ever_ringed(label):
    talk = Talk(label, "Display").say(f"press {label.lower()}").answer(label)
    assert talk.pressed == [] and talk.ring.now == ("hold", label)
    talk.say(f"press {label.lower()} please", over=True).wait(2)
    assert talk.pressed == []
    assert [r["what"] for r in talk.log.rows] == ["held"]


def test_jev_calling_it_risky_holds_it_too_whoever_picked():
    talk = Talk("Start the cleaning", "Display")
    talk.jev.risky = {"Start the cleaning"}
    talk.say("start the cleaning").answer("Start the cleaning")
    assert talk.pressed == [] and talk.ring.now == ("hold", "Start the cleaning")


def test_nothing_is_pressed_before_it_is_known_to_be_harmless():
    talk = Talk("Display")
    talk.jev.silent = True
    talk.say("open the display").answer("Display").wait(1)
    assert talk.pressed == [] and talk.ring.now == ("guess", "Display")


def test_with_jev_away_the_mind_answers_that_too():
    talk = Talk("Display")
    talk.jev.safe = lambda target, app, back: back(None)
    talk.say("open the display").answer("Display")
    assert talk.mind.safes == ["Display"] and talk.pressed == ["Display"]


def jev(target="e1", now="yes", sure=0.95):
    return lambda asked, near: {"now": now, "now_confidence": sure, "target": target, "target_confidence": sure}


def test_jev_presses_alone_when_the_label_was_spoken_and_it_is_sure():
    talk = Talk("Display", "Sound")
    talk.jev.say = jev()
    talk.say("show the display")
    assert talk.pressed == ["Display"]


@pytest.mark.parametrize("words, say, kind", [
    ("show the display", jev(sure=0.8), "button"), ("show the display", jev(now="wait"), "button"),
    ("show display things", jev(), "switch")])
def test_jev_alone_otherwise_only_moves_the_ring(words, say, kind):
    talk = Talk(thing("Display", kind), "Sound")
    talk.jev.say = say
    talk.say(words)
    assert talk.pressed == []


def test_jev_is_shown_only_names_his_words_come_close_to():
    talk = Talk("Display", "Letter from the bank", "Display scale").say("open the display")
    assert [e.text for e in talk.jev.asked[-1][1]] == ["Display", "Display scale", "Letter from the bank"]
    assert Talk("Display", "Sound").say("go back").jev.asked == []


def test_the_mind_overrules_jev():
    talk = Talk("Sound", "Sound effects")
    talk.jev.say = jev()
    talk.say("not the sound")
    talk.answer("wait").wait(1)
    assert talk.pressed == []


def test_a_name_that_may_go_on_waits_a_moment_for_the_rest():
    talk = Talk("Sound", "Sound effects").say("open sound").answer("Sound")
    assert talk.pressed == []
    talk.say("open sound effects", after=0.1).answer("Sound effects")
    assert talk.pressed == ["Sound effects"]
    talk = Talk("Sound", "Sound effects").say("open sound").answer("Sound").wait(0.9)
    assert talk.pressed == ["Sound"]


def test_a_switch_waits_for_a_pause():
    talk = Talk(thing("Night light", "switch")).say("turn on the night light").answer("Night light")
    assert talk.pressed == []
    assert talk.wait(0.7).pressed == ["Night light"]


def test_scrolling_needs_no_judge_and_more_repeats_it():
    talk = Talk("Display").say("scroll").say("scroll down")
    assert talk.eye.scrolled == ["down"]
    talk.say("scroll down a bit")
    assert talk.eye.scrolled == ["down"]
    talk.say("more", line="b", over=True)
    assert talk.eye.scrolled == ["down", "down"]
    assert talk.told[-1] == {"line": "b", "acted": True, "said": ""}


@pytest.mark.parametrize("words, way", [("rul ned", "down"), ("下にスクロールして", "down"), ("page up", "up")])
def test_scrolling_in_his_other_languages(words, way):
    assert Talk("Display").say(words).eye.scrolled == [way]


def test_stop_halts_first_and_ends_the_session_only_when_nothing_runs():
    talk = Talk("Display").say("open the display").answer("Display").say("stop", line="b", after=0.5).say("stop", line="b", over=True)
    assert talk.s.ended is None
    talk.say("stop", line="c", after=5).say("Stop.", line="c", over=True)
    assert talk.s.ended == "he said stop"


@pytest.mark.parametrize("words, ends", [("I'm done.", True), ("stop live", True), ("that's all", True), ("stop the music there", False),
                                         ("I'm done with the first page, open the next", False)])
def test_only_a_line_that_says_so_ends_it(words, ends):
    talk = Talk("Display").say(words, over=True, after=5)
    assert (talk.s.ended is not None) is ends


def test_escape_stops_and_twice_ends_it():
    talk = Talk("Display")
    talk.eye.hold = True
    talk.say("open the display").answer("Display")
    talk.s.post("hand", "escape")
    talk.s.drain()
    talk.eye.held[0]()
    talk.s.drain()
    assert talk.pressed == [] and talk.s.ended is None
    talk.now += 0.4
    talk.s.post("hand", "escape")
    talk.s.drain()
    assert talk.s.ended == "escape"


def test_his_hand_on_the_mouse_wins_and_it_goes_on_at_his_next_words_only():
    talk = Talk("Display", "Sound").say("open the display")
    talk.s.post("hand", "mouse")
    talk.s.drain()
    talk.answer("Display").wait(1)
    assert talk.pressed == []
    talk.say("open the display no the sound page").answer("Sound")
    assert talk.pressed == ["Sound"]


def test_a_locked_screen_ends_it():
    talk = Talk("Display")
    talk.eye.locked_now = True
    assert talk.wait(1.2).s.ended == "locked"


def test_five_silent_minutes_end_it():
    assert Talk("Display").wait(298).s.ended is None
    assert Talk("Display").wait(302).s.ended == "nothing said"


def test_talk_to_somebody_does_nothing_and_the_ears_are_told():
    talk = Talk("Display").say("he would come by on friday", over=True).answer("talk")
    assert talk.told == [{"line": "a", "acted": False, "said": "talk"}]
    assert talk.pressed == []


def test_the_ears_get_an_answer_even_when_nobody_judges():
    talk = Talk("Display").say("hmm what was it", over=True).wait(live.PLANNED_S + 0.2)
    assert talk.told == [{"line": "a", "acted": False, "said": ""}]


def test_a_line_that_was_not_his_is_forgotten():
    talk = Talk("Display").say("open the display")
    talk.s.post("drop", "a")
    talk.s.drain()
    assert talk.answer("Display").pressed == []


def test_a_page_that_changed_takes_the_press_to_where_the_control_is_now():
    talk = Talk(thing("Night light", "switch")).say("turn on the night light").answer("Night light")
    talk.eye.view = window("Display", "Sound")
    assert talk.wait(1.5).pressed == []


def test_words_before_the_first_look_are_asked_once_it_is_there():
    talk = Talk("Display")
    talk.s.view = None
    talk.eye.look = lambda back: None
    talk.say("open the display")
    assert talk.mind.asked == []
    talk.s.post("looked", window("Display"))
    talk.s.drain()
    assert talk.mind.words == "open the display"


@pytest.mark.parametrize("old, handled, new, left", [
    ("open this play", 3, "open the display page", "page"), ("open the", 2, "open the display", "display"),
    ("open the display page", 3, "Open the display page, please", "page, please"), ("go to sound", 3, "go to the sound", ""),
    ("", 0, "hello there", "hello there")])
def test_a_line_read_again_keeps_what_was_acted_on_apart(old, handled, new, left):
    tokens = live.pieces(new)
    assert live.joined(tokens[live.carried(live.pieces(old), handled, tokens):]) == left


def test_what_the_judges_see_holds_no_secrets_and_nothing_without_a_name():
    rows = live.listed([thing("Display"), thing(""), thing("Password", "password"), thing("Name", "field", value="his own text"),
                        thing("Off", states=["disabled"]), thing("Just text", "text"), thing("ab12cd34ef56ab78cd90ef12")])
    assert [e.text for e in rows] == ["Display", "Name"]
    assert "his own text" not in "\n".join(live.View("a", rows).lines())


def test_the_question_says_the_window_once_and_names_only():
    view = window("Display")
    asked = live.Asked(1, "a", 2, "open the", view, 0.0)
    first = live.question(asked, "", [], [], None)
    assert '1 button "Display"' in first and 'Words since: "open the"' in first
    assert '1 button' not in live.question(asked, "", [], [], view.sign())


class Cli:
    """A pretend `claude`: answers every question with the words it was given last."""

    CODE = r"""
import json, re, sys
n = 0
for line in sys.stdin:
    said = json.loads(line)["message"]["content"]
    n += 1
    word = "safe" if said.startswith("Harmless") else (re.findall(r'"([^"]*)"', said)[-1].split() or ["wait"])[-1]
    print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": word + "."}}}))
    print(json.dumps({"type": "result", "usage": {"input_tokens": 10, "output_tokens": 1}, "total_cost_usd": 0.01 * n}), flush=True)
"""


def test_the_warm_sessions_take_turns_and_only_the_newest_word_waits():
    import sys
    import threading

    log = livelog.Log(None)
    mind = live.Mind(log, command=[sys.executable, "-c", Cli.CODE])
    got, done = [], threading.Event()
    try:
        view = window("Display")
        for n in range(6):
            mind.ask(live.Asked(0, "a", n, f"word{n}", view, 0.0), "", [], [], lambda said: (got.append(said), said == "word5" and done.set()))
        assert done.wait(10)
        assert got[-1] == "word5"
        safe = []
        done.clear()
        mind.safe(view.rows[0], lambda ok: (safe.append(ok), done.set()))
        assert done.wait(10) and safe == [True]
        assert log.judges["opus"]["cost"] == pytest.approx(0.01 * log.judges["opus"]["asked"])
    finally:
        mind.close()


def test_a_mind_that_dies_is_replaced_and_costs_one_answer():
    import sys
    import threading

    mind = live.Mind(livelog.Log(None), command=[sys.executable, "-c", "pass"], minds=1)
    done, got = threading.Event(), []
    mind.ask(live.Asked(0, "a", 1, "open", window("Display"), 0.0), "", [], [], lambda said: (got.append(said), done.set()))
    mind.close()
    assert got in ([], [None])


def test_the_pipe_from_the_ears_and_its_end():
    talk = Talk("Display")
    live.listen(talk.s, io.StringIO('{"line": "a", "text": "open the display"}\nnonsense\n{"drop": "b"}\n'))
    talk.s.drain()
    assert talk.mind.words == "open the display"
    assert talk.s.ended == "the ears went away"


def test_the_ring_is_written_for_the_orb_and_goes_by_itself(tmp_path):
    now = [0.0]
    ring = live.Ring(tmp_path / "live.json", clock=lambda: now[0])
    ring.guess(thing("Display", box=(1, 2, 3, 4)))
    assert json.loads((tmp_path / "live.json").read_text()) == {
        "on": True, "pid": os.getpid(), "ring": {"box": [1, 2, 3, 4], "name": "Display", "state": "guess"}, "intro": None}
    now[0] = 10
    ring.tick()
    assert json.loads((tmp_path / "live.json").read_text())["ring"] is None
    assert "Display" not in (tmp_path / "live.json").read_text()
    ring.off()
    assert json.loads((tmp_path / "live.json").read_text())["on"] is False


def test_the_introduction_goes_on_as_he_does_things_and_comes_once(tmp_path):
    ring = live.Ring(tmp_path / "live.json")
    intro = live.Intro(ring, tmp_path / "intro.json")
    assert intro.due()
    intro.begin()
    assert ring.body["intro"] == "press"
    intro.did("press")
    assert ring.body["intro"] == "scroll"
    intro.did("press")
    assert ring.body["intro"] == "scroll"
    intro.did("scroll")
    assert ring.body["intro"] == "type"
    intro.did("type")
    assert ring.body["intro"] == "back"
    intro.did("stop")
    assert ring.body["intro"] is None
    intro.done()
    assert not intro.due()
    intro.forget()
    assert intro.due()
    intro.begin()
    intro.done()
    assert intro.due(), "a session that ended before he did anything did not introduce it"


def test_the_log_counts_and_never_holds_a_word(tmp_path):
    talk = Talk("Display", "Send")
    talk.log.path = tmp_path / "log.jsonl"
    talk.say("open the display").answer("Display").say("open the display page now", after=0.6).say("no", line="b")
    talk.log.judge("opus", 0.45, True, {"cost": 0.004, "input_tokens": 3})
    talk.log.end("escape", {"seven_day": 10.0}, {"seven_day": 10.2})
    text = (tmp_path / "log.jsonl").read_text()
    assert "isplay" not in text and "open" not in text
    out = livelog.report(tmp_path / "log.jsonl", now=200)
    assert (out["sessions"], out["acts"], out["halts"], out["cost"], out["weekly_plan_percent_at_most"]) == (1, 1, 1, 0.004, 0.2)
    assert out["mid_sentence"] == 1.0


def test_what_jev_costs_goes_in_the_log(monkeypatch):
    from hub import usage

    booked = []
    monkeypatch.setattr(usage, "record", lambda *a: booked.append(a))
    log = livelog.Log(None)
    log.judge("jev", 0.2, True)
    live.count_jev(log)
    usage.record("openrouter", "jev", "calls", 1, 900, 4, 0.0001, "jev reflex", True)
    usage.record("openrouter", "jev", "calls", 1, None, None, None, "jev reflex", False)
    told = log.summary("done")
    assert len(booked) == 2 and told["judges"]["jev"]["tokens"] == 904 and told["cost"] == 0.0001


def test_nobody_knowing_whether_it_is_harmless_is_no_answer_and_is_asked_again():
    talk = Talk("Display")
    talk.jev.safe = lambda target, app, back: back(None)
    talk.mind.safe = lambda target, back: back(None)
    talk.say("open the display").answer("Display").wait(0.5)
    assert talk.pressed == [] and talk.ring.now == ("guess", "Display")
    talk.jev.safe = lambda target, app, back: back(True)
    assert talk.wait(1).pressed == ["Display"]


def test_a_question_that_waited_goes_to_the_session_that_is_free_again():
    class Slow:
        def __init__(self):
            self.busy, self.asks, self.known, self.born, self.asked = False, 0, None, 0.0, []

        def alive(self):
            return True

        def ask(self, text):
            self.asked.append(text)
            return "2", {}

        def close(self):
            pass

    mind = live.Mind(livelog.Log(None), ["true"], minds=0)
    slow = Slow()
    slow.busy, mind.minds, got, there = True, [slow], [], threading.Event()
    view = window("Display", "Sound")
    asked = live.Asked(0, "a", 2, "open the second", view, 0.0)
    mind.ask(asked, "", [], [], lambda said: (got.append(said), there.set()))
    assert got == []
    mind._release(slow)
    assert there.wait(2) and got == ["2"]


def test_the_introduction_ends_once_he_stopped_something(tmp_path):
    shown = []

    class Shows:
        def intro(self, step):
            shown.append(step)

    intro = live.Intro(Shows(), tmp_path / "intro.json")
    intro.begin()
    talk = Talk("Display", intro=intro).say("open the display").answer("Display")
    talk.say("scroll down", line="b").say("scroll down stop", line="b")
    assert shown == ["press", "scroll", "type", None]


def test_a_stop_after_an_earlier_no_in_the_line_halts_only():
    talk = Talk("Display").say("no, open the display").answer("Display").say("no, open the display stop").say("no, open the display. Stop.", over=True)
    assert talk.pressed == ["Display"] and talk.s.ended is None
