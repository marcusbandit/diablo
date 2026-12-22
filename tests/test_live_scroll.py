"""Scrolling to something by its name, and slowly until he says stop (voice/modules/live/live.py, voice/rolling.py)."""

import threading
from types import SimpleNamespace
from unittest import mock

import pytest
from test_live import Talk, thing, window

from voice import hands, reflex, rolling
from voice.modules.live import live


@pytest.mark.parametrize("said,words,way", [
    ("scroll to the printers", "printers", None),
    ("scroll down to storage and then", "storage", "down"),
    ("scroll up until you see the display section please", "display section", "up"),
    ("rul ned til lyd", "lyd", "down"),
    ("プリンターまで下にスクロール", "プリンター", "down"),
])
def test_scrolling_to_a_name(said, words, way):
    made = Talk("Display").say(said).wait(0.7)
    assert made.eye.sought == [((words, *(("display",) if "section" in words else ())), way)]
    assert made.eye.scrolled == [] and made.ring.now == ("found", words) and made.pressed == []


def test_the_name_may_still_be_coming():
    made = Talk("Display", "Sound", "Sound effects").say("scroll to the").say("scroll until you see the sound", after=0.4).say("scroll to the sound", after=0.1)
    assert made.eye.sought == [] and made.mind.words is None and made.pressed == []
    made.say("scroll to the sound effects", after=0.3).wait(0.7)
    assert made.eye.sought == [(("sound effects",), None)]


def test_it_scrolls_at_once_and_goes_on_to_the_name_when_one_comes():
    made = Talk("Display").say("scroll down").say("scroll down to the printers").wait(0.7)
    assert made.eye.scrolled == ["down"] and made.eye.sought == [(("printers",), "down")]


@pytest.mark.parametrize("said,way", [("scroll to the bottom", "down"), ("scroll to the top", "up"), ("scroll to the bottom of the page", "down"),
                                      ("scroll to the top of the list", "up"), ("下までスクロール", "down"), ("rul til bunden af siden", "down")])
def test_the_top_and_the_bottom_are_no_names(said, way):
    assert Talk("Display").say(said, over=True).eye.sought == [((), way)]


@pytest.mark.parametrize("said,name", [("scroll to date and time", "date and time"), ("scroll to search and replace and open it", "search and replace"),
                                       ("scroll to storage and make it louder", "storage"), ("scroll to storage, then the sound", "storage"), ("scroll to storage and then please", "storage")])
def test_an_and_may_be_part_of_the_name(said, name):
    assert Talk("Display").say(said, over=True).eye.sought == [((name,), None)]


def test_until_i_say_so_is_no_name_and_its_stop_is_none_yet():
    made = Talk(thing("Display", box=None))
    made.say("scroll down until i").say("scroll down until i say so").wait(1)
    assert made.eye.sought == [] and len(made.eye.scrolled) > 3
    made = Talk(thing("Display", box=None)).say("keep scrolling until i say stop").wait(2)
    at = len(made.eye.scrolled)
    assert at > 5 and made.s.rolling
    made.say("keep scrolling until i say stop stop")
    assert made.s.rolling is None and made.s.ended is None


def test_the_answer_of_a_dropped_search_leaves_the_next_one_alone():
    made = Talk("Display")
    made.eye.hold = True
    made.say("scroll to storage and open").say("scroll to storage and no scroll to printers and open")
    first, second = made.eye.held
    first()
    made.s.drain()
    assert made.s.acting is not None and made.ring.now == ("seek", "printers")
    second()
    made.s.drain()
    assert made.s.acting is None and made.ring.now == ("found", "printers")


def test_one_that_was_in_view_all_along_is_nothing_to_take_back():
    made = Talk("Display", "Storage", "Network")
    made.say("open the display").wait(0.3)
    made.eye.finds = lambda words, way: {"ok": True, "element": thing("Storage"), "turns": 0}
    made.say("scroll to storage", line="b", over=True)
    assert made.s.acts.last().kind == "press"
    made.eye.finds = lambda words, way: {"ok": True, "element": thing("Storage"), "turns": 0, "asked": True}
    made.say("scroll to storage", line="c", over=True)
    assert made.s.acts.last().kind == "scroll"


def test_a_long_way_back_is_more_than_one_turn_of_the_wheel(monkeypatch):
    sent = []
    monkeypatch.setattr(hands, "locked", lambda: False)
    monkeypatch.setattr(hands, "resolve", lambda which: ({"at": [0, 0], "size": [100, 100]}, []))
    monkeypatch.setattr(hands, "cursor", lambda: (5, 5))
    monkeypatch.setattr(hands, "scroll", lambda way, n: sent.append((way, n)))
    eye, done = live.Eye(), threading.Event()
    eye.scroll("up", 40, lambda: True)
    eye.jobs.put(done.set)
    assert done.wait(5) and sent == [("up", 15), ("up", 15), ("up", 10)]


def test_only_the_very_name_is_pressed_from_the_pixels(monkeypatch):
    client, pressed = {"address": "0xa"}, []
    monkeypatch.setattr(hands, "locked", lambda: False)
    monkeypatch.setattr(hands, "cursor", lambda: (5, 5))
    monkeypatch.setattr(hands, "hypr", lambda what: client)

    def act(self, screen, step, element):
        if screen.source == "atspi":
            raise reflex.Placeless("no place")
        pressed.append(element.text)
    monkeypatch.setattr(reflex.Reflex, "act", act)
    monkeypatch.setattr(reflex.Reflex, "guard", lambda *a: None)
    seen = []
    monkeypatch.setattr(reflex.Reflex, "look", lambda self, pixels=False: reflex.Screen(client, [], list(seen), "pixels"))
    target = thing("Display", box=None)
    view = live.View("settings", [target], reflex.Screen(client, [], [target], "atspi"))
    seen[:] = [thing("Display brightness")]
    assert live.Eye()._press(target, view, lambda: True)["ok"] is False and pressed == []
    seen.append(thing("Display"))
    assert live.Eye()._press(target, view, lambda: True)["ok"] is True and pressed == ["Display"]


def test_what_comes_after_the_name_is_done_once_it_is_there():
    made = Talk("Display", "Storage")
    made.eye.hold = True
    made.say("scroll to storage and open the display")
    assert made.mind.words is None and made.pressed == []
    made.eye.hold = False
    made.eye.held.pop()()
    made.s.drain()
    assert made.wait(0.3).pressed == ["Display"]
    made.say("scroll to storage and open the display and make it louder")
    assert made.mind.asked[-1][2] == ['scrolled to "storage"', 'pressed "Display"']


def test_an_order_before_it_is_done_first():
    made = Talk("Display")
    made.eye.hold = True
    made.say("open the display and scroll to storage", over=True)
    assert made.eye.sought == []
    made.eye.hold = False
    made.eye.held.pop()()
    made.s.drain()
    made.wait(0.5)
    assert made.pressed == ["Display"] and made.eye.sought == [(("storage",), None)]


def test_stop_ends_it_and_his_hand_too():
    for stop in (lambda made: made.say("scroll to storage and open stop"), lambda made: made.s.post("hand", "mouse")):
        made = Talk("Display")
        made.eye.hold = True
        made.say("scroll to storage and open")
        stop(made)
        made.s.drain()
        made.eye.held.pop()()
        made.s.drain()
        assert made.ring.now is None and made.s.acting is None and made.s.ended is None


def test_a_name_that_is_not_there_is_said_so_and_nothing_is_pressed():
    made = Talk("Display")
    made.eye.finds = lambda words, way: {"ok": False, "why": "not there", "turns": 0}
    made.say("scroll to the moon", over=True)
    assert made.ring.now == ("lost", None) and made.pressed == [] and made.told[-1]["acted"] is True


def test_it_is_taken_back_by_as_many_notches():
    made = Talk("Display").say("scroll to storage", over=True).say("not that", line="b")
    assert made.eye.scrolled == ["up"] and made.s.acts.last() is None


def test_it_keeps_scrolling_until_he_says_stop_and_gives_back_what_went_past():
    made = Talk(thing("Display", box=None)).say("keep scrolling down").wait(2)
    turned = len(made.eye.scrolled)
    assert 6 <= turned <= 8 and set(made.eye.scrolled) == {"down"}
    made.say("keep scrolling down stop", after=0)
    assert made.eye.scrolled[turned:] == ["up"] and made.s.ended is None
    assert made.wait(2).eye.scrolled[turned:] == ["up"]


def test_slowly_after_a_scroll_goes_on():
    made = Talk("Display").say("scroll up").say("scroll up slowly").wait(1)
    assert len(made.eye.scrolled) > 3 and set(made.eye.scrolled) == {"up"}
    made.s.post("hand", "key")
    made.s.drain()
    at = len(made.eye.scrolled)
    assert made.wait(1).eye.scrolled[at:] == []


def test_it_stops_by_itself_where_the_list_ends_and_when_something_is_pressed():
    made = Talk("Display")
    made.s.view.screen = reflex.Screen({}, [], [thing("Row 9")], "atspi")
    made.eye.view = made.s.view
    assert len(made.say("keep scrolling").wait(5).eye.scrolled) < 7 and made.s.rolling is None
    made = Talk("Display").say("keep scrolling").say("keep scrolling open the display").wait(0.3)
    at = len(made.eye.scrolled)
    assert made.pressed == ["Display"] and len(made.wait(1).eye.scrolled) == at


# ---------------------------------------------------------------- the wheel itself


class Hand:
    """A list of rows in a window 400 high, a row 20 high and a notch 50."""

    ROW, NOTCH = 20, 50

    def __init__(self, rows, at=0, more=0, dead=(), source="atspi"):
        self.rows, self.at, self.more, self.dead, self.source = rows, at, more, dead, source
        self.address, self.pointer, self.turned, self.looks = "0xa", None, [], 0
        self.cursor, self.locked, self.away = (5, 5), False, False

    def look(self, pixels=False):
        self.looks += 1
        end = len(self.rows) * self.ROW - 400
        if self.at >= end and self.more and self.looks % 2:
            self.rows, self.more = [*self.rows, *(f"Later {n}" for n in range(30))], self.more - 1
        shown = [thing(text, box=(0, n * self.ROW - self.at, 100, 18)) for n, text in enumerate(self.rows) if 0 <= n * self.ROW - self.at < 400]
        return reflex.Screen({"address": "0xa", "at": [0, 0], "size": [800, 400]}, [], shown, self.source)

    def wheel(self, way, notches):
        self.turned.append((way, notches, self.cursor))
        if self.cursor not in self.dead:
            end = max(0, len(self.rows) * self.ROW - 400)
            self.at = max(0, min(end, self.at + notches * self.NOTCH * (1 if way == "down" else -1)))


@pytest.fixture
def rig(monkeypatch):
    def make(*a, **more):
        hand = Hand(*a, **more)
        monkeypatch.setattr(hands, "locked", lambda: hand.locked)
        monkeypatch.setattr(hands, "cursor", lambda: hand.cursor)
        monkeypatch.setattr(hands, "move", lambda x, y: setattr(hand, "cursor", (x, y)))
        monkeypatch.setattr(hands, "scroll", hand.wheel)
        monkeypatch.setattr(hands, "hypr", lambda what: {"address": "0xb" if hand.away else "0xa"})
        monkeypatch.setattr(hands, "short", lambda client, monitors: {"x": 0, "y": 0, "w": 800, "h": 400})
        hand.now = 0.0

        def wait(seconds):
            hand.now += seconds
        hand.roll = lambda words, way=None, may=lambda: True: rolling.Roll(hand, may, clock=lambda: hand.now, wait=wait).to(words, way)
        return hand
    return make


ROWS = [f"Row {n}" for n in range(500)]


def test_a_long_list_stops_at_the_name(rig):
    hand = rig(ROWS)
    got = hand.roll(["Row 250"])
    assert got.ok and got.element.text == "Row 250" and 0 <= got.element.box[1] < 400
    assert hand.cursor == (5, 5) and got.turns == sum(n for _, n, _ in hand.turned)
    assert hand.roll(["Row 20"]).element.text == "Row 20"


def test_a_name_in_view_needs_no_wheel(rig):
    hand = rig(ROWS)
    assert hand.roll(["Row 3"]).ok and hand.turned == []


def test_a_list_that_fetches_more_at_its_end_goes_on(rig):
    assert rig(ROWS[:40], more=2).roll(["Later 25"]).ok


@pytest.mark.parametrize("rows,at", [(100, 500), (60, 300), (100, 700), (100, 0), (100, 1600), (200, 1350)])
def test_a_name_that_is_nowhere_leaves_the_list_as_it_was(rig, rows, at):
    hand = rig(ROWS[:rows], at=at)
    got = hand.roll(["Zebra"])
    assert not got.ok and got.why == "not there" and abs(hand.at - at) <= hand.NOTCH // 2 and got.turns == 0
    assert hand.now < 2 * rolling.LIMIT_S + 2


def test_a_window_that_does_not_scroll_counts_no_turns(rig):
    hand = rig(ROWS[:5])
    look = hand.look

    def slow(pixels=False):
        hand.now += 0.45
        return look()
    hand.look = slow
    assert hand.roll([], "down").turns == 0


def test_the_wheel_turns_over_the_list_that_moves(rig):
    hand = rig(ROWS, dead={(400, 200)})
    assert hand.roll(["Row 60"]).ok
    assert hand.turned[0][2] == (400, 200) and hand.turned[-1][2] == (100, 200)


@pytest.mark.parametrize("change,why", [({"locked": True}, "locked"), ({"cursor": (300, 300)}, "mouse"), ({"away": True}, "another window")])
def test_the_lock_his_hand_and_another_window_stop_it(rig, change, why):
    hand, calls = rig(ROWS), []

    def may():
        calls.append(1)
        if len(calls) == 3:
            vars(hand).update(change)
        return True
    got = hand.roll(["Row 499"], may=may)
    assert not got.ok and got.why == why and len(hand.turned) == 2


def test_it_does_nothing_on_a_locked_screen_or_once_he_said_no(rig):
    hand = rig(ROWS)
    assert hand.roll(["Row 499"], may=lambda: False).why == "halted" and hand.turned == []
    hand.locked = True
    assert hand.roll(["Row 499"]).why == "locked" and hand.looks == 1


def test_scrolling_uses_mouse_wheel_never_atspi_scroll_to(rig, monkeypatch):
    hand = rig(ROWS)
    frame = SimpleNamespace(get_name=lambda: "", get_child_count=lambda: 1)
    row = SimpleNamespace(get_name=lambda: "Row 400", get_child_count=lambda: 0)
    frame.get_child_at_index = lambda n: row
    row.scroll_to = mock.Mock(side_effect=AssertionError("AT-SPI scroll_to forbidden"))
    look, tree = hand.look, SimpleNamespace(_frame=lambda: frame, map=lambda box: box)

    def with_tree(pixels=False):
        screen = look()
        screen.tree = tree
        return screen
    hand.look = with_tree
    got = hand.roll(["Row 400"])
    assert got.ok and not got.asked and len(hand.turned) > 0
    row.scroll_to.assert_not_called()


def test_without_places_the_pixels_are_read(rig):
    hand, asked = rig(ROWS), []
    look = hand.look

    def seen(pixels=False):
        asked.append(pixels)
        screen = look()
        if not pixels:
            for e in screen.elements:
                e.box = None
        return screen
    hand.look = seen
    assert hand.roll(["Row 60"]).ok and asked[0] is False and all(asked[1:])


# ---------------------------------------------------------------- the reflex's own step


def test_a_scroll_step_needs_words_or_a_way():
    steps = reflex.validate({"steps": [{"do": "scroll", "words": "Storage"}, {"do": "scroll", "way": "down"}]})
    assert steps[0]["words"] == ["Storage"] and steps[0]["want"] and steps[1]["way"] == "down"
    with pytest.raises(reflex.HandBack):
        reflex.validate({"steps": [{"do": "scroll"}]})


# ---------------------------------------------------------------- the apps that only list their controls when asked


class Bus:
    def __init__(self, on=False):
        self.on, self.set = on, []

    def __call__(self, cmd, timeout=None):
        if "set-property" in cmd:
            self.on = cmd[-1] == "true"
            self.set.append(self.on)
        return SimpleNamespace(returncode=0, stdout=f"b {'true' if self.on else 'false'}\n")


def test_apps_list_their_controls_only_while_a_session_lasts(tmp_path, monkeypatch):
    bus = Bus()
    monkeypatch.setattr(hands, "_run", bus)
    live.Listing(tmp_path / "on").on()
    assert bus.on is True
    # That session broke off. The next one puts it right.
    again = live.Listing(tmp_path / "on")
    again.on()
    again.off()
    assert bus.on is False and not (tmp_path / "on").exists()


def test_somebody_who_has_it_on_all_day_keeps_it(tmp_path, monkeypatch):
    bus = Bus(on=True)
    monkeypatch.setattr(hands, "_run", bus)
    listing = live.Listing(tmp_path / "on")
    listing.on()
    listing.off()
    assert bus.on is True and bus.set == []


def test_a_rolling_view_knows_where_things_stand():
    assert window("A").spot() == (("A", (10, 10, 80, 20)),)
    assert window(thing("A", box=None)).spot() is None


def test_numbers_are_never_read_loosely():
    assert rolling.named("Show plant 6", ["Show plant 60"]) == 0 and rolling.named("Show plant 60", ["Show plant 60"]) == 1
    assert rolling.named("Settinqs", ["Settings"]) < 1 and rolling.named("Printers", ["printers page", "printers"]) == 1


def test_a_terminal_is_handed_back(monkeypatch):
    client = {"address": "0xa", "class": "foot", "at": [0, 0], "size": [10, 10]}
    monkeypatch.setattr(hands, "resolve", lambda window: (client, []))
    monkeypatch.setattr(hands, "short", lambda *a: {"x": 0, "y": 0, "w": 10, "h": 10, "visible": True})
    monkeypatch.setattr(reflex.Reflex, "by_tree", lambda *a: reflex.Screen(client, [], [], "atspi"))
    with pytest.raises(reflex.HandBack, match="terminal"):
        reflex.Reflex("front").look()
