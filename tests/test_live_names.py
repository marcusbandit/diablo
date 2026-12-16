"""A live session on names said in full: code settles them, with no judge asked which (voice/live.py, named)."""

import pytest
from test_live import Talk, thing

from voice import live


def found(text, *names, start=0, going=False):
    got = live.named(live.pieces(text), start, [thing(n) for n in names], going)
    return got and (got[0].text, live.joined(live.pieces(text)[start:got[1]]), got[2])


@pytest.mark.parametrize("text, label, order", [
    ("open the display", "Display", "open the display"), ("Can you open the display page and then", "Display", "Can you open the display page"),
    ("go to sound effects", "Sound effects", "go to sound effects"), ("switch over to the history tab", "History", "switch over to the history tab"),
    ("show me the display", "Display", "show me the display"), ("åbn skærm", "Skærm", "åbn skærm"), ("gå til lyd og", "Lyd", "gå til lyd"),
    ("設定を開いて", "設定", "設定"), ("サウンドのページに行って", "サウンド", "サウンド"),
    ("open the updates page no wait the account page", "Account", "open the updates page no wait the account page"),
    ("open the updates then press account", "Updates", "open the updates"), ("open the account page and delete the account", "Account", "open the account page")])
def test_an_order_with_an_exact_name_needs_no_judge(text, label, order):
    names = ["Display", "Sound effects", "History", "Skærm", "Lyd", "設定", "サウンド", "Updates", "Account"]
    assert found(text, *names) == (label, order, True)


@pytest.mark.parametrize("text", [
    "the display is nice today", "don't open the display", "do not open the display", "when I open the display it blinks", "I was at the display",
    "open", "open the", "open the telescope", "no the display", "then the display", "delete the display", "設定がきれい", "turn the display off"])
def test_anything_less_is_left_to_the_judges(text):
    assert found(text, "Display", "設定") is None


def test_a_no_or_a_then_counts_only_when_something_was_going_on():
    assert found("no, the account", "Account", going=True)[0] == "Account"
    assert found("then to bluetooth", "Bluetooth", going=True)[0] == "Bluetooth"


def test_two_with_the_same_name_are_left_to_the_judges():
    assert found("open more", "More", "More") is None


def test_a_name_that_starts_another_is_not_sure_until_the_next_word():
    assert found("open sound", "Sound", "Sound effects")[2] is False
    assert found("open sound eff", "Sound", "Sound effects")[2] is False
    assert found("open sound and", "Sound", "Sound effects") == ("Sound", "open sound", True)
    assert found("open sound effects", "Sound", "Sound effects") == ("Sound effects", "open sound effects", True)


def test_it_is_pressed_at_once_and_nobody_is_asked_which():
    talk = Talk("Display", "Sound").say("open the display")
    assert talk.pressed == ["Display"] and talk.mind.asked == [] and talk.jev.asked == []
    assert talk.log.rows[0]["by"] == "name"
    talk.say("open the display page").wait(1)
    assert talk.pressed == ["Display"] and talk.mind.asked == []


def test_a_whole_sentence_at_once_is_worked_in_order():
    talk = Talk("Sound", "Storage", "History").say("go to the sound page and then open storage, then history", over=True).wait(1)
    assert talk.pressed == ["Sound", "Storage", "History"]
    assert talk.told == [{"line": "a", "acted": True, "said": ""}]


def test_a_correction_in_the_same_breath_presses_only_the_last():
    assert Talk("Updates", "Account").say("open the updates page no wait the account page").wait(1).pressed == ["Account"]
    talk = Talk("Updates", "Account").say("open the updates page").say("open the updates page no wait the account").wait(1)
    assert talk.pressed == ["Updates", "Account"]


def test_a_name_that_may_go_on_waits_for_the_rest():
    talk = Talk("Sound", "Sound effects").say("open sound")
    assert talk.pressed == []
    assert talk.say("open sound effects").pressed == ["Sound effects"]
    assert Talk("Sound", "Sound effects").say("open sound").wait(0.9).pressed == ["Sound"]


@pytest.mark.parametrize("label", ["Delete account", "Send", "Buy now", "Close", "Sign out", "Slet"])
def test_what_cannot_be_taken_back_is_only_ringed_and_the_rest_goes_on(label):
    talk = Talk(label, "Display").say(f"press {label.lower()} then open the display").wait(1)
    assert talk.pressed == ["Display"]
    assert [r["what"] for r in talk.log.rows] == ["held", "act"]


def test_it_waits_for_the_harmless_check_like_any_press():
    talk = Talk("Display")
    talk.jev.silent = True
    assert talk.say("open the display").wait(1).pressed == []
    talk = Talk("Display")
    talk.jev.risky = {"Display"}
    assert talk.say("open the display").wait(1).pressed == [] and talk.ring.now == ("hold", "Display")


def test_a_scroll_leaves_what_comes_after_it():
    talk = Talk("Printers").say("scroll down a bit then open printers").wait(1)
    assert talk.eye.scrolled == ["down"] and talk.pressed == ["Printers"]


def test_the_judges_hear_only_what_a_press_left_over():
    talk = Talk("Account", "Nickname").say("open the account and then whatever comes first").wait(0.2)
    assert talk.pressed == ["Account"]
    assert talk.mind.words == "and then whatever comes first"


def test_a_switch_still_waits_for_a_pause():
    talk = Talk(thing("Night light", "switch")).say("press night light")
    assert talk.pressed == []
    assert talk.wait(0.7).pressed == ["Night light"]
