"""A line of his outlives the ears: kept while he says it, gone once handled, asked about after a crash."""

import json
import os
import signal
import stat
import subprocess
import sys
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voice import caught, ears, timeline

BLOCK = np.full(1280, 0.5, dtype=np.float32)
QUIET = np.zeros(1280, dtype=np.float32)


@pytest.fixture(autouse=True)
def nothing_left_over(monkeypatch):
    monkeypatch.setitem(caught._state, "held", False)
    monkeypatch.setattr(caught, "_open", {})
    monkeypatch.setattr(ears, "CUT", {"text": "", "kind": "", "question": "", "lines": [], "n": 0, "told": False})


@pytest.fixture
def cards(monkeypatch):
    shown = mock.Mock()
    monkeypatch.setattr(ears, "presence", shown)
    return shown


@pytest.fixture
def offers(monkeypatch):
    said, keys = [], set()

    def offer(text, ask=True, interview=False, persona=None, key=None):
        if key in keys:
            return True, ""
        keys.add(key)
        said.append((text, ask, persona))
        return True, ""

    monkeypatch.setattr(ears, "offer", offer)
    return said


@pytest.fixture
def reads(monkeypatch):
    """What speech to text makes of a recovered line, with his voice in it."""
    found = {"text": "make a list of the birds in the garden", "his": True, "seconds": []}

    def transcribe(audio, cfg, **more):
        assert not more.get("fallback")
        found["seconds"].append(len(audio) / caught.RATE)
        if isinstance(found["text"], Exception):
            raise found["text"]
        return found["text"]

    monkeypatch.setattr(ears, "transcribe", transcribe)
    monkeypatch.setattr(ears, "talk_ok", lambda audio, cfg, slack=0.0: (found["his"], 0.9))
    monkeypatch.setattr(ears, "CUT_READ_WAITS", (0, 0))
    return found


def files():
    return sorted(path.name for path in caught.folder().glob("*"))


def cut_off(seconds=4.0, **about):
    """A line the last run never finished."""
    line = caught.Line(**{"kind": "wake", "persona": "diablo", **about})
    for _ in range(int(seconds * 12.5)):
        line.feed(BLOCK)
    line._close()
    return line


class Settings:
    def get(self):
        return {}


class TestLine:
    def test_nothing_is_written_before_he_talks_and_then_the_lead_is_there_too(self):
        line = caught.Line()
        for _ in range(500):
            line.feed(QUIET, spoke=False)
        assert files() == []
        assert line._lead_n <= caught.LEAD_S * caught.RATE + len(QUIET)
        line.feed(BLOCK)
        audio = caught.left()[0].audio()
        assert caught.LEAD_S * caught.RATE <= len(audio) <= (caught.LEAD_S + 0.2) * caught.RATE
        assert audio[-1] == pytest.approx(0.5, abs=1e-3)

    def test_only_his_user_can_read_it(self):
        line = caught.Line()
        line.feed(BLOCK)
        assert stat.S_IMODE(caught.folder().stat().st_mode) == 0o700
        assert {stat.S_IMODE((caught.folder() / name).stat().st_mode) for name in files()} == {0o600}

    def test_a_long_line_is_kept_whole_and_never_grows_past_its_cap(self):
        line = caught.Line()
        ramp = np.linspace(-0.9, 0.9, 480 * 1000, dtype=np.float32).repeat(16)
        for at in range(0, len(ramp), 1280):
            line.feed(ramp[at:at + 1280])
        audio = caught.left()[0].audio()
        assert len(audio) == len(ramp)
        np.testing.assert_allclose(audio[::997], ramp[::997], atol=1e-4)
        assert not line._lead
        for _ in range(200 * 13):
            line.feed(BLOCK)
        assert len(caught.left()[0].audio()) <= caught.MAX_S * caught.RATE

    def test_a_block_costs_the_mic_loop_next_to_nothing(self):
        line = caught.Line()
        took = []
        for _ in range(400):
            began = time.perf_counter()
            line.feed(BLOCK)
            took.append(time.perf_counter() - began)
        assert np.median(took) < 0.002

    def test_a_handled_line_leaves_nothing(self):
        line = caught.Line("ears-1")
        line.feed(BLOCK)
        line.words("make a")
        assert len(files()) == 2
        caught.handled("ears-1")
        assert files() == []
        line.feed(BLOCK)
        line.words("make a list")
        assert files() == []
        assert caught._open == {}

    def test_a_stop_leaves_the_line_for_the_next_run(self):
        line = caught.Line()
        line.feed(BLOCK)
        caught.hold()
        line.done()
        assert len(caught.left()) == 1

    def test_words_that_could_not_be_written_leave_no_piece_behind(self):
        line = caught.Line()
        line.feed(BLOCK)
        with mock.patch.object(Path, "replace", side_effect=OSError(28, "No space left on device")):
            line.words("make a list")
        line.done()
        assert files() == []

    def test_old_lines_go_unread(self):
        cut_off()
        old = time.time() - caught.KEEP_S - 5
        for name in files():
            os.utime(caught.folder() / name, (old, old))
        assert caught.left() == []
        assert files() == []

    def test_without_the_memory_folder_nothing_is_kept_anywhere(self, monkeypatch, tmp_path):
        monkeypatch.setattr(caught, "folder", lambda: tmp_path / "gone" / "diablo-ears")
        line = caught.Line()
        line.feed(BLOCK)
        line.feed(BLOCK)
        line.done()
        assert caught.left() == []
        assert not (tmp_path / "gone").exists()

    def test_a_dictation_keeps_its_words_and_lets_the_sound_go(self):
        line = caught.Line(kind="dictation")
        line.settle("")
        assert files() == []
        line.feed(BLOCK)
        line.settle("dear Alex")
        line.feed(BLOCK)
        left = caught.left()[0]
        assert left.said == "dear Alex"
        assert len(left.audio()) == len(BLOCK)


CHILD = """
    import sys, time
    import numpy as np
    from voice import caught, ears, livewords, timeline

    class Mic:
        fed = 0
        def read(self, timeout=1.0):
            self.fed += 1
            if self.fed == 1000:
                print("talking", flush=True)
            if self.fed > 1000:
                time.sleep(0.01)
            return 10.0 + self.fed * 0.08, np.full(1280, 0.5, dtype=np.float32)

    class VAD:
        def reset(self): pass
        def prob(self, chunk): return 1.0

    tl = timeline.Timeline("wake")
    tl.note(persona="milim")
    live = ears.live_words({}, tl)
    ears.record(Mic(), {"ears.turn_max_s": 480}, 0.0, VAD(), live=live, tl=tl)
"""


class TestKilledInTheMiddle:
    def test_a_long_line_survives_the_kill_and_is_asked_about(self, tmp_path, monkeypatch, cards, offers, reads):
        run = tmp_path / "run"
        run.mkdir()
        env = {**os.environ, "XDG_RUNTIME_DIR": str(run), "HOME": str(tmp_path), "PYTHONPATH": str(ROOT)}
        child = subprocess.Popen([sys.executable, "-c", textwrap.dedent(CHILD)], env=env, cwd=ROOT, stdout=subprocess.PIPE, text=True)
        try:
            assert child.stdout.readline().strip() == "talking"
        finally:
            child.send_signal(signal.SIGKILL)
            child.wait(10)
        assert child.returncode == -signal.SIGKILL
        monkeypatch.setattr(caught, "folder", lambda: run / "diablo-ears")
        lines = caught.left()
        assert [line.persona for line in lines] == ["milim"]
        with mock.patch.object(ears, "ask") as ask:
            ears.recover(lines, Settings())
        ask.assert_not_called()
        assert reads["seconds"][0] >= 78
        assert offers == [(ears.CUT_SAY["ask"], True, "milim")]
        assert cards.show.call_args.args[2] == [reads["text"]]
        assert files() != []
        ears.let_go_cut()
        assert files() == []


class TestRecover:
    def test_the_question_never_says_his_words_aloud(self, cards, offers, reads):
        cut_off()
        ears.recover(caught.left(), Settings())
        assert "birds" not in offers[0][0]
        assert ears.asks(offers[0][0])

    def test_nothing_recovered_is_said_plainly(self, cards, offers, reads):
        reads["text"] = httpx.ConnectError("away")
        cut_off()
        ears.recover(caught.left(), Settings())
        assert offers == [(ears.CUT_SAY["lost"], False, "diablo")]
        cards.show.assert_not_called()
        assert files() == []

    def test_the_words_so_far_do_when_the_sound_cannot_be_read(self, cards, offers, reads):
        reads["text"] = httpx.ConnectError("away")
        line = caught.Line(kind="wake", persona="diablo")
        line.feed(BLOCK)
        line.words("make a list of")
        ears.recover(caught.left(), Settings())
        assert ears.CUT["text"] == "make a list of"

    def test_somebody_elses_voice_is_neither_shown_nor_mentioned(self, cards, offers, reads):
        reads["his"] = False
        cut_off()
        ears.recover(caught.left(), Settings())
        assert offers == [] and files() == [] and reads["seconds"] == []
        cards.show.assert_not_called()

    def test_talk_in_speech_control_that_was_not_to_him_is_never_shown(self, cards, offers, reads):
        reads["text"] = "shall we eat at seven"
        cut_off(kind="loop")
        ears.recover(caught.left(), Settings())
        assert offers == [(ears.CUT_SAY["lost"], False, "diablo")]
        cards.show.assert_not_called()

    def test_sound_with_no_words_in_it_was_no_line(self, cards, offers, reads):
        reads["text"] = ""
        cut_off()
        ears.recover(caught.left(), Settings())
        assert offers == [] and files() == []

    def test_a_practice_answer_is_shown_and_asked_for_again(self, cards, offers, reads):
        line = caught.Line(kind="practice", persona="milim")
        line.feed(BLOCK)
        line.words("かさ です")
        ears.recover(caught.left(), Settings())
        assert offers == [(ears.CUT_SAY["practice"], False, "milim")]
        assert ears.CUT["text"] == "" and files() == []

    def test_a_dictation_comes_back_with_the_pieces_before_it(self, cards, offers, reads):
        reads["text"] = "see you on Friday"
        line = caught.Line(kind="dictation", persona="diablo")
        line.settle("Dear Alex,")
        line.feed(BLOCK)
        ears.recover(caught.left(), Settings())
        assert (ears.CUT["text"], ears.CUT["kind"]) == ("Dear Alex, see you on Friday", "dictation")
        assert offers[0][0] == ears.CUT_SAY["ask_type"]

    def test_the_pieces_of_a_dictation_stay_when_somebody_else_spoke_last(self, cards, offers, reads):
        reads["his"] = False
        line = caught.Line(kind="dictation", persona="diablo")
        line.settle("Dear Alex,")
        line.feed(BLOCK)
        line.words("buy now")
        ears.recover(caught.left(), Settings())
        assert ears.CUT["text"] == "Dear Alex," and reads["seconds"] == []

    def test_a_dictation_and_a_request_are_never_one_line(self, cards, offers, reads, monkeypatch):
        monkeypatch.setattr(ears, "CUT_POLL_S", 0.01)
        reads["text"] = httpx.ConnectError("away")
        for kind, words in (("dictation", "Dear Alex, see you"), ("wake", "what time is it")):
            line = cut_off(0.1, kind=kind)
            line.about["words"] = words
            line._save()
        run = threading.Thread(target=ears.recover, args=(caught.left(), Settings()), daemon=True)
        run.start()
        for n, (kind, words, asks) in enumerate((("dictation", "Dear Alex, see you", "ask_type"), ("wake", "what time is it", "ask"))):
            until = time.monotonic() + 5
            while (ears.CUT["text"] != words or len(offers) <= n) and time.monotonic() < until:
                time.sleep(0.01)
            assert (ears.CUT["text"], ears.CUT["kind"]) == (words, kind)
            assert ears.CUT["question"] == ears._plain(ears.CUT_SAY[asks])
            ears.let_go_cut()
        run.join(5)
        assert not run.is_alive() and files() == []
        assert [each[0] for each in offers] == [ears.CUT_SAY["ask_type"], ears.CUT_SAY["ask"]]

    def test_a_question_he_never_heard_is_not_settled_by_something_else(self, cards, reads, monkeypatch):
        monkeypatch.setattr(ears, "offer", lambda *a, **k: (False, "busy"))
        monkeypatch.setattr(ears, "CUT_TELL_S", 0.05)
        monkeypatch.setattr(ears, "CUT_POLL_S", 0.01)
        cut_off()
        ears.recover(caught.left(), Settings())
        assert ears.cut_line("what time is it", None) is None
        assert ears.cut_line("Diablo, go on", None) == (reads["text"], "wake", "")

    def test_what_he_says_before_he_was_asked_is_not_about_it(self, cards, reads, monkeypatch):
        said = []
        monkeypatch.setattr(ears, "offer", lambda *a, **k: (said.append(ears.cut_line("what time is it", None)) or True, ""))
        cut_off()
        ears.recover(caught.left(), Settings())
        assert said == [None]
        assert ears.CUT["text"] == reads["text"] and files() != []

    def test_the_sound_stays_on_this_box_also_when_the_hub_does_the_listening(self, cards, offers, reads, monkeypatch):
        seen = []
        monkeypatch.setattr(ears, "transcribe", lambda audio, cfg, **more: seen.append(cfg["stt_via"]) or "make a list")
        settings = Settings()
        settings.get = lambda: {"stt_via": "hub"}
        cut_off()
        ears.recover(caught.left(), settings)
        assert seen == ["gvoice"]

    def test_another_crash_before_he_answers_asks_again_without_reading_again(self, cards, offers, reads):
        cut_off()
        ears.recover(caught.left(), Settings())
        ears.CUT["text"] = ""
        ears.recover(caught.left(), Settings())
        assert len(reads["seconds"]) == 1
        assert ears.CUT["text"] == reads["text"]

    def test_a_line_that_takes_the_ears_down_is_not_read_for_ever(self, cards, offers, reads):
        cut_off()
        for _ in range(caught.TRIES):
            assert caught.left()[0].again()
        ears.recover(caught.left(), Settings())
        assert reads["seconds"] == []
        assert offers == [(ears.CUT_SAY["lost"], False, "diablo")]

    def test_the_voice_check_of_a_long_line_is_short(self):
        assert len(ears._stretches(np.zeros(480 * 16000))) == 3 * ears.CUT_CHECK_S * 16000
        assert len(ears._stretches(np.zeros(16000))) == 16000

    def test_it_waits_until_the_ears_are_free(self, cards, reads, monkeypatch):
        answers = [(False, "busy"), (False, "busy"), (True, "")]
        monkeypatch.setattr(ears, "offer", lambda *a, **k: answers.pop(0))
        monkeypatch.setattr(ears.time, "sleep", lambda s: None)
        cut_off()
        ears.recover(caught.left(), Settings())
        assert answers == []

    def test_it_goes_by_itself_when_he_never_answers(self, cards, offers, reads, monkeypatch):
        monkeypatch.setattr(caught, "KEEP_S", 0.3)
        line = cut_off()
        assert line
        ears.recover(caught.left(), Settings())
        until = time.monotonic() + 5
        while files() and time.monotonic() < until:
            time.sleep(0.02)
        assert files() == [] and ears.CUT["text"] == ""
        cards.clear.assert_called_with(ears.CUT_CARD)


class TestListenedLately:
    def state(self, **body):
        ears.STATE_FILE.write_text(json.dumps(body))
        return ears.listened_lately()

    def test_a_crash_while_listening_with_nothing_on_file_is_told(self, cards, offers):
        assert self.state(state="listening", at=time.time() - 5)
        ears.recover([], Settings())
        assert offers == [(ears.CUT_SAY["maybe_lost"], False, None)]

    def test_anything_else_is_not(self):
        assert not self.state(state="asleep", at=time.time())
        assert not self.state(state="listening", at=time.time() - 7200)
        ears.STATE_FILE.unlink()
        assert not ears.listened_lately()

    def test_a_stop_while_nobody_talks_leaves_no_word_of_it(self, monkeypatch):
        monkeypatch.setattr(ears, "_last_state", "listening")
        monkeypatch.setattr(ears, "REPORT", None)
        ears.STATE_FILE.write_text(json.dumps({"state": "listening", "at": time.time()}))
        ears.rested()
        assert not ears.listened_lately()


class TestHisAnswer:
    @pytest.fixture(autouse=True)
    def waiting(self, cards, offers, reads):
        cut_off()
        ears.recover(caught.left(), Settings())
        self.cards = cards

    def answered(self, text, asked=True, window=12.0):
        """The words that reach the hub for what he says, with the window after the question open."""
        if asked:
            ears.OPEN_QUESTION.update(question="You can say the rest, or should I go on with it?", said=ears.CUT_SAY["ask"],
                                      persona="diablo", at=time.monotonic())
        else:
            ears.OPEN_QUESTION.update(question="", said="", persona=None, at=0.0)
        sent = []

        def background(work, tl, said, **more):
            sent.append(said)
            caught.handled(tl.live.id)
            return None

        def record(*args, live=None, **more):
            live.caught.feed(BLOCK)
            return ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, text)

        with mock.patch.object(ears, "record", side_effect=record), mock.patch.object(ears, "chime"), mock.patch.object(ears, "set_state"), \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), mock.patch.object(ears, "tour_line", return_value=None), \
                mock.patch.object(ears, "dismissed", return_value=False), mock.patch.object(ears, "local_line", return_value=None), \
                mock.patch.object(ears, "answer_or_background", side_effect=background):
            ears.recordings.keep.return_value = "1"
            around.Snapshot.return_value.get.return_value = ([], None)
            tl = self.tl = timeline.Timeline("follow-up")
            ears.turn(None, Settings(), None, mock.Mock(), tl=tl, window=window if asked else None)
            tl.drop_live()
        return sent

    def test_yes_sends_the_line_as_it_was_caught(self):
        assert self.answered("Yes, please.") == ["make a list of the birds in the garden"]
        assert files() == [] and ears.CUT["text"] == ""
        self.cards.clear.assert_called_with(ears.CUT_CARD)

    @pytest.mark.parametrize("said", ["Absolutely.", "Of course.", "Yes, go ahead and send it.", "Please do."])
    def test_every_way_of_saying_yes_sends_it(self, said):
        assert self.answered(said) == ["make a list of the birds in the garden"]

    def test_a_stuck_transcript_does_not_hang_the_turn(self):
        began = time.perf_counter()
        ears.cut_line("please do " * 400 + "x", {"question": ears.CUT_SAY["ask"]})
        assert time.perf_counter() - began < 1

    def test_the_rest_of_it_goes_on_from_there(self):
        assert self.answered("and put it in my notes") == ["make a list of the birds in the garden and put it in my notes"]
        assert files() == []

    def test_no_lets_it_go(self):
        assert self.answered("No, forget it.") == []
        assert files() == [] and ears.CUT["text"] == ""

    @pytest.mark.parametrize("said", ["Don't send it.", "Stop.", "Skip it.", "I don't want that.", "No, don't do that.", "Please don't.",
                                      "Delete that.", "Okay, stop.", "OK never mind.", "No thanks, Diablo.", "Don\u2019t send it.", "Diablo, no.", "Diablo, forget it."])
    def test_every_way_of_saying_no_lets_it_go(self, said):
        assert self.answered(said) == []
        assert files() == [] and ears.CUT["text"] == ""
        self.cards.clear.assert_called_with(ears.CUT_CARD)

    @pytest.mark.parametrize("said", ["Wait.", "Not now.", "Later.", "Hold on.", "One second.", "I don't know.", "What?", "That's fine.", "Wait a minute.", "Yes but wait.", "Don't go ahead.",
                                      "Absolutely not.", "I'd rather not.", "Get rid of it.", "I changed my mind.", "Not right now.", "Cancel everything.",
                                      "I really don't want you to send that to anybody at all."])
    def test_a_moment_to_think_sends_nothing_and_keeps_it(self, said):
        assert self.answered(said) == []
        assert ears.CUT["text"] == "make a list of the birds in the garden" and files() != []
        assert self.answered("Diablo, go on with it", asked=False) == ["make a list of the birds in the garden"]

    @pytest.mark.parametrize("said", ["Throw it away.", "Let it go.", "Ignore everything.", "Negative.", "I wouldn't.", "Give me five minutes.",
                                      "Just a few minutes, please.", "Read it to me.", "and don't send it",
                                      "in that case don't send it to anyone please"])
    def test_nothing_is_sent_for_an_answer_that_is_no_yes(self, said):
        assert self.answered(said) == []
        assert ears.CUT["text"].startswith("make a list of the birds in the garden") and files() != []

    def test_anything_else_is_a_line_of_its_own_with_the_caught_one_beside(self, offers):
        assert self.answered("hedge behind the house") == ["hedge behind the house"]
        assert self.tl.info["cut_off_beside"] == "make a list of the birds in the garden"
        assert files() == [] and ears.CUT["text"] == ""
        assert len(offers) == 1

    @pytest.mark.parametrize("said", ["What did you catch?", "What does it say?", "Why did you crash?", "Did you get all of it",
                                      "I mean, what do you mean the rest? I did not see what you just said. That is what you saw. "
                                      "So what the hell you mean? I only caught and then something. What was the last thing you heard?"])
    def test_a_question_about_it_is_answered_from_it(self, said, offers):
        assert self.answered(said) == [said]
        assert self.tl.info["cut_off_beside"] == "make a list of the birds in the garden"
        assert files() == [] and len(offers) == 1

    @pytest.mark.parametrize("said", ["I think you should just not do that", "I think it's better if you don't",
                                      "you know what let's just forget about it"])
    def test_a_no_in_words_no_pattern_knows_reaches_the_brain_and_runs_nothing(self, said):
        assert self.answered(said) == [said]
        assert self.tl.info["cut_off_beside"] == "make a list of the birds in the garden"
        assert "make a list" not in self.tl.info["text"]

    def test_a_new_wake_that_says_go_on_at_the_end_keeps_the_line(self):
        said = ("Milim, I hate this loop. If I say something to you, use your brain instead of just adding it to the end. "
                "Now, go on with it.")
        assert self.answered(said, asked=False) == [said]
        assert self.tl.info["cut_off_beside"] == "make a list of the birds in the garden"
        assert files() == []

    def test_a_quick_path_that_takes_his_line_lets_the_cut_off_one_go(self):
        with mock.patch.object(ears, "card_line", return_value="Here it is."), mock.patch.object(ears, "say_answer", return_value=False):
            assert self.answered("Diablo, show me the weather", asked=False) == []
        assert ears.CUT["text"] == "" and files() == []

    def test_a_hub_that_never_got_it_leaves_the_line_waiting(self):
        ears.let_go_cut()
        ears.hold_cut_again("make a list of the birds in the garden")
        assert ears.CUT["text"] == "make a list of the birds in the garden" and ears.CUT["told"]
        assert ears.cut_line("Yes.", {"question": ears.CUT_SAY["ask"]}) == ("make a list of the birds in the garden", "wake", "")

    def test_a_question_about_a_cut_off_dictation_is_answered(self):
        ears.CUT["kind"] = "dictation"
        assert self.answered("What did you catch?") == ["What did you catch?"]
        assert self.tl.info["cut_off_beside"] == "make a list of the birds in the garden"

    def test_a_line_that_only_settles_it_is_not_left_with_no_answer(self):
        self.answered("Wait.")
        assert self.tl.live.outcome == ears.CUT_DID["waiting"]
        self.answered("No, forget it.")
        assert self.tl.live.outcome == ears.CUT_DID["let_go"]

    @pytest.mark.parametrize("said", ["and the ones in the hedge", "with their names in Latin", "in the hedge"])
    def test_words_that_plainly_go_on_are_sent_along(self, said):
        assert self.answered(said) == ["make a list of the birds in the garden " + said]

    def test_a_request_by_name_is_never_taken_for_a_doubt(self):
        assert self.answered("Diablo, stop the music.") == ["Diablo, stop the music."]
        assert self.tl.info["cut_off_beside"] == "make a list of the birds in the garden"

    def test_no_and_something_else_is_only_that(self):
        assert self.answered("No, what time is it?") == ["No, what time is it?"]
        assert files() == []

    def test_after_the_window_he_may_still_say_go_on(self):
        assert self.answered("Diablo, go on with it", asked=False) == ["make a list of the birds in the garden"]

    def test_a_bare_yes_outside_the_window_runs_nothing_of_it(self):
        assert self.answered("Yes.", asked=False) == ["Yes."]

    def test_once_he_asks_something_else_go_on_never_means_the_old_line(self):
        assert self.answered("Diablo, what time is it?", asked=False) == ["Diablo, what time is it?"]
        assert files() == []
        assert self.answered("Go on.", asked=False) == ["Go on."]

    def test_a_dictation_is_typed_and_never_sent(self):
        ears.CUT["kind"] = "dictation"
        with mock.patch.object(ears.commands, "type_text", return_value=(True, "")) as typed, mock.patch.object(ears, "say_answer"), \
                mock.patch.object(ears, "feedback"):
            assert self.answered("Yes.") == []
        typed.assert_called_once_with("make a list of the birds in the garden")
        assert files() == []
        assert self.tl.info["text"] == "Yes."

    @pytest.mark.parametrize("said, asked", [("Yes, that's fine.", True), ("Type it in.", True), ("Yes, paste it.", True), ("That would be great.", True),
                                             ("Yes, please type it in.", True), ("Diablo, type it.", False), ("Diablo, yes, type it.", False)])
    def test_every_yes_types_it(self, said, asked):
        ears.CUT["kind"] = "dictation"
        with mock.patch.object(ears.commands, "type_text", return_value=(True, "")) as typed, mock.patch.object(ears, "say_answer"), \
                mock.patch.object(ears, "feedback"):
            assert self.answered(said, asked=asked) == []
        typed.assert_called_once_with("make a list of the birds in the garden")

    def test_a_yes_he_was_not_asked_for_loses_nothing(self):
        ears.CUT["kind"] = "dictation"
        assert self.answered("Diablo, yes.", asked=False) == ["Diablo, yes."]
        assert ears.CUT["text"] and files() != []

    def test_anything_but_a_yes_types_nothing(self):
        ears.CUT["kind"] = "dictation"
        with mock.patch.object(ears.commands, "type_text") as typed:
            assert self.answered("what time is it") == ["what time is it"]
        typed.assert_not_called()
        assert files() == []

    def test_nothing_is_typed_on_a_locked_screen(self):
        ears.CUT["kind"] = "dictation"
        with mock.patch.object(ears, "locked", return_value=True), mock.patch.object(ears.commands, "type_text") as typed, \
                mock.patch.object(ears, "say_answer"), mock.patch.object(ears, "feedback"):
            self.answered("Yes.")
        typed.assert_not_called()
        assert ears.CUT["text"] and files() != []


class TestHandledByTheHub(unittest.TestCase):
    def line(self):
        tl = timeline.Timeline("wake")
        ears.live_words({}, tl).caught.feed(BLOCK)
        self.assertEqual(len(files()), 2)
        return tl

    def test_a_hub_that_is_away_leaves_nothing_behind(self):
        tl = self.line()
        with mock.patch.object(ears, "ask", side_effect=httpx.ConnectError("away")):
            ears.answer_words({}, "what time is it", [], None, None, tl)
        self.assertEqual(files(), [])

    def test_the_line_goes_the_moment_the_hub_has_it(self):
        tl = self.line()

        class Answer:
            headers = {"content-type": "application/x-ndjson"}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def raise_for_status(self):
                pass

            def iter_lines(answer):
                self.assertEqual(files(), [])
                yield json.dumps({"done": {"reply": "Noon."}})

        with mock.patch.object(ears.httpx, "stream", return_value=Answer()):
            found = ears.ask({"hub_url": "http://hub.example.com"}, "what time is it", on_say=lambda line: None, client_id=tl.live.id)
        self.assertEqual(found, {"reply": "Noon."})

    def test_a_turn_that_came_to_nothing_leaves_nothing(self):
        self.line().drop_live()
        self.assertEqual(files(), [])

    def test_it_leaves_nothing_either_when_the_live_words_are_down(self):
        tl = self.line()
        tl.live._over = True
        tl.drop_live()
        self.assertEqual((files(), caught.open_lines()), ([], 0))

    def test_work_that_never_reaches_the_hub_leaves_nothing(self):
        tl = self.line()
        ears.until_handled(lambda say: "done", tl.live.hand_over())(None)
        self.assertEqual((files(), caught.open_lines()), ([], 0))

    def test_a_line_that_could_not_be_written_to_its_end_goes_too(self):
        tl = self.line()
        with mock.patch.object(caught.os, "write", side_effect=OSError(28, "No space left on device")):
            tl.live.caught.feed(BLOCK)
        self.assertEqual(len(files()), 2)
        caught.handled(tl.live.hand_over())
        self.assertEqual((files(), caught.open_lines()), ([], 0))


if __name__ == "__main__":
    unittest.main()
