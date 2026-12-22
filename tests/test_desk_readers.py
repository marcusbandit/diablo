"""What the readers of the desk give back for a few invented desks: the state a voice line carries, the
notes of a turn and the probe the hub reads over ssh. hyprctl, playerctl and pw-dump are stand-ins on the PATH
that answer from files, so what is held here is everything between the programs and the answer."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from voice import commands, quiet, speakers, surroundings

ROOT = Path(__file__).resolve().parent.parent

HYPRCTL = """
name = next(a for a in sys.argv[1:] if a in ("activewindow", "clients", "monitors", "cursorpos", "locked"))
found = desk.get(name)
if found is None:
    print("Couldn't connect to the compositor")
    sys.exit(3)
print(json.dumps(found, indent=4) if "-j" in sys.argv else found)
"""
PLAYERCTL = """
args = sys.argv[1:]
wants = args[args.index("--format" if "--format" in args else "-f") + 1]
rows = [p for p in desk.get("players") or [] if "metadata" not in args or not p.get("bare")]
if not rows:
    print("No players found", file=sys.stderr)
    sys.exit(1)
for p in rows:
    print(wants.replace("{{playerInstance}}", p["instance"]).replace("{{playerName}}", p["instance"].split(".")[0])
          .replace("{{status}}", p["status"]))
"""
PW_DUMP = """
print(json.dumps(desk.get("streams") or []))
"""

EDITOR = {"address": "0xa1", "class": "editor", "title": "notes.md  -  Editor", "mapped": True, "hidden": False,
          "workspace": {"id": 1, "name": "1"}, "fullscreen": 0}
BROWSER = {"address": "0xb2", "class": "firefox", "title": "Ten cats in a box - YouTube", "mapped": True, "hidden": False,
           "workspace": {"id": 2, "name": "2"}, "fullscreen": 0}
TABBED = {"address": "0xc3", "class": "kitty", "title": "shell", "mapped": True, "hidden": True,
          "workspace": {"id": 1, "name": "1"}, "fullscreen": 0}
GHOST = {"address": "0xd4", "class": "ghost", "title": "", "mapped": False, "hidden": False,
         "workspace": {"id": 1, "name": "1"}, "fullscreen": 0}
CHAT = {"address": "0xe5", "class": "", "initialClass": "chat", "title": "x" * 130, "workspace": {"id": 7, "name": "seven"}}
SCREENS = [{"name": "DP-1", "focused": True, "activeWorkspace": {"id": 1, "name": "1"}},
           {"name": "DP-2", "focused": False, "activeWorkspace": {"id": 2, "name": "2"}}]
MUSIC = {"info": {"state": "running", "props": {"media.class": "Stream/Output/Audio", "application.name": "Spotify"}}}

DESKS = {
    "working": {
        "activewindow": EDITOR, "clients": [BROWSER, EDITOR, TABBED, GHOST, CHAT], "monitors": SCREENS,
        "cursorpos": "120, 340", "locked": {"locked": False}, "streams": [MUSIC],
        "players": [{"instance": "spotify", "status": "Playing"},
                    {"instance": "firefox.instance_1_7", "status": "Paused"},
                    {"instance": "mpv", "status": "Playing"},
                    {"instance": "radio", "status": "Playing", "bare": True}],
    },
    "fullscreen": {
        "activewindow": {**BROWSER, "fullscreen": 2}, "clients": [EDITOR, {**BROWSER, "fullscreen": 2}], "monitors": SCREENS,
        "cursorpos": "5, 5", "locked": {"locked": False},
        "players": [{"instance": "firefox.instance_1_7", "status": "Paused"}],
    },
    "maximised": {
        "activewindow": {**EDITOR, "fullscreen": 1}, "clients": [{**EDITOR, "fullscreen": 1}], "monitors": SCREENS[:1],
        "cursorpos": "5, 5", "locked": {"locked": False},
    },
    "locked": {
        "activewindow": {}, "clients": [EDITOR], "monitors": SCREENS[:1], "cursorpos": "0, 0", "locked": {"locked": True},
        "players": [{"instance": "spotify", "status": "Stopped"}],
    },
    "idle": {"activewindow": {}, "clients": [], "monitors": SCREENS, "cursorpos": "9, 9", "locked": {"locked": False}},
    "no compositor": {"players": [{"instance": "spotify", "status": "Playing"}]},
}

STATES = {
    "working": {
        "windows": [{"address": "0xa1", "class": "editor", "title": "notes.md - Editor", "workspace": 1, "focused": True},
                    {"address": "0xb2", "class": "firefox", "title": "Ten cats in a box - YouTube", "workspace": 2, "focused": False},
                    {"address": "0xe5", "class": "chat", "title": "x" * 80, "workspace": 7, "focused": False}],
        "players": ["spotify", "firefox.instance_1_7", "mpv", "radio"],
        "status": {"spotify": "playing", "firefox.instance_1_7": "paused", "mpv": "playing", "radio": "playing"},
    },
    "fullscreen": {
        "windows": [{"address": "0xb2", "class": "firefox", "title": "Ten cats in a box - YouTube", "workspace": 2, "focused": True},
                    {"address": "0xa1", "class": "editor", "title": "notes.md - Editor", "workspace": 1, "focused": False}],
        "players": ["firefox.instance_1_7"],
        "status": {"firefox.instance_1_7": "paused"},
    },
    "maximised": {
        "windows": [{"address": "0xa1", "class": "editor", "title": "notes.md - Editor", "workspace": 1, "focused": True}],
        "players": [],
        "status": {},
    },
    "locked": {
        "windows": [{"address": "0xa1", "class": "editor", "title": "notes.md - Editor", "workspace": 1, "focused": False}],
        "players": ["spotify"],
        "status": {"spotify": "stopped"},
    },
    "idle": {
        "windows": [],
        "players": [],
        "status": {},
    },
    "no compositor": {
        "windows": [],
        "players": ["spotify"],
        "status": {"spotify": "playing"},
    },
}

NOTES = {
    "working": ["Focused window: editor: notes.md - Editor (workspace 1)", "Also on screen: firefox: Ten cats in a box - YouTube"],
    "fullscreen": ["Focused window: firefox: Ten cats in a box - YouTube (workspace 2)", "Also on screen: editor: notes.md - Editor"],
    "maximised": ["Focused window: editor: notes.md - Editor (workspace 1)"],
    "locked": ["Also on screen: editor: notes.md - Editor"],
    "idle": [],
    "no compositor": [],
}

PROBES = {
    "working":
        '{"cursor": "120, 340", "window": "0xa1 editor", "fullscreen": false, "title": "notes.md - Editor", "visible": [{"class": "firefox", "title": "Ten cats in a box - YouTube"}, {"class": "editor", "title": "notes.md - Editor"}, {"class": "kitty", "title": "shell"}], '
        '"sound": ["Spotify", "mpv"], "call": null, "dictating": false, "ears": "asleep"}',
    "fullscreen":
        '{"cursor": "5, 5", "window": "0xb2 firefox", "fullscreen": true, "title": "Ten cats in a box - YouTube", "visible": [{"class": "editor", "title": "notes.md - Editor"}, {"class": "firefox", "title": "Ten cats in a box - YouTube"}], '
        '"sound": [], "call": null, "dictating": false, "ears": "asleep"}',
    "maximised":
        '{"cursor": "5, 5", "window": "0xa1 editor", "fullscreen": false, "title": "notes.md - Editor", "visible": [{"class": "editor", "title": "notes.md - Editor"}], '
        '"sound": [], "call": null, "dictating": false, "ears": "asleep"}',
    "locked":
        '{"cursor": "0, 0", "window": "", "fullscreen": false, "title": "", "visible": [{"class": "editor", "title": "notes.md - Editor"}], '
        '"sound": [], "call": null, "dictating": false, "ears": "asleep"}',
    "idle":
        '{"cursor": "9, 9", "window": "", "fullscreen": false, "title": "", "visible": [], '
        '"sound": [], "call": null, "dictating": false, "ears": "asleep"}',
    "no compositor":
        '{"cursor": null, "window": null, "fullscreen": null, "title": null, "visible": null, '
        '"sound": ["spotify"], "call": null, "dictating": false, "ears": "asleep"}',
}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """Puts one of DESKS behind the stand-in programs."""
    folder, state = tmp_path / "bin", tmp_path / "desk.json"
    folder.mkdir()
    for name, body in (("hyprctl", HYPRCTL), ("playerctl", PLAYERCTL), ("pw-dump", PW_DUMP)):
        program = folder / name
        program.write_text(f"#!{sys.executable}\nimport json, sys\ndesk = json.load(open({str(state)!r}))\n{body}")
        program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    monkeypatch.setattr(speakers._shared, "ops", [], raising=False)
    monkeypatch.setattr(quiet, "dictating", lambda: False)
    monkeypatch.setattr(quiet, "ears", lambda: "asleep")
    return lambda name: state.write_text(json.dumps(DESKS[name]))


@pytest.mark.parametrize("name", DESKS)
def test_the_state_a_voice_line_carries(desk, name):
    desk(name)
    assert json.dumps(commands.desktop_state()) == json.dumps(STATES[name])


@pytest.mark.parametrize("name", DESKS)
def test_the_notes_of_a_turn(desk, name):
    desk(name)
    assert surroundings.lines() == NOTES[name]


@pytest.mark.parametrize("name", DESKS)
def test_the_look_at_the_wake(desk, name, monkeypatch):
    shots = []
    monkeypatch.setattr(surroundings, "screenshot", lambda monitors=None: shots.append(monitors) or b"jpeg")
    desk(name)
    seen = surroundings.Snapshot()
    assert seen.get() == (NOTES[name], b"jpeg")
    assert seen.desktop == STATES[name]
    assert shots == [DESKS[name].get("monitors") or []]


@pytest.mark.parametrize("name", DESKS)
def test_the_line_the_probe_prints(desk, name, capsys):
    desk(name)
    assert quiet.main(["probe"]) == 0
    assert capsys.readouterr().out == PROBES[name] + "\n"


def test_the_probe_as_the_hub_runs_it(desk):
    desk("working")
    done = subprocess.run([sys.executable, "-m", "voice.quiet", "probe"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0
    lines = done.stdout.splitlines()
    assert len(lines) == 1
    found, held = json.loads(lines[0]), json.loads(PROBES["working"])
    assert list(found) == list(held)
    for part in ("dictating", "ears"):
        found.pop(part), held.pop(part)
    assert found == held
