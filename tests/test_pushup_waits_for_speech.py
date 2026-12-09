import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_pushup_rename import load_pushup


class TestWaitsForSpeech(unittest.TestCase):
    """A card never comes up while he dictates or talks to Diablo, nor for a short while after."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = load_pushup(Path(self.tmp.name))
        self.ears = Path(self.tmp.name) / "ears.json"
        mock.patch.object(self.m, "EARS_STATE", self.ears).start()
        self.addCleanup(mock.patch.stopall)
        self.m.LAST_SPEECH[:] = [0.0, ""]

    def write_ears(self, state, at, **extra):
        self.ears.write_text(json.dumps({"state": state, "at": at, "loop": False, "dictation": False, **extra}))

    def test_ears_states(self):
        now = time.time()
        for state in ("waking", "listening", "thinking", "speaking"):
            self.write_ears(state, now)
            self.assertTrue(self.m.ears_talking(now), state)
        self.write_ears("asleep", now)
        self.assertFalse(self.m.ears_talking(now))
        self.write_ears("asleep", now, dictation=True)
        self.assertTrue(self.m.ears_talking(now))
        self.write_ears("listening", now - self.m.EARS_STALE - 1)
        self.assertFalse(self.m.ears_talking(now), "a stuck ears file never holds cards forever")

    def test_real_proc_age(self):
        # A fresh child, not /proc/self: the test runner itself is as old as the suite run so far.
        child = subprocess.Popen(["sleep", "30"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        age = self.m.proc_age(Path(f"/proc/{child.pid}"))
        self.assertGreaterEqual(age, 0)
        self.assertLess(age, 10)

    def test_missing_ears_file(self):
        self.assertFalse(self.m.ears_talking())

    def test_holds_until_quiet_after_dictation(self):
        now = 1000.0
        with mock.patch.object(self.m, "gvoice_recording", return_value=True):
            self.assertEqual(self.m.speaking(now), "your dictation")
        with mock.patch.object(self.m, "gvoice_recording", return_value=False):
            self.assertEqual(self.m.speaking(now + self.m.SPEECH_QUIET - 1), "your dictation")
            self.assertIsNone(self.m.speaking(now + self.m.SPEECH_QUIET + 1))

    def test_talking_to_diablo(self):
        now = time.time()
        self.write_ears("speaking", now)
        with mock.patch.object(self.m, "gvoice_recording", return_value=False):
            self.assertEqual(self.m.speaking(now), "your talk with Diablo")


if __name__ == "__main__":
    unittest.main()
