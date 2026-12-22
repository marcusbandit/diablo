"""Regression tests for live mode separation, task-group queue, smart cancel, session rules,
clap/snap detection, Zen AT-SPI embeds, click effect verification, partial stability, video matching,
and hub outcome recording."""

import json
import threading
import time
from types import SimpleNamespace as N
from unittest import mock

import numpy as np
import pytest

from hub import context as hub_context
from hub import livewords as hub_livewords
from voice.modules.live import clap
from voice import deskmode, ears, ears_api, hands, liveaudit, timeline
from voice.modules.live import live, liveclauses, livedesk, liveplan, livequeue, liverules


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def step(self, dt):
        self.now += dt
        return self.now


class HoldableEye:
    def __init__(self, clock, hold=False):
        self.clock = clock
        self.hold = hold
        self.actions = []
        self.held = []
        self.view = live.View("zen", [], None, (100, 100), 5)

    def look(self, back):
        back(self.view)

    def cursor(self):
        return (100, 100)

    def halt(self):
        pass

    def lock(self, locked):
        pass

    def end_state(self):
        return {"window_class": "zen", "window_title": "YouTube", "url": "https://www.youtube.com/watch?v=1", "players": [{"player": "zen", "status": "Playing", "title": "The Cube Ep. 1", "artist": "CaptainSparklez", "url": "https://www.youtube.com/watch?v=1"}]}

    def clause(self, clause, may, back):
        def finish():
            if not may():
                back({"ok": False, "why": "halted", "input_events": [], "at": self.clock(), "ms": 5})
                return
            self.actions.append(dict(clause))
            back({"ok": True, "detail": f"did {clause['do']}", "input_events": [{"kind": "key", "combo": "Return"}], "at": self.clock(), "ms": 10})
        if self.hold:
            self.held.append(finish)
        else:
            finish()


def test_open_mic_defaults_off_so_normal_wake_word_is_default():
    assert ears.open_mic_on({}) is False
    assert ears.open_mic_on({"ears.open_mic": "off"}) is False
    assert ears.open_mic_on({"ears.open_mic": "on"}) is True


def test_live_mode_is_completely_silent_never_shows_face_and_never_drains_mic(monkeypatch, tmp_path):
    monkeypatch.setattr(deskmode, "STATE_DIR", tmp_path)
    monkeypatch.setattr(deskmode, "FILE", tmp_path / "control.json")
    monkeypatch.setattr(ears, "locked", lambda: False)
    monkeypatch.setattr(ears, "listening", lambda: True)
    states = []
    monkeypatch.setattr(ears, "set_state", lambda state, **k: states.append((state, k)))
    monkeypatch.setattr(ears, "feedback", mock.Mock(
        mode=mock.Mock(side_effect=AssertionError("no mode chime in live mode")),
        done=mock.Mock(side_effect=AssertionError("no done chime in live mode")),
        failed=mock.Mock(side_effect=AssertionError("no failed chime in live mode")),
    ))
    monkeypatch.setattr(ears, "say_ready", mock.Mock(side_effect=AssertionError("never speak in live mode")))
    monkeypatch.setattr(ears, "say_read", mock.Mock(side_effect=AssertionError("never read aloud in live mode")))
    monkeypatch.setattr(ears.speakers, "Hold", mock.Mock(side_effect=AssertionError("never dim speakers in live mode")))

    mic = mock.Mock()
    mic.drain.side_effect = AssertionError("never drain mic inside live mode")

    made = mock.MagicMock()
    made.start.return_value = True
    made.ended = "he said so"
    made.todo = mock.MagicMock()
    made.todo.empty.return_value = True
    made.audio_triggers = set()
    calls = [0]

    def running():
        calls[0] += 1
        return calls[0] <= 2

    made.running.side_effect = running
    monkeypatch.setattr(livedesk, "Desk", lambda check, **k: made)

    seen_live_mode = []

    def fake_live_line(*a, **k):
        seen_live_mode.append(deskmode.read().get("live_mode"))
        return 12.0

    monkeypatch.setattr(ears, "live_line", fake_live_line)

    assert ears.live_loop(mic, mock.Mock(get=lambda: {}), mock.Mock(), None) is False
    assert seen_live_mode and all(seen_live_mode)
    assert all(st == "asleep" and not kw.get("loop") for st, kw in states)
    assert deskmode.read().get("live_mode") is False


def test_live_background_task_runs_silently_without_pending_or_blocking(monkeypatch, tmp_path):
    monkeypatch.setattr(deskmode, "STATE_DIR", tmp_path)
    monkeypatch.setattr(deskmode, "FILE", tmp_path / "control.json")
    deskmode.hold(True, "diablo", live_mode=True)
    monkeypatch.setattr(ears.surroundings, "lines", lambda: [])
    monkeypatch.setattr(ears.commands, "desktop_state", lambda: {})
    monkeypatch.setattr(ears, "took_line", lambda *a, **k: None)
    monkeypatch.setattr(ears, "say_answer", mock.Mock(side_effect=AssertionError("never speak")))
    monkeypatch.setattr(ears, "answer_words", lambda *a, **k: "Silent status update from background")

    tl = timeline.Timeline("live")
    monkeypatch.setattr(tl, "save", lambda: None)
    before_pending = ears.PENDING.size()
    with ears._live_lock:
        ears.LIVE_STATE["active"] = True
    try:
        ears.live_request(mock.Mock(), mock.Mock(), mock.Mock(), None, None, {}, tl, "Check my schedule")
    finally:
        with ears._live_lock:
            ears.LIVE_STATE["active"] = False
    assert ears.PENDING.size() == before_pending
    assert deskmode.read()["message"]["text"] == "Silent status update from background"


def test_live_mute_api_toggles_control_json(monkeypatch, tmp_path):
    monkeypatch.setattr(deskmode, "STATE_DIR", tmp_path)
    monkeypatch.setattr(deskmode, "FILE", tmp_path / "control.json")
    with ears._live_lock:
        ears.LIVE_STATE.update(active=True, muted=False, want=None)
    deskmode.hold(True, "diablo", live_mode=True, muted=False)
    ctrl = ears_api.Controller(
        ears_api.Live(), mock.Mock(), lambda: True, mock.Mock(), lambda: 0.0, lambda: 0.0,
        live_state=ears.live_mode_snapshot, on_live_mute=ears.set_live_muted, on_live_mode=ears.request_live_mode,
    )
    code, body = ctrl.live_mute({"toggle": True})
    assert code == 200 and body == {"ok": True, "muted": True}
    assert deskmode.read()["muted"] is True
    assert ctrl.levels()["live_muted"] is True
    code, body = ctrl.live_mute({"muted": False})
    assert code == 200 and body == {"ok": True, "muted": False}
    assert deskmode.read()["muted"] is False
    with ears._live_lock:
        ears.LIVE_STATE.update(active=False, muted=False, want=None)


def test_multi_step_sequencing_and_task_group_queue_in_order():
    clock = FakeClock()
    eye = HoldableEye(clock, hold=True)
    session = live.Session(eye, mock.Mock(), mock.Mock(), mock.Mock(), clock=clock, idle_s=None)
    session.on_looked(eye.view)

    session.on_words("g1", "Go to YouTube and search for CaptainSparklez The Cube, Episode 1 and open the first video you find.", over=True)
    session.drain()
    assert len(eye.held) == 1
    assert session.queue.pending_steps() >= 3

    session.on_words("g2", "And then also open Reddit.", over=True)
    session.drain()
    assert len(session.queue.pending_groups()) == 2

    while eye.held:
        eye.held.pop(0)()
        session.drain()

    assert [a["do"] for a in eye.actions] == ["open_url", "search", "play_video", "open_url"]
    assert eye.actions[0]["site"] == "youtube"
    assert "Episode 1" in eye.actions[1]["query"]
    assert eye.actions[3]["site"] == "reddit"


def test_smart_cancel_cancels_newest_task_group_and_runs_replacement():
    clock = FakeClock()
    eye = HoldableEye(clock, hold=True)
    session = live.Session(eye, mock.Mock(), mock.Mock(), mock.Mock(), clock=clock, idle_s=None)
    session.on_looked(eye.view)

    session.on_words("g1", "Go to YouTube.", over=True)
    session.drain()
    session.on_words("g2", "Open GitHub and search for widgets.", over=True)
    session.drain()
    assert len(session.queue.pending_groups()) == 2

    session.on_words("g3", "Actually, never mind, I changed my mind, go back to Twitch.", over=True)
    session.drain()

    while eye.held:
        eye.held.pop(0)()
        session.drain()

    sites = [a.get("site") for a in eye.actions if a["do"] == "open_url"]
    assert sites == ["youtube", "twitch"]
    assert not any(a["do"] == "search" for a in eye.actions)


def test_stop_in_always_on_live_mode_halts_queue_without_exiting():
    clock = FakeClock()
    eye = HoldableEye(clock, hold=True)
    session = live.Session(eye, mock.Mock(), mock.Mock(), mock.Mock(), clock=clock, idle_s=None)
    session.on_looked(eye.view)

    session.on_words("g1", "Go to YouTube and open Reddit.", over=True)
    session.drain()
    session.on_words("g2", "Stop.", over=True)
    session.drain()
    assert session.ended is None
    assert not session.queue.has_work()

    session.on_words("g3", "Switch to normal mode.", over=True)
    session.drain()
    assert session.ended == "he said so"


def test_session_rules_memory_clap_phrase_and_planner_prompt():
    clock = FakeClock()
    eye = HoldableEye(clock, hold=False)
    told = []
    session = live.Session(eye, mock.Mock(), mock.Mock(), mock.Mock(), tell=told.append, clock=clock, idle_s=None)
    session.on_looked(eye.view)

    session.on_words("r1", "Every single time I clap, you are to fullscreen.", over=True)
    session.drain()
    assert eye.actions == []
    assert told[-1]["audio_triggers"] == ["clap"]

    session.on_trigger("clap")
    session.drain()
    assert [a["do"] for a in eye.actions] == ["fullscreen"]

    session.on_words("r2", "Whenever I say show code, open GitHub.", over=True)
    session.drain()
    session.on_words("r3", "Show code.", over=True)
    session.drain()
    assert eye.actions[-1]["do"] == "open_url" and eye.actions[-1]["site"] == "github"

    session.on_words("r4", "Remember that always prefer dark theme.", over=True)
    session.drain()
    prompt = liveplan.question(eye.view, [], [], "open settings", True, rules=session.rules.prompt_lines())
    assert "always prefer dark theme" in prompt

    session.on_words("r5", "Forget the clap rule.", over=True)
    session.drain()
    assert told[-1]["audio_triggers"] == []
    before = len(eye.actions)
    session.on_trigger("clap")
    session.drain()
    assert len(eye.actions) == before


def test_clap_and_snap_detector_triggers_and_rejects_speech():
    rng = np.random.default_rng(7)
    t = [10.0]
    det = clap.ClapDetector(clock=lambda: t[0])

    def make_clap(amp=0.55):
        n = 960
        env = np.exp(-np.linspace(0, 4.5, n)).astype(np.float32)
        noise = rng.standard_normal(n).astype(np.float32)
        fft = np.fft.rfft(noise)
        freqs = np.fft.rfftfreq(n, 1.0 / 16000)
        fft[(freqs < 900) | (freqs > 4200)] = 0.0
        hp = np.fft.irfft(fft, n=n).astype(np.float32)
        hp = hp / (np.max(np.abs(hp)) + 1e-9) * amp * env
        return np.concatenate([np.zeros(320, np.float32), hp, np.zeros(800, np.float32)])

    def make_snap(amp=0.45):
        n = 160
        env = np.exp(-np.linspace(0, 6.0, n)).astype(np.float32)
        ts = np.arange(n, dtype=np.float32) / 16000.0
        sig = (np.sin(2 * np.pi * 3800 * ts) + 0.3 * rng.standard_normal(n)).astype(np.float32) * env
        sig = sig / (np.max(np.abs(sig)) + 1e-9) * amp
        return np.concatenate([np.zeros(320, np.float32), sig, np.zeros(640, np.float32)])

    def make_vowel(amp=0.35):
        n = 4800
        ts = np.arange(n, dtype=np.float32) / 16000.0
        return (amp * (np.sin(2 * np.pi * 160 * ts) + 0.6 * np.sin(2 * np.pi * 320 * ts))).astype(np.float32)

    assert det.feed(make_vowel()) == []
    t[0] += 1.0
    assert det.feed(make_clap()) == ["clap"]
    t[0] += 0.25
    assert det.feed(make_clap()) == ["double_clap"]
    t[0] += 1.0
    assert det.feed(make_snap()) == ["snap"]
    t[0] += 1.0
    assert det.feed(make_clap(), suppressed=True) == []


def test_unstable_partials_do_not_trigger_search_and_episode_1_is_preserved():
    assert liveclauses.extract("find me.", over=False) is None
    assert liveclauses.extract("find me.", over=True) is None
    assert liveclauses.extract("search for Captain Spock.", over=False) is None

    done_search = liveclauses.extract("search for CaptainSparklez.", over=True)
    assert done_search is not None and done_search["query"] == "CaptainSparklez"

    ep = liveclauses.extract_all("And then play his The Cube, Episode 1.", over=True, last_creator="CaptainSparklez")
    assert [c["do"] for c in ep] == ["search", "play_video"]
    assert "The Cube, Episode 1" in ep[0]["query"]
    assert "CaptainSparklez" in ep[0]["query"]
    assert ep[1]["title"] == "The Cube, Episode 1"


def test_video_picker_prefers_matching_episode_over_channel_and_failed_step_never_done():
    channel = hands.Node(None, None, "link", "CaptainSparklez 11.4M subscribers", [100, 100, 300, 40], [])
    other = hands.Node(None, None, "link", "CaptainSparklez Random Survival Ep. 9 20:10", [100, 180, 400, 40], [])
    wanted = hands.Node(None, None, "link", "Minecraft: The Cube Ep. 1 32:14 1.2M views", [100, 260, 400, 40], [])
    picked = hands._pick_video_candidate([channel, other, wanted], creator="CaptainSparklez", title="The Cube, Episode 1")
    assert picked is wanted

    goal = liveaudit.infer_goal("Go to YouTube and I want to see his most interesting video.")
    assert goal["kind"] == "watch_video"

    verdict, reason = liveaudit.evaluate(
        {"kind": "open_site", "site": "youtube"},
        {"window_title": "CaptainSparklez - YouTube", "url": "https://www.youtube.com/results?search_query=CaptainSparklez", "players": []},
        actions=[{"step": "open_url", "ok": True}, {"step": "play_video", "ok": False, "detail": "no video is playing"}],
    )
    assert verdict != "done" and "no video is playing" in reason

    wrong_title_verdict, _ = liveaudit.evaluate(
        {"kind": "watch_video", "creator": "CaptainSparklez", "title": "The Cube, Episode 1"},
        {"window_title": "Other Video - YouTube", "url": "https://www.youtube.com/watch?v=x", "players": [{"status": "Playing", "title": "Other Video", "artist": "CaptainSparklez", "url": "https://www.youtube.com/watch?v=x"}]},
    )
    assert wrong_title_verdict == "failed"


def test_zen_atspi_walks_embedded_document_even_when_chrome_only_sets_showing():
    kinds = N(
        VISIBLE="visible", SHOWING="showing", DEFUNCT="defunct", EDITABLE="editable",
        FOCUSABLE="focusable", ENABLED="enabled", SENSITIVE="sensitive", FOCUSED="focused",
        CHECKED="checked", SELECTED="selected", EXPANDED="expanded", PRESSED="pressed",
        READ_ONLY="readonly", REQUIRED="required", DEFAULT="default",
    )

    def make_acc(role, name="", showing=True, children=(), box=(10, 10, 100, 30)):
        states = {"visible", "enabled"} | ({"showing"} if showing else set())
        return N(
            get_state_set=lambda: N(contains=states.__contains__),
            get_role=lambda: role,
            get_role_name=lambda: role,
            get_name=lambda: name,
            get_child_count=lambda: len(children),
            get_child_at_index=lambda n: children[n],
            get_extents=lambda coord: N(x=box[0], y=box[1], width=box[2], height=box[3]),
            get_text_iface=lambda: None,
            get_value_iface=lambda: None,
            get_relation_set=lambda: [],
        )

    search = make_acc("combo", "Search", showing=False, box=(400, 30, 500, 32))
    video = make_acc("link", "Minecraft: The Cube Ep. 1", showing=False, box=(400, 200, 500, 40))
    doc = make_acc("document_web", "YouTube", showing=False, children=[search, video], box=(0, 0, 2000, 1200))
    panel = make_acc("panel", "", showing=False, children=[doc], box=(0, 0, 2000, 1200))
    close_btn = make_acc("button", "Close", showing=True, box=(1960, 0, 30, 20))
    embed_rel = N(get_relation_type=lambda: "embeds", get_n_targets=lambda: 1, get_target=lambda i: doc)
    frame = make_acc("frame", "YouTube - Zen Browser", showing=True, children=[close_btn, panel], box=(0, 0, 2000, 1200))
    frame.get_relation_set = lambda: [embed_rel]

    tree = hands.Tree.__new__(hands.Tree)
    fake_atspi = N(
        StateType=kinds,
        CoordType=N(SCREEN="screen", WINDOW="window"),
        RelationType=N(EMBEDS="embeds"),
        Role=N(PUSH_BUTTON="button", COMBO_BOX="combo", LINK="link", DOCUMENT_WEB="document_web", TEXT="text", VIEWPORT="viewport"),
    )
    vars(tree).update(
        Atspi=fake_atspi,
        win={"x": 1200, "y": 240, "w": 2000, "h": 1200, "scale": 1.0},
        visited=0, max_nodes=200, deadline=float("inf"), truncated=False,
        controls=[], texts=[], items=[], mode="none", app=None, hint=None,
    )
    tree._frame = lambda: frame
    tree._walk_window()
    names = [c.name for c in tree.controls]
    assert "Search" in names and "Minecraft: The Cube Ep. 1" in names


def test_click_without_visible_effect_is_detected():
    before = {"address": "0xa", "title": "YouTube", "fullscreen": False, "controls": (("link", "Ep 1", ()),), "pixels": "abc"}
    same = dict(before)
    changed_pixels = {**before, "pixels": "def"}
    changed_title = {**before, "title": "Ep 1 - YouTube"}
    assert hands.click_had_effect(before, same) is False
    assert hands.click_had_effect(before, changed_pixels) is True
    assert hands.click_had_effect(before, changed_title) is True


def test_hub_context_records_live_outcome_instead_of_no_answer():
    entry = hub_livewords.leave("live-1", "Focus browser.", "diablo", "diablo", now=100.0, outcome="done: focused zen")
    assert entry["outcome"] == "done: focused zen"
    rows = [{"id": 1, "ts": 100.0, "source": "voice", "role": "user", "text": "Focus browser.", "meta": {"section": "diablo", "persona": "diablo", "did": "done: focused zen"}}]
    found = hub_context.turns(now=110.0, limit=5, rows=rows, horizon=3600)
    line = hub_context._turn_line(found[0], full=True)
    assert "no answer is recorded yet" not in line
    assert "done: done: focused zen" in line
