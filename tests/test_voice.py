import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import config, voiceid


class TestVoiceGateToggle(unittest.TestCase):
    def test_off_by_string(self):
        for value in ("0", "false", "no", "off", ""):
            self.assertFalse(voiceid.gate_on({"voiceprint": value}), value)

    def test_on_by_string(self):
        for value in ("1", "true", "yes", "on"):
            self.assertTrue(voiceid.gate_on({"voiceprint": value}), value)

    def test_bool_and_default(self):
        self.assertTrue(voiceid.gate_on({}))
        self.assertTrue(voiceid.gate_on({"voiceprint": True}))
        self.assertFalse(voiceid.gate_on({"voiceprint": False}))

    def test_verify_off_passes_everyone(self):
        passed, similarity, speaker = voiceid.verify(None, 16000, {"voiceprint": "0"})
        self.assertTrue(passed)
        self.assertEqual(similarity, 1.0)
        self.assertIn("gate off", speaker)


class TestConfig(unittest.TestCase):
    def test_required_defaults_exist(self):
        for key in (
            "voice_rms_floor", "engage_window_s",
            "rms_floor", "min_speech_s", "silence_tail_s", "join_window_s",
            "env_decay", "release_floor", "meter_ceiling",
        ):
            self.assertIn(key, config.DEFAULTS, f"missing default: {key}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
