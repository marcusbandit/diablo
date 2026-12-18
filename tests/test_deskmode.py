import json

import pytest

from voice import deskmode


@pytest.mark.parametrize("line", [
    "Diablo, open Firefox", "Can you go to the second tab, please?", "Milim, scroll down", "Hey Diablo, could you press enter",
    "go there", "close this and go back", "select the third one", "move this window to the left", "ダークモードを開いてください。",
    "Diablo, åbn indstillinger", "then click the blue button"])
def test_an_order_for_the_desktop_is_told_by_its_opening_words(line):
    assert deskmode.looks(line)


@pytest.mark.parametrize("line", [
    "", "Diablo", "What is the weather tomorrow?", "open question, what do you think", "close to the station is there a cafe",
    "go to bed early", "type of animal is this", "remind me to open the window tomorrow", "move my meeting to Friday",
    "turn the lights off", "駅の近くに開いてる店ある?"])
def test_anything_else_is_conversation(line):
    assert not deskmode.looks(line)


def test_the_first_words_of_an_order_start_the_mode_and_a_plain_line_does_not():
    assert not deskmode.words("a", "What is the weather", "diablo", now=100)
    assert not deskmode.on(now=100)
    assert deskmode.words("b", "Open the", "milim", now=100)
    state = deskmode.read()
    assert deskmode.on(now=100) and state["persona"] == "milim" and state["since"] == 100
    assert state["line"] == {"id": "b", "text": "Open the", "state": "live", "at": 100}


def test_while_it_is_on_every_line_goes_in_the_field():
    deskmode.touch("diablo", now=100)
    assert deskmode.words("c", "What does that switch do?", "diablo", now=110)
    assert deskmode.read()["line"]["text"] == "What does that switch do?"
    assert deskmode.read()["since"] == 100


def test_it_ends_by_itself_after_the_last_thing_done():
    deskmode.touch(now=100)
    assert deskmode.on(now=100 + deskmode.LINGER_S - 1)
    deskmode.touch(now=110)
    assert deskmode.on(now=110 + deskmode.LINGER_S - 1)
    assert not deskmode.on(now=110 + deskmode.LINGER_S + 1)


def test_speech_control_holds_it_until_it_is_over():
    deskmode.hold(True, "diablo", now=100)
    assert deskmode.on(now=5000)
    deskmode.hold(False, now=5000)
    assert not deskmode.on(now=5000)
    assert deskmode.read()["line"] is None


def test_the_line_goes_from_live_to_said_to_done():
    deskmode.words("a", "open fire fox", now=100)
    deskmode.said("a", "Open Firefox.", now=101)
    assert deskmode.read()["line"]["state"] == "said"
    assert deskmode.read()["line"]["text"] == "Open Firefox."
    deskmode.touch(now=102)
    assert deskmode.read()["line"]["state"] == "done"


def test_live_words_that_come_late_never_take_the_transcription_back():
    deskmode.words("a", "open fire fox", now=100)
    deskmode.said("a", "Open Firefox.", now=101)
    assert not deskmode.words("a", "open fire fox now", now=101.1)
    assert deskmode.read()["line"]["text"] == "Open Firefox."
    assert deskmode.words("b", "open", now=102)


def test_one_step_of_many_by_hand_leaves_his_words_up_and_a_second_act_does_not_bring_them_back():
    deskmode.EARS.write_text('{"state": "thinking"}')
    deskmode.said("a", "Open the settings and turn on dark mode.", now=100)
    deskmode.touch_by_hand(now=101)
    assert deskmode.read()["line"]["state"] == "said"
    deskmode.touch(now=102)
    deskmode.touch(now=120)
    assert deskmode.read()["line"] == {"id": "a", "text": "Open the settings and turn on dark mode.", "state": "done", "at": 102}


def test_noise_leaves_the_field_but_only_its_own_line():
    deskmode.words("a", "open this", now=100)
    deskmode.unsay("b", now=100)
    assert deskmode.read()["line"]
    deskmode.unsay("a", now=100)
    assert deskmode.read()["line"] is None
    assert not deskmode.words("a", "open this one", now=100.1)
    assert not deskmode.words("b", "open", now=100.1)


def test_a_line_cut_off_when_the_mode_ends_does_not_start_it_again():
    deskmode.hold(True, now=100)
    deskmode.words("a", "scroll", now=101)
    deskmode.hold(False, now=102)
    assert not deskmode.words("a", "scroll down", now=102.1)
    deskmode.words("b", "open", now=103)
    deskmode.end(now=104)
    assert not deskmode.words("b", "open the", now=104.1)
    assert not deskmode.on(now=104.1)


def test_talk_lets_the_mode_run_out_and_an_order_makes_it_last():
    deskmode.touch(now=100)
    deskmode.words("a", "nice weather today", now=124)
    assert not deskmode.on(now=126)
    assert deskmode.words("a", "nice weather today is it not", now=126), "the line it began with still shows"
    assert not deskmode.words("b", "I had soup", now=127)
    deskmode.touch(now=200)
    deskmode.words("c", "scroll down", now=224)
    assert deskmode.on(now=230)


@pytest.mark.parametrize("ears, counts", [
    ({"state": "thinking"}, True), ({"state": "asleep", "loop": True}, True), ({"state": "asleep"}, False), (None, False), ([], False)])
def test_background_work_on_the_desktop_never_puts_the_field_up(ears, counts):
    if ears is not None:
        deskmode.EARS.write_text(json.dumps(ears))
    assert deskmode.touch_by_hand(now=100) is counts
    assert deskmode.on(now=101) is counts


def test_a_broken_file_is_just_off():
    deskmode.FILE.write_text("[1")
    assert not deskmode.on()
    deskmode.FILE.write_text("[1]")
    assert not deskmode.on()
    assert deskmode.touch()


@pytest.mark.parametrize("said, reply, plain", [
    ("Open Firefox", "Done, sir. Firefox is open.", True),
    ("Open Firefox", "Opened it, sir.", True),
    ("Open Firefox", "Right away, sir.", True),
    ("Open Firefox", "All done.", True),
    ("Open the second one", "There you go.", True),
    ("Firefoxを開いて", "開きました。", True),
    ("Åbn Firefox", "Færdig, sir.", True),
    ("Open the calendar and tell me when the dentist is", "Thursday at 14:30, sir.", False),
    ("Open the calendar and tell me when the dentist is", "Opened. Thursday at 14:30, sir.", False),
    ("Open the battery page", "Forty percent, sir.", False),
    ("Open the battery page", "There are three of them, sir.", False),
    ("Open Firefox", "I couldn't find it.", False),
    ("Open the file", "Which one, sir?", False),
    ("What does this do?", "It is done.", False),
    ("Open the mail", "It is open. " * 12, False),
    (None, "Done.", False)])
def test_only_a_plain_done_needs_no_card(said, reply, plain):
    assert deskmode.plain_done(said, reply) is plain


@pytest.mark.parametrize("reply", ["Done, sir.", "Opened.", "There you go!", "Right away, sir.", "It's done.", "開きました。"])
def test_a_reply_that_only_says_it_was_done_stays_off_the_screen_during_computer_control(reply):
    assert deskmode.chatter(reply)
    deskmode.set_live_message(reply, now=100)
    assert deskmode.read().get("message") is None


def test_chatter_never_takes_down_an_answer_he_is_still_reading():
    deskmode.set_live_message("Fourteen degrees and dry.", now=100)
    deskmode.set_live_message("Done, sir.", now=101)
    assert deskmode.read()["message"] == {"text": "Fourteen degrees and dry.", "at": 100}


@pytest.mark.parametrize("reply", [
    "Fourteen degrees and dry until the evening.", "I couldn't find a Bluetooth page, sir.", "Done, but the mail had no subject.",
    "Your next meeting is at three.", "Up to fourteen degrees today, sir.", "Yes, it is open until nine tonight.",
    "Done. Your next meeting is at three.", "Back at five, sir.", "明日は晴れで、最高気温は十四度になりました。"])
def test_an_answer_he_asked_for_is_kept_for_its_card(reply):
    deskmode.set_live_message(reply, now=100)
    assert deskmode.read()["message"] == {"text": reply, "at": 100}
