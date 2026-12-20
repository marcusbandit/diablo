import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests.test_tts import make_wav
from voice import ears, ears_api, presence, spoken, tts


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg keeps the audio")
class Kept(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        patch = mock.patch.dict(os.environ, {"DIABLO_SPOKEN": str(self.root)})
        patch.start()
        self.addCleanup(patch.stop)

    def wav(self, seconds=1.0):
        wav = tts.TimedWav(make_wav(seconds))
        wav.words = [("Good", 0.0, 0.3), ("evening.", 0.3, 0.9)]
        return wav

    def test_a_line_comes_back_with_its_word_times(self):
        self.assertTrue(spoken.keep("Good evening.", "diablo", self.wav()))
        pcm, rate, words = spoken.load("**good** evening.", "diablo")
        self.assertAlmostEqual(len(pcm) / 2 / rate, 1.0, delta=0.05)
        self.assertEqual(words[1], ("evening.", 0.3, 0.9))

    def test_a_sign_or_a_currency_is_another_line(self):
        spoken.keep("It is -5 degrees.", "diablo", self.wav())
        self.assertIsNone(spoken.load("It is 5 degrees.", "diablo"))
        self.assertNotEqual(spoken.name("That is $5.", "diablo"), spoken.name("That is €5.", "diablo"))

    def test_a_stand_in_voice_is_kept_but_never_read_back(self):
        spoken.keep("Good evening.", "diablo", self.wav())
        standin = self.wav(2.0)
        standin.local = True
        self.assertTrue(spoken.keep("Good evening.", "diablo", standin))
        pcm, rate, _ = spoken.load("Good evening.", "diablo")
        self.assertAlmostEqual(len(pcm) / 2 / rate, 1.0, delta=0.05)
        spoken.keep("New line.", "milim", standin)
        self.assertIsNone(spoken.load("New line.", "milim"))

    def test_a_long_message_is_split_without_trying_every_run(self):
        with mock.patch.object(spoken, "has", return_value=False) as has:
            self.assertEqual(len(spoken.lines("Yes it is. " * 400, "diablo")), 400)
        self.assertLess(has.call_count, 400 * spoken.JOIN_MOST)

    def test_each_persona_has_her_own(self):
        spoken.keep("Good evening.", "diablo", self.wav())
        self.assertIsNone(spoken.load("Good evening.", "milim"))

    def test_neighbours_he_said_as_one_line_are_joined(self):
        spoken.keep("One is here. Two is there.", "diablo", self.wav())
        self.assertEqual(spoken.lines("**One** is here. Two is [there](https://example.com). Three is new.", "diablo"),
                         ["One is here. Two is there.", "Three is new."])

    def test_the_longest_unheard_go_first(self):
        spoken.keep("Old line.", "diablo", self.wav())
        os.utime(self.root / f"{spoken.name('Old line.', 'diablo')}.opus", (1, 1))
        with mock.patch.object(spoken, "CAP_BYTES", 1):
            spoken.keep("New line.", "diablo", self.wav())
        self.assertFalse(spoken.has("Old line.", "diablo"))

    def test_off_keeps_nothing(self):
        with mock.patch.dict(os.environ, {"DIABLO_SPOKEN": "off"}):
            self.assertFalse(spoken.keep("Good evening.", "diablo", self.wav()))
            self.assertIsNone(spoken.load("Good evening.", "diablo"))

    def test_a_kept_line_is_read_without_the_voice_service(self):
        spoken.keep("Good evening.", "diablo", self.wav())
        speaker = tts.Speaker({}, mock.Mock(), spawn=mock.Mock())
        speaker.reading = True
        with mock.patch.object(speaker, "_fetch", side_effect=AssertionError("fetched")), \
                mock.patch.object(tts.feelings, "tag_soon", return_value=lambda wait: None):
            wav, face = speaker.fetch_face("Good evening.", {})
        self.assertEqual(face["caption"]["text"], "Good evening.")
        self.assertEqual(wav.words[0][0], "Good")


class Read(unittest.TestCase):
    def setUp(self):
        saved = ears._last_state
        self.addCleanup(setattr, ears, "_last_state", saved)
        self.addCleanup(ears.READING.update, job=None)
        ears._last_state = "asleep"
        for patch in (mock.patch.object(ears, "listening", return_value=True),
                      mock.patch.object(ears.vstate, "is_deaf", return_value=False),
                      mock.patch.object(ears.vstate, "is_muted", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_he_reads_it_when_he_is_quiet(self):
        self.assertEqual(ears.read_aloud("One. Two.", "milim", "42"), (True, ""))
        job = ears.READING["job"]
        self.assertEqual(job["lines"], ["One.", "Two."])
        self.assertEqual((job["tl"].info["persona"], job["tl"].info["message"]), ("milim", "42"))

    def test_he_refuses_while_busy(self):
        ears._last_state = "listening"
        self.assertEqual(ears.read_aloud("One."), (False, "he is busy (listening)"))

    def test_a_second_message_takes_the_first_ones_place(self):
        ears.read_aloud("One.", message="1")
        first = ears.READING["job"]
        ears._last_state = "speaking"
        self.assertEqual(ears.read_aloud("Two.", message="2"), (True, ""))
        self.assertTrue(first["tl"].cancel.is_set())
        self.assertEqual(ears.READING["job"]["lines"], ["Two."])

    def test_a_stop_before_the_first_word_says_nothing(self):
        ears.read_aloud("One.")
        self.assertTrue(ears.stop_reading())
        with mock.patch.object(ears, "say_answer", side_effect=AssertionError("said")):
            self.assertFalse(ears.say_read(None, mock.Mock(), {}, None, None))
        self.assertIsNone(ears.READING["job"])

    def test_the_hub_waits_until_he_has_read(self):
        ears.read_aloud("One.")
        self.assertEqual(ears.offer("Lunch?"), (False, "busy (reading a message aloud)"))
        self.assertEqual(ears.busy(), "reading a message aloud")

    def test_one_replaced_as_it_starts_still_stops(self):
        ears.read_aloud("One.", message="1")

        def replaced(mic, speaker, words, cfg, detector, tap, tl):
            ears.read_aloud("Two.", message="2")
            self.assertTrue(tl.cancel.is_set())
            self.assertEqual(list(words), ["One."])
            return False

        with mock.patch.object(ears, "say_answer", side_effect=replaced):
            ears.say_read(None, mock.Mock(), {}, None, None)
        self.assertEqual(ears.READING["job"]["lines"], ["Two."])
        self.assertFalse(ears.READING["job"]["tl"].cancel.is_set())

    def test_the_panel_passes_it_on(self):
        read = mock.Mock(return_value=(False, "he is muted"))
        live = mock.Mock()
        controller = ears_api.Controller(live, None, None, None, None, None, on_read=read, on_read_stop=lambda: True)
        self.assertEqual(controller.read({"text": "One.", "persona": "Milim", "message": 7}),
                         (409, {"ok": False, "why": "he is muted"}))
        read.assert_called_once_with("One.", persona="milim", message="7")
        self.assertEqual(controller.read({})[0], 400)
        self.assertEqual(controller.read_stop(), (200, {"ok": True, "stopped": True}))

    def test_the_card_names_the_message(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(presence, "FILE", Path(folder) / "presence.json"), \
                mock.patch.object(presence, "STATE_DIR", Path(folder)):
            presence.show_reply("One.", voiced=True, persona="diablo", message="42")
            card = json.loads((Path(folder) / "presence.json").read_text())["cards"][-1]
        self.assertEqual(card["message"], "42")
