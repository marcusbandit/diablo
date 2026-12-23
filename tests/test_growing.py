"""A line played while its voice is still making it (voice/growing.py, playback.Output.add)."""

import base64
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import fishaudio, speechjoin
from voice import captions, growing, playback, tts
from tests.test_playback import Capture, Clock, Stream, pull, times

RATE = 24000
LINE = "The lamp is off now, and the door is locked."


def tone(seconds, rate=RATE, level=0.3, hz=220.0):
    at = np.arange(int(seconds * rate)) / rate
    return (np.sin(2 * np.pi * hz * at) * level * 32767).astype("<i2").tobytes()


def quiet(seconds, rate=RATE):
    return bytes(2 * int(seconds * rate))


def event(pcm, words, offset=0.0, seq=0):
    return "data: " + json.dumps({
        "audio_base64": base64.b64encode(pcm).decode(), "chunk_seq": seq, "chunk_audio_offset_sec": offset,
        "alignment": {"segments": [{"text": word, "start": start, "end": end} for word, start, end in words]}})


def word_times(line=LINE, each=0.2):
    return [(word, i * each, (i + 1) * each) for i, word in enumerate(line.split())]


class TestNumbered(unittest.TestCase):
    """Samples that carry their own number, so what was heard says exactly which ones they were."""

    def setUp(self):
        self.clock = Clock()
        self.output = playback.Output(opener=Stream, clock=self.clock, wall=lambda: 1000.0 + self.clock(), idle_s=60)
        self.addCleanup(self.output.close)

    def samples(self, count, of=2000):
        return (np.arange(1, count + 1, dtype=np.float32) + 0.0) / of

    def pull(self, frames=100):
        out = pull(self.output, frames)
        self.clock.sleep(frames / 1000)
        return out

    def test_more_samples_go_on_without_a_seam(self):
        clip = self.output.play(self.samples(400), 1000, growing=True)
        heard = [self.pull(), self.pull()]
        self.output.add(clip, self.samples(800))
        heard += [self.pull() for _ in range(5)]
        self.output.whole(clip, self.samples(900))
        heard += [self.pull() for _ in range(2)]
        np.testing.assert_allclose(np.concatenate(heard), self.samples(900), atol=1e-6)
        self.assertTrue(clip.finished.is_set())
        self.assertEqual(clip.dries, 0)
        self.assertAlmostEqual(clip.ended_at - clip.heard_at, 0.9)

    def test_running_dry_fades_waits_and_goes_on_from_where_it_faded(self):
        clip = self.output.play(self.samples(300), 1000, growing=True)
        heard = np.concatenate([self.pull() for _ in range(4)])
        np.testing.assert_allclose(heard[:290], self.samples(290), atol=1e-6)
        self.assertLess(heard[299], heard[290])
        self.assertTrue(np.all(heard[300:] == 0))
        self.assertEqual((clip.dries, clip.finished.is_set()), (1, False))
        self.assertAlmostEqual(clip.held_at, clip.heard_at + 0.3)
        self.output.add(clip, self.samples(400))
        self.assertTrue(np.all(self.pull() == 0))
        self.output.add(clip, self.samples(700))
        first = clip.heard_at
        heard = self.pull()
        self.assertLess(abs(heard[0]), 0.02)
        np.testing.assert_allclose(heard[40:], self.samples(700)[330:390], atol=1e-6)
        self.assertIsNone(clip.held_at)
        self.assertAlmostEqual(clip.heard_at, first + 0.21)
        self.output.whole(clip, self.samples(700))
        for _ in range(4):
            self.pull()
        self.assertTrue(clip.finished.is_set())
        self.assertAlmostEqual(clip.ended_at - clip.heard_at, 0.7)

    def test_a_line_that_ends_while_it_is_dry_ended_when_it_went_quiet(self):
        clip = self.output.play(self.samples(300), 1000, growing=True)
        for _ in range(5):
            self.pull()
        self.output.whole(clip, self.samples(300))
        self.assertTrue(np.all(self.pull() == 0))
        self.assertTrue(clip.finished.is_set())
        self.assertAlmostEqual(clip.ended_at, clip.heard_at + 0.3)

    def test_a_tail_cut_off_behind_the_place_it_plays_ends_it(self):
        clip = self.output.play(self.samples(600), 1000, growing=True)
        for _ in range(4):
            self.pull()
        self.output.whole(clip, self.samples(350))
        self.pull()
        self.assertTrue(clip.finished.is_set())

    def test_a_hold_while_it_grows_keeps_the_place(self):
        clip = self.output.play(self.samples(300), 1000, growing=True)
        self.pull()
        self.output.hold()
        self.pull()
        self.output.whole(clip, self.samples(800))
        self.assertTrue(np.all(self.pull() == 0))
        self.output.go_on(lambda c: 100)
        heard = self.pull()
        np.testing.assert_allclose(heard[40:], self.samples(800)[140:200], atol=1e-6)

    def test_a_hold_while_it_is_dry_goes_on_once_there_is_more(self):
        clip = self.output.play(self.samples(300), 1000, growing=True)
        for _ in range(4):
            self.pull()
        self.output.hold()
        self.assertTrue(np.all(self.pull() == 0))
        self.output.go_on(lambda c: 250)
        self.pull()
        self.output.whole(clip, self.samples(500))
        heard = np.concatenate([self.pull() for _ in range(4)])
        self.assertAlmostEqual(float(heard.max()), 500 / 2000)
        self.assertTrue(clip.finished.is_set())

    def test_a_cut_is_silent_from_the_next_buffer(self):
        clip = self.output.play(self.samples(300), 1000, growing=True)
        self.pull()
        self.output.cut(clip)
        self.assertTrue(np.all(self.pull() == 0))
        self.assertTrue(clip.finished.is_set())

    def test_the_ears_own_sound_covers_what_was_added(self):
        own = playback.ownsound.OwnSound(clock=self.clock)
        output = playback.Output(opener=Stream, clock=self.clock, idle_s=60, own=own)
        self.addCleanup(output.close)
        clip = output.play(self.samples(300), 1000, growing=True)
        output.add(clip, np.zeros(20000, dtype=np.float32))
        self.assertTrue(own.busy(self.clock() + 19.0))


class TestSilence(unittest.TestCase):
    def test_the_ends_go_and_the_words_move_with_them(self):
        pcm = quiet(0.3) + tone(1.0) + quiet(0.28)
        cut, words = growing.without_silence(pcm, RATE, [("Hi", 0.3, 1.3)])
        self.assertAlmostEqual(len(cut) / 2 / RATE, 1.0 + growing.HEAD_KEEP_S + growing.TAIL_KEEP_S, delta=0.011)
        self.assertAlmostEqual(words[0][1], growing.HEAD_KEEP_S, delta=0.006)

    def test_a_silent_or_tight_clip_stays_as_it_is(self):
        for pcm in (quiet(0.5), tone(0.5)):
            self.assertEqual(growing.without_silence(pcm, RATE)[0], pcm)

    def test_a_pause_inside_the_line_is_kept(self):
        pcm = tone(0.4) + quiet(0.5) + tone(0.4)
        self.assertEqual(growing.without_silence(pcm, RATE)[0], pcm)


class TestRestOf(unittest.TestCase):
    def test_it_goes_on_from_the_first_word_that_was_not_all_there(self):
        words = [("One", 0.0, 0.2), ("two", 0.2, 0.4), ("thr", 0.4, 0.5)]
        again = [("One", 0.0, 0.25), ("two", 0.25, 0.5), ("three", 0.5, 0.75), ("four.", 0.75, 1.0)]
        pcm, placed = growing.rest_of(tone(0.5), words, 0, tone(1.0), again, RATE)
        self.assertEqual([word for word, _, _ in placed], ["One", "two", "three", "four."])
        self.assertAlmostEqual(placed[2][1], 0.4, delta=0.03)
        self.assertAlmostEqual(len(pcm) / 2 / RATE, 0.9, delta=0.04)

    def test_what_may_have_been_heard_stays(self):
        words = [("One", 0.0, 0.2), ("two", 0.2, 0.5)]
        first = tone(0.5)
        pcm, _ = growing.rest_of(first, words, int(0.45 * RATE), tone(1.0), [("One", 0.0, 0.3), ("two", 0.3, 1.0)], RATE)
        self.assertEqual(pcm[:int(0.43 * RATE) * 2], first[:int(0.43 * RATE) * 2])

    def test_without_word_times_the_whole_line_is_said_again(self):
        pcm, _ = growing.rest_of(tone(0.5), [], 0, tone(1.0), None, RATE)
        self.assertAlmostEqual(len(pcm) / 2 / RATE, 1.5, delta=0.02)


class Slow:
    """Fish, whose pieces come when the test lets them. A piece that is an exception breaks the stream."""

    status_code = 200

    def __init__(self, *pieces):
        self.pieces = pieces
        self.go = [threading.Event() for _ in pieces]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_lines(self):
        for piece, go in zip(self.pieces, self.go):
            go.wait(5)
            if isinstance(piece, Exception):
                raise piece
            yield piece


class Client:
    def __init__(self, *streams):
        self.streams = list(streams)
        self.asked = 0

    def stream(self, *args, **kwargs):
        self.asked += 1
        return self.streams.pop(0)


class TestFishHandsPiecesOut(unittest.TestCase):
    def test_every_piece_comes_with_all_there_is(self):
        got = []
        stream = Slow(event(tone(0.4), word_times()[:2]), event(tone(0.4), word_times()[:4]))
        for go in stream.go:
            go.set()
        fishaudio.say("x", "k", "v", client=Client(stream), on_audio=lambda pcm, words: got.append((len(pcm), len(words))))
        self.assertEqual(got, [(19200, 2), (38400, 4)])

    def test_a_line_that_broke_after_its_first_piece_is_not_tried_again_there(self):
        import httpx

        stream = Slow(event(tone(0.4), []), httpx.ReadError("gone"))
        for go in stream.go:
            go.set()
        client = Client(stream, Slow())
        with self.assertRaises(httpx.ReadError):
            fishaudio.speak("x", "k", "v", client=client, on_audio=lambda *_: None)
        self.assertEqual(client.asked, 1)

    def test_the_connection_is_opened_once_a_minute_at_most(self):
        client, now = mock.Mock(), [100.0]
        self.addCleanup(fishaudio._warmed.update, at=0.0)
        fishaudio._warmed.update(at=0.0)
        self.assertEqual([fishaudio.warm(client, lambda: now[0]) for _ in range(2)], [True, False])
        now[0] += fishaudio.WARM_S + 1
        self.assertTrue(fishaudio.warm(client, lambda: now[0]))


class Pump:
    """A stream pulled in real time, keeping what it played."""

    def __init__(self, rate, callback):
        self.rate, self.callback, self.on = rate, callback, True
        self.played = []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        frames, next_at = self.rate // 100, time.monotonic()
        while self.on:
            out = np.zeros((frames, 1), dtype=np.float32)
            self.callback(out, frames, times(0.01), None)
            self.played.append(out[:, 0].copy())
            next_at += 0.01
            time.sleep(max(0.0, next_at - time.monotonic()))

    def stop(self):
        self.on = False

    def close(self):
        self.on = False

    def loud(self):
        heard = np.abs(np.concatenate(self.played)) > 0.01
        return float(heard.sum()) / self.rate


class TestHeSpeaksWhileItIsMade(unittest.TestCase):
    CFG = {"fish.api_key": "k", "fish.voice_id": "f", "hub_url": "http://hub.example.com", "speech_hold": "off", "kokoro": "off"}

    def setUp(self):
        for target, value in (("voice.state.is_deaf", False), ("voice.state.is_muted", False)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in ("voice.hubclient.report_usage", "voice.tts.mouth.stopped", "voice.tts.spoken.keep_soon"):
            patcher = mock.patch(target)
            setattr(self, target.rsplit(".", 1)[-1], patcher.start())
            self.addCleanup(patcher.stop)
        self.faces = []
        patcher = mock.patch.object(tts.mouth, "playing", side_effect=lambda track, *a, **k: self.faces.append(track))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch("hub.feelings.tag_soon", return_value=lambda wait=0.0: [])
        patcher.start()
        self.addCleanup(patcher.stop)
        tts._fish_out.update(until=0.0)
        self.streams = []

        def opener(rate, callback):
            self.streams.append(Pump(rate, callback))
            return self.streams[-1]

        self.output = playback.Output(opener=opener, idle_s=60)
        self.addCleanup(self.output.close)
        self.speaker = tts.Speaker({}, Capture(), gap=lambda: 0.0, output=self.output, local=False, clips_wait=lambda **_: None)

    def say(self, client, lines=(LINE,), cfg=None, **more):
        heard = threading.Event()
        done = []
        with mock.patch.object(fishaudio, "_client", return_value=client):
            thread = threading.Thread(target=lambda: done.append(
                self.speaker.say_stream(list(lines), {**self.CFG, **(cfg or {})}, on_heard=heard.set, **more)))
            thread.start()
            yield heard
            thread.join(8)
        self.assertTrue(done, "he never finished")
        yield done[0]

    def test_he_begins_on_the_first_piece_and_says_all_of_it(self):
        words = word_times()
        stream = Slow(event(tone(0.5), words[:2]), event(tone(1.3), words), event(quiet(0.28), words))
        saying = self.say(Client(stream))
        heard = next(saying)
        stream.go[0].set()
        self.assertTrue(heard.wait(2), "he waited for the whole line")
        self.assertFalse(self.keep_soon.called)
        stream.go[1].set()
        stream.go[2].set()
        state, _, duration = next(saying)
        self.assertEqual(state, "done")
        self.assertAlmostEqual(duration, 1.8 + growing.TAIL_KEEP_S, delta=0.02)
        self.assertAlmostEqual(self.streams[0].loud(), 1.8, delta=0.12)
        self.assertEqual(self.faces[-1]["caption"]["text"], LINE)
        self.assertAlmostEqual(self.faces[-1]["caption"]["words"][3][0], words[3][1], delta=0.02)
        self.assertGreater(len(self.faces), 1)
        line, _, wav = self.keep_soon.call_args.args
        self.assertEqual((line, wav.engine, len(wav.words)), (LINE, "fish", len(words)))

    def test_a_slow_network_costs_a_pause_and_no_words(self):
        words = word_times()
        stream = Slow(event(tone(0.5), words[:2]), event(tone(1.3), words))
        saying = self.say(Client(stream))
        heard = next(saying)
        stream.go[0].set()
        heard.wait(2)
        time.sleep(0.9)
        stream.go[1].set()
        self.assertEqual(next(saying)[0], "done")
        self.assertAlmostEqual(self.streams[0].loud(), 1.8, delta=0.15)

    def test_a_line_that_breaks_off_goes_on_from_the_next_word(self):
        import httpx

        words = word_times()
        broken = Slow(event(tone(0.5), words[:2]), httpx.ReadError("gone"))
        again = Slow(event(tone(1.8), words))
        broken.go[0].set()
        again.go[0].set()
        saying = self.say(Client(broken, again))
        heard = next(saying)
        self.assertTrue(heard.wait(2))
        with self.assertLogs("diablo.tts", "WARNING"):
            broken.go[1].set()
            state, _, duration = next(saying)
        self.assertEqual((state, self.speaker.missed), ("done", []))
        self.assertGreater(duration, 1.75)
        self.assertLess(duration, 2.2)
        self.assertEqual([word for word, _, _ in self.keep_soon.call_args.args[2].words], LINE.split())

    def test_a_line_that_cannot_be_put_together_still_ends(self):
        import httpx

        words = word_times()
        for broken_by, again, missed in (("rest_of", [Slow(event(tone(1.8), words))], [LINE]), ("without_silence", [], [])):
            with self.subTest(broken_by=broken_by), mock.patch.object(growing, broken_by, side_effect=ValueError("no")):
                self.speaker.missed.clear()
                first = Slow(event(tone(0.5), words[:2]), *([httpx.ReadError("gone")] if again else [event(tone(1.0), words)]))
                for stream in (first, *again):
                    stream.go[0].set()
                saying = self.say(Client(first, *again))
                self.assertTrue(next(saying).wait(2))
                with self.assertLogs("diablo.tts", "ERROR"):
                    first.go[1].set()
                    state, _, duration = next(saying)
                self.assertEqual((state, self.speaker.missed), ("done", missed))
                self.assertGreater(duration, 0.45)

    def test_nothing_at_all_hands_the_line_on_as_before(self):
        import httpx

        stream = Slow(httpx.ReadTimeout("dead"))
        stream.go[0].set()
        with mock.patch.object(self.speaker, "_piper_wav", return_value=tts.TimedWav(growing.as_wav(tone(0.3), RATE))) as piper:
            saying = self.say(Client(stream))
            next(saying)
            self.assertEqual(next(saying)[0], "done")
        piper.assert_called_once()

    def test_a_cut_stops_it_at_once(self):
        stream = Slow(event(tone(0.5), []), event(tone(3.0), []))
        saying = self.say(Client(stream))
        heard = next(saying)
        stream.go[0].set()
        heard.wait(2)
        cut = time.monotonic()
        self.speaker.stop_now()
        self.assertEqual(next(saying)[0], "interrupted")
        self.assertLess(time.monotonic() - cut, 0.3)
        stream.go[1].set()

    def test_the_setting_turns_it_off(self):
        stream = Slow(event(tone(0.5), []), event(tone(0.5), []))
        saying = self.say(Client(stream), cfg={"tts.grow": "0"})
        heard = next(saying)
        stream.go[0].set()
        self.assertFalse(heard.wait(0.4))
        stream.go[1].set()
        next(saying)

    def test_only_the_first_line_is_played_while_it_is_made(self):
        first = Slow(event(tone(0.4), []))
        second = Slow(event(tone(0.4), []), event(tone(0.2), []))
        first.go[0].set()
        second.go[0].set()
        saying = self.say(Client(first, second), lines=("One here.", "Two there."))
        next(saying).wait(2)
        time.sleep(0.9)
        self.assertLess(self.streams[0].loud(), 0.45)
        second.go[1].set()
        next(saying)
        self.assertAlmostEqual(self.streams[0].loud(), 1.0, delta=0.1)


class TestTheCardFollows(unittest.TestCase):
    def setUp(self):
        captions.begin()
        captions.finish()
        self.card = {"said": []}
        for name, run in (("add_said", lambda card, said, **_: self.card["said"].extend(dict(line) for line in said)),
                          ("holds", lambda *_: True), ("take_voiced", lambda *_: "card"), ("end_said", lambda *_, **__: None),
                          ("hold_said", lambda *_: None),
                          ("move_said", lambda *_, **__: None),
                          ("retime_said", lambda card, first, moved, **_: [line.update(new) for line, new in
                                                                          zip(self.card["said"][first:], moved)])):
            patcher = mock.patch.object(captions.presence, name, side_effect=run)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(captions.begin)
        self.addCleanup(captions.finish)

    def caption(self, *starts, text="One two. Three four."):
        return {"text": text, "words": [[at, at + 0.2] for at in starts]}

    def test_a_line_already_begun_keeps_its_start_and_a_later_one_moves(self):
        captions.heard(self.caption(0.0, 0.3, 0.9, 1.2), 100.0)
        captions.retimed(self.caption(0.05, 0.4, 1.4, 1.8), now=100.2)
        first, second = self.card["said"]
        self.assertEqual((first["at"], second["at"]), (100.0, 101.4))
        self.assertEqual(first["words"][1], [0.4, 0.6])
        self.assertEqual(captions.words_heard(now=100.5), ["One two."])

    def test_while_he_is_held_it_waits_until_he_goes_on(self):
        captions.heard(self.caption(0.0, 0.3, 0.9, 1.2), 100.0)
        captions.held(100.2)
        captions.retimed(self.caption(0.0, 0.4, 1.4, 1.8), now=100.3)
        self.assertEqual(self.card["said"][1]["at"], 100.9)
        captions.went_on(105.0)
        self.assertEqual(self.card["said"][1]["at"], 106.4)

    def test_a_part_of_the_words_anchors_the_guess_for_the_rest(self):
        line = "One two three four five six."
        words = [("One", 0.0, 0.3), ("two", 0.3, 0.6)]
        length = captions.expected(line, 0.7, words)
        self.assertGreater(length, 1.5)
        found = captions.timed(line, length, None, words, part=True)
        self.assertEqual((found["source"], found["words"][1][0]), ("service", 0.3))
        self.assertGreater(found["words"][5][0], 1.0)


if __name__ == "__main__":
    unittest.main()
