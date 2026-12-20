"""The ears speaking a streamed answer: sentence by sentence, each fetched while the one before
plays, cut off by his name, and no sentence twice."""

import json
import threading
import time
import unittest
from unittest import mock

import numpy as np

from voice import burst, ears, phrases, timeline, tts, wake


def asked(say_lines, done):
    def ask(cfg, text, context, shot, desktop, on_say=None, **_):
        for line in say_lines:
            on_say(line)
        return done

    return ask


class TestNothingTwice(unittest.TestCase):
    def words(self, say_lines, done):
        heard, tl = [], timeline.Timeline()
        with mock.patch.object(ears, "ask", side_effect=asked(say_lines, done)):
            words = ears.answer_words({}, "lights", [], None, {}, tl, heard.append)
        ears.bring(tl)
        return heard, words

    def test_every_streamed_sentence_is_handed_over_and_the_rest_is_what_is_left(self):
        heard, words = self.words(
            ["On it.", "The lamp is off."],
            {"reply": "On it.\n\nThe lamp is off. The panel is dimmed.", "spoken_first": "On it.",
             "rest": "The lamp is off. The panel is dimmed.", "backend": "claude"})
        self.assertEqual(heard, ["On it.", "The lamp is off."])
        self.assertEqual(words, "The panel is dimmed.")

    def test_an_answer_wholly_streamed_says_nothing_more(self):
        heard, words = self.words(
            ["Checking.", "It is sunny."],
            {"reply": "Checking.\n\nIt is sunny.", "spoken_first": "Checking.", "rest": "It is sunny.",
             "backend": "claude"})
        self.assertEqual(words, "")

    def test_a_sentence_with_a_link_streamed_is_not_said_again(self):
        heard, words = self.words(
            ["See https://example.com/a for it."],
            {"reply": "See https://example.com/a for it.", "spoken_first": "See https://example.com/a for it.",
             "rest": "See https://example.com/a for it.", "backend": "claude"})
        self.assertEqual(words, "")

    def test_list_items_left_unstreamed_are_said(self):
        heard, words = self.words(
            ["You have three reminders:"],
            {"reply": "You have three reminders:\n- dentist at 10\n- call mum\n- gym",
             "spoken_first": "You have three reminders:", "rest": "- dentist at 10\n- call mum\n- gym",
             "backend": "claude"})
        self.assertEqual(words, "dentist at 10. call mum. gym.")

    def test_a_closing_line_inside_a_streamed_one_is_said(self):
        heard, words = self.words(
            ["Checking whether the build is done."],
            {"reply": "Checking whether the build is done.\n\nDone.", "spoken_first": "Checking whether the build is done.",
             "rest": "Done.", "backend": "claude"})
        self.assertEqual(words, "Done.")

    def test_the_rest_shares_the_spoken_length_with_the_streamed_lines_when_the_sum_up_fails(self):
        line = "This is one sentence of a long answer that goes on for quite a while indeed."
        streamed = [line] * 8
        rest = " ".join(f"Item number {n} is on the list." for n in range(40))
        with mock.patch.object(ears, "sum_up", return_value=""):
            heard, words = self.words(streamed, {"reply": " ".join(streamed) + " " + rest, "spoken_first": line,
                                                 "rest": rest, "backend": "claude"})
        self.assertEqual(heard, streamed)
        self.assertTrue(words.endswith("The rest is in the chat."))
        spoken_words = words[: -len("The rest is in the chat.")]
        self.assertLessEqual(sum(len(h) + 1 for h in heard) + len(spoken_words), ears.SPOKEN_CHARS)

    def test_a_long_rest_is_said_as_the_hubs_sum_up_of_what_was_not_said(self):
        line = "This is one sentence of a long answer that goes on for quite a while indeed."
        streamed = [line] * 8
        rest = " ".join(f"Item number {n} is on the list." for n in range(40))
        whole = " ".join(streamed) + " " + rest
        summary = "That ran long, sir. Twenty items, the first is item zero. Shall I read it all, or open the chat?"
        with mock.patch.object(ears, "sum_up", return_value=summary) as summed:
            heard, words = self.words(streamed, {"reply": whole, "spoken_first": line, "rest": rest, "backend": "claude"})
        self.assertEqual(words, summary)
        self.assertEqual(summed.call_args.args[1], whole)
        self.assertEqual(summed.call_args.args[2], " ".join(streamed))
        self.assertEqual(ears.LONG["text"], whole)
        self.assertTrue(ears.asked_question() or ears.ASKED["text"])

    def test_without_streamed_lines_the_reply_is_said_as_before(self):
        heard, words = self.words([], {"reply": "Here:\n- one\n- two", "backend": "claude"})
        self.assertEqual(heard, [])
        self.assertEqual(words, ears.spoken("Here:\n- one\n- two"))



def lines_of_length(length, width=100):
    lines = []
    while length > 2 * width:
        lines.append(f"Line {len(lines):02d} ".ljust(width - 1, "a") + ".")
        length -= width + 1
    return lines + ["Last ".ljust(length - 1, "b") + "."]


class TestMargin(unittest.TestCase):
    SUMMARY = "It ran long. The gist. Shall I read it all, or open the chat?"

    def tearDown(self):
        ears.LONG.update(text="", at=0.0)

    def answer(self, lines, streamed=0, summary=SUMMARY, **more):
        whole = " ".join(lines)
        done = dict({"reply": whole, "backend": "claude"}, **more)
        if streamed:
            done.update(spoken_first=lines[0], rest=" ".join(lines[1:]))
        heard, early = [], []

        def ask(cfg, text, context, shot, desktop, on_say=None, **_):
            for line in lines[:streamed]:
                on_say(line)
            early.extend(heard)
            return done

        tl = timeline.Timeline()
        with mock.patch.object(ears, "ask", side_effect=ask), \
                mock.patch.object(ears, "sum_up", return_value=summary) as summed:
            words = ears.answer_words({}, "tell me", [], None, {}, tl, heard.append)
        return heard, early, words, summed, tl

    def said(self, heard, words):
        return " ".join([*heard, words]).strip()

    def test_a_reply_within_the_margin_is_read_to_its_end(self):
        for length in (ears.SPOKEN_CHARS, ears.SPOKEN_CHARS + 1, 1700):
            lines = lines_of_length(length)
            self.assertEqual(len(" ".join(lines)), length)
            _, _, words, summed, tl = self.answer(lines)
            self.assertEqual(words, " ".join(lines), length)
            summed.assert_not_called()
            self.assertFalse(tl.info.get("unread"), length)
            ears.bring(tl)
            self.assertEqual(ears.LONG["text"], "")

    def test_a_reply_past_the_margin_is_summed_up(self):
        lines = lines_of_length(1701)
        _, _, words, summed, tl = self.answer(lines)
        self.assertEqual(words, self.SUMMARY)
        self.assertEqual(summed.call_args.args[1:3], (" ".join(lines), ""))
        self.assertTrue(tl.info.get("unread"))
        ears.bring(tl)
        self.assertEqual(ears.LONG["text"], " ".join(lines))

    def test_past_the_margin_a_failed_sum_up_leaves_more_than_the_margin_to_the_chat(self):
        lines = lines_of_length(1701)
        _, _, words, _, _ = self.answer(lines, summary="")
        self.assertTrue(words.endswith(ears.REST_IN_CHAT))
        self.assertLessEqual(len(words) - len(ears.REST_IN_CHAT) - 1, ears.SPOKEN_CHARS)

    def test_a_streamed_reply_that_ends_within_the_margin_is_held_and_then_read_on(self):
        for length in (ears.SPOKEN_CHARS + 1, 1700):
            lines = lines_of_length(length)
            heard, early, words, summed, tl = self.answer(lines, streamed=len(lines))
            self.assertLess(len(" ".join(early)), ears.SPOKEN_CHARS)
            self.assertEqual(heard, lines, length)
            self.assertEqual(words, "", length)
            summed.assert_not_called()
            self.assertFalse(tl.info.get("unread"), length)

    def test_a_streamed_reply_past_the_margin_is_summed_up_where_it_stopped(self):
        lines = lines_of_length(1701)
        heard, early, words, summed, _ = self.answer(lines, streamed=len(lines))
        self.assertEqual(heard, early)
        self.assertEqual(heard, lines[:len(heard)])
        self.assertLessEqual(len(" ".join(heard)), ears.SPOKEN_CHARS)
        self.assertEqual(words, self.SUMMARY)
        self.assertEqual(summed.call_args.args[2], " ".join(heard))

    def test_the_part_never_streamed_counts_with_the_streamed_lines(self):
        lines = lines_of_length(1700)
        heard, _, words, summed, _ = self.answer(lines, streamed=8)
        self.assertEqual(self.said(heard, words), " ".join(lines))
        summed.assert_not_called()
        lines = lines_of_length(1701)
        heard, _, words, summed, _ = self.answer(lines, streamed=8)
        self.assertEqual(heard, lines[:8])
        self.assertEqual(words, self.SUMMARY)

    def test_held_lines_and_the_rest_are_each_said_once_in_order(self):
        lines = lines_of_length(1600)
        heard, _, words, _, _ = self.answer(lines, streamed=len(lines) - 2)
        self.assertEqual(heard, lines[:-2])
        self.assertEqual(words, " ".join(lines[-2:]))

    def test_the_intro_line_does_not_count_towards_the_margin(self):
        lines = lines_of_length(1700)
        heard = []

        def ask(cfg, text, context, shot, desktop, on_say=None, on_intro=None, **_):
            on_intro("Of course, I will look at that now.")
            for line in lines:
                on_say(line)
            return {"reply": " ".join(lines), "spoken_first": lines[0], "rest": " ".join(lines[1:]), "backend": "claude"}

        with mock.patch.object(ears, "ask", side_effect=ask), mock.patch.object(ears, "sum_up") as summed:
            words = ears.answer_words({}, "tell me", [], None, {}, timeline.Timeline(), heard.append)
        self.assertEqual(heard[1:], lines)
        self.assertEqual(words, "")
        summed.assert_not_called()

    def test_a_question_after_a_reply_within_the_margin_leaves_none_of_it_to_the_chat(self):
        lines = lines_of_length(1700)
        heard, _, words, summed, _ = self.answer(lines, streamed=len(lines), say="Ship it? One, now. Two, later.")
        self.assertEqual(heard, lines)
        self.assertEqual(words, "Ship it? One, now. Two, later.")
        summed.assert_not_called()

    def test_a_failed_sum_up_of_one_long_line_after_the_intro_still_says_its_opening(self):
        line = "word " * 360 + "end."
        heard = []

        def ask(cfg, text, context, shot, desktop, on_say=None, on_intro=None, **_):
            on_intro("Of course, I will look at that now.")
            on_say(line)
            return {"reply": line, "spoken_first": line, "rest": "", "backend": "claude"}

        with mock.patch.object(ears, "ask", side_effect=ask), mock.patch.object(ears, "sum_up", return_value=""):
            words = ears.answer_words({}, "tell me", [], None, {}, timeline.Timeline(), heard.append)
        self.assertTrue(words.startswith("word word"), words[:60])
        self.assertTrue(words.endswith(ears.REST_IN_CHAT))

    def test_a_hub_that_goes_away_past_the_margin_leaves_the_reply_unread(self):
        lines = lines_of_length(1800)
        heard, tl = [], timeline.Timeline()

        def ask(cfg, text, context, shot, desktop, on_say=None, **_):
            for line in lines:
                on_say(line)
            raise ValueError("the stream broke off")

        with mock.patch.object(ears, "ask", side_effect=ask):
            ears.answer_words({}, "tell me", [], None, {}, tl, heard.append)
        self.assertLessEqual(len(" ".join(heard)), ears.SPOKEN_CHARS)
        self.assertTrue(tl.info.get("unread"))

    def test_lines_held_when_the_hub_goes_away_are_still_said(self):
        lines = lines_of_length(1600)
        heard = []

        def ask(cfg, text, context, shot, desktop, on_say=None, **_):
            for line in lines:
                on_say(line)
            raise ValueError("the stream broke off")

        with mock.patch.object(ears, "ask", side_effect=ask):
            words = ears.answer_words({}, "tell me", [], None, {}, timeline.Timeline(), heard.append)
        self.assertEqual(heard, lines)
        self.assertEqual(words, "I can't reach my hub right now.")


class Capture:
    interrupted = threading.Event()

    def begin_playback(self):
        pass

    def end_playback(self):
        pass


class PipeSpeaker(tts.Speaker):
    """A real Speaker whose fetch and playback only take time and write down when they ran."""

    def __init__(self, fetch_s=0.05, play_s=0.3):
        super().__init__({}, Capture(), gap=lambda: 0.0, spawn=lambda path: None)
        self.pause = 0.0
        self.fetch_s, self.play_s = fetch_s, play_s
        self.log, self.waits = [], []
        self.lock = threading.Lock()

    def note(self, what, text):
        with self.lock:
            self.log.append((what, text, time.monotonic()))

    def at(self, what, text):
        return next(t for w, x, t in self.log if (w, x) == (what, text))

    def did(self, what):
        return [x for w, x, _ in self.log if w == what]

    def prime(self):
        pass

    def _enter_hold(self, cfg):
        return None

    def fetch_face(self, text, cfg, eyes_wait=tts.EYES_WAIT):
        self.note("fetch", text)
        self.waits.append(eyes_wait)
        time.sleep(self.fetch_s)
        return text.encode(), {"mouth": [], "eyes": []}

    def _play(self, wav, interruptible, duration, track=None, on_heard=None):
        text = wav.decode()
        self.note("play", text)
        if on_heard is not None:
            on_heard()
        end = time.monotonic() + self.play_s
        while time.monotonic() < end:
            if self._killed.is_set():
                self.note("cut", text)
                return "interrupted", 0.0, duration
            time.sleep(0.005)
        self.note("end", text)
        return "done", self.play_s, duration


class Quiet(unittest.TestCase):
    def setUp(self):
        for target in ("voice.state.is_deaf", "voice.state.is_muted"):
            patcher = mock.patch(target, return_value=False)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("stopped", "playing"):
            patcher = mock.patch.object(tts.mouth, name)
            patcher.start()
            self.addCleanup(patcher.stop)


class TestPipelined(Quiet):
    def test_lines_play_in_order_and_the_next_is_fetched_while_one_plays(self):
        speaker = PipeSpeaker()
        heard = []
        state, _, _ = speaker.say_stream(iter(["One.", "Two.", "Three."]), {}, on_heard=lambda: heard.append(1))
        self.assertEqual(state, "done")
        self.assertEqual(speaker.did("play"), ["One.", "Two.", "Three."])
        self.assertEqual(speaker.did("fetch"), ["One.", "Two.", "Three."])
        self.assertLess(speaker.at("fetch", "Two."), speaker.at("end", "One."))
        self.assertLess(speaker.at("fetch", "Three."), speaker.at("end", "Two."))
        self.assertGreaterEqual(speaker.at("fetch", "Three."), speaker.at("play", "Two."))
        self.assertLess(speaker.at("play", "Two.") - speaker.at("end", "One."), 0.05)
        self.assertEqual(heard, [1])

    def test_the_first_line_never_waits_for_its_eyes(self):
        speaker = PipeSpeaker(play_s=0.05)
        speaker.say_stream(iter(["One.", "Two."]), {})
        self.assertEqual(speaker.waits, [0.0, tts.EYES_WAIT])

    def test_a_line_still_being_written_joins_the_reply(self):
        speaker = PipeSpeaker(play_s=0.2)

        def lines():
            yield "One."
            time.sleep(0.1)
            yield "Two."

        speaker.say_stream(lines(), {})
        self.assertEqual(speaker.did("play"), ["One.", "Two."])
        self.assertLess(speaker.at("play", "Two.") - speaker.at("end", "One."), 0.05)


class NameWhilePlaying:
    """Says his name once the speaker has started the given line."""

    threshold = 0.8
    word = "diablo"

    def __init__(self, speaker, line):
        self.speaker, self.line, self.last = speaker, line, 0.0

    def feed(self, chunk):
        fire = self.line in self.speaker.did("play") and not self.last
        self.last = 0.95 if fire else self.last
        return fire

    def reset(self):
        pass


class Mic:
    def read(self, timeout=1.0):
        time.sleep(0.005)
        return time.monotonic(), np.zeros(wake.CHUNK, dtype=np.float32)

    def drain(self):
        pass


class TestBargeIn(Quiet):
    def test_his_name_stops_the_clip_and_drops_every_line_behind_it(self):
        speaker = PipeSpeaker(play_s=0.5)
        pulled = []

        def lines():
            for line in ("One.", "Two.", "Three.", "Four."):
                pulled.append(line)
                yield line

        with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)):
            cut = ears.speak_until_named(Mic(), speaker, lines(), {}, NameWhilePlaying(speaker, "Two."), None)
        self.assertTrue(cut)
        self.assertEqual(speaker.did("play"), ["One.", "Two."])
        self.assertEqual(speaker.did("cut"), ["Two."])
        self.assertNotIn("Four.", pulled)
        time.sleep(0.2)
        self.assertNotIn("Three.", speaker.did("play"))

    def test_the_other_name_is_told_apart_from_his_own(self):
        for word, by in (("diablo", None), ("milim", "milim")):
            speaker, tl = PipeSpeaker(play_s=0.3), timeline.Timeline()
            tl.note(persona="diablo")
            detector = NameWhilePlaying(speaker, "One.")
            detector.word = word
            self.addCleanup(ears.address, "diablo")
            with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)):
                self.assertTrue(ears.speak_until_named(Mic(), speaker, iter(["One.", "Two."]), {}, detector, None, tl))
            self.assertEqual(tl.info.get("cut_by"), by)

    def test_without_the_name_every_line_is_said(self):
        speaker = PipeSpeaker(play_s=0.05)
        detector = NameWhilePlaying(speaker, "never")
        self.assertFalse(ears.speak_until_named(Mic(), speaker, iter(["One.", "Two."]), {}, detector, None))
        self.assertEqual(speaker.did("play"), ["One.", "Two."])


class TestFollowing(unittest.TestCase):
    def setUp(self):
        self.group = burst.Burst()
        patcher = mock.patch.object(ears, "PENDING", self.group)
        patcher.start()
        self.addCleanup(patcher.stop)

    def job(self, work):
        return self.group.start(work, timeline.Timeline(), "lights")

    def test_lines_keep_coming_while_the_next_is_close_and_wait_after_a_pause(self):
        gate = threading.Event()

        def work(say):
            say("One.")
            time.sleep(0.05)
            say("Two.")
            time.sleep(0.5)
            say("Three.")
            gate.wait(2)
            return ""

        job = self.job(work)
        time.sleep(0.01)
        [(found, early)] = self.group.take_early()
        with mock.patch.object(ears, "FOLLOW_S", 0.2):
            self.assertEqual(list(ears.following(found, early)), ["One.", "Two."])
        time.sleep(0.5)
        self.assertEqual(job["early"], ["Three."])
        gate.set()

    def test_a_tool_starting_ends_the_reply_once_its_lines_are_said(self):
        gate, started = threading.Event(), threading.Event()

        def work(say):
            say("I will find where that fix belongs.")
            say("One moment.")
            say.working()
            started.set()
            gate.wait(5)
            say("Found it.")
            return ""

        self.group.work_grace_s = 0.1
        job = self.job(work)
        started.wait(1)
        [(found, early)] = self.group.take_early()
        begun = time.monotonic()
        lines = list(ears.following(found, early))
        self.assertLess(time.monotonic() - begun, 0.5, "the reply waited on the work")
        self.assertEqual(lines, ["I will find where that fix belongs.", "One moment."])
        gate.set()
        job["done"].wait(1)
        self.assertEqual(job["early"], ["Found it."])

    def test_a_tool_mid_reply_still_lets_the_queued_lines_out_first(self):
        gate, first, started = threading.Event(), threading.Event(), threading.Event()

        def work(say):
            say("Checking.")
            first.set()
            started.wait(1)
            say("Still on it.")
            say.working()
            gate.wait(5)
            return ""

        self.group.work_grace_s = 0.1
        self.job(work)
        first.wait(1)
        [(found, early)] = self.group.take_early()
        started.set()
        begun = time.monotonic()
        self.assertEqual(list(ears.following(found, early)), ["Checking.", "Still on it."])
        self.assertLess(time.monotonic() - begun, 0.5)
        gate.set()

    def test_a_quick_tool_between_two_lines_leaves_one_reply(self):
        gate, started, go = threading.Event(), threading.Event(), threading.Event()

        def work(say):
            say("Let me check.")
            say.working()
            started.set()
            go.wait(1)
            say("It is in the panel.")
            gate.wait(5)
            return ""

        self.group.work_grace_s = 1.0
        self.job(work)
        started.wait(1)
        [(found, early)] = self.group.take_early()
        threading.Timer(0.05, go.set).start()
        with mock.patch.object(ears, "FOLLOW_S", 0.3):
            self.assertEqual(list(ears.following(found, early)), ["Let me check.", "It is in the panel."])
        gate.set()

    def test_lines_after_the_work_flow_as_one_reply_again(self):
        gate, said = threading.Event(), threading.Event()

        def work(say):
            say.working()
            say("Found it.")
            say("It is in the panel.")
            said.set()
            gate.wait(5)
            return ""

        self.group.work_grace_s = 0.05
        job = self.job(work)
        said.wait(1)
        self.assertIsNone(job["working"])
        [(found, early)] = self.group.take_early()
        with mock.patch.object(ears, "FOLLOW_S", 0.1):
            self.assertEqual(list(ears.following(found, early)), ["Found it.", "It is in the panel."])
        gate.set()

    def test_the_rest_of_a_finished_answer_joins_the_same_reply(self):
        def work(say):
            say("I run your lights.")
            time.sleep(0.1)
            return "Shall I show you? It takes half a minute."

        job = self.job(work)
        time.sleep(0.02)
        [(found, early)] = self.group.take_early()
        with mock.patch.object(ears, "FOLLOW_S", 1.0):
            lines = list(ears.following(found, early))
        self.assertEqual(lines, ["I run your lights.", "Shall I show you?", "It takes half a minute."])
        self.assertEqual(job["words"], "")

    def test_a_first_line_is_said_without_waiting_out_the_inline_wait(self):
        gate = threading.Event()

        def work(say):
            say("On it.")
            gate.wait(2)
            return "Done."

        started = time.monotonic()
        with mock.patch.object(ears.feedback, "thinking") as chime, mock.patch.object(ears, "thinking_changed"):
            self.assertIsNone(ears.answer_or_background(work, timeline.Timeline(), "do it"))
        self.assertLess(time.monotonic() - started, 0.6)
        chime.assert_not_called()
        gate.set()

    def test_a_cut_drops_the_lines_waiting_but_not_those_written_after(self):
        gate = threading.Event()

        def work(say):
            say("One.")
            say("Two.")
            gate.wait(2)
            say("Later.")
            return ""

        job = self.job(work)
        time.sleep(0.01)
        self.group.take_early()
        job["early"].append("Queued.")
        self.group.drop_early(job)
        self.assertEqual(job["early"], [])
        gate.set()
        job["done"].wait(2)
        self.assertEqual(job["early"], ["Later."])


class TestLongReply(unittest.TestCase):
    def tearDown(self):
        ears.LONG.update(text="", at=0.0)

    def test_a_long_streamed_reply_stops_quietly_and_is_summed_up(self):
        line = "This is one sentence of a long answer that goes on for quite a while indeed."
        lines = [line] * 30
        heard = []
        with mock.patch.object(ears, "ask", side_effect=asked(lines, {"reply": " ".join(lines), "spoken_first": line,
                                                                      "rest": "", "backend": "claude"})), \
                mock.patch.object(ears, "sum_up", return_value="It ran long. Shall I read it all?") as summed:
            words = ears.answer_words({}, "tell me", [], None, {}, timeline.Timeline(), heard.append)
        self.assertNotIn("The rest is in the chat.", heard)
        self.assertLessEqual(sum(len(h) + 1 for h in heard), ears.SPOKEN_CHARS)
        self.assertEqual(words, "It ran long. Shall I read it all?")
        self.assertEqual(summed.call_args.args[2], " ".join(heard))

    def test_a_short_reply_is_never_summed_up(self):
        with mock.patch.object(ears, "ask", side_effect=asked([], {"reply": "The lamp is off.", "backend": "claude"})), \
                mock.patch.object(ears, "sum_up") as summed:
            words = ears.answer_words({}, "lamp", [], None, {}, timeline.Timeline(), lambda _: None)
        self.assertEqual(words, "The lamp is off.")
        summed.assert_not_called()

    def test_the_offer_takes_read_and_open_and_nothing_else(self):
        ears.LONG.update(text="The whole answer.", at=time.monotonic())
        for line in ("Just read it out.", "Read the whole thing, please.", "Go on."):
            self.assertEqual(ears.long_choice(line), "read", line)
        for line in ("Just open the chat.", "Open the chat for me.", "Show me the history."):
            self.assertEqual(ears.long_choice(line), "open", line)
        for line in ("What was the second point again?", "Turn the lights off.", "Read all my unread mail.",
                     "Read out my calendar for today.", "What did you say it was?", "Say it again, the second point.",
                     "Open the browser history.", "Show me my Discord chat."):
            self.assertEqual(ears.long_choice(line), "", line)

    def test_a_capped_stream_whose_sum_up_fails_still_points_at_the_chat(self):
        line = "This is one sentence of a long answer that goes on for quite a while indeed."
        lines = [line] * 30
        with mock.patch.object(ears, "ask", side_effect=asked(lines, {"reply": " ".join(lines), "spoken_first": line,
                                                                      "rest": "", "backend": "claude"})), \
                mock.patch.object(ears, "sum_up", return_value=""):
            words = ears.answer_words({}, "tell me", [], None, {}, timeline.Timeline(), lambda _: None)
        self.assertEqual(words, "The rest is in the chat.")

    def test_the_window_opens_after_the_offer_even_without_a_question_mark(self):
        ears.ASKED["text"] = ""
        tl = timeline.Timeline()
        with mock.patch.object(ears, "ask", side_effect=asked([], {"reply": "Word. " * 300, "backend": "claude"})), \
                mock.patch.object(ears, "sum_up", return_value="It ran long. The gist. I can read it all or open the chat."):
            ears.answer_words({}, "tell me", [], None, {}, tl, lambda _: None)
        self.assertFalse(ears.ASKED["text"], "nothing is asked before it is said")
        ears.bring(tl)
        ears.LAST_LINE["text"] = "I can read it all or open the chat."
        self.assertTrue(ears.asked_question())

    def test_any_other_line_ends_the_offer(self):
        ears.LONG.update(text="The whole answer.", at=time.monotonic())
        ears.heard_line("Read it out.")
        self.assertEqual(ears.LONG["text"], "The whole answer.")
        ears.heard_line("Volume 30.")
        self.assertEqual(ears.LONG["text"], "")

    def test_the_offer_goes_stale_and_a_new_turn_drops_it(self):
        ears.LONG.update(text="The whole answer.", at=time.monotonic() - ears.LONG_KEEP_S - 1)
        self.assertEqual(ears.long_choice("Read it out."), "")
        ears.LONG.update(text="The whole answer.", at=time.monotonic())
        with mock.patch.object(ears, "ask", side_effect=asked([], {"reply": "Sure.", "backend": "claude"})):
            ears.answer_words({}, "next", [], None, {}, timeline.Timeline(), lambda _: None)
        self.assertEqual(ears.long_choice("Read it out."), "")

    def test_read_it_out_says_the_whole_reply(self):
        whole = " ".join(f"Sentence number {i} is here." for i in range(100))
        ears.LONG.update(text=whole, at=time.monotonic())
        settings = mock.Mock(get=mock.Mock(return_value={}))
        words = ears.local_line(None, settings, None, "Just read it out.", timeline.Timeline())
        self.assertEqual(words, whole)
        self.assertEqual(ears.LONG["text"], "")

    def test_open_the_chat_opens_history(self):
        ears.LONG.update(text="The whole answer.", at=time.monotonic())
        settings = mock.Mock(get=mock.Mock(return_value={"hub_url": "http://hub", "hub_token": "t"}))
        with mock.patch.object(ears.httpx, "post") as post, mock.patch.object(ears, "feedback"):
            words = ears.local_line(None, settings, None, "Open the chat.", timeline.Timeline())
        self.assertEqual(words, "")
        self.assertEqual(post.call_args.args[0], "http://hub/v1/screen/open")
        self.assertEqual(post.call_args.kwargs["json"], {"page": "history"})


class TestBeat(unittest.TestCase):
    def words(self, say_lines, done, beat="Very well."):
        heard, beats = [], []

        def ask(cfg, text, context, shot, desktop, on_say=None, on_brain=None, **_):
            on_brain()
            for line in say_lines:
                on_say(line)
            return done

        def on_brain():
            beats.append(beat)
            return beat

        tl = timeline.Timeline()
        with mock.patch.object(ears, "ask", side_effect=ask):
            words = ears.answer_words({}, "do it", [], None, {}, tl, heard.append, on_brain)
        return heard, words, beats, tl

    def test_a_first_line_that_only_acknowledges_is_not_said_after_the_beat(self):
        heard, words, beats, tl = self.words(["On it, sir.", "The lamp is off."],
                                             {"reply": "On it, sir.\n\nThe lamp is off.", "spoken_first": "On it, sir.",
                                              "rest": "", "backend": "claude"})
        self.assertEqual(beats, ["Very well."])
        self.assertEqual(heard, ["The lamp is off."])
        self.assertEqual(tl.info["beat"], "Very well.")
        self.assertEqual(words, "")

    def test_a_first_line_keeps_what_follows_its_acknowledgement(self):
        heard, _, _, _ = self.words(["On it, checking the weather now.", "Right, sunny."],
                                    {"reply": "x", "spoken_first": "x", "rest": "", "backend": "claude"})
        self.assertEqual(heard, ["Checking the weather now.", "Right, sunny."])

    def test_without_a_beat_the_first_line_is_said_whole(self):
        heard, _, _, _ = self.words(["On it, sir."], {"reply": "On it, sir.", "spoken_first": "On it, sir.",
                                                      "rest": "", "backend": "claude"}, beat="")
        self.assertEqual(heard, ["On it, sir."])

    def test_read_lines_hands_the_step_line_over(self):
        import json

        seen = []
        lines = [json.dumps({"say": "Looking."}), json.dumps({"step": "Grep: rows"}), json.dumps({"done": {"reply": "Found."}})]
        self.assertEqual(ears.read_lines(iter(lines), seen.append, None, lambda: seen.append("work")), {"reply": "Found."})
        self.assertEqual(seen, ["Looking.", "work"])
        self.assertEqual(ears.read_lines(iter(lines), seen.append), {"reply": "Found."})

    def test_read_lines_hands_the_brain_line_over(self):
        import json

        seen = []
        lines = [json.dumps({"brain": "claude"}), json.dumps({"say": "Hi."}), json.dumps({"done": {"reply": "Hi."}})]
        self.assertEqual(ears.read_lines(iter(lines), seen.append, lambda: seen.append("brain")), {"reply": "Hi."})
        self.assertEqual(seen, ["brain", "Hi."])

    def test_read_lines_says_when_an_intro_is_coming_and_plays_no_beat_for_it(self):
        import json

        seen = []
        lines = [json.dumps({"brain": "claude", "beat": False, "intro_s": 1.8}),
                 json.dumps({"say": "Of course, checking the build.", "intro": True}),
                 json.dumps({"done": {"reply": "It passed."}})]
        found = ears.read_lines(iter(lines), seen.append, lambda: seen.append("beat"), None, None,
                                lambda s: seen.append(("expect", s)))
        self.assertEqual(found, {"reply": "It passed."})
        self.assertEqual(seen, [("expect", 1.8), "Of course, checking the build."])
        seen.clear()
        ears.read_lines(iter(lines), seen.append, None, None, None, None, lambda line: seen.append(("intro", line)))
        self.assertEqual(seen, [("intro", "Of course, checking the build.")], "the intro is timed apart from the answer")

    def test_an_intro_that_will_not_come_ends_the_wait_for_it(self):
        import json

        seen = []
        ears.read_lines(iter([json.dumps({"brain": "claude", "beat": False, "intro_s": 1.8}),
                              json.dumps({"brain": "claude", "beat": False, "intro_s": 0}),
                              json.dumps({"done": {"reply": "Hi."}})]), seen.append, None, None, None, seen.append)
        self.assertEqual(seen, [1.8, 0])

    def test_after_beat(self):
        self.assertEqual(phrases.after_beat("On it."), "")
        self.assertEqual(phrases.after_beat("Right away, sir."), "")
        self.assertEqual(phrases.after_beat("One moment. Checking."), "Checking.")
        self.assertEqual(phrases.after_beat("On it, launching that now."), "Launching that now.")
        self.assertEqual(phrases.after_beat("Right now the lamp is on."), "Right now the lamp is on.")
        self.assertEqual(phrases.after_beat("On iteration two it failed."), "On iteration two it failed.")


class BeatSpeaker:
    def __init__(self):
        self.speaking = False
        self.played = []
        self.done = threading.Event()

    def play_wav(self, wav, interruptible=False, on_heard=None):
        if on_heard:
            on_heard()
        self.played.append(wav)
        self.done.set()


class TestBeatFor(unittest.TestCase):
    def setUp(self):
        self.group = burst.Burst()
        patcher = mock.patch.object(ears, "PENDING", self.group)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch("voice.state.is_muted", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_beat_plays_a_cached_line_at_once(self):
        speaker, tl = BeatSpeaker(), timeline.Timeline()
        self.group.start(lambda say: "", tl, "x", run=False)
        with mock.patch.object(ears.phrases, "pick", return_value=("At once.", b"wav")) as pick:
            self.assertEqual(ears.beat_for(speaker, {}, tl)(), "At once.")
            self.assertTrue(speaker.done.wait(2))
        pick.assert_called_with({"tts_voice_id": "", "fish.voice_id": "678035d6b95945398596c1137bbde937",
                                  "fish.speed": "1.22"}, "beat")
        self.assertEqual(speaker.played, [b"wav"])
        self.assertIn("beat_audio", tl.points)

    def test_no_beat_in_a_burst_while_speaking_or_switched_off(self):
        speaker, tl = BeatSpeaker(), timeline.Timeline()
        with mock.patch.object(ears.phrases, "pick", return_value=("At once.", b"wav")):
            self.group.start(lambda say: "", tl, "x", run=False)
            self.assertEqual(ears.beat_for(speaker, {"ears.beat": "0"}, tl)(), "")
            speaker.speaking = True
            self.assertEqual(ears.beat_for(speaker, {}, tl)(), "")
            speaker.speaking = False
            self.group.start(lambda say: "", tl, "y", run=False)
            self.assertEqual(ears.beat_for(speaker, {}, tl)(), "")
        self.assertEqual(speaker.played, [])


class TestBeatBank(unittest.TestCase):
    def test_the_beat_lines_are_short_and_fetched_for_the_voice(self):
        import tempfile
        from pathlib import Path

        self.assertTrue(4 <= len(phrases.BEAT) <= 6)
        self.assertTrue(all(len(line.split()) <= 4 for line in phrases.BEAT))
        fetched = []
        speaker = mock.Mock(_cloud_one=lambda name, text, cfg: fetched.append(text) or b"RIFF")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(phrases, "ROOT", Path(folder)):
            phrases.ensure({"tts_voice_id": "voice-a", "tts_provider": "cartesia"}, speaker)
            self.assertTrue(set(phrases.BEAT) <= set(fetched))
            text, wav = phrases.pick({"tts_voice_id": "voice-a", "tts_provider": "cartesia"}, "beat")
        self.assertIn(text, phrases.BEAT)



class TestTimings(unittest.TestCase):
    def test_the_first_sentence_and_the_first_sound_are_marked(self):
        tl = timeline.Timeline()
        with mock.patch.object(ears, "ask", side_effect=asked(["One."], {"reply": "One.", "spoken_first": "One.",
                                                                         "rest": "", "backend": "claude"})):
            ears.answer_words({}, "x", [], None, {}, tl, lambda w: None)
        self.assertIn("first_sentence", tl.points)

        class Speaker:
            def say_stream(self, lines, cfg, interruptible=False, on_heard=None, on_done=None, on_ready=None):
                list(lines)
                on_heard()

        with mock.patch.object(ears, "set_state"), mock.patch.object(ears.presence, "show_reply"):
            ears.say_answer(None, Speaker(), ["One.", "Two."], {}, None, None, tl)
        self.assertIn("first_audio", tl.points)
        self.assertIn("spoken", tl.points)

    def test_medians_from_the_end_of_his_speech(self):
        rows = [
            {"points": {"speech_end": 1000, "first_sentence": 3000, "first_audio": 3500, "spoken": 6000}},
            {"points": {"speech_end": 1000, "first_sentence": 5000, "first_audio": 5600, "beat_audio": 1900}},
            {"points": {"speech_end": 2000, "first_audio": 2400}},
            {"points": {"first_audio": 100}},
        ]
        got = {label: (count, median) for label, count, median in timeline.latency(rows)}
        self.assertEqual(got["first sentence back"], (2, 3000))
        self.assertEqual(got["first audio"], (3, 2500))
        self.assertEqual(got["beat heard"], (1, 900))
        self.assertEqual(got["answer spoken"], (1, 5000))
        self.assertIn("not measured yet", timeline.latency_report([{"points": {}}]))

    def test_the_cli_prints_the_medians(self):
        import io
        from contextlib import redirect_stdout

        rows = [{"points": {"speech_end": 0, "first_audio": 1200}}]
        out = io.StringIO()
        with mock.patch.object(timeline, "load", return_value=rows) as load, redirect_stdout(out):
            self.assertEqual(ears.timings_cli(["--medians"]), 0)
        load.assert_called_with(last=200)
        self.assertIn("first audio", out.getvalue())
        self.assertIn("1.20 s", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class FollowUp(unittest.TestCase):
    def setUp(self):
        ears.REPLIED.clear()
        ears.new_reply()
        self.addCleanup(ears.REPLIED.clear)
        self.addCleanup(ears.new_reply)
        self.addCleanup(ears.asking, "")

    def said(self, *lines):
        for line in lines:
            ears.spoke(None, line)

    def test_only_a_question_keeps_him_listening(self):
        self.said("Withdrawing, as you wish.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), 0.0)

    def test_an_answer_said_to_the_end_opens_the_window_once(self):
        self.said("Shall I give you the short tour?")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), ears.QUESTION_FOLLOW_S)
            self.assertEqual(ears.follow_up({}), 0.0)

    def test_no_window_while_more_is_on_its_way_or_when_turned_off(self):
        self.said("Shall I?")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=1), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), 0.0)
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({"ears.follow_s": "0"}), 0.0)

    def test_an_ask_user_question_always_reopens_the_mic(self):
        say = "Which lamp? One, corner lamp. Two, ceiling panel. I would pick one."
        ears.asking(say)
        ears.LAST_LINE["text"] = "Let me ask. " + say
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=1), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.again(False, {}), (True, ears.QUESTION_FOLLOW_S))
            self.assertEqual(ears.again(False, {}), (False, 0.0))

    def test_a_question_said_on_an_earlier_turn_opens_nothing_later(self):
        ears.asking("Which lamp? One, corner lamp. Two, ceiling panel.")
        self.said("Done, the lights are on.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), 0.0)
        self.assertEqual(ears.ASKED["text"], "")

    def test_the_question_window_has_its_own_length_and_follows_the_off_switch(self):
        say = "Ship it? One, tonight. Two, tomorrow."
        for cfg, want in (({"ears.question_follow_s": "20"}, 20.0), ({"ears.follow_s": "0"}, 0.0)):
            ears.asking(say)
            ears.LAST_LINE["text"] = say
            ears.REPLIED.set()
            with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                    mock.patch.object(ears.PENDING, "has_speech", return_value=False):
                self.assertEqual(ears.follow_up(cfg), want, cfg)

    def test_the_hubs_question_is_kept_when_the_answer_is_worded(self):
        found = {"reply": "A choice for you.", "backend": "claude", "say": "Which one? One, red. Two, blue."}
        tl = timeline.Timeline()
        with mock.patch.object(ears, "ask", return_value=found):
            words = ears.answer_words({}, "pick a colour", None, None, None, tl=tl)
        ears.bring(tl)
        self.assertTrue(words.endswith("Which one? One, red. Two, blue."))
        ears.LAST_LINE["text"] = words
        self.assertTrue(ears.asked_question())

    def test_a_question_with_a_sentence_after_it_reopens_the_mic(self):
        # 2026-12-09: the question, then a reason after it, streamed line by line.
        self.said("You don't have to fix it all at once.",
                  "Shall I remind you to eat something small when you wake, and again mid-afternoon?",
                  "That way you aren't relying on your appetite.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.again(False, {}), (True, ears.QUESTION_FOLLOW_S))
            self.assertEqual(ears.again(False, {}), (False, 0.0))

    def test_a_question_inside_one_line_reopens_the_mic(self):
        self.said("Want the lamps dimmed too? I can do it now. Just say the word.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), ears.QUESTION_FOLLOW_S)

    def test_question_marks_that_end_sentences(self):
        for text in ("Shall I?", 'He said "ready?" and left.', "Ready? Fine.", "Lamps (all of them?) off.",
                     "Really?!", "Ready?.. Go."):
            self.assertTrue(ears.asks(text), text)
        for text in ("Done.", "Lights are on, sir.", "", "a?b"):
            self.assertFalse(ears.asks(text), text)

    def test_a_question_waits_for_what_is_still_on_its_way(self):
        self.said("Shall I order it?")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=1), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), 0.0)
        # The rest of the answer is said, and only then the window opens.
        self.said("The shop opens at nine.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), ears.QUESTION_FOLLOW_S)

    def test_no_window_when_he_speaks_or_dictates(self):
        self.said("Shall I order it?")
        ears.REPLIED.set()
        with mock.patch.dict(ears.STICKY, {"dictation": True}):
            self.assertEqual(ears.follow_up({}), 0.0)
        # The question is spent: a later plain answer opens nothing.
        self.said("Done.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), 0.0)

    def test_marcus_speaking_spends_an_earlier_question(self):
        self.said("Shall I order it?")
        ears.new_reply()
        self.said("Ordered.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), 0.0)

    def test_a_held_question_goes_stale(self):
        self.said("Shall I order it?")
        ears.REPLY_LINES[:] = [(at - ears.QUESTION_KEEP_S - 1, line) for at, line in ears.REPLY_LINES]
        self.said("The report is done.")
        ears.REPLIED.set()
        with mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.assertEqual(ears.follow_up({}), 0.0)

    def speaker(self, clock, long_s):
        class Speaker:
            def say(self, words, cfg, interruptible=False, on_heard=None, on_done=None):
                on_heard()
                clock[0] += long_s
                on_done()

        return Speaker()

    def say_aloud(self, words, long_s, before=(), tl=None):
        """Says words on a clock that ticks long_s while they play. Lines in before were said 5 s
        ahead of them, on the same clock, so their age never depends on the box's uptime."""
        clock = [1000.0]
        with mock.patch.object(ears.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears.presence, "show_reply"), \
                mock.patch.object(ears.PENDING, "thinking", return_value=0), \
                mock.patch.object(ears.PENDING, "has_speech", return_value=False):
            self.said(*before)
            clock[0] += 5.0 if before else 0.0
            self.assertFalse(ears.say_answer(None, self.speaker(clock, long_s), words, {}, None, None,
                                             tl or timeline.Timeline()))
            return ears.again(False, {})

    def test_a_question_that_takes_long_to_say_still_reopens_the_mic(self):
        # 2026-12-09: a T3 read-out took 30 s to say, so its question had gone stale by the end.
        words = ("It asks: the disk is 99% full. May I free space there? Option one, Clear the cache, "
                 "recommended. Option two, Touch nothing. Which shall it be?")
        self.assertEqual(self.say_aloud(words, ears.QUESTION_KEEP_S + 10), (True, ears.QUESTION_FOLLOW_S))

    def test_a_long_plain_answer_still_opens_nothing(self):
        self.assertEqual(self.say_aloud("The disk is clear now, sir.", ears.QUESTION_KEEP_S + 10), (False, 0.0))

    def test_a_question_card_read_out_reopens_the_mic_whatever_its_words(self):
        found = {"reply": "It asks: free space on the box. Option one, Clear the cache. Option two, Touch nothing.",
                 "backend": "proactive", "objects": [{"kind": "question", "id": "q-1"}]}
        tl = timeline.Timeline()
        with mock.patch.object(ears, "ask", return_value=found):
            words = ears.answer_words({}, "read it out", None, None, None, tl=tl)
        self.assertEqual(self.say_aloud(words, ears.QUESTION_KEEP_S + 10, tl=tl), (True, ears.QUESTION_FOLLOW_S))

    def test_a_long_question_card_read_out_is_said_in_full(self):
        options = " ".join(f"Option {n}, keep the {n} build caches and clear the rest of the disk." for n in range(1, 20))
        reply = f"It asks: what goes? {options} Which shall it be?"
        found = {"reply": reply, "backend": "proactive", "objects": [{"kind": "question", "id": "q-1"}]}
        with mock.patch.object(ears, "ask", return_value=found):
            words = ears.answer_words({}, "read it out", None, None, None, tl=timeline.Timeline())
        self.assertGreater(len(reply), ears.SPOKEN_CHARS)
        self.assertEqual(words, reply)

    def test_a_card_read_out_cut_off_leaves_nothing_for_the_next_reply(self):
        found = {"reply": "It asks: free space? Option one, Clear. Which shall it be?", "backend": "proactive",
                 "objects": [{"kind": "question", "id": "q-1"}]}
        with mock.patch.object(ears, "ask", return_value=found):
            ears.answer_words({}, "read it out", None, None, None, tl=timeline.Timeline())
        ears.new_reply()
        self.assertEqual(self.say_aloud("Lights off.", 1.0), (False, 0.0))

    def test_a_held_question_keeps_while_the_rest_takes_long_to_say(self):
        self.assertEqual(self.say_aloud("The shop opens at nine and the parcel comes on Friday.",
                                        ears.QUESTION_KEEP_S + 10, before=["Shall I order it?"]),
                         (True, ears.QUESTION_FOLLOW_S))

    def test_a_proactive_answer_without_a_card_opens_nothing(self):
        found = {"reply": "All settled; I answered Clear the cache.", "backend": "proactive", "objects": []}
        with mock.patch.object(ears, "ask", return_value=found):
            words = ears.answer_words({}, "option one", None, None, None, tl=timeline.Timeline())
        self.assertEqual(self.say_aloud(words, 3.0), (False, 0.0))

    def test_an_offer_reopens_the_mic_once_said(self):
        line = "Fix the parser in T3 waits on you, sir; will you look yourself, or shall I read it out?"
        saved = ears._last_state
        self.addCleanup(setattr, ears, "_last_state", saved)
        self.addCleanup(ears.PENDING.drop_all)
        ears._last_state = "asleep"
        with mock.patch.object(ears, "listening", return_value=True):
            self.assertEqual(ears.offer(line), (True, ""))
        self.assertTrue(ears.PENDING.jobs[-1]["done"].wait(2))
        clock = [1000.0]
        with mock.patch.object(ears.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "thinking_changed"), \
                mock.patch.object(ears.presence, "show_reply"), mock.patch.object(timeline.Timeline, "save"):
            self.assertFalse(ears.say_ready(None, self.speaker(clock, ears.QUESTION_KEEP_S + 10), {}, None, None))
            self.assertEqual(ears.again(False, {}), (True, ears.QUESTION_FOLLOW_S))

    def test_a_told_line_never_opens_the_window(self):
        tl = timeline.Timeline("offer")
        tl.note(tell=True)
        ears.spoke(tl, "Your parcel came? No, it was the post.")
        self.assertFalse(ears.asked_back())

    def test_a_line_fetched_after_marcus_spoke_belongs_to_the_old_reply(self):
        gen = ears.REPLY_GEN["n"]
        ears.new_reply()
        ears.spoke(None, "Shall I go on?", gen)
        self.assertFalse(ears.asked_back())
        ears.spoke(None, "Shall I go on?", ears.REPLY_GEN["n"])
        self.assertTrue(ears.asked_back())

    def test_a_cut_reply_goes_on_without_a_window(self):
        self.assertEqual(ears.again(True, {}), (True, None))
        self.assertEqual(ears.again(ears.LOOP, {}), (True, None))
        self.assertEqual(ears.again(None, {}), (False, None))

    def test_say_answer_marks_a_reply_heard_to_the_end(self):
        def spoken(mic, speaker, words, cfg, detector, tap, tl=None, first=False):
            ears._spoke["any"] = True
            return False

        with mock.patch.object(ears, "_say_answer", side_effect=spoken):
            self.assertFalse(ears.say_answer(None, None, "Done.", {}, None, None))
        self.assertTrue(ears.REPLIED.is_set())
        ears.REPLIED.clear()
        with mock.patch.object(ears, "_say_answer", return_value=True):
            ears._spoke["any"] = True
            self.assertTrue(ears.say_answer(None, None, "Done.", {}, None, None))
        self.assertFalse(ears.REPLIED.is_set())


class BeatFlag(unittest.TestCase):
    def test_the_hub_can_hold_the_beat_back(self):
        called = []
        lines = [json.dumps({"brain": "claude", "beat": False}), json.dumps({"done": {"reply": "Hi."}})]
        ears.read_lines(lines, None, lambda: called.append(1))
        self.assertEqual(called, [])
        lines = [json.dumps({"brain": "claude", "beat": True}), json.dumps({"done": {"reply": "Hi."}})]
        ears.read_lines(lines, None, lambda: called.append(1))
        self.assertEqual(called, [1])


class SaidLog(unittest.TestCase):
    def test_spoken_and_written_are_compared_sentence_by_sentence(self):
        rows = [{"at": 1.0, "text": "Nah, it's fine.", "beat": "But of course.",
                 "spoken": ["The offer stands whenever you want it."],
                 "written": "Very well. The offer stands whenever you want it."}]
        [row] = ears.said_rows(rows)
        self.assertEqual(row["spoken"], ["But of course.", "The offer stands whenever you want it."])
        self.assertEqual(row["only_said"], ["But of course."])
        self.assertEqual(row["only_wrote"], ["Very well."])

    def test_his_reply_card_starts_over_when_the_other_persona_takes_the_answer(self):
        tl = timeline.Timeline()
        tl.note(persona="diablo")

        def lines():
            yield "One."
            yield "Two."
            tl.note(persona="milim")
            yield "Three."

        with mock.patch.object(ears.presence, "show_reply", side_effect=["a", "a", "b"]) as shown:
            list(ears.told(lines(), tl, False, True))
        self.assertEqual([(c.args[0], c.kwargs["card_id"], c.kwargs["persona"]) for c in shown.call_args_list],
                         [("One.", None, "diablo"), ("One. Two.", "a", "diablo"), ("Three.", None, "milim")])

    def test_every_line_handed_to_his_voice_is_kept_in_order(self):
        tl = timeline.Timeline()
        list(ears.told(iter(["One.", "Two."]), tl, True, False))
        ears.spoke(tl, "Three.")
        self.assertEqual(tl.info["spoken"], ["One.", "Two.", "Three."])


class Dismiss(unittest.TestCase):
    def test_plain_goodbyes_need_no_one_to_read_them(self):
        with mock.patch.object(ears.jevfast, "ask") as asked:
            for line in ("Dismiss.", "That's all.", "That's all, thanks.", "Thanks, Diablo.", "go away", "nah I'm good",
                         "Shut up. Dismiss.", "Okay stop talking", "That's enough, thanks", "Never mind.", "Die.",
                         "Forget it", "Begone"):
                with self.subTest(line=line):
                    self.assertTrue(ears.dismissed(line))
        asked.assert_not_called()

    def test_jev_reads_every_other_way_of_saying_it(self):
        def read(state, questions, timeout=None, origin=""):
            away = "go away" in state or "be gone" in state.lower()
            return {"away": "away" if away and "how would" not in state else "other", "away_confidence": 0.95}

        with mock.patch.object(ears.jevfast, "ask", side_effect=read):
            self.assertTrue(ears.dismissed("I said go away."))
            self.assertTrue(ears.dismissed("Be gone."))
            self.assertFalse(ears.dismissed("If I wanted someone to go away, how would I make them do that?"))

    def test_an_unsure_or_failed_read_goes_on_to_the_brain(self):
        with mock.patch.object(ears.jevfast, "ask", return_value={"away": "away", "away_confidence": 0.5}):
            self.assertFalse(ears.dismissed("I said go away."))
        with mock.patch.object(ears.jevfast, "ask", return_value=None):
            self.assertFalse(ears.dismissed("I said go away."))

    def test_ordinary_lines_never_ask_jev(self):
        with mock.patch.object(ears.jevfast, "ask") as asked:
            for line in ("What's the weather tomorrow?", "Stop the music", "Stop.", "No.", "Close the window"):
                self.assertFalse(ears.dismissed(line))
        asked.assert_not_called()

    def test_dismissing_closes_the_window_and_clears_his_cards(self):
        ears.REPLIED.set()
        tl = timeline.Timeline()
        with mock.patch.object(ears.presence, "clear") as clear, mock.patch.object(ears, "set_state"), \
                mock.patch.object(ears.PENDING, "size", return_value=0), \
                mock.patch.object(ears.phrases, "pick", return_value=None), mock.patch.object(ears.chime, "play"), \
                mock.patch.object(ears.tour.Screen, "clear_marks") as marks:
            self.assertFalse(ears.dismiss({}, None, tl))
        clear.assert_called_once_with("reply", "diablo")
        marks.assert_called_once_with()
        self.assertFalse(ears.REPLIED.is_set())
        self.assertEqual(tl.info["outcome"], "dismissed")


class CutDrops(unittest.TestCase):
    def test_a_cut_reply_says_nothing_more_of_that_job(self):
        group = burst.Burst()
        job = group.start(lambda say: "", timeline.Timeline(), "count the words", run=False)
        job["early"] = ["Queued."]
        group.drop(job)
        self.assertTrue(job["dropped"])
        self.assertEqual(job["early"], [])
