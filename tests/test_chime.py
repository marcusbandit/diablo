"""A chime goes into a stream that is open already, and to a player when there is none (voice/chime.py)."""

import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_playback import Stream, times
from voice import chime, ownsound, playback


class TestChime(unittest.TestCase):
    def setUp(self):
        self.gate, self.heard, self.opened = ownsound.OwnSound(), [], []
        for patch in (mock.patch.object(chime, "LATE_S", 0.15), mock.patch.object(chime, "_player", side_effect=self.said_by_player)):
            patch.start()
            self.addCleanup(patch.stop)
        self.players = []
        self.addCleanup(chime.install, None)

    def said_by_player(self, name, wait=False):
        self.players.append(name)
        return mock.Mock()

    def stream(self, alive=True):
        def opener(rate, callback):
            stream = Stream(rate, callback)
            self.opened.append(stream)
            if alive:
                threading.Thread(target=self.pump, args=(stream,), daemon=True).start()
            return stream

        output = playback.Output(opener=opener, idle_s=5, own=self.gate)
        self.addCleanup(output.close)
        chime.install(output)
        return output

    def pump(self, stream):
        frames = stream.rate // 100
        while not stream.closed:
            out = np.zeros((frames, 1), dtype=np.float32)
            stream.callback(out, frames, times(0.0), None)
            self.heard.append(out[:, 0].copy())
            time.sleep(0.01)

    def test_no_stream_yet_a_player_says_it_and_the_next_one_is_in_the_stream(self):
        output = self.stream()
        chime.play("listen")
        self.assertEqual(self.players, ["listen"])
        until = time.monotonic() + 2
        while not output.ready and time.monotonic() < until:
            time.sleep(0.005)
        before = time.monotonic()
        sound = chime.play("ok")
        self.assertTrue(sound.clip.started.wait(1))
        self.assertLess(sound.clip.heard_at - before, 0.1)
        self.assertTrue(self.gate.busy())
        self.assertEqual(sound.wait(), 0)
        self.assertEqual(self.players, ["listen"])
        self.assertGreater(max(float(np.max(np.abs(each))) for each in self.heard), 0.1)

    def test_the_stream_opens_once_and_only_when_installed(self):
        chime.ready()
        output = self.stream()
        chime.ready()
        until = time.monotonic() + 2
        while not output.ready and time.monotonic() < until:
            time.sleep(0.005)
        chime.ready()
        self.assertEqual(len(self.opened), 1)

    def test_a_new_one_does_not_wait_for_the_one_still_ringing(self):
        output = self.stream()
        output.prime(chime.RATE)
        first = chime.play("listen")
        first.clip.started.wait(1)
        second = chime.play("done")
        self.assertTrue(second.clip.started.wait(1))
        self.assertLess(second.clip.heard_at - first.clip.heard_at, chime.seconds("listen") / 2)
        self.assertEqual(self.players, [])

    def test_a_stream_that_takes_nothing_gives_way_to_the_player(self):
        output = self.stream(alive=False)
        output.prime(chime.RATE)
        chime.play("done")
        until = time.monotonic() + 2
        while not self.players and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(self.players, ["done"])
        self.assertFalse(output.ready)


if __name__ == "__main__":
    unittest.main()
