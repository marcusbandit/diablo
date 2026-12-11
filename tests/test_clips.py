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
        self.assertEqual([pid for pid, _ in found], [200])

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
            pids = [pid for pid, _ in clips.playing(own=-1)]
            if proc.pid in pids:
                break
            time.sleep(0.02)
        self.assertIn(proc.pid, pids)
        self.assertNotIn(proc.pid, [pid for pid, _ in clips.playing(own=os.getpid())])


class TestWaitQuiet(unittest.TestCase):
    def tearDown(self):
        clips._ignored.clear()

    def test_nothing_playing_does_not_wait(self):
        clock = FakeClock()
        self.assertEqual(clips.wait_quiet(scan=lambda: [], clock=clock, sleep=clock.sleep), 0.0)
        self.assertEqual(clock(), 0.0)

    def test_waits_for_the_clip_then_a_settle(self):
        clock = FakeClock()
        scan = lambda: [(7, "player pw-play x.wav")] if clock() < 5.0 else []
        waited = clips.wait_quiet(scan=scan, clock=clock, sleep=clock.sleep)
        self.assertGreaterEqual(waited, 5.0 + clips.SETTLE_S)
        self.assertLess(waited, 5.0 + clips.SETTLE_S + 0.5)

    def test_the_gap_between_two_clips_does_not_let_a_reply_in(self):
        clock = FakeClock()
        scan = lambda: [(8, "player")] if clock() < 3.0 or 3.4 <= clock() < 6.0 else []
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
        scan = lambda: [(5, "player pw-play sample.wav")] if clock() < until else []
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
        with mock.patch("voice.eyes.tag_soon", return_value=lambda wait: []), \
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
        from hub import mcp_server

        self.mcp = mcp_server
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.clip = self.folder / "c0.wav"
        self.clip.write_bytes(make_wav(0.2))

    def test_is_a_tool(self):
        tool = next(t for t in self.mcp.EXTRA if t["name"] == "play_at_desk")
        self.assertIn("files", tool["inputSchema"]["properties"])

    def test_copies_the_clips_to_the_desk_and_queues_them(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            out = json.dumps({"ok": True, "seconds": 3.2}) if "voice.quiet" in " ".join(argv) else ""
            return SimpleNamespace(returncode=0, stdout=out, stderr="")

        with mock.patch("hub.desktop.desktop_host", return_value="desk"), \
                mock.patch("hub.desktop.desktop_repo", return_value="Projects/diablo"), \
                mock.patch("hub.mcp_server.socket.gethostname", return_value="pi"):
            said = self.mcp.play_at_desk({"files": [str(self.clip)]}, run=run)
        self.assertIn("3.2 s", said)
        self.assertEqual(calls[0][0], "ssh")
        self.assertEqual(calls[1][0], "scp")
        self.assertTrue(calls[1][-1].startswith("desk:.cache/diablo/clips/"))
        self.assertTrue(calls[1][-1].endswith("/00-c0.wav"))
        self.assertIn("voice.quiet clip '~/.cache/diablo/clips/", calls[2][-1])

    def test_a_clip_already_on_the_desk_is_played_from_there(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=json.dumps({"ok": True, "seconds": 2.0}), stderr="")

        with mock.patch("hub.desktop.desktop_host", return_value="desk"), \
                mock.patch("hub.desktop.desktop_repo", return_value="Projects/diablo"), \
                mock.patch("hub.mcp_server.socket.gethostname", return_value="pi"):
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
