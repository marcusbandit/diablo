"""Taking the last thing back, "this one", numbers on a tie, and the keyboard as a stop (voice/live.py, voice/liveback.py)."""

import json
from types import SimpleNamespace

import pytest
from test_live import Talk, thing, window

from voice import live, liveback, reflex


def page(*things, heading="", address="0x1"):
    """A view with its screen: what stands in the window besides what can be pressed, and which window it is."""
    view = window(*things)
    view.screen = reflex.Screen({"address": address}, [], [*view.rows, *([thing(heading, "text")] if heading else [])], "atspi")
    return view


def talk(view, **then):
    made = Talk()
    made.eye.then = {name.replace("_", " "): after for name, after in then.items()}
    made.eye.view = view
    made.s.look()
    made.s.drain()
    return made


SIDE = ("Network", "Display", "Sound")


def test_not_that_goes_back_to_the_page_he_was_on():
    made = talk(page(*SIDE, heading="Network"), Display=page(*SIDE, "Scale", heading="Display"), Network=page(*SIDE, heading="Network"))
    made.say("open the display").wait(0.5)
    made.say("no not that", line="b").wait(0.5)
    assert made.pressed == ["Display", "Network"]
    assert made.say("no not that the sound", line="b").wait(0.5).pressed == ["Display", "Network", "Sound"]


def test_a_heading_the_reflex_left_out_still_names_the_page():
    """In a GTK 4 window nothing has a place, so a heading that says what a button says is left out of the elements."""
    def bare(name):
        view = page(*SIDE)
        view.screen.tree = SimpleNamespace(items=[SimpleNamespace(kind="text", name=f"{name}\n"), *(SimpleNamespace(kind="button", name=one) for one in SIDE)])
        return view
    made = talk(bare("Network"), Display=bare("Display"), Network=bare("Network"))
    made.say("open the display").wait(0.5)
    made.say("no not that", line="b").wait(0.5)
    assert made.pressed == ["Display", "Network"]


def test_the_press_that_led_there_is_the_way_back():
    display, sound = page(*SIDE, "Scale"), page(*SIDE, "Volume")
    made = talk(page(*SIDE), Display=display, Sound=sound)
    made.say("open the display").wait(0.5)
    made.say("open sound", line="b").wait(0.5)
    made.say("undo that", line="c").wait(0.5)
    assert made.pressed == ["Display", "Sound", "Display"]
    made.say("undo that", line="d").wait(0.5)
    assert made.pressed == ["Display", "Sound", "Display"] and made.ring.now == ("stuck", None)


def test_the_tab_that_was_chosen_is_the_way_back():
    one, two = thing("Overview", "tab", states=["selected"]), thing("History", "tab")
    made = talk(page(one, two), History=page(thing("Overview", "tab"), thing("History", "tab", states=["selected"])))
    assert made.say("open history").wait(0.3).say("not that", line="b").wait(0.3).pressed == ["History", "Overview"]


def test_a_back_button_is_the_way_back_and_a_switch_is_its_own():
    made = talk(page("Letters"), Letters=page("Back", "Reply to this"))
    assert made.say("open letters").wait(0.3).say("go back", line="b", over=True).wait(0.3).pressed == ["Letters", "Back"]
    made = talk(page(thing("Night light", "switch")))
    assert made.say("press night light").wait(0.8).say("undo", line="b").wait(0.3).pressed == ["Night light", "Night light"]


def test_a_scroll_and_a_window_go_back_too():
    made = talk(page("Display")).say("scroll down").say("scroll down no not that")
    assert made.eye.scrolled == ["down", "up"]
    made = talk(page("Display", thing("browser", "window")), browser=page("Tab", address="0x2"))
    made.say("go to the browser").wait(0.3)
    made.eye.targets = []
    made.say("not that", line="b").wait(0.3)
    assert made.pressed == ["browser", "the window before"]


def test_the_way_back_is_checked_like_any_press():
    made = talk(page("Send", "Display", heading="Send"), Display=page("Send", "Display", heading="Display"))
    made.say("open the display").wait(0.3).say("not that", line="b").wait(0.5)
    assert made.pressed == ["Display"] and made.ring.now == ("hold", "Send")


def test_with_nothing_done_there_is_nothing_to_take_back():
    made = talk(page("Display")).say("not that")
    assert made.pressed == [] and made.ring.now is None


def test_go_back_waits_for_the_word_after_it():
    made = talk(page(*SIDE), Display=page(*SIDE, "Scale"), Sound=page(*SIDE, "Volume"))
    made.say("open sound").wait(0.5).say("open the display", line="b").wait(0.5)
    assert made.say("go back", line="c").say("go back to the sound page", line="c", after=0.1).wait(0.6).pressed == ["Sound", "Display", "Sound"]
    assert not any(act.undone for act in made.s.acts.all)


def test_opus_may_ask_for_the_way_back_once_a_line():
    made = talk(page(*SIDE, heading="Network"), Display=page("Scale", "Network", heading="Display"))
    made.say("open the display").wait(0.5).say("I wanted the louder one", line="b").answer("back").wait(0.5)
    assert made.pressed == ["Display", "Network"]
    made.answer("back").wait(0.5)
    assert made.pressed == ["Display", "Network"]


def test_this_one_is_what_the_pointer_is_on():
    made = talk(page("Display", "Sound"))
    made.eye.cursor = lambda: (20, 50)
    assert made.say("click this one").pressed == ["Sound"]
    made.eye.cursor = lambda: (500, 500)
    assert made.say("click this one", line="b").pressed == ["Sound"]
    assert made.mind.words == "click this one"


def test_opus_is_told_what_the_pointer_is_on():
    view = page("Display", "Sound")
    view.pointer = (20, 50)
    made = talk(view).say("make that bigger")
    assert "His pointer is on: 2" in live.question(*made.mind.asked[-1][:4], None)


def test_two_of_a_name_get_numbers_and_he_says_which():
    def two():
        return talk(page(thing("More", box=(10, 100, 50, 20)), thing("More", box=(10, 10, 50, 20)), "Display"))

    made = two().say("open more")
    assert made.pressed == [] and made.ring.now == ("ties", [(10, 10), (10, 100)])
    made.eye.boxes = []
    made.say("open more two")
    assert made.eye.boxes == [[10, 100, 50, 20]]
    made = two().say("open more")
    made.eye.boxes = []
    assert made.say("the first one", line="b").eye.boxes == [[10, 10, 50, 20]]
    made = two().say("open more").say("no", line="b")
    assert made.ring.now is None and made.say("two", line="c").pressed == []
    made = two().say("open more").wait(13)
    assert made.ring.now is None


def test_opus_may_give_numbers_too():
    made = talk(page("Save as", "Save copy", "Display")).say("open the saved thing").answer("1 2")
    assert made.ring.now[0] == "ties" and made.say("open the saved thing two").pressed == ["Save copy"]


def test_a_number_means_nothing_without_a_tie():
    assert talk(page("Display", "Sound")).say("two").pressed == []


@pytest.mark.parametrize("what", ["key", "mouse"])
def test_his_hand_on_the_keyboard_or_the_mouse_stops_it(what):
    made = talk(page("Display"))
    made.eye.hold = True
    made.say("open the display")
    made.s.post("hand", what)
    made.s.drain()
    made.eye.held[0]()
    made.s.drain()
    assert made.wait(1).pressed == []


def test_the_last_ten_are_kept():
    acts = liveback.Acts()
    for n in range(14):
        acts.add(liveback.Act("scroll", f"scrolled {n}", n, way="down", notches=5))
    assert len(acts.all) == 10 and acts.told(20)[-1] == "scrolled 13, 7 s ago"


def test_a_new_step_is_introduced_to_him_who_has_seen_the_others(tmp_path):
    shown = []

    class Shows:
        def intro(self, step):
            shown.append(step)

    (tmp_path / "intro.json").write_text(json.dumps({"at": 1}))
    intro = live.Intro(Shows(), tmp_path / "intro.json")
    assert intro.due()
    intro.begin()
    intro.did("back")
    intro.done()
    assert shown == ["back", None] and not intro.due()
