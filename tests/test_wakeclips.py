"""Every real call is saved with its score, and the Voice page lists, plays and deletes a name's
activation recordings and training takes."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from voice import ears, ears_api, wake, wakeclips

CLIP = np.zeros(int(wake.CLIP_S * wake.RATE), dtype=np.float32)


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, value in (("DATA", self.root), ("SAMPLES", self.root / "samples")):
            patch = mock.patch.object(wake, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def take(self, word, n):
        wake.write_wav(wake.word_of(word).samples / "pos" / f"{n:03d}.wav", CLIP[:8000])

    def controller(self):
        return ears_api.Controller(ears_api.Live(), None, lambda: True, None, lambda: 0, lambda: 0)


class TestKeptWithItsScore(Case):
    def test_a_call_is_saved_with_who_fired_when_and_how_sure(self):
        path = ears.keep_wake(CLIP, "pos", "milim", {"score": 0.9312, "voice": 0.88, "outcome": "answered"},
                              heard_at=1_800_000_000.25)
        self.assertEqual(path.parent, wake.word_of("milim").samples / "live-pos")
        about = json.loads(path.with_suffix(".json").read_text())
        self.assertEqual(about["word"], "milim")
        self.assertEqual(about["label"], "pos")
        self.assertEqual(about["score"], 0.931)
        self.assertEqual(about["heard_at"], 1_800_000_000.25)
        self.assertEqual(about["seconds"], wake.CLIP_S)

    def test_a_misfire_never_lands_among_the_calls(self):
        ears.keep_wake(CLIP, "neg", "diablo", {"score": 0.8, "outcome": "heard nothing"})
        ears.keep_wake(CLIP, None, "diablo", {"score": 0.8, "outcome": "speech to text failed"})
        self.assertEqual(wakeclips.listed("diablo", "activation"), [])
        self.assertEqual(wake.live_counts(word="diablo"), {"pos": 0, "neg": 1})

    def test_pruning_takes_the_notes_with_the_clips(self):
        with mock.patch.object(wake, "LIVE_KEEP", 2):
            for i in range(4):
                wake.keep_live(CLIP, "pos", at=1000 + i, info={"score": 0.9})
        folder = wake.SAMPLES / "live-pos"
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["1002000.json", "1002000.wav", "1003000.json", "1003000.wav"])

    def test_a_note_that_cannot_be_written_keeps_the_clip(self):
        real = Path.write_text
        with mock.patch.object(Path, "write_text", lambda self, *a, **k: (_ for _ in ()).throw(OSError("full"))
                               if self.suffix == ".json" else real(self, *a, **k)):
            path = wake.keep_live(CLIP, "pos", at=1000, info={"score": 0.9})
        self.assertTrue(path.exists())
        self.assertFalse(path.with_suffix(".json").exists())

    def test_the_newest_call_moves_when_pruning_holds_the_count(self):
        with mock.patch.object(wake, "LIVE_KEEP", 2):
            for i in range(3):
                wake.keep_live(CLIP, "pos", at=1000 + i)
            before = wake.newest_live()
            wake.keep_live(CLIP, "pos", at=1010)
        self.assertEqual(wake.live_counts()["pos"], 2)
        self.assertEqual((before, wake.newest_live()), (1002000, 1010000))
        self.assertEqual(wake.newest_live("milim"), 0)


class TestListed(Case):
    def test_each_name_has_its_two_groups_newest_first(self):
        wake.keep_live(CLIP, "pos", at=1000, word="diablo", info={"score": 0.95, "heard_at": 999.5})
        wake.keep_live(CLIP, "pos", at=2000, word="diablo", info={"score": 0.81})
        wake.keep_live(CLIP, "pos", at=3000, word="milim", info={"score": 0.9})
        for n in (0, 1, 2):
            self.take("diablo", n)
        listed = wakeclips.all_listed("diablo")
        self.assertEqual([r["id"] for r in listed["activation"]], ["2000000", "1000000"])
        self.assertEqual(listed["activation"][1]["at"], 999.5)
        self.assertEqual(listed["activation"][0]["score"], 0.81)
        self.assertEqual(listed["training"], [{"id": "002", "take": 3}, {"id": "001", "take": 2}, {"id": "000", "take": 1}])
        self.assertEqual([r["id"] for r in wakeclips.listed("milim", "activation")], ["3000000"])
        self.assertEqual(wakeclips.listed("milim", "training"), [])

    def test_a_clip_saved_before_the_notes_still_lists(self):
        folder = wake.SAMPLES / "live-pos"
        wake.write_wav(folder / "1800000000123.wav", CLIP)
        rows = wakeclips.listed("diablo", "activation")
        self.assertEqual(rows, [{"id": "1800000000123", "at": 1800000000.123}])


class TestApi(Case):
    def test_lists_a_name(self):
        wake.keep_live(CLIP, "pos", at=1000, word="milim", info={"score": 0.9})
        code, body = self.controller().clips({"word": ["milim"]})
        self.assertEqual(code, 200)
        self.assertEqual(body["word"], "milim")
        self.assertEqual(len(body["activation"]), 1)
        self.assertEqual(self.controller().clips({"word": ["nobody"]})[0], 400)

    def test_plays_both_groups_and_guards_the_mic(self):
        wake.keep_live(CLIP, "pos", at=1000, word="milim")
        self.take("milim", 4)
        control = self.controller()
        with mock.patch.object(subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 0
            self.assertEqual(control.play({"kind": "activation", "word": "milim", "id": "1000000"})[0], 200)
            self.assertEqual(control.play({"kind": "training", "word": "milim", "id": "004"})[0], 200)
        self.assertTrue(control.playing())

    def test_refuses_paths_and_gone_clips(self):
        control = self.controller()
        for body in ({"kind": "activation", "id": "../../etc/passwd"}, {"kind": "training", "id": "004"},
                     {"kind": "activation", "word": "nobody", "id": "1"}):
            self.assertEqual(control.play(body)[0], 404, body)
        self.assertEqual(control.delete_clip({"group": "activation", "id": "../x"})[0], 404)
        self.assertEqual(control.delete_clip({"group": "room", "id": "1"})[0], 400)

    def test_delete_removes_the_clip_and_its_notes(self):
        path = wake.keep_live(CLIP, "pos", at=1000, word="diablo", info={"score": 0.9})
        self.take("diablo", 7)
        control = self.controller()
        self.assertEqual(control.delete_clip({"word": "diablo", "group": "activation", "id": "1000000"})[0], 200)
        self.assertFalse(path.exists() or path.with_suffix(".json").exists())
        self.assertEqual(control.delete_clip({"word": "diablo", "group": "training", "id": "007"})[0], 200)
        self.assertEqual(wakeclips.all_listed("diablo"), {"activation": [], "training": []})
        self.assertEqual(control.delete_clip({"word": "diablo", "group": "training", "id": "007"})[0], 404)


if __name__ == "__main__":
    unittest.main()
