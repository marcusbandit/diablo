"""The steps ahead and typing in a live session (voice/liveplan.py, voice/live.py)."""

import json
import threading
import time

import pytest
from test_live import Talk, thing, window

from voice import hands, live, liveback, livelog, liveplan, reflex


class Planner:
    """Writes what the test says, when it says so."""

    def __init__(self):
        self.asked, self.dropped = [], 0

    def ask(self, text, each, done):
        self.asked.append((text, each, done))

    def drop(self):
        self.dropped += 1


class Talks(Talk):
    def __init__(self, *things, **more):
        self.planner = Planner()
        super().__init__(*things, planner=self.planner, **more)

    def write(self, *steps, done=True, which=-1):
        _, each, over = self.planner.asked[which]
        for step in steps:
            each(json.dumps(step))
        if done:
            over(True)
        self.s.drain()
        return self


def click(*words):
    return {"do": "click", "words": list(words)}


def typed(text, *words):
    return {"do": "type", "words": list(words), "text": text}


def field(text, value="", **more):
    return thing(text, kind="field", value=value, **more)


def test_it_goes_on_through_steps_he_did_not_name():
    made = Talks("Keyboard", "Sound")
    made.eye.then = {"Keyboard": window("Layouts", "Shortcuts"), "Layouts": window("Norwegian", "Danish")}
    made.say("i want to write in norwegian").wait(0.7).write(click("Keyboard"), click("Layouts", "Layout"), click("Norwegian"))
    assert made.wait(0.5).pressed == ["Keyboard", "Layouts", "Norwegian"]
    rows = [r for r in made.log.rows if r["what"] == "act"]
    assert [("ms" in r, "step_ms" in r) for r in rows] == [(True, False), (False, True), (False, True)]
    made.say("i want to write in norwegian", over=True)
    assert made.told[-1]["acted"] is True and len(made.planner.asked) == 1


def test_the_first_step_is_done_while_the_rest_is_written():
    made = Talks("Keyboard")
    made.eye.then = {"Keyboard": window("Layouts")}
    made.say("change how i write").wait(0.7).write(click("Keyboard"), done=False)
    assert made.pressed == ["Keyboard"] and made.s.plan is not None
    assert made.write(click("Layouts")).wait(0.2).pressed == ["Keyboard", "Layouts"] and made.s.plan is None


def test_a_step_waits_too_when_the_name_may_still_grow():
    made = Talks("Keyboard")
    made.eye.then = {"Keyboard": window("Sound", "Sound effects")}
    made.say("i would like to see sound").wait(0.6).write(click("Keyboard"), click("Sound"))
    assert made.wait(0.1).pressed == ["Keyboard"]
    assert made.wait(0.3).pressed == ["Keyboard", "Sound"]


def test_it_is_only_asked_at_a_pause_once_and_not_when_all_is_done():
    made = Talks("Display").say("make it so that").say("make it so that the screen", after=0.2)
    assert made.planner.asked == []
    made.wait(1)
    assert len(made.planner.asked) == 1 and "He paused and may go on." in made.planner.asked[0][0]
    made.say("make it so that the screen.", over=True).wait(1)
    assert len(made.planner.asked) == 1
    made = Talks("Display").say("open the display", over=True).wait(1)
    assert made.pressed == ["Display"] and made.planner.asked == []


def test_new_words_replace_the_steps_that_were_not_done():
    made = Talks("Keyboard", "Sound")
    made.say("change how i write").wait(0.7).write(click("Layouts"), click("Norwegian"), done=False)
    made.say("change how i write the numbers").wait(0.1)
    assert made.planner.dropped == 1 and made.s.plan is None
    made.eye.view = window("Layouts")
    made.wait(0.8)
    assert made.pressed == [] and 'click "Layouts"; click "Norwegian"' in made.planner.asked[-1][0]
    assert made.write(click("Layouts")).wait(0.2).pressed == ["Layouts"]


@pytest.mark.parametrize("stop", [lambda made: made.say("change how i write stop"), lambda made: made.s.post("hand", "key"), lambda made: made.s.post("locked")])
def test_stop_his_hand_and_the_lock_end_the_steps(stop):
    made = Talks("Keyboard")
    made.eye.then = {"Keyboard": window("Nothing")}
    made.say("change how i write").wait(0.7).write(click("Keyboard"), click("Layouts"), done=False)
    stop(made)
    made.s.drain()
    made.eye.view = window("Layouts")
    made.write(click("More")).wait(1)
    assert made.pressed == ["Keyboard"] and made.s.plan is None


def test_what_is_risky_is_pointed_at_and_ends_the_steps():
    made = Talks("Delete account", "Sound").say("get rid of me").wait(0.7).write(click("Delete account"), click("Sound")).wait(1)
    assert made.pressed == [] and made.ring.now == ("hold", "Delete account")
    made = Talks("Wipe", "Sound")
    made.jev.risky = {"Wipe"}
    made.say("start all over").wait(0.7).write(click("Wipe"), click("Sound")).wait(1)
    assert made.pressed == [] and made.ring.now == ("hold", "Wipe")


def test_a_step_that_is_not_there_is_written_again_once_and_then_said():
    made = Talks("Keyboard")
    made.eye.then = {"Keyboard": window("Input sources")}
    made.say("change how i write", over=True).wait(0.1).write(click("Keyboard"), click("Layouts")).wait(2)
    assert len(made.planner.asked) == 2 and 'click "Layouts"' in made.planner.asked[1][0] and "Input sources" in made.planner.asked[1][0]
    made.write(click("Input sources")).wait(0.3)
    assert made.pressed == ["Keyboard", "Input sources"]
    made = Talks("Keyboard").say("do the thing", over=True).wait(0.1).write(click("Layouts")).wait(2).write(click("Moon")).wait(2)
    assert made.ring.now == ("lost", None) and len(made.planner.asked) == 2 and made.pressed == []


def test_a_press_by_another_judge_is_not_done_twice():
    made = Talks("Keyboard", "Sound")
    made.eye.then = {"Keyboard": window("Layouts", "Keyboard")}
    made.say("i want the thing i write with").wait(0.7).answer("Keyboard")
    assert made.pressed == ["Keyboard"]
    made.write(click("Keyboard"), click("Layouts")).wait(0.3)
    assert made.pressed == ["Keyboard", "Layouts"]


def test_the_steps_that_are_written_go_before_a_late_pick():
    made = Talks("Keyboard", "Sound")
    made.eye.hold = True
    made.say("change how i write").wait(0.7).write(click("Keyboard"), click("Layouts")).answer("Sound")
    for go in made.eye.held:
        go()
    made.s.drain()
    assert made.pressed == ["Keyboard"]


def test_it_scrolls_to_a_step_that_is_further_down():
    made = Talks("Keyboard", "Danish").say("make it norwegian", over=True).wait(0.1)
    made.eye.finds = lambda words, way: (setattr(made.eye, "view", window("Norwegian")), {"ok": True, "element": thing("Norwegian"), "turns": 6})[1]
    made.write({"do": "scroll", "words": ["Norwegian"]}, click("Norwegian")).wait(0.5)
    assert made.eye.sought == [(("Norwegian",), None)] and made.pressed == ["Norwegian"]


def test_two_by_that_name_get_numbers():
    made = Talks(thing("Edit", box=(10, 10, 50, 20)), thing("Edit", box=(10, 90, 50, 20))).say("change the thing").wait(0.7).write(click("Edit")).wait(0.2)
    assert made.pressed == [] and made.ring.now[0] == "ties"


def test_the_likeliest_name_counts_first_and_a_whole_one_before_a_part():
    pick = lambda words, *names: [row.text for row in liveplan.pick(liveplan.Step("click", words), window(*names).rows)]
    assert pick(("Add layout", "Layout"), "Layout", "Add layout") == ["Add layout"]
    assert pick(("Add layout", "Layout"), "Keyboard layout", "Layout") == ["Layout"]
    assert pick(("Layout",), "Keyboard layout", "Layout options") == []


def test_steps_dropped_by_another_reading_of_the_line_are_asked_for_again():
    box = field("Message")
    made = Talks("Compose")
    made.eye.then = {"Compose": window(box)}
    made.say("tell them hello there").wait(0.7).write(click("Compose"), typed("Hello there", "Message")).wait(0.2)
    assert made.pressed == ["Compose"] and box.value == ""
    made.say("tell them hello their", over=True).wait(0.2)
    assert len(made.planner.asked) == 2 and 'Already done in this sentence: pressed "Compose"' in made.planner.asked[1][0]
    made.write(typed("Hello their", "Message")).wait(0.2)
    assert box.value == "Hello their" and made.told[-1]["acted"] is True


def test_after_a_scroll_that_found_nothing_the_planner_sees_the_window_as_it_is_now():
    made = Talks("Keyboard", "Danish").say("make it norwegian", over=True).wait(0.1)
    made.eye.finds = lambda words, way: (setattr(made.eye, "view", window("Swedish")), {"ok": False, "why": "not there", "turns": 3})[1]
    made.write({"do": "scroll", "words": ["Norwegian"]}, click("Norwegian")).wait(0.5)
    assert len(made.planner.asked) == 2 and "Swedish" in made.planner.asked[1][0] and "Danish" not in made.planner.asked[1][0]


def test_the_ears_are_told_before_a_long_scroll_ends():
    made = Talks("Keyboard").say("make it norwegian", over=True).wait(0.1)
    made.eye.hold = True
    made.write({"do": "scroll", "words": ["Norwegian"]})
    assert made.told == [{"line": "a", "acted": True, "said": ""}]


def test_a_line_is_answered_when_the_next_one_comes_right_behind_it():
    made = Talks("Keyboard", "Sound").say("i want the thing i write with").wait(0.2)
    made.eye.hold = True
    made.say("i want the thing i write with", over=True, after=0).answer("Keyboard")
    for go in made.eye.held:
        go()
    made.say("and then", line="b", after=0)
    assert [row for row in made.told if row["line"] == "a"] == [{"line": "a", "acted": True, "said": "1"}]


# ---------------------------------------------------------------- questions


def test_half_a_sentence_is_no_question_once_it_went_on():
    made = Talks("Display").say("can you").wait(0.7).write({"do": "ask"}).say("can you open the display", over=True).wait(0.3)
    assert made.pressed == ["Display"] and all("asks" not in row for row in made.told)


def test_a_question_goes_to_diablo_and_nothing_is_pressed():
    made = Talks("Display").say("what is on tomorrow", over=True).wait(0.1).write({"do": "ask"}).answer("talk")
    assert made.told == [{"line": "a", "acted": False, "said": "", "asks": "what is on tomorrow"}] and made.pressed == []


def test_only_the_rest_of_a_line_is_the_question():
    made = Talks("Display").say("open the display page and what is on tomorrow", over=True).wait(0.1).write({"do": "ask"}).answer("talk")
    assert made.pressed == ["Display"] and made.told[-1] == {"line": "a", "acted": True, "said": "", "asks": "and what is on tomorrow"}


def test_a_line_waits_for_its_steps_but_not_for_ever():
    made = Talks("Display").say("hum de dum", over=True).wait(0.1).answer("talk")
    assert made.told == []
    assert made.write({"do": "none"}).told == [{"line": "a", "acted": False, "said": "talk"}]
    made = Talks("Display").say("hum de dum", over=True).wait(0.1).answer("talk").wait(live.PLANNED_S + 0.2)
    assert len(made.told) == 1 and made.s.plan is None


# ---------------------------------------------------------------- typing


def test_it_types_what_he_said_once_the_line_is_over():
    box = field("Search")
    made = Talks(box, "Display").say("type red shoes in the search").wait(0.7).write(typed("Red shoes", "Search")).wait(0.5)
    assert box.value == ""
    made.say("type red shoes in the search", over=True).wait(0.1)
    assert box.value == "Red shoes" and made.told[-1]["acted"] is True
    assert made.s.acts.last().said == 'typed "Red shoes" into "Search"'


def test_it_types_also_when_the_field_was_pressed_before_the_step_came():
    box = field("Note")
    made = Talks(box).say("type hello", over=True).wait(0.1).answer("Note")
    made.write(typed("Hello", "Note")).wait(0.2)
    assert made.pressed == ["Note"] and box.value == "Hello"


def test_a_field_that_was_pressed_still_gets_its_words():
    box = field("Note")
    made = Talks(box).say("type hello in the note").answer("Note").wait(0.8)
    assert made.pressed == ["Note"] and len(made.planner.asked) == 1
    made.write(typed("Hello", "Note")).say("type hello in the note", over=True).wait(0.2)
    assert box.value == "Hello"


def test_a_field_the_app_emptied_is_empty():
    box = field("Message")
    made = Talks(box).say("type hello", over=True).wait(0.1).write(typed("Hello", "Message")).wait(0.1)
    box.value = ""
    made.say("type bye", line="b", over=True).wait(0.1).write(typed("Bye", "Message")).wait(0.1)
    assert box.value == "Bye"


def test_letters_are_taken_back_through_the_app_else_with_the_key(monkeypatch):
    class Acc:
        def __init__(self, able):
            self.able, self.text = able, "Hello you"

        def get_character_count(self):
            return len(self.text)

        def set_caret_offset(self, at):
            return False

        def get_editable_text_iface(self):
            return self if self.able else None

        def delete_text(self, a, b):
            self.text = self.text[:a] + self.text[b:]
            return True
    from voice import desktop

    sent = []
    monkeypatch.setattr(hands, "press", lambda key: sent.append(key))
    monkeypatch.setattr(desktop, "_run", lambda cmd: sent.append(cmd) or "ok")
    able, other = Acc(True), Acc(False)
    hands.erase(able, 4)
    assert able.text == "Hello" and sent == []
    hands.erase(other, 2)
    assert sent == ["End", ["key", "-d", "4", "14:1", "14:0", "14:1", "14:0"]]


def test_more_goes_behind_it_and_it_is_taken_back_word_by_word():
    box = field("Note")
    made = Talks(box).say("type hello", over=True).wait(0.1).write(typed("Hello", "Note")).wait(0.1)
    made.say("type my friend", line="b", over=True).wait(0.1).write(typed("my friend")).wait(0.1)
    assert box.value == "Hello my friend"
    made.say("undo that", line="c", over=True).wait(0.2)
    assert box.value == "Hello"
    made.say("undo that", line="d", over=True).wait(0.2)
    assert box.value == ""


def test_a_field_that_holds_his_own_words_is_left_alone():
    box = field("Note", value="Dear Sam")
    made = Talks(box).say("type hello", over=True).wait(0.1).write(typed("Hello")).wait(0.3)
    assert box.value == "Dear Sam" and made.ring.now == ("shut", None) and made.s.plan is None


def test_words_he_did_not_say_are_never_typed():
    box = field("Note")
    Talks(box).say("type hello", over=True).wait(0.1).write(typed("my password is secret", "Note")).wait(0.5)
    assert box.value == ""


def test_a_password_field_is_never_typed_into():
    for box in (thing("Password", kind="password"), field("Password"), field("PIN code")):
        made = Talks(box).say("type hello", over=True).wait(0.1).write(typed("hello", box.text)).wait(0.5)
        assert box.value == "" and made.s.acts.last() is None


def test_without_a_name_it_is_the_field_with_the_keyboard():
    one, two = field("One"), field("Two", states=["focused"])
    Talks(one, two).say("type hello", over=True).wait(0.1).write(typed("hello")).wait(0.2)
    assert (one.value, two.value) == ("", "hello")
    assert liveplan.field_for(liveplan.Step("type", (), "hi"), window(field("One"), field("Two"))) is None


@pytest.mark.parametrize("text,said,ok", [
    ("Hello, my friend.", "type hello my friend", True), ("me@example.com", "write me at example dot com", True), ("23 apples", "type twenty three apples", True),
    ("482913", "type the code", False), ("555", "type hello", False), ("482", "type four eight two", True), ("1984", "type nineteen eighty four", True),
    ("205", "type two hundred and five", True), ("June 3rd", "type june third", True), ("23", "skriv treogtyve", True), ("24", "type twenty three", False),
    ("こんにちは", "こんにちはと入力して", True), ("rm everything", "type hello", False), ("さようなら", "こんにちはと入力して", False)])
def test_what_is_typed_was_said(text, said, ok):
    assert liveplan.heard(text, said) is ok


@pytest.mark.parametrize("holds,text,out", [("", "a", "a"), ("a", "b", " b"), ("a ", "b", "b"), ("a", ", b", ", b"), ("今日", "は", "は")])
def test_a_space_goes_between_words_only(holds, text, out):
    assert liveplan.joining(holds, text) == out


@pytest.mark.parametrize("line", ["", "steps:", "[]", '{"do":"press"}', '{"do":"click","words":[]}', '{"do":"type","words":[],"text":""}',
                                  json.dumps({"do": "type", "text": "a\nb"}), json.dumps({"do": "type", "text": "a" * 400}), '{"do":"scroll"}', '{"do":"click","words":[3]}'])
def test_what_is_no_step_is_thrown_away(line):
    assert liveplan.read(line) is None


def test_opus_gets_no_field_contents():
    asked = liveplan.question(window(field("Note", value="Dear Sam"), "Send"), [], [], "type hello", True)
    assert "Note" in asked and "Dear" not in asked


def test_the_hands_write_only_into_a_field_that_holds_what_they_wrote(monkeypatch):
    class Acc:
        text = ""

        def grab_focus(self):
            return True
    acc, sent, client = Acc(), [], {"address": "0xa"}
    monkeypatch.setattr(hands, "locked", lambda: False)
    monkeypatch.setattr(hands, "cursor", lambda: (5, 5))
    monkeypatch.setattr(hands, "hypr", lambda what: client)
    monkeypatch.setattr(hands, "Hands", lambda address: type("Front", (), {})())
    monkeypatch.setattr(hands, "to_end", lambda acc: sent.append("End"))
    monkeypatch.setattr(hands, "type_text", lambda text: setattr(acc, "text", acc.text + text))
    monkeypatch.setattr(hands, "erase", lambda acc, n: setattr(acc, "text", acc.text[:-n]))
    monkeypatch.setattr(reflex.Reflex, "focused", staticmethod(lambda screen, acc: True))
    monkeypatch.setattr(reflex.Reflex, "guard", lambda *a: None)
    tree = type("Tree", (), {"_text": staticmethod(lambda acc: hands.clean(acc.text))})()

    def write(text, holds="", erase=False):
        target = field("Note", value=acc.text)
        target.node = type("Node", (), {"acc": acc, "kind": "field"})()
        view = live.View("notes", [target], reflex.Screen(client, [], [target], "atspi", tree=tree))
        return live.Eye()._write(target, view, text, holds, erase, lambda: True)
    assert write("Hello") == {"ok": True} and sent == []
    with pytest.raises(reflex.HandBack):
        write("again")
    assert write(" you", holds="Hello")["ok"] and acc.text == "Hello you" and sent == ["End"]
    assert write(" you", holds="Hello", erase=True)["ok"] and acc.text == "Hello"
    monkeypatch.setattr(live, "READ_S", 0.05)
    monkeypatch.setattr(hands, "type_text", lambda text: None)
    assert write(" you", holds="Hello") == {"ok": False, "why": "it does not read back"}


def test_the_field_is_found_again_for_the_way_back():
    act = liveback.Act("type", "", 0.0, field("Note"), holds="", text="Hi")
    acts = liveback.Acts()
    acts.add(act)
    assert acts.back(window(field("Note", value="Hi"))).target.value == "Hi"
    assert acts.back(window("Other")) is None


# ---------------------------------------------------------------- the session that writes them


class Warm:
    def __init__(self):
        self.asks, self.texts, self.cuts, self.go = 0, [], 0, threading.Event()

    def alive(self):
        return True

    def ask(self, text, each=None, seconds=0):
        self.asks += 1
        self.texts.append(text)
        if each:
            self.go.wait(2)
            self.go.clear()
            each(f'{{"do":"click","words":["{text}"]}}')
        return "", {}

    def cut(self):
        self.cuts += 1
        self.go.set()

    def uncut(self):
        pass

    def close(self):
        pass


def test_only_the_newest_question_is_answered():
    warm, got, done = Warm(), [], threading.Event()
    planner = liveplan.Planner(livelog.Log(None), lambda: warm)
    planner.ask("one", got.append, lambda ok: None)
    until = time.monotonic() + 2
    while not planner.busy and time.monotonic() < until:
        time.sleep(0.01)
    planner.ask("two", got.append, lambda ok: done.set())
    until = time.monotonic() + 2
    while "two" not in warm.texts and time.monotonic() < until:
        time.sleep(0.01)
    warm.go.set()
    assert done.wait(2) and warm.cuts == 1 and [json.loads(line)["words"] for line in got] == [["two"]]
    planner.close()
