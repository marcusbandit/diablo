"""A box without a desktop: on the null platform every module of voice/ still imports, a command says it cannot be
done instead of raising, and no program is started."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from tests.deskrig import Rig
from tests.test_desk_acts import ACTS
from voice import act, apps, chime, commands, duck, ears, hands, ownsound, quiet, reflex, snapshot, speakers, surroundings, tour, tts
from voice.modules.live import live
from voice import platform as plat
from voice.platform import null

ROOT = Path(__file__).resolve().parent.parent

IMPORT_ALL = """
import importlib, pathlib
for path in sorted(pathlib.Path("voice").rglob("*.py")):
    name = ".".join(path.with_suffix("").parts).removesuffix(".__init__")
    if name.endswith("__main__"):
        continue
    try:
        importlib.import_module(name)
    except ModuleNotFoundError as error:
        if error.name.split(".")[0] in ("voice", "hub"):
            raise
"""


@pytest.fixture
def bare(monkeypatch, tmp_path):
    adapter = null.NullPlatform()
    monkeypatch.setattr(plat, "standing", lambda: adapter)
    monkeypatch.setattr(snapshot, "standing", lambda: adapter)
    monkeypatch.setattr(commands, "HISTORY", commands.collections.deque(maxlen=30))
    monkeypatch.setattr(commands, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(commands, "VERIFY_WAIT_S", 0)
    return Rig(monkeypatch, tmp_path)


def test_every_module_imports(tmp_path):
    config = tmp_path / ".config" / "diablo"
    config.mkdir(parents=True)
    (config / "config.toml").write_text('platform = "null"\n')
    env = {**os.environ, "HOME": str(tmp_path), "PATH": str(tmp_path), "DIABLO_HUB_URL": "http://hub.example:1"}
    done = subprocess.run([sys.executable, "-c", IMPORT_ALL], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


@pytest.mark.parametrize("name", ACTS)
def test_an_act_says_it_cannot(bare, name):
    ok, why = commands.run(dict(ACTS[name]))
    assert ok is False and why
    assert bare.log == []


def test_the_other_ways_in_say_so_too(bare):
    for call in (lambda: commands.type_text("hello"), lambda: commands.press("ctrl+l"), lambda: commands.browser_tab("mail"),
                 lambda: commands.set_volume(30), lambda: commands.undo_last(), lambda: commands._focus("0x1"),
                 lambda: commands.reopen({"class": "editor"})):
        ok, why = call()
        assert ok is False and why
    assert commands.desktop_state() == {"windows": [], "players": [], "status": {}}
    assert bare.log == []


def test_the_sound_of_a_box_without_a_mixer(bare, monkeypatch, tmp_path):
    monkeypatch.setattr(speakers, "HELD_FILE", tmp_path / "held.json")
    monkeypatch.setattr(speakers, "PAUSE_DROP_FILE", tmp_path / "dropped.json")
    monkeypatch.setattr(chime, "path", lambda name: tmp_path / f"{name}.wav")
    ducker = duck.Ducker(config_file=tmp_path / "duck.json", state_file=tmp_path / "ducked.json")
    ducker.started = True
    ducker.recover()
    ducker.active = True
    ducker._tick()
    ducker.dim([{"stream": 7, "from": [65536], "to": [30000]}])
    assert ducker.held == {} and ducker.calls() == set() and ducker.claim() == set()
    ducker.stop()
    assert speakers.gvoice_media() is None
    with speakers.Hold(mode="pause", gap=0, holder=speakers.SoundHold(gap=0)) as hold:
        assert hold.paused == []
    speakers.Hold.recover()
    monkeypatch.setattr(speakers.Speakers, "_watch", lambda self: None)
    tap = speakers.Speakers(detect=False)
    assert (tap.sink, tap.proc) == ("", None)
    tap.close()
    monkeypatch.setattr(ownsound, "GATE", ownsound.OwnSound())
    assert chime.play("ok", wait=True) is None
    assert not ownsound.GATE.busy()
    speaker = tts.Speaker({}, None, output=None)
    assert speaker._play_spawned(b"RIFF", False, 1.5) == ("done", 0.0, 1.5)
    with pytest.raises(SystemExit):
        act.record("/takes/one.wav")
    assert quiet.sound(snapshot.take().platform.mixer.nodes()) is None
    assert bare.log == []


def test_a_look_at_a_box_nobody_can_see(bare, monkeypatch, tmp_path):
    screens = [{"name": "DP-1", "focused": True, "x": 0, "y": 0, "width": 800, "height": 600, "scale": 1.0}]
    window = {"address": "0xa1", "class": "editor", "title": "notes.md", "at": [0, 0], "size": [400, 300], "workspace": {"id": 1}, "monitor": 0}
    assert surroundings.screenshot() is None and surroundings.screenshot(screens) is None
    monkeypatch.setattr(hands, "resolve", lambda target: (window, screens))
    assert tour.heading_target() is None
    with pytest.raises((reflex.HandBack, hands.HandsError)):
        reflex.grab((0, 0, 10, 10))
    with pytest.raises((reflex.HandBack, hands.HandsError)):
        reflex.Tesseract().read(np.zeros((4, 4, 3), np.uint8))
    with pytest.raises(reflex.HandBack):
        reflex.Reflex("front").tree()
    listing = live.Listing(tmp_path / "listing")
    listing.on()
    listing.off()
    assert not listing.path.exists() and bare.log == []


def test_nothing_opens_and_no_note_shows(bare, monkeypatch, tmp_path):
    monkeypatch.setattr(ears, "STATE_DIR", tmp_path)
    monkeypatch.setattr(ears, "NOTIFIED", tmp_path / "notified")
    monkeypatch.setattr(apps, "find_app", lambda query: {"name": "Painter"})
    ears.notify_untrained()
    for skill, args in ((apps.open_app, {"name": "Painter"}), (apps.open_url, {"url": "example.org"}), (apps.web_search, {"query": "pandas"}),
                        (apps.notify, {"title": "Tea"})):
        ok, why = skill(args, {})
        assert ok is False and "not supported" in why
    monkeypatch.setattr(quiet, "spotify_running", lambda: False)
    monkeypatch.setattr(quiet, "players", dict)
    assert quiet.play()["ok"] is False
    monkeypatch.setattr(hands, "locked", lambda: False)
    eye = SimpleNamespace(fresh=lambda: None)
    for clause in ({"do": "open_app", "target": "Painter"}, {"do": "open_url", "url": "https://example.org"}, {"do": "workspace", "workspace": 3}):
        out = live.Eye._clause(eye, clause, lambda: True)
        assert out["ok"] is False and "not supported" in out["why"]
    assert bare.log == []
