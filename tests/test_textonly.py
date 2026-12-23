"""Text only at the desk (voice/textonly.py): a reply is shown and nothing is made into sound."""

import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import followup, heard
from tests.test_replies_in_full import LAMP, HubCase, Voice
from voice import ears, presence, textonly, timeline

ASKS = "Two boats leave on Friday. Shall I book the early one?"


class TestWords(unittest.TestCase):
    def test_the_lines_that_change_it(self):
        for line in ("Text only.", "Diablo, text only please", "switch to text only mode", "only show me your answers", "Don't read your replies aloud."):
            with self.subTest(line=line):
                self.assertEqual(textonly.intent(line), "off")
        for line in ("Speak again.", "Start speaking again, please.", "turn off text only", "say your answers aloud again"):
            with self.subTest(line=line):
                self.assertEqual(textonly.intent(line), "on")

    def test_other_lines_are_left_alone(self):
        for line in ("Stop talking.", "send a text only to the group", "is this file text only", "speak again about the boats", "say that again",
                     "read your answers from yesterday", ""):
            with self.subTest(line=line):
                self.assertIsNone(textonly.intent(line))

    def test_the_setting(self):
        self.assertTrue(textonly.speaks({}) and textonly.speaks(None) and textonly.speaks({"ears.speak": "1"}))
        self.assertFalse(textonly.speaks({"ears.speak": "0"}) or textonly.speaks({"ears.speak": "off"}))


class TestSwitch(unittest.TestCase):
    def switch(self, line, taken=True):
        settings, tl = ears.Settings({"hub_url": "http://hub"}), timeline.Timeline()
        settings.at = float("inf")
        with mock.patch.object(ears.hubclient, "set_setting", return_value=taken) as told, mock.patch.object(ears, "feedback") as sound, \
                mock.patch.object(ears, "quiet_error") as wrong:
            self.assertEqual(ears.local_line(None, settings, None, line, tl), "")
        return settings, told, sound, wrong

    def test_it_holds_at_the_hub_and_here_at_once(self):
        settings, told, sound, _ = self.switch("text only")
        told.assert_called_once_with(mock.ANY, "ears.speak", "0")
        self.assertFalse(textonly.speaks(settings.live))
        sound.done.assert_called_once_with()
        settings, told, _, _ = self.switch("speak again")
        told.assert_called_once_with(mock.ANY, "ears.speak", "1")
        self.assertTrue(textonly.speaks(settings.live))

    def test_a_hub_that_does_not_take_it_changes_nothing(self):
        settings, _, sound, wrong = self.switch("text only", taken=False)
        self.assertTrue(textonly.speaks(settings.live))
        sound.done.assert_not_called()
        wrong.assert_called_once()


class TestReply(HubCase):
    def setUp(self):
        super().setUp()
        self.cfg["ears.speak"] = "0"
        self.states = []
        state = mock.patch.object(ears, "_set_state", side_effect=lambda state, **_: self.states.append(state))
        state.start()
        self.addCleanup(state.stop)
        ears.REPLIED.clear()
        self.addCleanup(ears.REPLIED.clear)
        self.addCleanup(ears.new_reply)
        ears.new_reply()

    def answer(self, text, reply):
        self.ask(text, reply, hold=True)
        self.gates[text].set()

    def test_it_is_shown_not_said_and_the_hub_knows(self):
        self.answer("the lamp button is broken", LAMP)
        voice = Voice()
        voice.fetch_face = mock.Mock(side_effect=AssertionError("nothing is made into sound"))
        self.assertFalse(self.speak(voice))
        self.assertEqual(voice.played, [])
        shown = presence.show_reply.call_args_list[-1]
        self.assertEqual((shown.args[0], shown.kwargs["voiced"]), (LAMP, False))
        self.assertNotIn("speaking", self.states)
        row = self.aloud(LAMP, "shown")
        self.assertFalse(row["spoken"])
        self.assertIsNone(row.get("voice_place"))
        self.assertIn("shown to him", followup.heard_words({"text": LAMP, "meta": {"aloud": {"state": "shown", "at": 1}}}))

    def test_a_question_opens_the_window_with_time_to_read(self):
        self.answer("when do the boats leave", ASKS)
        self.speak(Voice())
        self.assertTrue(ears.REPLIED.is_set())
        window = ears.follow_up(self.cfg)
        self.assertAlmostEqual(window, ears.question_follow_s(self.cfg) + len(ASKS) / textonly.READ_CHARS_S, delta=0.2)

    def test_the_whole_of_a_long_answer_is_shown_and_nobody_sums_it_up(self):
        reply = " ".join(f"Boat number {n} leaves the harbour a little after the one before it." for n in range(40))
        with mock.patch.object(ears, "sum_up", side_effect=AssertionError("not summed up")):
            self.answer("tell me about every boat", reply)
            self.speak(Voice())
        self.assertEqual(presence.show_reply.call_args_list[-1].args[0], reply)

    def test_what_he_asks_to_hear_is_said(self):
        voice, tl = Voice(), timeline.Timeline()
        tl.note(act="read it all")
        ears.say_answer(None, voice, LAMP, self.cfg, None, None, tl)
        self.assertEqual(" ".join(voice.played), LAMP)
        voice = Voice()
        voice.reading = "part"
        ears.say_answer(None, voice, LAMP, self.cfg, None, None, timeline.Timeline("read"))
        self.assertEqual(" ".join(voice.played), LAMP)
        voice = Voice()
        ears.say_answer(None, voice, LAMP, self.cfg, None, None, timeline.Timeline("practice"))
        self.assertEqual(" ".join(voice.played), LAMP)

    def test_no_beat_and_nothing_made_ahead(self):
        voice = Voice()
        with mock.patch.object(ears.phrases, "pick", return_value=("Very well.", b"wav")) as picked:
            self.assertEqual(ears.beat_for(voice, self.cfg, timeline.Timeline())(), "")
        picked.assert_not_called()


class TestName(unittest.TestCase):
    def test_his_name_is_heard_while_the_lines_still_come(self):
        import queue

        import numpy as np

        more, blocks = threading.Event(), queue.Queue()

        class Mic:
            def read(self, timeout=0.5):
                blocks.put(1)
                return float(blocks.qsize()), np.zeros(1280, dtype=np.float32)

            def drain(self):
                pass

        def lines():
            yield "The first one."
            more.wait(3)
            yield "The second one."

        self.addCleanup(more.set)
        detector = mock.Mock(word="diablo", last=0.9)
        detector.feed.side_effect = lambda block: blocks.qsize() > 3
        tl = timeline.Timeline()
        with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)), mock.patch.object(ears, "address"), \
                mock.patch.object(ears.presence, "show_reply", return_value="card"), mock.patch.object(ears, "_set_state"), \
                mock.patch.object(ears, "over_reply", side_effect=AssertionError("nothing is played to talk over")), \
                mock.patch.object(ears.hubclient, "report_cut") as cut, mock.patch.object(ears.ownsound, "gated", return_value=False):
            self.assertTrue(ears._say_answer(Mic(), None, lines(), {"ears.speak": "0"}, detector, None, tl))
        cut.assert_not_called()
        self.assertEqual(ears.aloud(tl, True), "shown")
        self.assertIn("shown", tl.points)
        self.assertFalse({"tts_ready", "ack_ready", "first_audio"} & set(tl.points), "no voice was waited for")


class TestHeard(unittest.TestCase):
    def test_shown_is_a_state_of_its_own(self):
        self.assertEqual(heard.aloud({"aloud": {"state": "shown"}}), "shown")
        self.assertLess(heard.STATES["shown"], heard.STATES["all"], "reading it aloud later lifts it")


if __name__ == "__main__":
    unittest.main()
