"""Words in live mode that used to be read wrong: a yes for a held button, a stop inside a search, a pause right after an
act, going back by seconds, and two controls that fit equally well (voice/live.py, voice/livequeue.py)."""

from test_live import Eye, Talk, thing, window

from voice import live, livequeue


class Approving(Eye):
    def __init__(self, view):
        super().__init__(view)
        self.approved = []

    def press(self, target, view, may, back, approved=False):
        self.approved.append(approved)
        super().press(target, view, may, back)


def held(*things):
    made = Talk(*things)
    made.eye = Approving(made.eye.view)
    made.eye.clock = lambda: made.now
    made.s.eye = made.eye
    return made


def test_a_risky_button_is_held_and_a_spoken_yes_presses_it():
    made = held("Send", "Draft")
    made.say("press send").wait(0.3)
    assert made.pressed == [] and made.ring.now == ("hold", "Send")
    made.say("yes", line="b", over=True).wait(0.3)
    assert made.pressed == ["Send"] and made.eye.approved == [True]


def test_a_yes_waits_for_the_end_of_the_line():
    made = held("Send", "Draft")
    made.say("press send").wait(0.3)
    made.say("yes", line="b").wait(0.3)
    assert made.pressed == []
    made.say("yes go ahead", line="b", over=True).wait(0.3)
    assert made.pressed == ["Send"]


def test_a_yes_long_after_the_hold_presses_nothing():
    made = held("Send", "Draft")
    made.say("press send").wait(0.3)
    made.now += live.HELD_S + 1
    made.say("yes", line="b", over=True).wait(0.3)
    assert made.pressed == []


def test_a_no_after_the_hold_forgets_it():
    made = held("Send", "Draft")
    made.say("press send").wait(0.3)
    made.say("no", line="b", over=True).wait(0.3)
    made.say("yes", line="c", over=True).wait(0.3)
    assert made.pressed == []


def test_a_yes_never_lets_a_password_field_through():
    field = thing("Password", "password")
    try:
        live.vet(field, None, approved=True)
    except live.reflex.HandBack:
        return
    raise AssertionError("a password field went through")


def test_yes_words():
    for said in ("yes", "Yes.", "yeah do it", "ok yes", "go ahead", "ja", "gør det", "はい"):
        assert live.YES.match(said), said
    for said in ("yes and then open the mail", "yesterday", "no"):
        assert not live.YES.match(said), said


def test_a_stop_word_inside_a_search_is_part_of_the_search():
    for said in ("search for no time to die", "search for stop motion videos", "type wait for me"):
        assert live.IN_QUERY.search(said[:said.index(next(w for w in ("no ", "stop", "wait") if w in said))]), said
    assert not live.IN_QUERY.search("search for cats, ")


def test_pause_right_after_an_act_is_the_video_not_a_stop():
    made = Talk("Display", "Sound").say("open the display").wait(0.3)
    assert made.pressed == ["Display"]
    ln = made.s.line
    ln.tokens = live.pieces("pause")
    ln.handled = 0
    assert made.s.halted(ln) == 0


def test_go_back_by_seconds_is_not_taking_the_last_thing_back():
    for said in ("go back ten seconds", "go back 10 seconds", "go back a few seconds", "go back 30 secs"):
        assert not live.GO_BACK.match(said), said
    for said in ("go back", "no go back", "go back please"):
        assert live.GO_BACK.match(said), said


def test_actually_go_back_to_a_place_is_an_order_not_a_cancel():
    assert livequeue.parse_cancel_replace("actually, go back to YouTube") == (False, "")
    assert livequeue.parse_cancel_replace("actually go back")[0] is True


def test_a_tie_is_picked_nearest_the_pointer():
    view = window(thing("More", box=(10, 10, 50, 20)), thing("More", box=(10, 300, 50, 20)))
    view.pointer = (30, 310)
    made = Talk()
    made.eye.view = view
    made.s.look()
    made.s.drain()
    made.say("open more").wait(0.5)
    assert made.eye.boxes == [[10, 300, 50, 20]]
