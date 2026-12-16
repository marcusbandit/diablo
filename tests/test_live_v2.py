"""Tests for open mic (B), mid-speech clause acting (1), silence (2), outcome audit (3), and real user input only (4)."""

import json
import os
import subprocess
import time
from unittest import mock

import numpy as np
import pytest

from hub import intro, route
from voice import apps, commands, deskmode, desktop, ears, hands, live, liveaudit, liveclauses, livedesk, livewords, media, reflex, rolling, shortcuts, speakers, timeline, window


def _done(stdout="", stderr="", rc=0):
    return subprocess.CompletedProcess([], rc, stdout=stdout, stderr=stderr)


# --- Point 4: Only real user input & smooth pointer motion ---


def test_pointer_motion_arrives_as_multiple_real_motion_events_not_one_jump():
    calls = []

    def fake_ydotool(args, timeout=15):
        calls.append(args)
        return "ok"

    with mock.patch.object(desktop, "_run", side_effect=fake_ydotool), \
            mock.patch.object(desktop, "_cursorpos", return_value=(100, 100)), \
            desktop.record_input() as events:
        out = desktop.mouse_move_smooth(700, 450, duration=0.0)

    assert out == "ok"
    assert len(calls) >= 4, "pointer must travel across the screen in multiple steps, not one jump"
    assert all(c[:2] == ["mousemove", "--absolute"] for c in calls)
    xs = [int(c[c.index("-x") + 1]) for c in calls]
    ys = [int(c[c.index("-y") + 1]) for c in calls]
    assert xs[0] > 100 and xs[-1] == 700
    assert ys[0] > 100 and ys[-1] == 450
    assert xs == sorted(xs) and ys == sorted(ys)
    assert len(events) == 1 and events[0]["kind"] == "mouse_move" and len(events[0]["steps"]) == len(calls)


def test_computer_control_guard_blocks_all_non_input_routes():
    forbidden = []

    def guard_subprocess(cmd, *args, **kwargs):
        argv = [str(x) for x in cmd]
        head = argv[0] if argv else ""
        if head == "hyprctl" and len(argv) > 1 and argv[1] in ("dispatch", "eval"):
            forbidden.append(argv)
            raise AssertionError(f"forbidden hyprctl action: {argv}")
        if head in ("xdg-open", "gtk-launch"):
            forbidden.append(argv)
            raise AssertionError(f"forbidden launcher: {argv}")
        if head == "playerctl" and not any(tok in argv for tok in ("status", "metadata")):
            forbidden.append(argv)
            raise AssertionError(f"forbidden playerctl action: {argv}")
        if head == "wpctl" and any(tok.startswith("set-") for tok in argv):
            forbidden.append(argv)
            raise AssertionError(f"forbidden wpctl mutation: {argv}")
        if head == "hyprctl" and argv[:3] == ["hyprctl", "-j", "clients"]:
            return _done(json.dumps([
                {"address": "0x1", "mapped": True, "class": "zen", "title": "Zen Browser", "workspace": {"id": 1, "name": "1"}, "at": [100, 50], "size": [1200, 900], "focusHistoryID": 0},
                {"address": "0x2", "mapped": True, "class": "foot", "title": "Terminal", "workspace": {"id": 2, "name": "2"}, "at": [0, 0], "size": [800, 600], "focusHistoryID": 1},
            ]))
        if head == "hyprctl" and argv[:3] == ["hyprctl", "-j", "activewindow"]:
            return _done(json.dumps({"address": "0x1", "class": "zen", "title": "Zen Browser", "at": [100, 50], "size": [1200, 900]}))
        if head == "hyprctl" and argv[:3] == ["hyprctl", "-j", "activeworkspace"]:
            return _done(json.dumps({"id": 1}))
        if head == "hyprctl" and argv[:3] == ["hyprctl", "-j", "cursorpos"]:
            return _done(json.dumps({"x": 50, "y": 50}))
        if head == "playerctl":
            return _done("firefox\tPlaying\n")
        if head == "wpctl" and "get-volume" in argv:
            return _done("Volume: 0.50\n")
        if head in ("ydotool", "wtype"):
            return _done("ok")
        return _done("")

    real_move = desktop.mouse_move_smooth
    with mock.patch("subprocess.run", side_effect=guard_subprocess), \
            mock.patch("subprocess.Popen", side_effect=AssertionError("Popen must not run for computer control")), \
            mock.patch.object(window, "FOCUS_WAIT_S", 0.0), \
            mock.patch.object(desktop, "mouse_move_smooth", side_effect=lambda x, y, **k: real_move(x, y, duration=0.0, start=(50, 50))):
        assert hands.open_url_in_browser("https://www.youtube.com")[0] is True
        assert apps.switch_workspace({"number": 3}, {})[0] is True
        assert apps.move_to_workspace({"number": 4}, {})[0] is True
        assert commands._run_act({"action": "pause"})[0] is True
        assert commands._run_act({"action": "volume_up"})[0] is True
        assert commands._run_act({"action": "mute"})[0] is True
        assert media.media_control({"action": "pause"}, {})[0] is True
        assert window.focus("0x1")[0] is True
    assert forbidden == []
    with pytest.raises(desktop.InputOnlyViolation):
        apps._dispatch("hl.dsp.window.close()")


def test_atspi_actions_are_never_called_for_clicks_or_scrolling():
    acc = mock.Mock()
    acc.do_action.side_effect = AssertionError("AT-SPI do_action forbidden")
    acc.grab_focus.side_effect = AssertionError("AT-SPI grab_focus forbidden")
    acc.delete_text.side_effect = AssertionError("AT-SPI delete_text forbidden")
    acc.set_caret_offset.side_effect = AssertionError("AT-SPI set_caret_offset forbidden")
    acc.scroll_to.side_effect = AssertionError("AT-SPI scroll_to forbidden")

    node = hands.Node(acc, "push button", "button", "Play", [100, 200, 80, 30], [])
    node.id = 1
    hand = hands.Hands.__new__(hands.Hands)
    hand.client = {"address": "0x1", "class": "zen", "title": "YouTube"}
    hand.monitors = []
    hand._tree = mock.Mock(control=mock.Mock(return_value=node))
    hand.pointer = None
    hand.acted = False

    with mock.patch.object(hands, "click_point") as click, \
            mock.patch.object(hands, "cursor", return_value=(10, 10)):
        out = hand.run({"do": "click", "id": 1, "button": "left", "double": False})
    assert "clicked" in out
    click.assert_called_once_with(140, 215, "left", False)

    roll = rolling.Roll(mock.Mock())
    assert roll.ask(acc, ("Norwegian",), rolling.Rolled()) is False
    acc.scroll_to.assert_not_called()


# --- Point 1: Act while still talking (streamed unbroken utterance, 3+ steps, revisions, corrections) ---


class FakeClock:
    def __init__(self, start=100.0):
        self.now = start

    def __call__(self):
        return self.now

    def step(self, dt):
        self.now += dt


class FakeYoutubeEye:
    """Simulates a browser and desktop driven strictly by mouse/keyboard input events."""

    def __init__(self, clock, stop_at_channel=False):
        self.clock = clock
        self.stop_at_channel = stop_at_channel
        self.actions = []
        self.window_class = "foot"
        self.window_title = "Terminal"
        self.url = ""
        self.players = []
        self.view = live.View("foot", [], None, (10, 10), 1.0)

    def cursor(self):
        return (10, 10)

    def halt(self):
        pass

    def lock(self, cb):
        pass

    def look(self, back):
        back(self.view)

    def clause(self, clause, may, back):
        act_at = self.clock()
        do = clause["do"]
        events = []
        if do == "open_app":
            self.window_class = "zen"
            self.window_title = "Zen Browser"
            events = [
                {"kind": "key", "combo": "super+1"},
                {"kind": "mouse_move", "origin": [10, 10], "target": [600, 400], "steps": [[120, 90], [320, 220], [500, 340], [600, 400]]},
            ]
            out = {"ok": True, "detail": "opened browser", "input_events": events, "ms": 20}
        elif do == "open_url":
            self.window_class = "zen"
            self.url = clause["url"]
            self.window_title = "YouTube - Zen Browser" if "youtube" in self.url else f"{clause.get('site', 'site')} - Zen Browser"
            events = [
                {"kind": "key", "combo": "ctrl+t"},
                {"kind": "key", "combo": "ctrl+l"},
                {"kind": "type", "text": self.url, "device": "wtype"},
                {"kind": "key", "combo": "Return"},
            ]
            out = {"ok": True, "detail": f"opened {self.url}", "input_events": events, "ms": 30}
        elif do == "search":
            q = clause["query"]
            self.url = f"https://www.youtube.com/results?search_query={q}"
            self.window_title = f"{q} - YouTube"
            events = [
                {"kind": "mouse_move", "origin": [600, 400], "target": [700, 110], "steps": [[625, 320], [660, 210], [700, 110]]},
                {"kind": "mouse_click", "button": "left", "times": 1},
                {"kind": "type", "text": q, "device": "wtype"},
                {"kind": "key", "combo": "Return"},
            ]
            out = {"ok": True, "detail": f"searched {q}", "input_events": events, "ms": 35}
        elif do == "play_video":
            creator = clause.get("creator") or "CaptainSparklez"
            if self.stop_at_channel:
                self.url = f"https://www.youtube.com/@{creator}/videos"
                self.window_title = f"{creator} - YouTube"
                self.players = []
                events = [
                    {"kind": "mouse_move", "origin": [700, 110], "target": [520, 320], "steps": [[640, 180], [580, 250], [520, 320]]},
                    {"kind": "mouse_click", "button": "left", "times": 1},
                ]
                out = {"ok": False, "detail": "opened channel or listing page only; no video is playing", "why": "opened channel or listing page only; no video is playing", "input_events": events, "ms": 40}
            else:
                self.url = "https://www.youtube.com/watch?v=abc123"
                self.window_title = f"{creator} - Latest Adventure - YouTube"
                self.players = [{"player": "firefox", "status": "Playing", "artist": creator, "title": f"{creator} - Latest Adventure", "url": self.url}]
                events = [
                    {"kind": "mouse_move", "origin": [700, 110], "target": [520, 420], "steps": [[640, 210], [580, 315], [520, 420]]},
                    {"kind": "mouse_click", "button": "left", "times": 1},
                ]
                out = {"ok": True, "detail": f"playing {creator} - Latest Adventure", "input_events": events, "ms": 40}
        elif do == "fullscreen":
            events = [{"kind": "key", "combo": "f"}]
            self.video_fullscreen = True
            out = {"ok": True, "detail": "fullscreened video via keyboard", "input_events": events, "ms": 15}
        elif do == "key_cmd":
            cmd = clause.get("cmd")
            if cmd == "pause":
                for p in self.players:
                    p["status"] = "Paused"
                events = [{"kind": "key", "combo": "k"}]
            elif cmd == "volume up":
                events = [{"kind": "key", "combo": "volumeup"}]
            else:
                events = [{"kind": "key", "combo": cmd or "key"}]
            out = {"ok": True, "detail": cmd, "input_events": events, "ms": 12}
        else:
            out = {"ok": False, "why": f"unexpected {do}", "input_events": [], "ms": 5}
        self.actions.append({"at": act_at, "do": do, "clause": clause, "events": events})
        back(out)

    def end_state(self):
        return {
            "window_class": self.window_class,
            "window_title": self.window_title,
            "url": self.url,
            "video_fullscreen": bool(getattr(self, "video_fullscreen", False)),
            "players": list(self.players),
        }


class QuietRing:
    def __init__(self):
        self.events = []

    def clear(self):
        self.events.append(("clear", ""))

    def tick(self):
        pass

    def failed(self, reason=""):
        self.events.append(("failed", reason))

    def guess(self, target):
        pass

    def pressed(self, target):
        pass

    def hold(self, target):
        pass


def test_streamed_unbroken_utterance_executes_every_step_before_speech_ends(tmp_path):
    clock = FakeClock(1000.0)
    eye = FakeYoutubeEye(clock)
    ring = QuietRing()
    audit_log = liveaudit.AuditLog(tmp_path / "audit.jsonl")
    told = []
    mind = mock.Mock()
    jev = mock.Mock()
    session = live.Session(eye, jev, mind, ring, tell=told.append, clock=clock, idle_s=None, audit_log=audit_log)
    session.on_looked(eye.view)

    speech_end = 1003.4
    stream = [
        (1000.4, "Go to my browser"),
        (1000.9, "Go to my browser and go to YouTube"),
        (1001.3, "Go to my browser and go to You Tube, find"),
        (1001.9, "Go to my browser and go to YouTube, find something from CaptainSparklez"),
        (1002.2, "Go to my browser and go to YouTube, find something from CaptainSparklez and"),
        (1002.6, "Go to my browser and go to YouTube, find something from CaptainSparklez and play it"),
        (1003.1, "Go to my browser and go to YouTube, find something from CaptainSparklez and play it while I keep talking"),
    ]
    clause_end_times = {
        "open_app": 1000.4,
        "open_url": 1000.9,
        "search": 1002.2,
        "play_video": 1002.6,
    }

    for ts, partial in stream:
        clock.now = ts
        session.on_words("line-1", partial, over=False)
        session.drain()

    assert [a["do"] for a in eye.actions] == ["open_app", "open_url", "search", "play_video"]
    for action in eye.actions:
        assert action["at"] < speech_end, f"{action['do']} waited for speech end"
        delay_ms = round((action["at"] - clause_end_times[action["do"]]) * 1000)
        assert delay_ms <= 50, f"{action['do']} delay too high: {delay_ms} ms"
        for ev in action["events"]:
            if ev["kind"] == "mouse_move":
                assert len(ev["steps"]) >= 2

    clock.now = speech_end
    session.on_words("line-1", "Go to my browser and go to YouTube, find something from CaptainSparklez and play it.", over=True)
    session.drain()

    assert len(eye.actions) == 4, "final transcript revision must not re-run any step"
    entries = audit_log.recent(5)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["verdict"] == "done"
    assert entry["goal"]["kind"] == "watch_video"
    assert entry["goal"]["creator"].lower() == "captainsparklez"
    assert len(entry["actions"]) == 4
    assert all(a["input_events"] for a in entry["actions"])
    assert oct(os.stat(tmp_path / "audit.jsonl").st_mode)[-3:] == "600"


def test_mid_sentence_correction_redirects_without_replaying_old_target(tmp_path):
    clock = FakeClock(2000.0)
    eye = FakeYoutubeEye(clock)
    session = live.Session(eye, mock.Mock(), mock.Mock(), QuietRing(), clock=clock, idle_s=None, audit_log=liveaudit.AuditLog(tmp_path / "audit.jsonl"))
    session.on_looked(eye.view)

    session.on_words("c1", "go to YouTube", over=False)
    session.drain()
    clock.step(0.4)
    session.on_words("c1", "go to YouTube, no wait, go to Twitch", over=False)
    session.drain()
    assert [a["clause"].get("site") for a in eye.actions] == ["youtube", "twitch"]


# --- Point 3: CaptainSparklez replay (stored wording + with "and play it", channel-only fails, transcript gap shows in audit) ---


@pytest.mark.parametrize("wording", [
    "Go to my browser and open up YouTube. I want to see something from CaptainSparkles.",
    "Go to my browser and open up YouTube, find something from CaptainSparklez and play it.",
])
def test_captainsparklez_replay_ends_with_video_playing_using_mouse_and_keyboard_only(tmp_path, wording):
    clock = FakeClock(3000.0)
    eye = FakeYoutubeEye(clock, stop_at_channel=False)
    audit_log = liveaudit.AuditLog(tmp_path / "audit.jsonl")
    session = live.Session(eye, mock.Mock(), mock.Mock(), QuietRing(), clock=clock, idle_s=None, audit_log=audit_log)
    session.on_looked(eye.view)

    session.on_words("cs-1", "Go to my browser", over=False)
    session.drain()
    clock.step(0.5)
    session.on_words("cs-1", "Go to my browser and open up YouTube", over=False)
    session.drain()
    clock.step(0.7)
    session.on_words("cs-1", wording, over=True)
    session.drain()

    assert [a["do"] for a in eye.actions] == ["open_app", "open_url", "search", "play_video"]
    entry = audit_log.recent(1)[0]
    assert entry["verdict"] == "done"
    assert entry["end_state"]["players"][0]["status"] == "Playing"


def test_opening_only_channel_page_is_judged_failed_and_shown_quietly(tmp_path):
    clock = FakeClock(4000.0)
    eye = FakeYoutubeEye(clock, stop_at_channel=True)
    ring = QuietRing()
    audit_log = liveaudit.AuditLog(tmp_path / "audit.jsonl")
    session = live.Session(eye, mock.Mock(), mock.Mock(), ring, clock=clock, idle_s=None, audit_log=audit_log)
    session.on_looked(eye.view)

    wording = "Go to my browser and open up YouTube. I want to see something from CaptainSparkles."
    session.on_words("cs-fail", wording, over=True)
    session.drain()

    entry = audit_log.recent(1)[0]
    assert entry["verdict"] == "failed"
    assert "channel" in entry["reason"] or "no video is playing" in entry["reason"]
    assert any(ev[0] == "failed" for ev in ring.events)


def test_missing_or_misheard_last_clause_shows_up_in_audit(tmp_path):
    audit_log = liveaudit.AuditLog(tmp_path / "audit.jsonl")
    audit = liveaudit.OrderAudit("gap-1", source="live", log=audit_log)
    audit.add_partial("go to YouTube and find something from CaptainSparklez and play it")
    audit.set_final("open up YouTube. I want to see something from CaptainSparkles.")
    entry = audit.finish(end_state={
        "window_class": "zen",
        "window_title": "CaptainSparklez - YouTube",
        "url": "https://www.youtube.com/@CaptainSparklez/videos",
        "players": [],
    })
    assert entry["verdict"] == "failed"
    assert entry["heard"]["partials"][0]["text"].endswith("and play it")
    assert entry["heard"]["final"] == "open up YouTube. I want to see something from CaptainSparkles."
    assert any("and play it" in gap for gap in entry["heard"]["transcript_gaps"])
    assert any("no explicit 'play'" in gap for gap in entry["heard"]["transcript_gaps"])


# --- Point 2: Silence for computer action orders (both live and ordinary "Diablo, ..." path, both personas) ---


@pytest.mark.parametrize("persona", ["diablo", "milim"])
@pytest.mark.parametrize("line", [
    "open up YouTube. I want to see something from CaptainSparkles.",
    "Go to YouTube, find something from CaptainSparklez and play it.",
    "Switch to my browser.",
    "Pause.",
    "Volume up.",
])
def test_hub_intro_is_silent_for_computer_action_orders(persona, line):
    ans = {"intro": intro.ORDER, "intro_confidence": 0.95, "intro_topic": "screen", "intro_topic_confidence": 0.9}
    assert intro.compose(line, persona, ans) == intro.SILENT
    ans_other = {"intro": intro.ORDER, "intro_confidence": 0.95, "intro_topic": "other", "intro_topic_confidence": 0.9}
    assert intro.compose(line, persona, ans_other) == intro.SILENT


def test_ordinary_path_produces_no_speech_for_action_orders_but_answers_questions(monkeypatch):
    spoken_lines = []
    monkeypatch.setattr(ears, "ask", lambda *a, **k: {"reply": "His channel is open. Tell me which one.", "backend": "claude"})
    monkeypatch.setattr(ears, "show_visuals", lambda *a, **k: None)
    monkeypatch.setattr(ears, "interview_from", lambda *a, **k: None)
    monkeypatch.setattr(ears, "goes_to", lambda *a, **k: None)

    out_action = ears.answer_words(
        {}, "Go to YouTube and find something from CaptainSparklez and play it.",
        [], None, {}, tl=timeline.Timeline("wake"),
        on_say=spoken_lines.append, on_brain=lambda: spoken_lines.append("BEAT") or "BEAT",
    )
    assert out_action == ""
    assert spoken_lines == []

    out_question = ears.answer_words(
        {}, "What is on my calendar tomorrow?",
        [], None, {}, tl=timeline.Timeline("wake"),
        on_say=spoken_lines.append,
    )
    assert "His channel" in out_question or out_question != ""


def test_ordinary_diablo_turn_runs_live_bridge_mid_speech_silently(monkeypatch):
    heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, "Go to YouTube and play something from CaptainSparklez.")
    tl = timeline.Timeline("wake")
    tl.mark("fired")
    fake_desk = mock.Mock()
    fake_desk.start.return_value = True
    fake_desk.over.return_value = {"line": "x", "acted": True}

    def fake_record(mic, cfg, after, vad, **more):
        more["live"].desk.words("x", "Go to YouTube")
        more["live"].desk.words("x", "Go to YouTube and play something from CaptainSparklez.")
        more["live"].id = "x"
        return heard

    ask_hub = mock.Mock(side_effect=AssertionError("hub must not be called when live bridge handled the computer order"))
    say_ans = mock.Mock(side_effect=AssertionError("no speech allowed for action order"))
    with mock.patch.multiple(
        ears,
        record=fake_record,
        talk_ok=mock.Mock(return_value=(True, 1.0)),
        sound_slack=mock.Mock(return_value=0.0),
        set_state=mock.DEFAULT,
        chime=mock.DEFAULT,
        recordings=mock.DEFAULT,
        surroundings=mock.DEFAULT,
        locked=mock.Mock(return_value=False),
        tour_line=mock.Mock(return_value=None),
        answer_or_background=ask_hub,
        say_answer=say_ans,
        worked=mock.DEFAULT,
    ), mock.patch.object(ears.speakers, "Hold"), mock.patch.object(livedesk, "Desk", return_value=fake_desk):
        got = ears.turn(None, mock.Mock(get=lambda: {}), None, None, woke_at=10.0, tl=tl)

    assert got is False
    assert fake_desk.start.called
    assert fake_desk.words.call_count == 2
    ask_hub.assert_not_called()
    say_ans.assert_not_called()


# --- Part B: Open mic stays open without dimming, respects calls, guests, locked screen ---


@pytest.mark.parametrize("guard_name,patch_target,patch_val", [
    ("locked", "locked", lambda: True),
    ("call", "duck", mock.Mock(DUCK=mock.Mock(calls=lambda: True))),
    ("guests", "REPORT", mock.Mock(guests=True)),
])
def test_open_mic_respects_existing_guards(monkeypatch, guard_name, patch_target, patch_val):
    monkeypatch.setattr(ears, "locked", lambda: False)
    monkeypatch.setattr(ears, "duck", mock.Mock(DUCK=mock.Mock(calls=lambda: False)))
    monkeypatch.setattr(ears, "REPORT", mock.Mock(guests=False))
    monkeypatch.setattr(ears, patch_target, patch_val)
    assert ears.open_mic_guarded(fresh=True) == guard_name
    monkeypatch.setattr(livedesk, "Desk", mock.Mock(side_effect=AssertionError("must not start while guarded")))
    assert ears.live_loop(mock.Mock(), mock.Mock(get=lambda: {}), None, None, open_mic=True) == "guarded"


def test_open_mic_does_not_dim_speakers_and_only_pauses_when_user_ends_it(monkeypatch):
    monkeypatch.setattr(ears, "locked", lambda: False)
    monkeypatch.setattr(ears, "duck", mock.Mock(DUCK=mock.Mock(calls=lambda: False)))
    monkeypatch.setattr(ears, "REPORT", mock.Mock(guests=False))
    monkeypatch.setattr(ears, "listening", lambda: True)
    monkeypatch.setattr(ears, "set_state", mock.Mock())
    monkeypatch.setattr(ears, "feedback", mock.MagicMock())
    hold_cls = mock.Mock(side_effect=AssertionError("open mic must not dim speakers while listening"))
    monkeypatch.setattr(ears.speakers, "Hold", hold_cls)

    made = mock.MagicMock()
    made.start.return_value = True
    made.running.side_effect = [True, False]
    made.ended = "he said so"
    made.todo.empty.return_value = True
    monkeypatch.setattr(livedesk, "Desk", lambda check, open_mic=False: made)
    monkeypatch.setattr(ears, "live_line", lambda *a, **k: 1.0)

    out = ears.live_loop(mock.Mock(), mock.Mock(get=lambda: {}), None, None, open_mic=True)
    assert out == "user_stopped"
    hold_cls.assert_not_called()


# --- Tonight's exact sentences: streamed audio, no turns, no hub fallthrough, no lost words, real desktop ---


class _StreamAudioSocket:
    """Fake livewords Unix socket that emits partial transcripts at normal speaking pace as PCM audio arrives."""

    def __init__(self, schedule):
        self.schedule = list(schedule)
        self.received_bytes = 0
        self.sent_idx = 0
        self.closed = False
        self.outbox = []

    def settimeout(self, _):
        pass

    def sendall(self, data):
        if data.startswith(b"{"):
            return
        self.received_bytes += len(data)
        audio_s = self.received_bytes / (livewords.RATE * 2)
        while self.sent_idx < len(self.schedule) and audio_s >= self.schedule[self.sent_idx][0]:
            _, text = self.schedule[self.sent_idx]
            self.sent_idx += 1
            self.outbox.append((json.dumps({"text": text, "revise": True}) + "\n").encode())

    def recv(self, _):
        deadline = time.monotonic() + 2.0
        while not self.outbox and not self.closed and time.monotonic() < deadline:
            time.sleep(0.005)
        if self.outbox:
            return self.outbox.pop(0)
        return b""

    def shutdown(self, _):
        self.closed = True

    def close(self):
        self.closed = True


def _run_streamed_sentence(tmp_path, schedule, final_text, initial_players=None):
    """Streams synthetic 16 kHz PCM audio chunks at normal pace through LiveWords into live.Session."""
    clock = FakeClock(5000.0)
    eye = FakeYoutubeEye(clock)
    if initial_players:
        eye.players = list(initial_players)
    ring = QuietRing()
    told = []
    audit_log = liveaudit.AuditLog(tmp_path / "audit.jsonl")
    session = live.Session(eye, mock.Mock(), mock.Mock(), ring, tell=told.append, clock=clock, idle_s=None, audit_log=audit_log)
    session.on_looked(eye.view)

    class _SessionBridge:
        def __init__(self):
            self.sent = []

        def hear(self, line, block):
            pass

        def words(self, line, text):
            self.sent.append((clock.now, text))
            session.on_words(line, text, over=False)
            session.drain()

    bridge = _SessionBridge()
    sock = _StreamAudioSocket(schedule)
    lw = livewords.LiveWords({}, connect=lambda: sock, send=lambda *a, **k: True)
    lw.desk = bridge

    chunk_s = 0.1
    total_s = schedule[-1][0] + 0.3
    chunk = np.full(int(livewords.RATE * chunk_s), 0.05, dtype=np.float32)
    t = 0.0
    while t <= total_s + 1e-6:
        clock.now = 5000.0 + t + chunk_s
        lw.feed(chunk, speech=True, spoke=True)
        deadline = time.monotonic() + 0.5
        want_n = sum(1 for ts, _ in schedule if ts <= t + chunk_s + 1e-6)
        while len(bridge.sent) < want_n and time.monotonic() < deadline:
            time.sleep(0.005)
        t += chunk_s

    lw.drop()
    clock.now = 5000.0 + total_s + 0.2
    session.on_words(lw.id, final_text, over=True)
    session.drain()
    return eye, told, audit_log, bridge


def test_streamed_audio_go_to_youtube_and_then_start_playing_theo(tmp_path):
    schedule = [
        (0.4, "go to"),
        (0.8, "go to YouTube"),
        (1.2, "go to YouTube and then"),
        (1.8, "go to YouTube and then start playing"),
        (2.4, "go to YouTube and then start playing something from Theo"),
        (2.8, "go to YouTube and then start playing something from Theo and"),
        (3.4, "go to YouTube and then start playing something from Theo and turn the volume up"),
    ]
    eye, told, audit_log, _ = _run_streamed_sentence(
        tmp_path,
        schedule,
        "Go to YouTube and then start playing something from Theo and turn the volume up.",
    )
    assert [a["do"] for a in eye.actions] == ["open_url", "search", "play_video", "key_cmd"]
    assert eye.actions[0]["at"] < 5001.2, "browser navigation must start before 'and then' finishes"
    assert eye.actions[1]["at"] < 5003.4, "search must start before following clause finishes"
    assert eye.actions[2]["at"] < 5003.4, "video play must start before speech ends"
    assert told[-1]["acted"] is True
    assert not told[-1].get("asks"), "action order must never be handed to hub"
    assert audit_log.recent(1)[0]["verdict"] == "done"


def test_streamed_audio_go_to_youtube_wanna_see_what_theo_has_been_making(tmp_path):
    schedule = [
        (0.4, "Go to"),
        (0.8, "Go to YouTube"),
        (1.3, "Go to YouTube, I wanna see"),
        (1.9, "Go to YouTube, I wanna see what Theo"),
        (2.5, "Go to YouTube, I wanna see what Theo has been making"),
        (3.1, "Go to YouTube, I wanna see what Theo has been making, and make it fullscreen"),
    ]
    eye, told, audit_log, _ = _run_streamed_sentence(
        tmp_path,
        schedule,
        "Go to YouTube, I wanna see what Theo has been making, and make it fullscreen.",
    )
    assert [a["do"] for a in eye.actions] == ["open_url", "search", "play_video", "fullscreen"]
    assert eye.actions[0]["at"] < 5001.3
    assert eye.actions[1]["clause"]["query"] == "Theo"
    assert eye.actions[1]["at"] < 5003.1
    assert "youtube.com/@" not in eye.actions[0]["clause"]["url"], "must not guess a channel URL"
    assert not told[-1].get("asks")
    assert audit_log.recent(1)[0]["verdict"] == "done"


def test_streamed_audio_pause_that_video_go_to_youtube_home_find_something_else(tmp_path):
    schedule = [
        (0.5, "You can pause"),
        (0.9, "You can pause that video"),
        (1.6, "You can pause that video, go to the home screen"),
        (2.1, "You can pause that video, go to the home screen of YouTube"),
        (2.7, "You can pause that video, go to the home screen of YouTube and then"),
        (3.3, "You can pause that video, go to the home screen of YouTube and then find something else"),
    ]
    initial = [{"player": "firefox", "status": "Playing", "artist": "Theo", "title": "Old Video", "url": "https://www.youtube.com/watch?v=old"}]
    eye, told, audit_log, _ = _run_streamed_sentence(
        tmp_path,
        schedule,
        "You can pause that video, go to the home screen of YouTube and then find something else.",
        initial_players=initial,
    )
    assert [a["do"] for a in eye.actions] == ["key_cmd", "open_url", "play_video"]
    assert eye.actions[0]["clause"]["cmd"] == "pause"
    assert eye.actions[0]["at"] < 5001.6, "pause must fire before next clause finishes, not be dropped by HALT"
    assert eye.actions[1]["clause"]["new_tab"] is False
    assert eye.actions[1]["at"] < 5002.7, "YouTube home navigation must fire before 'and then' finishes"
    assert eye.actions[2]["clause"].get("different") is True
    assert not told[-1].get("asks"), "action order must never be handed to hub"
    assert audit_log.recent(1)[0]["verdict"] == "done"


def test_live_session_never_hands_action_order_to_hub_even_when_planner_says_ask():
    clock = FakeClock(6000.0)
    eye = FakeYoutubeEye(clock)
    told = []
    planner = mock.Mock()
    session = live.Session(eye, mock.Mock(), mock.Mock(), QuietRing(), tell=told.append, clock=clock, planner=planner)
    session.on_looked(eye.view)
    session.on_words("q1", "Go to YouTube, I wanna see what Theo has been making.", over=True)
    session.plan = live.liveplan.Plan("q1", "Go to YouTube, I wanna see what Theo has been making.", 10, clock.now)
    session.on_step(session.plan, json.dumps({"do": "ask"}))
    assert session.line.asks == "", "planner asking hub on an action order must be ignored"

    session2 = live.Session(eye, mock.Mock(), mock.Mock(), QuietRing(), tell=told.append, clock=clock, planner=planner)
    session2.on_looked(eye.view)
    session2.on_words("q2", "What is on my calendar tomorrow?", over=True)
    session2.plan = live.liveplan.Plan("q2", "What is on my calendar tomorrow?", 6, clock.now)
    session2.on_step(session2.plan, json.dumps({"do": "ask"}))
    assert session2.line.asks == "What is on my calendar tomorrow?"


# --- Fullscreen video vs window, Jev keyboard-vs-mouse choice, page focus, fallback ---


def test_shortcuts_data_and_jev_keyboard_vs_mouse_choice_with_fallback():
    info = shortcuts.for_context("zen", "Theo Video - YouTube", "https://www.youtube.com/watch?v=123")
    assert info["app"] == "youtube" and info["is_video"] is True and info["needs_page_focus"] is True
    assert info["shortcuts"]["fullscreen"]["combo"] == "f"
    assert info["shortcuts"]["play_pause"]["combo"] == "k"
    assert info["shortcuts"]["seek_back_10"]["combo"] == "j"
    assert info["shortcuts"]["seek_forward_10"]["combo"] == "l"
    assert info["shortcuts"]["frame_back"]["combo"] == "comma"
    assert info["shortcuts"]["frame_forward"]["combo"] == "period"

    fs_btn = hands.Node(mock.Mock(), "push button", "button", "Full screen (f)", [1200, 700, 40, 40], [])
    search_box = hands.Node(mock.Mock(), "entry", "field", "Search", [400, 90, 500, 36], ["focused"])
    tree = mock.Mock(controls=[search_box, fs_btn])

    pressed_keys = []
    clicked_pts = []
    fs_checks = iter([False, False, True])

    def fake_press(k):
        pressed_keys.append(k)
        return k

    def fake_click(x, y, *a, **kw):
        clicked_pts.append((x, y))

    seen_options = []

    def fake_jev_chooser(action, options, ctx):
        seen_options.extend(options)
        return "keyboard"

    active_win = {"address": "0x1", "class": "zen", "title": "Theo - YouTube", "at": [0, 0], "size": [1920, 1080], "fullscreen": 0, "fullscreenClient": 0}
    with mock.patch.object(hands, "hypr", side_effect=lambda *a: active_win if a == ("activewindow",) else []), \
            mock.patch.object(hands, "Tree", return_value=tree), \
            mock.patch.object(hands, "press", side_effect=fake_press), \
            mock.patch.object(hands, "click_point", side_effect=fake_click), \
            mock.patch.object(hands, "move"), \
            mock.patch.object(hands, "_video_is_fullscreen", side_effect=lambda *a, **k: next(fs_checks)), \
            mock.patch.object(liveaudit, "read_end_state", return_value={"url": "https://www.youtube.com/watch?v=123", "players": []}), \
            mock.patch("time.sleep"):
        ok, why = hands.fullscreen_target(target="auto", chooser=fake_jev_chooser)

    assert ok is True and "mouse" in why
    assert {o["method"] for o in seen_options} == {"keyboard", "mouse"}, "Jev must be given both keyboard and mouse options"
    assert "Escape" in pressed_keys, "must leave focused search box so 'f' reaches the page"
    assert "f" in pressed_keys, "must try YouTube 'f' shortcut first"
    assert "super+a" not in pressed_keys, "must NEVER toggle Hyprland window fullscreen on a video page"
    assert (1220, 720) in clicked_pts, "must fall back to clicking player's Full screen button when 'f' check fails"


def test_fullscreen_routing_for_ordinary_spoken_orders():
    desktop_state = {"windows": [{"address": "0x1", "class": "zen", "title": "Video - YouTube", "focused": True}], "players": ["firefox"]}
    ans = {"desktop": "fullscreen", "desktop_confidence": 0.95}
    with mock.patch.object(route, "_threshold", return_value=0.6):
        assert route.desktop_action(ans, "Fullscreen.", desktop_state)["target"] == "auto"
        assert route.desktop_action(ans, "Fullscreen video.", desktop_state)["target"] == "video"
        assert route.desktop_action(ans, "Fullscreen, the video.", desktop_state)["target"] == "video"
        assert route.desktop_action(ans, "Fullscreen the browser.", desktop_state)["target"] == "window"

    with mock.patch.object(hands, "fullscreen_target", return_value=(True, "fullscreened video via keyboard")) as fs:
        ok, why = commands._run_act({"action": "fullscreen", "target": "video"})
    assert ok is True and "keyboard" in why
    fs.assert_called_once_with(target="video")


def test_fullscreen_already_active_does_not_blindly_toggle_off():
    active_win = {"address": "0x1", "class": "zen", "title": "Video - YouTube", "at": [0, 0], "size": [1920, 1080], "fullscreen": 2, "fullscreenClient": 2}
    with mock.patch.object(hands, "hypr", side_effect=lambda *a: active_win if a == ("activewindow",) else []), \
            mock.patch.object(hands, "Tree", return_value=mock.Mock(controls=[])), \
            mock.patch.object(hands, "press", side_effect=AssertionError("must not toggle off when already fullscreen")), \
            mock.patch.object(liveaudit, "read_end_state", return_value={"url": "https://www.youtube.com/watch?v=123", "players": []}):
        ok, why = hands.fullscreen_target(target="auto")
    assert ok is True and "already" in why


# --- Real desktop obstacles: fullscreen covering app, open address bar, other workspace ---


def test_window_bring_unfullscreens_covering_app_with_real_key_only():
    anibeam = {"address": "0xani", "mapped": True, "class": "anibeam", "fullscreen": 2, "workspace": {"id": 1, "name": "1"}, "at": [0, 0], "size": [1920, 1080]}
    zen = {"address": "0xzen", "mapped": True, "class": "zen", "fullscreen": 0, "workspace": {"id": 1, "name": "1"}, "at": [100, 100], "size": [1200, 800]}
    state = {"active": anibeam}
    keys = []
    moves = []

    def fake_json(*args):
        if args == ("activewindow",):
            return state["active"]
        if args == ("clients",):
            return [anibeam, zen]
        if args == ("activeworkspace",):
            return {"id": 1}
        return None

    def fake_key(combo):
        keys.append(combo)
        if combo == window.FULLSCREEN_KEY:
            anibeam["fullscreen"] = 0
        return "ok"

    def fake_move(x, y):
        moves.append((x, y))
        state["active"] = zen
        return "ok"

    with mock.patch.object(window, "_json", side_effect=fake_json), \
            mock.patch.object(desktop, "press_key", side_effect=fake_key), \
            mock.patch.object(desktop, "mouse_move_smooth", side_effect=fake_move), \
            mock.patch.object(window, "FOCUS_WAIT_S", 0.0):
        ok, why = window.bring("0xzen")

    assert ok is True and why == ""
    assert window.FULLSCREEN_KEY in keys, "must un-fullscreen covering app with user keybind"
    assert moves == [(700, 500)], "must smoothly move pointer into target browser window"


def test_search_in_browser_dismisses_open_address_bar_before_searching():
    addr = hands.Node(mock.Mock(), "entry", "field", "Search with Google or enter address", [200, 50, 900, 32], ["focused"])
    yt_search = hands.Node(mock.Mock(), "entry", "field", "Search", [450, 110, 500, 36], [])
    tree = mock.Mock(controls=[addr, yt_search])
    keys = []
    typed = []
    clicks = []
    browser = {"address": "0xzen", "class": "zen", "title": "YouTube", "at": [0, 0], "size": [1920, 1080]}

    with mock.patch.object(hands, "_find_browser", return_value=browser), \
            mock.patch.object(window, "bring", return_value=(True, "")), \
            mock.patch.object(hands, "hypr", return_value=[]), \
            mock.patch.object(hands, "Tree", return_value=tree), \
            mock.patch.object(hands, "press", side_effect=lambda k: keys.append(k) or k), \
            mock.patch.object(hands, "type_text", side_effect=lambda t: typed.append(t) or "typed"), \
            mock.patch.object(hands, "click_point", side_effect=lambda x, y, *a: clicks.append((x, y))), \
            mock.patch("time.sleep"):
        ok, why = hands.search_in_browser("Theo")

    assert ok is True and why == ""
    assert keys[0] == "Escape", "must dismiss focused address bar first"
    assert (700, 128) in clicks, "must click YouTube search input, not address bar"
    assert typed == ["Theo"]
    assert keys[-1] == "Return"


# --- Speakers SoundHold reliable resume & explicit pause protection ---


def test_speakers_hold_retries_resume_when_zen_stays_paused_and_respects_drop_pause(tmp_path, monkeypatch):
    monkeypatch.setattr(speakers, "PAUSE_DROP_FILE", tmp_path / "pause-dropped.json")
    fake_media = mock.Mock()
    hold = speakers.SoundHold(media=fake_media, gap=0)
    hold.taken = True
    hold.taken_at = time.time()
    hold.ops = [{"op": "pause", "player": "firefox.instance_1", "name": "Zen", "id": "firefox.instance_1"}]
    hold.resumes = (["Zen"], [])

    statuses = iter(["Paused", "Playing"])
    calls = []

    def fake_pctl(*args):
        calls.append(args)
        if args[-1] == "status":
            return next(statuses, "Playing")
        return ""

    with mock.patch.object(speakers, "_playerctl", side_effect=fake_pctl), \
            mock.patch.object(speakers.duck.DUCK, "before_resume"), \
            mock.patch.object(speakers.duck.DUCK, "lift"), \
            mock.patch("time.sleep"):
        hold._give_back()

    assert ("-p", "firefox.instance_1", "play") in calls, "must retry playerctl play if Zen stayed Paused after undo"

    hold2 = speakers.SoundHold(media=fake_media, gap=0)
    hold2.taken = True
    hold2.taken_at = time.time()
    hold2.ops = [{"op": "pause", "player": "firefox.instance_1", "name": "Zen", "id": "firefox.instance_1"}]
    hold2.resumes = (["Zen"], [])
    speakers._write_pause_drop("firefox")
    with mock.patch.object(speakers, "_playerctl", side_effect=AssertionError("must not resume after cross-process drop_pause")), \
            mock.patch.object(speakers.duck.DUCK, "before_resume"), \
            mock.patch.object(speakers.duck.DUCK, "lift"):
        hold2._give_back()
    assert hold2.ops == []


def test_fullscreen_in_non_browser_uses_window_key_even_when_youtube_tab_exists():
    term = {"address": "0x2", "class": "foot", "title": "zsh", "at": [0, 0], "size": [1200, 800], "fullscreen": 0, "fullscreenClient": 0}
    term_fs = {**term, "fullscreen": 2}
    wins = iter([term, term_fs])
    pressed = []
    with mock.patch.object(hands, "hypr", side_effect=lambda *a: next(wins) if a == ("activewindow",) else []), \
            mock.patch.object(hands, "Tree", return_value=mock.Mock(controls=[])), \
            mock.patch.object(hands, "press", side_effect=lambda k: pressed.append(k) or k), \
            mock.patch.object(liveaudit, "read_end_state", return_value={
                "url": "https://www.youtube.com/watch?v=123",
                "players": [{"player": "firefox", "status": "Paused", "url": "https://www.youtube.com/watch?v=123"}],
            }), \
            mock.patch("time.sleep"):
        ok, why = hands.fullscreen_target(target="auto")
    assert ok is True and "window" in why
    assert pressed == ["super+a"], "must toggle Hyprland window fullscreen in non-browser apps, never type 'f'"


def test_direct_questions_not_silenced_and_chained_pause_not_halted(tmp_path):
    for q in (
        "Could you tell me what's playing on Spotify?",
        "Can you search my emails for the flight?",
        "Should I visit Japan in autumn?",
        "Can we resume Japanese practice?",
    ):
        assert deskmode.is_action_order(q) is False, q
        assert deskmode.is_direct_question(q) is True, q
    for cmd in ("stage Discord", "center T3 Code", "louder", "quieter", "next track"):
        assert deskmode.is_action_order(cmd) is True, cmd
        assert deskmode.is_direct_question(cmd) is False, cmd

    assert liveclauses.extract("navigate to YouTube")["do"] == "open_url"
    assert liveclauses.extract("visit Reddit")["do"] == "open_url"
    assert liveclauses.already_acted(("fullscreen", "video"), [("fullscreen", "auto")]) is True
    assert liveclauses.already_acted(("play_video", "captainsparklez"), [("play_video", "captain sparkles")]) is True

    clock = FakeClock(7000.0)
    eye = FakeYoutubeEye(clock)
    session = live.Session(eye, mock.Mock(), mock.Mock(), QuietRing(), clock=clock, idle_s=None)
    session.on_looked(eye.view)
    session.on_words("p1", "Go to YouTube", over=False)
    session.drain()
    clock.step(0.3)
    session.on_words("p1", "Go to YouTube and pause", over=False)
    session.drain()
    clock.step(0.3)
    session.on_words("p1", "Go to YouTube and pause that video", over=False)
    session.drain()
    assert [a["do"] for a in eye.actions] == ["open_url", "key_cmd"]
    assert eye.actions[1]["clause"]["cmd"] == "pause"
