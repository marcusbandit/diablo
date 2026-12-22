"""The ears' end of a live session: how it starts, whose words reach it, and what becomes of a line (voice/modules/live/livedesk.py)."""

import json
import sys
import threading
import time
from unittest import mock

import numpy as np
import pytest

from voice import ears, livewords, timeline
from voice.modules.live import livedesk

BLOCK = np.full(1280, 0.5, dtype=np.float32)


@pytest.mark.parametrize("line", ["Diablo, live.", "Diablo, live please.", "Milim, go live", "live session", "Diablo, start a live session please.", "Hey Diablo, live mode.",
                                  "Go live.", "start live mode", "Diablo, life."])
def test_asking_for_it(line):
    assert livedesk.wanted(line)


@pytest.mark.parametrize("line", ["Where does he live?", "live", "Diablo, is the stream live?", "Diablo, open the live stream", "the live version is better",
                                  "Diablo, turn on the light", "Diablo, play some live music", "life", ""])
def test_everything_else_that_has_the_word_in_it(line):
    assert not livedesk.wanted(line)


@pytest.mark.parametrize("line", ["Live.", "live", "Go live.", "Life.", "Alive.", "Live please.", "Live mode."])
def test_the_name_that_woke_the_ears_is_not_in_the_line(line):
    assert livedesk.wanted(line, named=True) and ears.early_local(line) == {"local": "live"}


@pytest.mark.parametrize("line", ["Play.", "Where does he live?", "live music please", "Life is good.", "Open the live stream.", ""])
def test_nothing_longer_counts_after_the_name_either(line):
    assert not livedesk.wanted(line, named=True)


@pytest.mark.parametrize("line", ["Live.", "Go live.", "Diablo, live."])
def test_a_woken_turn_that_heard_only_live_opens_the_session(line):
    heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, line)
    tl = timeline.Timeline("wake")
    tl.mark("fired")
    asked = mock.Mock(side_effect=AssertionError("it went on as a request"))
    with mock.patch.multiple(ears, record=mock.Mock(return_value=heard), talk_ok=mock.Mock(return_value=(True, 1.0)), sound_slack=mock.Mock(return_value=0.0),
                             set_state=mock.DEFAULT, chime=mock.DEFAULT, recordings=mock.DEFAULT, surroundings=mock.DEFAULT,
                             tour_line=mock.Mock(return_value=None), local_line=asked, answer_or_background=asked), \
            mock.patch.object(ears.speakers, "Hold"):
        got = ears.turn(None, mock.Mock(get=lambda: {}), None, None, woke_at=10.0, tl=tl)
    assert got == ears.LIVE_SESSION and ears.again(got, {})[0]


def test_bare_live_in_a_followup_window_does_not_open_a_session():
    assert ears.early_local("Live.", named=False) is None
    assert not livedesk.wanted("Live.", named=False)
    heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, "Live.")
    tl = timeline.Timeline("follow-up")
    asked = mock.Mock(return_value="handled")
    with mock.patch.multiple(ears, record=mock.Mock(return_value=heard), talk_ok=mock.Mock(return_value=(True, 1.0)), sound_slack=mock.Mock(return_value=0.0),
                             set_state=mock.DEFAULT, chime=mock.DEFAULT, recordings=mock.DEFAULT, surroundings=mock.DEFAULT,
                             tour_line=mock.Mock(return_value=None), local_line=asked, say_answer=mock.Mock(return_value=False)), \
            mock.patch.object(ears.speakers, "Hold"):
        got = ears.turn(None, mock.Mock(get=lambda: {}), None, None, window=8.0, tl=tl)
    assert got is False and asked.called


ECHO = r"""
import json, sys
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    said = json.loads(line)
    if said.get("over"):
        print(json.dumps({"line": said["line"], "acted": "open" in said["text"], "said": "talk" if "friday" in said["text"] else ""}), flush=True)
    if said.get("stop") or said.get("text") == "stop":
        print(json.dumps({"ended": "he said stop"}), flush=True)
        break
"""


@pytest.fixture
def desk():
    made = livedesk.Desk(lambda audio: (True, 0.9), command=[sys.executable, "-c", ECHO])
    assert made.start() and livedesk.wait_ready(made)
    yield made
    made.stop("the test is over")


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


def test_a_line_goes_in_and_its_fate_comes_back(desk):
    assert desk.over("a", "open the display") == {"line": "a", "acted": True, "said": ""}
    assert desk.over("b", "he comes on friday")["said"] == "talk"
    assert desk.running()
    desk._send({"line": "c", "text": "stop"})
    assert until(lambda: not desk.running()) and desk.ended == "he said stop"
    assert desk.over("d", "open it") == {}


def test_a_program_that_breaks_off_ends_the_session():
    made = livedesk.Desk(lambda audio: (True, None), command=[sys.executable, "-c", "pass"])
    assert made.start()
    assert until(lambda: not made.running())
    assert made.ended == "it broke off"
    assert not livedesk.Desk(None, command=["/nonexistent/live"]).start()


class Check:
    """The voice check as the test wants it, one answer for each look."""

    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def __call__(self, audio):
        self.seen.append(len(audio))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def spoken(voice, sent, *words):
    for text in words:
        voice.hear(BLOCK)
        voice.words(text)
        assert until(lambda: not voice.busy)
    return sent


def test_words_wait_until_they_are_his():
    sent, check = [], Check((False, 0.3), (True, 0.8))
    voice = livedesk.Voice("a", check, lambda line, text: sent.append(text))
    assert spoken(voice, sent, "open") == []
    assert spoken(voice, sent, "open the", "open the display") == ["open the", "open the display"]
    assert len(check.seen) == 2, "once they are his nobody asks again"


def test_somebody_else_in_the_room_moves_nothing():
    sent = []
    assert spoken(livedesk.Voice("a", Check((False, 0.2)), lambda line, text: sent.append(text)), sent, "open", "open the", "open the display") == []


def test_talk_too_short_to_tell_passes_and_is_asked_again():
    sent, check = [], Check((True, None), (False, 0.3))
    assert spoken(livedesk.Voice("a", check, lambda line, text: sent.append(text)), sent, "open", "open the") == ["open"]


def test_a_failing_check_lets_nothing_through():
    sent = []
    voice = livedesk.Voice("a", mock.Mock(side_effect=RuntimeError), lambda line, text: sent.append(text))
    assert spoken(voice, sent, "open") == []


class Desk(livedesk.Desk):
    def __init__(self, **answer):
        super().__init__(None)
        self.answer, self.dropped, self.lines = answer, [], []

    def over(self, line, text):
        self.lines.append(text)
        return self.answer

    def drop(self, line):
        self.dropped.append(line)

    def running(self):
        return self.ended is None


@pytest.fixture
def quiet(monkeypatch):
    for name in ("feedback", "recordings", "speakers"):
        monkeypatch.setattr(ears, name, mock.MagicMock())
    monkeypatch.setattr(ears, "set_state", mock.Mock())
    monkeypatch.setattr(ears, "locked", lambda: False)
    monkeypatch.setattr(ears, "talk_ok", lambda audio, cfg, slack=0.0: (True, 0.9))


def heard(text, desk, monkeypatch, plain=None, ok=True):
    """A finished line, as live_loop hands it on. (its timeline, the control call)"""
    tl = timeline.Timeline("live")
    monkeypatch.setattr(tl, "save", lambda: None)
    tl.live = mock.Mock(id="line-1", section="diablo", keep=False)
    control = mock.Mock(return_value=plain or {})
    monkeypatch.setattr(ears, "control", control)
    monkeypatch.setattr(ears, "run_act", mock.Mock())
    monkeypatch.setattr(ears, "transcribe", mock.Mock(return_value=text))
    if not ok:
        monkeypatch.setattr(ears, "talk_ok", lambda audio, cfg, slack=0.0: (False, 0.2))
    ears.live_heard({}, ears.Heard(BLOCK, True), tl, desk, True)
    return tl, control


def test_a_line_the_session_worked_is_kept_and_runs_nothing_else(quiet, monkeypatch):
    tl, control = heard("Open the display page.", Desk(acted=True), monkeypatch)
    control.assert_not_called()
    assert tl.live.keep is True and tl.info["outcome"] == "live session"


def test_his_voice_is_never_transcribed_in_the_cloud(quiet, monkeypatch):
    heard("Open the display page.", Desk(acted=True), monkeypatch)
    assert not ears.transcribe.call_args.kwargs.get("fallback")


def test_a_stranger_is_dropped_before_his_words_are_read(quiet, monkeypatch):
    desk = Desk()
    tl, control = heard("Open the display page.", desk, monkeypatch, ok=False)
    ears.transcribe.assert_not_called()
    assert desk.dropped == ["line-1"] and desk.lines == []
    tl.live.drop.assert_called_with("", True)


@pytest.mark.parametrize("act, runs", [("volume_up", True), ("workspace", True), ("close_window", False), ("enter", False), ("save", False)])
def test_a_plain_command_still_runs_but_never_one_that_closes_or_types(quiet, monkeypatch, act, runs):
    heard("Do the thing.", Desk(acted=False, said="wait"), monkeypatch, {"act": {"action": act}, "confidence": 0.99})
    assert ears.run_act.called is runs


def test_talk_is_left_alone(quiet, monkeypatch):
    tl, control = heard("He comes by on Friday.", Desk(acted=False, said="talk"), monkeypatch)
    control.assert_not_called()
    assert tl.live.keep is False


def test_a_line_said_to_him_by_name_goes_to_all_of_him(quiet, monkeypatch):
    desk = Desk(acted=False, said="talk")
    tl, control = heard("Diablo, what is on my calendar?", desk, monkeypatch)
    control.assert_not_called()
    assert desk.todo.get_nowait()[2] == "Diablo, what is on my calendar?"
    tl.live.drop.assert_not_called()


@pytest.mark.parametrize("acted", [True, False])
def test_a_question_goes_to_all_of_him_without_a_name_and_only_the_question(quiet, monkeypatch, acted):
    desk = Desk(acted=acted, said="", asks="what is on tomorrow")
    tl, _ = heard("Open the display and what is on tomorrow?", desk, monkeypatch)
    assert desk.todo.get_nowait()[2] == "what is on tomorrow"
    tl.live.drop.assert_not_called()


def test_a_question_that_is_a_plain_command_is_just_done(quiet, monkeypatch):
    desk = Desk(acted=False, said="", asks="play the next song")
    heard("Play the next song.", desk, monkeypatch, {"act": {"action": "next"}, "confidence": 0.99})
    assert ears.run_act.called and desk.todo.empty()


def test_no_picture_of_his_screen_goes_with_a_question(quiet, monkeypatch):
    asked = []
    monkeypatch.setattr(ears.surroundings, "lines", lambda: [])
    monkeypatch.setattr(ears.surroundings, "screenshot", mock.Mock(side_effect=AssertionError("a picture")))
    monkeypatch.setattr(ears, "answer_or_background", lambda work, tl, text: work(mock.MagicMock()))
    monkeypatch.setattr(ears, "answer_words", lambda cfg, text, context, shot, *a, **k: asked.append(shot))
    monkeypatch.setattr(ears.commands, "desktop_state", lambda: {})
    tl = timeline.Timeline("live")
    monkeypatch.setattr(tl, "save", lambda: None)
    ears.live_request(mock.Mock(), mock.Mock(), mock.Mock(), None, None, {}, tl, "Diablo, what is this on my screen?")
    assert asked == [None]


def test_the_loop_listens_on_from_where_the_last_line_ended(quiet, monkeypatch):
    made, afters = Desk(acted=True), []
    made.start, made.stop, made.hear, made.words = lambda: True, lambda why: None, mock.Mock(), mock.Mock()
    monkeypatch.setattr(livedesk, "Desk", lambda check: made)
    monkeypatch.setattr(ears, "listening", lambda: True)

    def record(mic, cfg, after, vad, **more):
        afters.append(after)
        assert more["live"].desk is made and "early" not in more and "probe" not in more
        assert more["ends"](1.0, None) and not more["ends"](0.9, None)
        if len(afters) == 3:
            made.ended = "he said stop"
            return ears.Heard(BLOCK, False)
        return ears.Heard(BLOCK, True, until=10.0 * len(afters))

    lines = []
    monkeypatch.setattr(ears, "record", record)
    monkeypatch.setattr(ears, "live_heard", lambda *args: lines.append(args))
    monkeypatch.setattr(livewords.LiveWords, "drop", lambda self, *a, **k: None)
    assert ears.live_loop(mock.Mock(), mock.Mock(get=lambda: {}), None, None) is False
    assert afters[1:] == [10.0, 20.0]
    assert until(lambda: len(lines) == 2)
    assert ears.deskmode.read()["held"] is False


def test_it_does_not_start_on_a_locked_screen(quiet, monkeypatch):
    monkeypatch.setattr(ears, "locked", lambda: True)
    monkeypatch.setattr(livedesk, "Desk", mock.Mock(side_effect=AssertionError))
    assert ears.live_loop(mock.Mock(), mock.Mock(get=lambda: {}), None, None) is False


def test_live_words_reach_the_desk_the_moment_they_are_read():
    """The words go from the reader straight to the session, not by way of the hub."""
    ours, theirs = __import__("socket").socketpair()
    got, desk = threading.Event(), mock.Mock()
    desk.words.side_effect = lambda line, text: got.set()
    live = livewords.LiveWords({}, connect=lambda: ours, send=mock.Mock(return_value=True))
    live.desk = desk
    live.feed(BLOCK)
    theirs.sendall(b'{"text": "open the display"}\n')
    assert got.wait(3)
    desk.words.assert_called_with(live.id, "open the display")
    desk.hear.assert_called()
    live.drop()
    theirs.close()


def test_asking_for_it_ends_the_turn_at_the_first_pause():
    assert ears.early_local("Diablo, live.") == {"local": "live"}
    assert ears.early_local("Diablo, live.", loop=True) is None


def test_a_session_that_died_leaves_no_ring(tmp_path):
    file = tmp_path / "live.json"
    file.write_text(json.dumps({"on": True, "pid": 40, "ring": {"box": [1, 2, 3, 4], "state": "hold"}, "intro": None}))
    livedesk._ring_off(41, file)
    assert json.loads(file.read_text())["on"] is True, "a newer session's ring is not touched"
    livedesk._ring_off(40, file)
    assert json.loads(file.read_text()) == {"on": False, "ring": None, "intro": None}
    livedesk._ring_off(40, tmp_path / "none.json")
    assert not (tmp_path / "none.json").exists()


def test_a_request_still_being_read_when_the_session_ends_is_not_lost(quiet, monkeypatch):
    made, asked = Desk(), []
    made.start, made.stop = lambda: True, lambda why: None
    monkeypatch.setattr(livedesk, "Desk", lambda check: made)
    monkeypatch.setattr(ears, "listening", lambda: True)

    def slow(cfg, heard, tl, desk, ours):
        time.sleep(0.3)
        desk.todo.put((cfg, tl, "Diablo, what is on my calendar?"))

    def record(*args, **more):
        made.ended = "locked"
        return ears.Heard(BLOCK, True, until=1.0)

    monkeypatch.setattr(ears, "record", record)
    monkeypatch.setattr(ears, "live_heard", slow)
    monkeypatch.setattr(ears, "live_request", lambda *args: asked.append(args[-1]))
    monkeypatch.setattr(livewords.LiveWords, "drop", lambda self, *a, **k: None)
    ears.live_loop(mock.Mock(), mock.Mock(get=lambda: {}), None, None)
    assert asked == ["Diablo, what is on my calendar?"]
