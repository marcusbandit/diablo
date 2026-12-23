"""Cutting a reply off with the name while it plays: the echo canceller (voice/echo.py), the
rules a name heard over his own voice must pass (voice/ears.py), and the cut reaching the hub's
history (hub/cutoffs.py)."""

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import context, cutoffs, db
from voice import ears, echo, hubclient, ownsound, wake


def noise(n, seed=1):
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32) * 0.05


class TestReference(unittest.TestCase):
    def test_samples_come_back_across_the_ring_edge(self):
        ref = echo.Reference(keep_s=0.1, rate=1000)
        data = np.arange(250, dtype=np.float32)
        for at in range(0, 250, 30):
            ref.feed(data[at:at + 30], stamp=at / 1000)
        self.assertEqual(ref.count, 250)
        self.assertTrue(np.array_equal(ref.take(160, 90), data[160:250]))

    def test_samples_gone_or_not_yet_there_are_none(self):
        ref = echo.Reference(keep_s=0.1, rate=1000)
        ref.feed(np.zeros(250, dtype=np.float32), stamp=0.25)
        self.assertIsNone(ref.take(100, 10))
        self.assertIsNone(ref.take(245, 10))

    def test_a_restart_starts_a_new_epoch(self):
        ref = echo.Reference()
        epoch = ref.epoch
        ref.feed(np.zeros(100, dtype=np.float32), stamp=1.0)
        ref.restart()
        self.assertEqual(ref.count, 0)
        self.assertEqual(ref.epoch, epoch + 1)
        self.assertIsNone(ref.origin())


class TestLag(unittest.TestCase):
    def test_finds_where_the_echo_sits(self):
        far = noise(16000 * 3)
        near = far[9000:9000 + 16000] * 0.1 + noise(16000, seed=2) * 0.01
        start = 9000 - 4000
        shift, sharp = echo.lag(near, far[start:start + 16000 + 8000], 4000)
        self.assertEqual(start + shift, 9000)
        self.assertGreater(sharp, echo.ALIGN_SHARP)

    def test_unrelated_sound_is_not_sharp(self):
        shift, sharp = echo.lag(noise(16000, seed=3), noise(24000, seed=4), 4000)
        self.assertLess(sharp, echo.ALIGN_SHARP)


class Subtract:
    """Stands in for Speex: takes the reference straight out."""

    def __init__(self):
        self.calls = self.resets = 0

    def process(self, mic, ref):
        self.calls += 1
        return mic - ref

    def reset(self):
        self.resets += 1


class TestEcho(unittest.TestCase):
    """The tap and the mic are lined up by measuring the echo, not by their clocks, which put them
    780 ms apart on the desk box (2026-12-11)."""

    def run_echo(self, skew, delay=700, seconds=7, level=1.0, lost=None, astray=None, rung=None):
        n = 16000 * seconds
        sound = level * noise(n + 16000)
        if rung is not None:
            chime, sound = sound[:4800], np.zeros_like(sound)
            for at, loud in rung:
                sound[at:at + 4800] = loud * chime
        mic = np.zeros(n, dtype=np.float32)
        mic[delay:] = sound[:n - delay]
        ref = echo.Reference()
        cleaner = echo.Echo(reference=ref, canceller=Subtract(), worker=False)
        playing = lambda at: rung is None or any(ring <= at < ring + 20000 for ring, _ in rung)
        out, fed = [], 0
        for at in range(0, n, 320):
            while fed + 1280 <= at + 4000:
                ref.feed(sound[fed:fed + 1280], stamp=(fed + 1280) / 16000 + skew)
                fed += 1280
            if lost and lost[0] <= at < sum(lost):
                continue
            if astray and at == astray[0]:
                cleaner.offset += astray[1]
            out += [piece if cleaned else None for piece, cleaned, _ in cleaner.feed(mic[at:at + 320], (at + 320) / 16000, active=playing(at))]
            if cleaner._wake.is_set():
                cleaner._wake.clear()
                cleaner.align()
        return cleaner, out, mic

    def test_lines_up_however_far_off_the_clocks_are(self):
        cleaner, out, mic = self.run_echo(skew=0.78, seconds=8)
        lead = int(round(echo.LEAD_S * 16000))
        self.assertGreater(lead, 0)
        self.assertEqual(cleaner.offset, -700 + lead)
        self.assertIsNone(out[0])
        last = np.concatenate([o for o in out[-50:]])
        self.assertTrue(all(o is not None for o in out[-50:]))
        self.assertTrue(np.array_equal(last, mic[-16000:] - cleaner.reference.take(len(mic) - 16000 + cleaner.offset, 16000)))

    def test_mic_samples_lost_on_the_way_are_noticed_within_two_seconds(self):
        cleaner, _, _ = self.run_echo(skew=0.78, seconds=9, lost=(16000 * 7, 960))
        self.assertEqual(cleaner.offset, -700 + 960 + int(round(echo.LEAD_S * 16000)))

    def test_speakers_out_of_step_after_lost_sound_are_lined_up_at_once(self):
        lead = int(round(echo.LEAD_S * 16000))
        for ago, lost in ((4800, 960), (3520, 640), (16000, 1600)):
            with self.subTest(ago=ago, lost=lost), mock.patch.object(echo, "CHECK_S", 1e9), mock.patch.object(echo, "SLIP_S", 1e9):
                cleaner, _, _ = self.run_echo(skew=0.0, lost=(16000 * 7 - ago - lost, lost))
                self.assertEqual(cleaner.offset, -700 + lead)
                self.assertTrue(cleaner.own(noise(5120, seed=8)))
                self.assertEqual(cleaner.offset, -700 + lost + lead)
                self.assertFalse(cleaner.own(noise(5120, seed=8)))
                self.assertEqual(cleaner.canceller.resets, 0)

    def test_a_mic_that_loses_sound_meanwhile_keeps_no_line_up(self):
        lead = int(round(echo.LEAD_S * 16000))
        with mock.patch.object(echo, "CHECK_S", 1e9), mock.patch.object(echo, "SLIP_S", 1e9):
            cleaner, _, _ = self.run_echo(skew=0.0, lost=(16000 * 7 - 4800 - 960, 960))
        measured = echo.alike

        def meanwhile(*args):
            cleaner.lost()
            return measured(*args)

        self.assertEqual(cleaner.offset, -700 + lead)
        with mock.patch.object(echo, "alike", side_effect=meanwhile):
            cleaner.own(noise(5120, seed=8))
        self.assertIsNone(cleaner.offset)

    def test_what_the_canceller_lets_through_is_his_own_voice(self):
        cleaner, _, mic = self.run_echo(skew=0.0)
        used, tail, talk = cleaner.offset, mic[-6400:-1280], noise(5120, seed=8)
        for heard, want in ((tail, True), (0.2 * tail, True), (tail + 0.8 * talk, True), (talk, False), (talk + 0.2 * tail, False), (tail[:0], False),
                            (np.zeros(5120, dtype=np.float32), False)):
            self.assertIs(cleaner.own(heard), want)
        self.assertEqual(cleaner.offset, used)

    def test_a_person_moves_no_line_up_and_quiet_speakers_let_nothing_through(self):
        cleaner, _, mic = self.run_echo(skew=0.0)
        used = cleaner.offset
        for talk in (noise(6400, seed=8), noise(6400, seed=9) + 0.15 * np.roll(mic[-6400:], 960)):
            with mock.patch.object(cleaner.mic, "take", side_effect=lambda start, n, talk=talk: talk[-n:]):
                self.assertFalse(cleaner.own(talk[-5120:]))
        self.assertEqual(cleaner.offset, used)
        with mock.patch.object(echo, "ALIGN_FAR_DB", 0.0):
            self.assertFalse(cleaner.own(mic[-6400:-1280]))
        self.assertFalse(echo.Echo(reference=echo.Reference(), canceller=Subtract(), worker=False).own(mic[-5120:]))

    def test_how_alike_two_sounds_are_and_where(self):
        far = noise(16000, seed=5)
        found = echo.alike(0.1 * far[3000:8000], far)
        self.assertEqual((len(found), int(np.argmax(found))), (11001, 3000))
        self.assertGreater(found[3000], 0.98)
        self.assertLess(float(np.max(echo.alike(noise(5000, seed=6), far))), 0.2)

    def test_the_canceller_keeps_the_room_unless_the_line_up_was_far_off(self):
        self.assertEqual(self.run_echo(skew=0.0, seconds=9, lost=(16000 * 7, 960))[0].canceller.resets, 0)
        self.assertGreater(self.run_echo(skew=0.0, seconds=14, astray=(16000 * 6, 8000))[0].canceller.resets, 0)

    def test_a_chime_that_rings_twice_is_not_taken_for_the_first_one(self):
        for gap in (24000, 32000):
            with self.subTest(gap=gap):
                cleaner, _, _ = self.run_echo(skew=0.0, seconds=9, rung=((80000, 1.0), (80000 + gap, 0.7)))
                self.assertEqual(cleaner.offset, -700 + int(round(echo.LEAD_S * 16000)))

    def test_a_place_near_where_it_should_be_goes_first_unless_another_is_far_higher(self):
        chime, far = noise(4800), np.zeros(16000 * 5, dtype=np.float32)
        far[16000:20800], far[48000:52800] = chime, 0.9 * chime
        near = np.pad(chime, (4000, 16000 * 2 - 8800))
        early, late = 16000 - 4000, 48000 - 4000
        self.assertEqual(echo.lag(near, far, 24000)[0], early)
        self.assertEqual(echo.lag(near, far, 24000, likely=[late + 700])[0], late)
        self.assertEqual(echo.lag(near, far, 24000, likely=[late + 700, early - 700])[0], early)
        self.assertEqual(echo.lag(near, far, 24000, likely=[30000])[0], early)
        far[48000:52800] *= 0.4
        self.assertEqual(echo.lag(near, far, 24000, likely=[late + 700])[0], early)

    def test_looks_that_find_one_speaker_and_then_the_other_still_line_up(self):
        for off, after in ((16000, echo.ALIGN_S), (1600, None)):
            ways = iter([0, 224] * 100)
            with self.subTest(off=off), mock.patch.object(echo, "lag", side_effect=lambda *_: (int(2 * echo.SEARCH_S * 16000) - off + next(ways), 90.0)):
                self.assertEqual(self.looks_until_found(), after)

    def test_a_line_up_gone_astray_is_found_again(self):
        for off in (-40000, -16000, 30000):
            with self.subTest(off=off):
                cleaner, _, _ = self.run_echo(skew=0.0, seconds=14, astray=(16000 * 6, off))
                self.assertEqual(cleaner.offset, -700 + int(round(echo.LEAD_S * 16000)))

    def looks_until_found(self):
        """Seconds from the first look, one every 0.1 s, to the one that lines the two up."""
        cleaner = echo.Echo(reference=echo.Reference(), canceller=Subtract(), worker=False)
        for at in range(0, 16000 * 8, 1600):
            for stream in (cleaner.reference, cleaner.mic):
                stream.feed(noise(1600, seed=at), (at + 1600) / 16000)
            if at >= 16000 * 5:
                cleaner.align()
                if cleaner.offset is not None:
                    return round(at / 16000 - 5, 3)
        return None

    def test_a_place_far_from_where_it_should_be_is_believed_only_in_sound_that_is_all_new(self):
        for off, after in ((1600, 0.1), (16000, echo.ALIGN_S)):
            with self.subTest(off=off), mock.patch.object(echo, "lag", return_value=(int(2 * echo.SEARCH_S * 16000) - off, 90.0)):
                self.assertEqual(self.looks_until_found(), after)

    def test_nothing_is_cleaned_while_inactive(self):
        cleaner = echo.Echo(reference=echo.Reference(), canceller=Subtract(), worker=False)
        self.assertFalse(cleaner.feed(np.zeros(320, dtype=np.float32), 0.02, active=False)[0][1])
        self.assertEqual(cleaner.count, 320)
        self.assertFalse(cleaner._wake.is_set())

    def test_a_lost_mic_lines_up_again(self):
        cleaner, _, _ = self.run_echo(skew=0.0)
        self.assertIsNotNone(cleaner.offset)
        cleaner.lost()
        self.assertIsNone(cleaner.offset)
        self.assertEqual(cleaner.count, 0)

    def test_a_reopened_tap_lines_up_again(self):
        cleaner, _, _ = self.run_echo(skew=0.0)
        cleaner.reference.restart()
        self.assertFalse(cleaner.feed(np.zeros(320, dtype=np.float32), 9.0)[0][1])
        self.assertIsNone(cleaner.offset)

    def test_a_piece_waits_for_a_late_reference_and_keeps_its_place(self):
        cleaner, _, _ = self.run_echo(skew=0.0)
        ref, sound = cleaner.reference, noise(3200, seed=9)
        cleaner.offset = ref.count - cleaner.count
        pieces = [np.full(320, i / 10, dtype=np.float32) for i in range(1, 4)]
        self.assertEqual(cleaner.feed(pieces[0], 7.02), [])
        self.assertEqual(cleaner.feed(pieces[1], 7.04, active=False), [])
        ref.feed(sound[:640], 7.05)
        done = cleaner.feed(pieces[2], 7.06, active=False)
        self.assertEqual([(cleaned, at) for _, cleaned, at in done], [(True, 7.02), (False, 7.04), (False, 7.06)])
        self.assertTrue(np.array_equal(done[0][0], pieces[0] - sound[:320]))
        self.assertTrue(np.array_equal(done[1][0], pieces[1]))

    def test_a_reference_that_never_comes_holds_the_mic_back_only_so_long(self):
        cleaner, _, _ = self.run_echo(skew=0.0)
        cleaner.offset = cleaner.reference.count - cleaner.count
        out = [cleaner.feed(np.zeros(320, dtype=np.float32), 7.0 + i / 50) for i in range(echo.WAIT + 3)]
        self.assertEqual([len(done) for done in out], [0] * echo.WAIT + [1, 1, 1])
        self.assertFalse(any(cleaned for done in out for _, cleaned, _ in done))

    def test_dropped_pieces_never_come_out(self):
        cleaner, _, _ = self.run_echo(skew=0.0)
        cleaner.offset = cleaner.reference.count - cleaner.count
        self.assertEqual(cleaner.feed(np.ones(320, dtype=np.float32), 7.0), [])
        cleaner.drop()
        self.assertEqual([at for _, _, at in cleaner.feed(np.zeros(320, dtype=np.float32), 7.02, active=False)], [7.02])

    def test_a_check_asked_for_by_the_worker_midway_does_not_stop_the_mic(self):
        cleaner, _, _ = self.run_echo(skew=0.0)

        class Midway(echo.Echo):
            reads = 0

            @property
            def checked_at(self):
                self.reads += 1
                return None if self.reads > 1 else 0.0

            @checked_at.setter
            def checked_at(self, value):
                pass

        cleaner._playing, cleaner.__class__ = True, Midway
        self.assertEqual(len(cleaner.feed(np.zeros(320, dtype=np.float32), 7.0)), 1)

    def test_a_line_up_moves_only_when_the_canceller_cannot_cover_it(self):
        cleaner, _, _ = self.run_echo(skew=0.0)
        self.assertTrue(cleaner._covers(cleaner.offset + 224))
        self.assertTrue(cleaner._covers(cleaner.offset - 224))
        self.assertFalse(cleaner._covers(cleaner.offset + 480))
        self.assertFalse(cleaner._covers(cleaner.offset - 1600))

    def test_a_sound_too_quiet_to_trust_lines_nothing_up(self):
        with mock.patch.object(echo, "lag", return_value=(100, 90.0)) as lag:
            cleaner, _, _ = self.run_echo(skew=0.0, level=0.003)
            self.assertIsNone(cleaner.offset)
            lag.assert_not_called()

    def test_the_second_look_at_a_line_up_waits_for_new_sound(self):
        looks = []
        with mock.patch.object(echo, "lag", side_effect=lambda near, *rest: looks.append(near) or (100, 90.0)):
            self.run_echo(skew=0.0, seconds=6)
        self.assertGreater(len(looks), 1)
        self.assertGreaterEqual(int(np.flatnonzero(looks[0] == looks[1][0])[0]), echo.RETRY_S * 16000)

    def test_level_is_the_loudest_block(self):
        self.assertAlmostEqual(echo.level_db([np.full(10, 0.01), np.full(10, 0.1)]), -20.0, places=3)
        self.assertLess(echo.level_db([]), -100)


@unittest.skipUnless(echo.available(), "libspeexdsp is not installed")
class TestSpeex(unittest.TestCase):
    def test_lined_up_it_takes_the_speakers_out_of_the_mic(self):
        n = 16000 * 10
        far, ref, delay = noise(n), echo.Reference(), 1600
        mic = np.zeros(n, dtype=np.float32)
        mic[delay:] = 0.1 * far[:n - delay]
        mic[delay + 900:] += 0.03 * far[:n - delay - 900]
        cleaner, out = echo.Echo(reference=ref, worker=False), []
        for at in range(0, n, 320):
            ref.feed(far[at:at + 320], (at + 320) / 16000)
            out += [piece for piece, _, _ in cleaner.feed(mic[at:at + 320], (at + 320) / 16000)]
            if cleaner._wake.is_set():
                cleaner._wake.clear()
                cleaner.align()
        last = np.concatenate(out[-100:])
        self.assertLess(10 * np.log10(np.mean(last ** 2) / np.mean(mic[-32000:] ** 2)), -15)

    def test_takes_a_delayed_echo_out(self):
        n = 16000 * 6
        far = noise(n)
        room = np.zeros(n, dtype=np.float32)
        room[400:] = 0.3 * far[:n - 400]
        room[700:] += 0.1 * far[:n - 700]
        canceller = echo.Speex(suppress=False)
        out = canceller.process(room, far)
        before = np.mean(room[-16000:] ** 2)
        after = np.mean(out[-16000:] ** 2)
        self.assertLess(10 * np.log10(after / before), -15)
        canceller.reset()
        canceller.close()


class TestMute(unittest.TestCase):
    def setUp(self):
        self.gate = ownsound.OwnSound(clock=lambda: 0.0)
        self.gate.open(at=0.0)
        self.detector = mock.Mock()

    def test_a_cleaned_block_in_a_sound_gets_through(self):
        mute = ownsound.Mute(self.gate)
        self.assertFalse(mute.skip({}, 1.0, self.detector, cleaned=True))
        self.assertTrue(mute.over)

    def test_a_raw_block_in_a_sound_stays_out(self):
        mute = ownsound.Mute(self.gate)
        self.assertTrue(mute.skip({}, 1.0, self.detector))
        self.assertFalse(mute.over)

    def test_moving_between_raw_and_cleaned_resets_the_detector(self):
        mute = ownsound.Mute(self.gate)
        mute.skip({}, 1.0, self.detector)
        mute.skip({}, 1.1, self.detector, cleaned=True)
        self.assertEqual(self.detector.reset.call_count, 1)
        mute.skip({}, 1.2, self.detector, cleaned=True)
        self.assertEqual(self.detector.reset.call_count, 1)
        mute.skip({}, 99.0, self.detector)
        self.assertEqual(self.detector.reset.call_count, 2)
        self.assertFalse(mute.over)
        mute.skip({}, 99.1, self.detector)
        self.assertEqual(self.detector.reset.call_count, 2)


class FakeSpeaker:
    speaking = True

    def __init__(self, play_s, line="Here is the list.", lines=None):
        self.play_s = play_s
        self.playing = line
        self.line = line
        self.lines = lines or []
        self.stopped = threading.Event()

    def fetch_face(self, words, cfg, eyes_wait=None):
        return b"wav", {}

    def prime(self):
        pass

    def _speak(self, wavs, interruptible, cfg=None, on_heard=None, on_done=None):
        self.line = self.playing
        self.stopped.wait(self.play_s)

    def stop_now(self):
        self.stopped.set()
        return True

    def cut_clips(self):
        return False


class Detector:
    threshold = 0.8
    word = "diablo"

    def __init__(self, fire_at=3):
        self.fire_at, self.fed, self.last = fire_at, 0, 0.0

    def feed(self, chunk):
        self.fed += 1
        self.last = 0.99 if self.fed == self.fire_at else 0.0
        return self.fed == self.fire_at

    def reset(self):
        pass


class CleanMic:
    def __init__(self, level, cleaned=True):
        self.t, self.amp, self.clean = 0.0, 10 ** (level / 20), cleaned

    def read(self, timeout=1.0):
        time.sleep(0.003)
        self.t += 0.08
        return self.t, np.full(wake.CHUNK, self.amp, dtype=np.float32)

    def drain(self):
        pass

    def cleaned(self, stamp):
        return self.clean


class Tap:
    def __init__(self, said=False):
        self.said = said

    def said_name(self, at=None):
        return self.said


class TestNameOverHisVoice(unittest.TestCase):
    """While a clip plays, a name heard through the echo canceller cuts the reply off when it is
    loud enough. His own name from the speakers sat at -47 to -57 dB after cancelling."""

    def reply(self, level, cfg=None, line="Here is the list.", cleaned=True, said=False):
        gate = ownsound.OwnSound()
        gate.open(at=0.0)
        speaker = FakeSpeaker(1.0, line=line)
        detector = Detector()
        with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)), \
                mock.patch.object(ownsound, "GATE", gate), mock.patch.object(ears, "address"):
            cut = ears.speak_until_named(CleanMic(level, cleaned), speaker, "words", cfg or {}, detector, Tap(said))
        return cut, detector, speaker

    def test_owner_calling_over_the_reply_cuts_it(self):
        cut, detector, speaker = self.reply(-20.0)
        self.assertTrue(cut)
        self.assertTrue(speaker.stopped.is_set())

    def test_what_is_left_of_his_own_voice_does_not(self):
        cut, detector, speaker = self.reply(-50.0)
        self.assertFalse(cut)
        self.assertGreaterEqual(detector.fed, 3)

    def test_a_line_that_says_a_name_asks_for_more(self):
        self.assertTrue(self.reply(-38.0)[0])
        self.assertFalse(self.reply(-38.0, line="Diablo will remind you at four.")[0])
        self.assertFalse(self.reply(-38.0, line="Milim asked me to tell you.")[0])

    def test_the_floor_is_a_setting(self):
        self.assertFalse(self.reply(-30.0, cfg={"ears.barge_floor_db": "-25"})[0])

    def test_the_speakers_saying_the_name_never_cuts(self):
        self.assertFalse(self.reply(-20.0, said=True)[0])

    def test_blocks_not_cleaned_never_reach_the_detector(self):
        cut, detector, _ = self.reply(-20.0, cleaned=False)
        self.assertFalse(cut)
        self.assertEqual(detector.fed, 0)

    def test_barge_off_keeps_the_gate_shut(self):
        cut, detector, _ = self.reply(-20.0, cfg={"ears.barge": "0"})
        self.assertFalse(cut)
        self.assertEqual(detector.fed, 0)

    def test_floor_reads_bad_values_as_the_default(self):
        self.assertEqual(ears.barge_floor({"ears.barge_floor_db": "loud"}), ears.BARGE_FLOOR_DB)
        self.assertEqual(ears.barge_floor({"ears.barge_floor_db": "-500"}), -90.0)


class TestCutReport(unittest.TestCase):
    def test_the_hub_hears_what_he_heard(self):
        tl = ears.timeline.Timeline("wake")
        tl.note(client_id="ears-1")
        speaker = FakeSpeaker(0, lines=[("One.", "done"), ("Two is long.", "interrupted")])
        with mock.patch.object(hubclient, "report_cut") as report:
            ears.cut_report({}, tl, speaker)
        report.assert_called_once_with({}, "ears-1", ["One."], "Two is long.")
        self.assertEqual(tl.info["cut_in"], "Two is long.")

    def test_a_cut_before_any_clip_ended_names_the_line_playing(self):
        tl = ears.timeline.Timeline("wake")
        tl.note(client_id="ears-2")
        speaker = FakeSpeaker(0, line="First line.")
        with mock.patch.object(hubclient, "report_cut") as report:
            ears.cut_report({}, tl, speaker)
        report.assert_called_once_with({}, "ears-2", [], "First line.")

    def test_lines_heard_in_an_earlier_part_of_the_answer_count(self):
        tl = ears.timeline.Timeline("wake")
        tl.note(client_id="ears-3")
        ears.heard_lines(tl, FakeSpeaker(0, lines=[("First.", "done")]))
        speaker = FakeSpeaker(0, lines=[("Second.", "done"), ("Third.", "interrupted")])
        with mock.patch.object(hubclient, "report_cut") as report:
            ears.cut_report({}, tl, speaker)
        report.assert_called_once_with({}, "ears-3", ["First.", "Second."], "Third.")

    def test_a_cut_before_the_first_clip_does_not_count_the_last_reply(self):
        gate = ownsound.OwnSound()
        gate.open(at=0.0)
        speaker = FakeSpeaker(1.0, line="", lines=[("Old line.", "done")])
        speaker.line = "Old line."
        tl = ears.timeline.Timeline("wake")
        tl.note(client_id="ears-5")
        with mock.patch.object(ears, "speaker_ok", return_value=(True, 0.9)), \
                mock.patch.object(ownsound, "GATE", gate), mock.patch.object(ears, "address"), \
                mock.patch.object(hubclient, "report_cut") as report:
            self.assertTrue(ears.speak_until_named(CleanMic(-20.0), speaker, "words", {}, Detector(), Tap(), tl))
        report.assert_called_once_with({}, "ears-5", [], "")

    def test_a_turn_with_no_client_id_tells_nobody(self):
        with mock.patch.object(hubclient, "report_cut") as report:
            ears.cut_report({}, ears.timeline.Timeline("wake"), FakeSpeaker(0))
        report.assert_not_called()


class TestCutsInHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        cutoffs._pending.clear()
        self.addCleanup(cutoffs._pending.clear)

    def test_a_stored_reply_is_marked_at_once(self):
        db.add_message("voice", "user", "read me the list", {"section": "main", "client_id": "ears-1"})
        reply = db.add_message("voice", "assistant", "One. Two. Three.", {"section": "main", "client_id": "ears-1"})
        self.assertTrue(cutoffs.note("ears-1", ["One."], "Two.", now=100.0))
        stored = db.reply_by_client_id("ears-1")
        self.assertEqual(stored["id"], reply)
        self.assertEqual(stored["meta"]["cut_off"], {"heard": ["One."], "cut_in": "Two.", "at": 100.0})

    def test_a_reply_still_running_gets_the_mark_when_stored(self):
        self.assertFalse(cutoffs.note("ears-2", [], "One.", now=100.0))
        reply = db.add_message("voice", "assistant", "One. Two.", {"section": "main", "client_id": "ears-2"})
        self.assertEqual(cutoffs.stored("ears-2", reply, now=200.0)["cut_in"], "One.")
        self.assertEqual(db.reply_by_client_id("ears-2")["meta"]["cut_off"]["cut_in"], "One.")
        self.assertIsNone(cutoffs.stored("ears-2", reply, now=200.0))

    def test_a_waiting_mark_expires(self):
        cutoffs.note("ears-3", [], "One.", now=100.0)
        self.assertIsNone(cutoffs.take("ears-3", now=100.0 + cutoffs.PENDING_S + 1))

    def test_the_next_turn_reads_that_he_did_not_hear_the_rest(self):
        db.add_message("voice", "user", "read me the list", {"section": "main", "client_id": "ears-4"})
        db.add_message("voice", "assistant", "One. Two. Three.", {"section": "main", "client_id": "ears-4"})
        cutoffs.note("ears-4", ["One."], "Two.")
        with mock.patch.object(context, "_setting", side_effect=lambda key, default=None: default):
            turn = context.turns()[0]
        line = context._turn_line(turn, True)
        self.assertIn("he cut this reply off aloud", line)
        self.assertIn('he heard only "One."', line)
        self.assertIn('stopped it during "Two."', line)

    def test_a_cut_on_the_first_line_says_he_heard_almost_none(self):
        self.assertIn("he heard almost none of it", context.cut_words({"heard": [], "cut_in": "One."}))


if __name__ == "__main__":
    unittest.main()
