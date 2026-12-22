import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import clips, ears_api, quiet, tts
from tests.test_tts import FakeCapture, FakeClock, FakeHolder, FakeProc, make_wav


class TestKind(unittest.TestCase):
    def test_sample_players_count(self):
        self.assertEqual(clips.kind("pw-play", ["pw-play", "/tmp/x.wav"]), "player")
        self.assertEqual(clips.kind("paplay", ["paplay", "/tmp/x.wav"]), "player")
        self.assertEqual(clips.kind("aplay", ["aplay", "-q", "/tmp/x.wav"]), "player")

    def test_his_own_voice_and_chimes_do_not(self):
        argv = ["pw-play", "-P", '{ application.name = "Diablo" }', "/tmp/chime.wav"]
        self.assertIsNone(clips.kind("pw-play", argv))

    def test_mpv_counts_only_when_it_plays_sound_alone(self):
        self.assertEqual(clips.kind("mpv", ["mpv", "/tmp/sample.mp3"]), "mpv")
        self.assertEqual(clips.kind("mpv", ["mpv", "--no-video", "https://example.com/v"]), "mpv")
        self.assertIsNone(clips.kind("mpv", ["mpv", "/srv/films/a.mkv"]))
        self.assertIsNone(clips.kind("mpv", ["mpv", "https://example.com/watch?v=1"]))

    def test_a_shell_playing_clips_in_turn_counts(self):
        argv = ["bash", "-c", "for f in /tmp/vt/*.wav; do pw-play \"$f\"; sleep 1; done"]
        self.assertEqual(clips.kind("bash", argv), "sequence")

    def test_mpv_in_his_own_terminal_is_his_music(self):
        self.assertIsNone(clips.kind("mpv", ["mpv", "--no-video", "/srv/music/album.flac"], tty=34817))

    def test_his_shells_music_and_browser_do_not(self):
        self.assertIsNone(clips.kind("zsh", ["zsh"]))
        self.assertIsNone(clips.kind("bash", ["bash", "-c", "git status"]))
        self.assertIsNone(clips.kind("bash", ["bash", "-c", "ls pw-player-notes"]))
        self.assertIsNone(clips.kind("spotify", ["spotify"]))
        self.assertIsNone(clips.kind("firefox", ["firefox"]))


class TestPlaying(unittest.TestCase):
    def tearDown(self):
        clips._ignored.clear()

    def test_players_outside_the_ears_count_and_the_ears_own_children_do_not(self):
        table = {
            1: ("systemd", [], 0),
            100: ("python3", [], 1),
            101: ("pw-play", ["pw-play", "-P", "{ application.name = \"x\" }", "/tmp/chime.wav"], 100),
            200: ("pw-play", ["pw-play", "/tmp/sample.wav"], 1),
            300: ("spotify", [], 1),
        }
        found = clips.playing(own=100, table=table)
        self.assertEqual([key[0] for key, _ in found], [200])

    def test_a_player_running_for_long_is_not_a_sample(self):
        table = {
            200: ("pw-play", ["pw-play", "/tmp/sample.wav"], 1, 5.0, 0, 900),
            201: ("pw-play", ["pw-play", "/tmp/noise.wav"], 1, clips.MAX_AGE_S + 1, 0, 800),
        }
        self.assertEqual([key[0] for key, _ in clips.playing(own=-1, table=table)], [200])

    def test_a_loop_waited_out_to_the_cap_is_not_waited_for_again_with_its_next_clip(self):
        loop = ["bash", "-c", "for f in /tmp/vt/*.wav; do pw-play $f; done"]
        table = {50: ("bash", loop, 1, 1.0, 0, 700), 51: ("pw-play", ["pw-play", "/tmp/vt/a.wav"], 50, 1.0, 0, 701)}
        clips._ignored.update(key for key, _ in clips.playing(own=-1, table=table))
        table = {50: table[50], 52: ("pw-play", ["pw-play", "/tmp/vt/b.wav"], 50, 1.0, 0, 760)}
        self.assertEqual(clips.playing(own=-1, table=table), [])

    def test_a_new_process_on_a_reused_pid_still_counts(self):
        clips._ignored.add((60, 100))
        table = {60: ("pw-play", ["pw-play", "/tmp/new.wav"], 1, 1.0, 0, 999)}
        self.assertEqual(len(clips.playing(own=-1, table=table)), 1)

    def test_a_real_player_process_is_seen(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        player = folder / "pw-play"
        player.symlink_to(shutil.which("sleep"))
        proc = subprocess.Popen([str(player), "5"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            pids = [key[0] for key, _ in clips.playing(own=-1)]
            if proc.pid in pids:
                break
            time.sleep(0.02)
        self.assertIn(proc.pid, pids)
        self.assertNotIn(proc.pid, [key[0] for key, _ in clips.playing(own=os.getpid())])


class TestWaitQuiet(unittest.TestCase):
    def tearDown(self):
        clips._ignored.clear()

    def test_nothing_playing_does_not_wait(self):
        clock = FakeClock()
        self.assertEqual(clips.wait_quiet(scan=lambda: [], clock=clock, sleep=clock.sleep), 0.0)
        self.assertEqual(clock(), 0.0)

    def test_waits_for_the_clip_then_a_settle(self):
        clock = FakeClock()
        scan = lambda: [((7, 1), "player pw-play x.wav")] if clock() < 5.0 else []
        waited = clips.wait_quiet(scan=scan, clock=clock, sleep=clock.sleep)
        self.assertGreaterEqual(waited, 5.0 + clips.SETTLE_S)
        self.assertLess(waited, 5.0 + clips.SETTLE_S + 0.5)

    def test_the_gap_between_two_clips_does_not_let_a_reply_in(self):
        clock = FakeClock()
        scan = lambda: [((8, 1), "player")] if clock() < 3.0 or 3.4 <= clock() < 6.0 else []
        waited = clips.wait_quiet(scan=scan, clock=clock, sleep=clock.sleep)
        self.assertGreaterEqual(waited, 6.0 + clips.SETTLE_S)

    def test_gives_up_at_the_cap_and_never_waits_for_that_player_again(self):
        clock = FakeClock()
        table = {9: ("pw-play", ["pw-play", "/tmp/noise.wav"], 1)}
        scan = lambda: clips.playing(own=-1, table=table)
        waited = clips.wait_quiet(scan=scan, cap_s=180, clock=clock, sleep=clock.sleep)
        self.assertGreaterEqual(waited, 180)
        self.assertLess(waited, 181)
        self.assertEqual(clips.wait_quiet(scan=scan, clock=clock, sleep=clock.sleep), 0.0)


def speaker_with_clip(until, clock):
    started = []

    def spawn(path):
        started.append(clock())
        return FakeProc()

    def wait(stop=None):
        scan = lambda: [((5, 1), "player pw-play sample.wav")] if clock() < until else []
        return clips.wait_quiet(scan=scan, clock=clock, sleep=clock.sleep, stop=stop)

    speaker = tts.Speaker({}, FakeCapture(), clock=clock, sleep=clock.sleep, gap=lambda: 0.0, spawn=spawn,
                          hold=FakeHolder(), clips_wait=wait)
    return speaker, started


class TestSpeakerWaitsForClips(unittest.TestCase):
    def setUp(self):
        for patcher in (mock.patch("voice.tts.vstate.is_muted", return_value=False),
                        mock.patch("voice.state.is_deaf", return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_reply_queued_while_a_sample_plays_waits_for_it(self):
        clock = FakeClock()
        speaker, started = speaker_with_clip(12.0, clock)
        speaker._cloud_wav = lambda text, cfg: make_wav(1.0)
        with mock.patch("hub.feelings.tag_soon", return_value=lambda wait: []), \
                mock.patch("voice.mouth.face_for", return_value={}):
            state, _, _ = speaker.say("Here is the third voice, sir.", {})
        self.assertEqual(state, "done")
        self.assertEqual(len(started), 1)
        self.assertGreaterEqual(started[0], 12.0 + clips.SETTLE_S)

    def test_the_instant_acknowledgement_waits_too(self):
        clock = FakeClock()
        speaker, started = speaker_with_clip(4.0, clock)
        speaker.play_wav(make_wav(0.3))
        self.assertGreaterEqual(started[0], 4.0)

    def test_with_nothing_playing_the_reply_goes_at_once(self):
        clock = FakeClock()
        speaker, started = speaker_with_clip(0.0, clock)
        speaker.play_wav(make_wav(0.3))
        self.assertEqual(started, [0.0])

    def test_his_name_ends_the_wait_and_the_line_is_not_said(self):
        clock = FakeClock()
        speaker, started = speaker_with_clip(60.0, clock)
        real_sleep = clock.sleep

        def sleep(seconds):
            real_sleep(seconds)
            if clock() > 2.0:
                self.assertTrue(speaker.stop_now())
        clock.sleep = sleep
        speaker._sleep = sleep
        state, _, _ = speaker.play_wav(make_wav(0.3))
        self.assertEqual(started, [])
        self.assertEqual(state, "unspoken")
        self.assertLess(clock(), 3.0)

    def test_a_clip_started_mid_reply_holds_the_next_line(self):
        clock = FakeClock()
        started = []

        def spawn(path):
            started.append(clock())
            return FakeProc()

        playing_from = []

        def wait(stop=None):
            scan = lambda: [((5, 1), "player")] if playing_from and clock() < playing_from[0] + 4.0 else []
            return clips.wait_quiet(scan=scan, clock=clock, sleep=clock.sleep, stop=stop)

        speaker = tts.Speaker({}, FakeCapture(), clock=clock, sleep=clock.sleep, gap=lambda: 0.0, spawn=spawn,
                              hold=FakeHolder(), clips_wait=wait)
        orig = speaker._play_spawned

        def play(*args, **kwargs):
            out = orig(*args, **kwargs)
            if not playing_from:
                playing_from.append(clock())
            return out
        speaker._play_spawned = play
        speaker._speak([make_wav(0.5), make_wav(0.5)], False)
        self.assertEqual(len(started), 2)
        self.assertGreaterEqual(started[1], playing_from[0] + 4.0)

    def test_a_failing_check_never_keeps_him_silent(self):
        clock = FakeClock()
        started = []
        speaker = tts.Speaker({}, FakeCapture(), clock=clock, sleep=clock.sleep, gap=lambda: 0.0,
                              spawn=lambda path: started.append(clock()) or FakeProc(), hold=FakeHolder(),
                              clips_wait=mock.Mock(side_effect=OSError("no /proc")))
        speaker.play_wav(make_wav(0.3))
        self.assertEqual(len(started), 1)

    def test_the_real_speaker_checks_and_test_speakers_do_not(self):
        with mock.patch("voice.tts.playback.Output"), mock.patch("voice.tts.kokoro.ENGINE", None):
            self.assertIs(tts.Speaker({}, FakeCapture())._clips_wait, clips.wait_quiet)
        self.assertIsNone(tts.Speaker({}, FakeCapture(), spawn=lambda p: FakeProc())._clips_wait)


class TestQueuedClips(unittest.TestCase):
    def setUp(self):
        for patcher in (mock.patch("voice.tts.vstate.is_muted", return_value=False),
                        mock.patch("voice.state.is_deaf", return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_clips_and_a_reply_take_turns(self):
        events = []
        lock = threading.Lock()

        def spawn(path):
            with lock:
                events.append(("start", Path(path).stat().st_size, time.monotonic()))
            return FakeProc()

        speaker = tts.Speaker({}, FakeCapture(), gap=lambda: 0.05, spawn=spawn, hold=FakeHolder(),
                              clips_wait=lambda stop=None: 0.0)
        clip_a, clip_b, reply = make_wav(0.3), make_wav(0.31), make_wav(0.1)
        played = threading.Thread(target=speaker.play_clips, args=([clip_a, clip_b],), kwargs={"pause": 0.05})
        played.start()
        while not events:
            time.sleep(0.005)
        speaker.play_wav(reply)
        played.join(5)
        sizes = [size for _, size, _ in events]
        self.assertEqual(sizes, [len(clip_a), len(clip_b), len(reply)])
        clip_end = events[1][2] + 0.31
        self.assertGreaterEqual(events[2][2], clip_end + 0.05 - 0.02)

    def test_clips_waiting_for_their_turn_go_before_a_reply_asked_for_after_them(self):
        events = []
        speaker = tts.Speaker({}, FakeCapture(), gap=lambda: 0.0, spawn=lambda path: events.append(
            Path(path).stat().st_size) or FakeProc(), hold=FakeHolder(), clips_wait=lambda stop=None: 0.0)
        first, clip, reply = make_wav(0.2), make_wav(0.21), make_wav(0.22)
        speaker._turn.acquire()
        clipper = threading.Thread(target=speaker.play_clips, args=([clip],))
        clipper.start()
        while not speaker._clips_queued:
            time.sleep(0.005)
        replier = threading.Thread(target=speaker.play_wav, args=(reply,))
        replier.start()
        time.sleep(0.05)
        speaker._turn.release()
        clipper.join(5)
        replier.join(5)
        self.assertEqual(events, [len(clip), len(reply)])

    def test_his_name_cuts_the_clips_and_his_turn_goes_on(self):
        events = []
        speaker = tts.Speaker({}, FakeCapture(), gap=lambda: 0.0, spawn=lambda path: events.append(
            time.monotonic()) or SlowProc(), hold=FakeHolder(), clips_wait=lambda stop=None: 0.0)
        speaker._turn.acquire()
        clipper = threading.Thread(target=speaker.play_clips, args=([make_wav(3.0), make_wav(3.0)],))
        clipper.start()
        while not speaker._clips_queued:
            time.sleep(0.005)
        speaker._turn.release()
        while not events:
            time.sleep(0.005)
        self.assertTrue(speaker.cut_clips())
        began = time.monotonic()
        clipper.join(5)
        self.assertLess(time.monotonic() - began, 1.0)
        self.assertEqual(len(events), 1)
        self.assertFalse(speaker.cut_clips())


    def test_cutting_clips_never_cuts_a_reply_of_several_lines(self):
        started = []
        speaker = tts.Speaker({}, FakeCapture(), gap=lambda: 0.0, spawn=lambda path: started.append(1) or FakeProc(),
                              hold=FakeHolder(), clips_wait=lambda stop=None: 0.0)
        speaker._clips_cut.set()
        speaker._speak([make_wav(0.05), make_wav(0.05), make_wav(0.05)], False)
        self.assertEqual(len(started), 3)


class SlowProc(FakeProc):
    def poll(self):
        return None if not self.killed else 0


class TestLoad(unittest.TestCase):
    def test_a_16_bit_wav_is_used_as_it_is(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "c0.wav"
        path.write_bytes(make_wav(0.2))
        self.assertEqual(clips.load(path), make_wav(0.2))

    def test_anything_else_goes_through_ffmpeg(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "c0.mp3"
        path.write_bytes(b"ID3 not really")
        run = mock.Mock(return_value=SimpleNamespace(returncode=0, stdout=make_wav(0.1), stderr=b""))
        self.assertEqual(clips.load(path, run=run), make_wav(0.1))
        self.assertEqual(run.call_args.args[0][0], "ffmpeg")

    def test_a_missing_file_says_so(self):
        with self.assertRaises(ValueError):
            clips.load("/nonexistent/clip.wav")

    def test_only_inbox_copies_are_removed(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        inbox = folder / "inbox"
        (inbox / "abc").mkdir(parents=True)
        copied, own = inbox / "abc" / "00-c0.wav", folder / "keep.wav"
        copied.write_bytes(b"x")
        own.write_bytes(b"x")
        clips.drop_if_inbox(copied, inbox=inbox)
        clips.drop_if_inbox(own, inbox=inbox)
        self.assertFalse(copied.exists())
        self.assertFalse((inbox / "abc").exists())
        self.assertTrue(own.exists())


class TestClipEndpoint(unittest.TestCase):
    def controller(self, on_clip=None):
        live = SimpleNamespace(snapshot=lambda: {"state": "asleep"})
        return ears_api.Controller(live, None, lambda: True, None, lambda: 0, lambda: 0, on_clip=on_clip)

    def test_hands_the_paths_on_and_answers_with_the_seconds(self):
        got = []
        controller = self.controller(lambda paths: got.append(paths) or (True, "", 9.25))
        self.assertEqual(controller.clip({"paths": ["/tmp/a.wav", "/tmp/b.wav"]}),
                         (200, {"ok": True, "seconds": 9.25}))
        self.assertEqual(got, [["/tmp/a.wav", "/tmp/b.wav"]])

    def test_bad_requests_are_refused(self):
        controller = self.controller(lambda paths: (True, "", 1.0))
        self.assertEqual(controller.clip({})[0], 400)
        self.assertEqual(controller.clip({"paths": [""]})[0], 400)
        self.assertEqual(controller.clip({"paths": ["/tmp/x.wav"] * 21})[0], 400)

    def test_a_refusal_carries_why(self):
        controller = self.controller(lambda paths: (False, "he is muted", 0.0))
        self.assertEqual(controller.clip({"paths": ["/tmp/a.wav"]}), (409, {"ok": False, "why": "he is muted"}))

    def test_inbox_copies_go_whatever_the_answer(self):
        controller = self.controller(lambda paths: (False, "he is muted", 0.0))
        with mock.patch("voice.ears_api.clips.drop_inbox") as drop:
            controller.clip({"paths": ["/tmp/a.wav"]})
        drop.assert_called_once_with(["/tmp/a.wav"])


class Reply:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self.body).encode()


class TestQuietClip(unittest.TestCase):
    def test_posts_absolute_paths_to_the_ears(self):
        sent = []

        def opener(request, timeout):
            sent.append((request.full_url, json.loads(request.data), request.headers))
            return Reply({"ok": True, "seconds": 4.5})

        out = quiet.clip(["~/x.wav"], opener=opener)
        self.assertEqual(out, {"ok": True, "seconds": 4.5})
        url, body, headers = sent[0]
        self.assertTrue(url.endswith("/v1/ears/clip"))
        self.assertEqual(body["paths"], [str(Path("~/x.wav").expanduser().resolve())])
        self.assertEqual(headers.get("X-diablo-ears"), "1")

    def test_a_refusal_says_why(self):
        out = quiet.clip(["/tmp/x.wav"], opener=lambda request, timeout: Reply({"ok": False, "why": "busy"}))
        self.assertEqual(out, {"ok": False, "why": "busy"})


class TestPlayAtDesk(unittest.TestCase):
    def setUp(self):
        from hub.parts.desktop import desktools

        self.mcp = desktools
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.clip = self.folder / "c0.wav"
        self.clip.write_bytes(make_wav(0.2))

    def test_is_a_tool(self):
        from hub import tools

        tool = tools.spec("play_at_desk")
        self.assertIn("files", tool["inputSchema"]["properties"])

    def test_copies_the_clips_to_the_desk_and_queues_them(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            out = json.dumps({"ok": True, "seconds": 3.2}) if "voice.quiet" in " ".join(argv) else ""
            return SimpleNamespace(returncode=0, stdout=out, stderr="")

        with mock.patch("hub.deskbox.host_name", return_value="desk"), \
                mock.patch("hub.deskbox.repo_path", return_value="Projects/diablo"), \
                mock.patch("hub.parts.desktop.desktools.socket.gethostname", return_value="pi"):
            weird = self.folder / "Diablo (calm) $x.wav"
            weird.write_bytes(make_wav(0.1))
            said = self.mcp.play_at_desk({"files": [str(self.clip), str(weird)]}, run=run)
        self.assertIn("3.2 s", said)
        self.assertTrue(calls[2][-1].endswith("/01-Diablo__calm___x.wav"))
        self.assertEqual(calls[0][0], "ssh")
        self.assertEqual(calls[1][0], "scp")
        self.assertTrue(calls[1][-1].startswith("desk:.cache/diablo/clips/"))
        self.assertTrue(calls[1][-1].endswith("/00-c0.wav"))
        self.assertIn("voice.quiet clip '~/.cache/diablo/clips/", calls[3][-1])

    def test_a_clip_already_on_the_desk_is_played_from_there(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=json.dumps({"ok": True, "seconds": 2.0}), stderr="")

        with mock.patch("hub.deskbox.host_name", return_value="desk"), \
                mock.patch("hub.deskbox.repo_path", return_value="Projects/diablo"), \
                mock.patch("hub.parts.desktop.desktools.socket.gethostname", return_value="pi"):
            said = self.mcp.play_at_desk({"files": ["/tmp/vt-elsewhere/c1.wav"]}, run=run)
        self.assertIn("2.0 s", said)
        self.assertEqual(len(calls), 1)
        self.assertIn("voice.quiet clip /tmp/vt-elsewhere/c1.wav", calls[0][-1])

    def test_refuses_what_is_not_a_clip(self):
        text = self.folder / "notes.txt"
        text.write_text("hi")
        self.assertIn("not an audio file", self.mcp.play_at_desk({"files": [str(text)]}))
        self.assertIn("give files", self.mcp.play_at_desk({}))


if __name__ == "__main__":
    unittest.main()
