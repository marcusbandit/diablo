"""Every act of a voice command, held to the programs it runs: the command lines, their order, timeouts, the
waits between them and what is said when one fails (tests/golden/desk-acts.json, tests/deskrig.py)."""

import pytest

from tests.deskrig import EDITOR, MUSIC, Rig, held
from voice import apps, commands, desktop, hands, speakers

ENTRY = "[Desktop Entry]\nType=Application\nName={}\nExec={}\n"
FAULTS = {
    "all well": {},
    "no compositor": {"hyprctl": "fails"},
    "no hyprctl": {"hyprctl": "missing"},
    "no input": {"ydotool": "missing", "wtype": "missing"},
    "input fails": {"ydotool": "fails", "wtype": "fails"},
    "input hangs": {"ydotool": "hangs", "wtype": "hangs"},
    "no players": {"playerctl": "missing"},
    "no mixer": {"wpctl": "fails"},
    "nothing at all": {name: "missing" for name in ("hyprctl", "ydotool", "wtype", "playerctl", "wpctl", "wl-copy", "wl-paste",
                                                    "xdg-open", "busctl")},
}
ACTS = {
    "close here": {"action": "close_window", "window": "0xa1", "name": "the editor"},
    "close elsewhere": {"action": "close_window", "window": "0xd4", "name": "the terminal"},
    "close a bad address": {"action": "close_window", "window": "0xa1; ls"},
    "focus": {"action": "focus_window", "window": "0xb2", "name": "Firefox"},
    "focus a gone window": {"action": "focus_window", "window": "0xff", "name": "Ghost"},
    "stage": {"action": "stage_window", "window": "0xa1", "name": "the editor"},
    "open a thread": {"action": "open_thread", "link": "t3code://threads/here/abc", "name": "Fix the door"},
    "open a bad link": {"action": "open_thread", "link": "https://example.com"},
    "workspace": {"action": "workspace", "workspace": 3},
    "workspace out of range": {"action": "workspace", "workspace": 12},
    "move to workspace": {"action": "move_to_workspace", "workspace": 5},
    "fullscreen the window": {"action": "fullscreen", "target": "window"},
    "seek": {"action": "seek_forward"},
    "play": {"action": "play"},
    "pause": {"action": "pause"},
    "play the named player": {"action": "play", "player": "firefox.instance_1_7"},
    "pause the named player": {"action": "pause", "player": "spotify"},
    "next": {"action": "next"},
    "previous": {"action": "previous", "player": "spotify"},
    "volume up": {"action": "volume_up"},
    "volume down": {"action": "volume_down"},
    "volume to 35": {"action": "volume_set", "level": 35},
    "mute": {"action": "mute"},
    "unmute": {"action": "unmute"},
    "reopen": {"action": "reopen_window"},
    "undo with nothing done": {"action": "undo"},
    "again with nothing done": {"action": "again"},
    "copy": {"action": "copy"},
    "scroll": {"action": "scroll_down"},
    "double click": {"action": "double_click"},
    "unknown": {"action": "dance"},
}


@pytest.fixture
def rig(monkeypatch, tmp_path):
    folder = tmp_path / "applications"
    folder.mkdir()
    for name in ("Kitty", "Spotify", "Editor"):
        (folder / f"{name.lower()}.desktop").write_text(ENTRY.format(name, name.lower()))
    monkeypatch.setattr(apps, "APP_DIRS", [folder])
    monkeypatch.setattr(apps, "_CACHE", {"stamp": None, "apps": []})
    monkeypatch.setattr(commands, "HISTORY", commands.collections.deque(maxlen=30))
    monkeypatch.setattr(commands, "HISTORY_FILE", tmp_path / "history.json")
    for module in (commands, desktop):
        monkeypatch.setattr(module, "TERMINALS", tmp_path / "terminal-classes", raising=False)
    monkeypatch.setattr(hands, "_atspi", lambda: None)
    monkeypatch.setattr(speakers, "HELD_FILE", tmp_path / "held.json")
    return Rig(monkeypatch, tmp_path)


def story(rig, call):
    gave = call()
    return {"gave": list(gave) if isinstance(gave, tuple) else gave, "ran": rig.ran()}


def remembered():
    return [{k: v for k, v in entry.items() if k != "at"} for entry in commands.HISTORY]


@pytest.mark.parametrize("fault", FAULTS)
def test_an_act_runs_what_it_always_ran(rig, fault):
    found = {}
    for name, act in ACTS.items():
        rig.reset()
        commands.HISTORY.clear()
        rig.faults = FAULTS[fault]
        found[name] = {**story(rig, lambda: commands.run(dict(act))), "kept": remembered()}
    held(f"desk-acts-{fault.replace(' ', '-')}.json", found)


def test_other_desks(rig):
    found = {}

    def on(name, act, stubborn=False, faults=(), **desk):
        rig.reset(**desk)
        commands.HISTORY.clear()
        rig.stubborn, rig.faults = stubborn, dict(faults)
        found[name] = story(rig, lambda: commands.run(act))

    on("a window that asks to save", {"action": "close_window", "window": "0xa1", "name": "the editor"}, stubborn=True)
    on("the sound is at the top", {"action": "volume_up"}, volume=1.0)
    on("already muted", {"action": "mute"}, muted=True)
    on("nothing plays", {"action": "play"}, players={})
    on("nothing to skip", {"action": "next"}, players={})
    on("already paused", {"action": "pause"}, players={"spotify": "Paused"})
    on("no window has focus", {"action": "copy"}, active="", windows=[MUSIC])
    on("the link will not open", ACTS["open a thread"], faults={"xdg-open": "missing"})
    held("desk-acts-other.json", found)


def test_walking_things_back(rig):
    found = {}
    for name in ("close elsewhere", "focus", "stage", "workspace", "move to workspace", "pause", "volume up", "mute", "copy", "volume to 35",
                 "scroll"):
        rig.reset()
        commands.HISTORY.clear()
        commands.run(dict(ACTS[name]))
        rig.log.clear()
        found[f"undo {name}"] = story(rig, commands.undo_last)
    for name in ("volume up", "copy"):
        rig.reset()
        commands.HISTORY.clear()
        commands.run(dict(ACTS[name]))
        rig.log.clear()
        found[f"again {name}"] = story(rig, commands.again)
    rig.reset()
    commands.HISTORY.clear()
    commands.remember("type", "typed something")
    found["undo typing"] = story(rig, commands.undo_last)
    held("desk-acts-undo.json", found)


def test_typing_and_tabs(rig):
    found = {}

    def on(name, call, faults=(), clipboard=("text/plain", b"before"), **desk):
        rig.reset(**desk)
        commands.HISTORY.clear()
        rig.clipboard, rig.faults = clipboard, dict(faults)
        found[name] = {**story(rig, call), "kept": remembered()}

    def write():
        return commands.type_text("Dear Sam, it is green.")

    on("type", write)
    on("type nothing", lambda: commands.type_text(""))
    on("type in a terminal", write, active="0xd4")
    on("an empty clipboard", write, clipboard=None)
    on("a picture on the clipboard", write, clipboard=("image/png", b"\x89PNG"))
    on("no window list", write, {"hyprctl": "fails"})
    on("no clipboard to write to", write, {"wl-copy": "missing"})
    on("the clipboard hangs", write, {"wl-copy": "hangs"})
    on("a clipboard that cannot be read", write, {"wl-paste": "missing"})
    on("the first keys fail", write, {"wtype": "missing"})
    on("no keys at all", write, {"wtype": "missing", "ydotool": "fails"})
    on("a tab", lambda: commands.browser_tab("mail"))
    on("a tab, no browser", lambda: commands.browser_tab("mail"), windows=[EDITOR])
    on("a tab, no compositor", lambda: commands.browser_tab("mail"), {"hyprctl": "missing"})
    on("a tab, no keys", lambda: commands.browser_tab("mail"), {"ydotool": "missing"})
    on("the volume, no keys", lambda: commands.set_volume(80), {"ydotool": "missing"})
    on("reopen an app that is up", lambda: commands.reopen({"class": "Spotify", "initial": "", "title": "", "cmd": []}))
    on("reopen an app that is gone", lambda: commands.reopen({"class": "org.example.Editor", "initial": "", "title": "", "cmd": []}),
       windows=[MUSIC], active="0xc3")
    on("reopen, no keys", lambda: commands.reopen({"class": "kitty", "initial": "", "title": "", "cmd": []}),
       {"ydotool": "missing", "wtype": "missing"}, windows=[MUSIC], active="0xc3")
    held("desk-acts-typing.json", found)


def test_the_state_reads(rig):
    found = {}
    for name, faults in FAULTS.items():
        rig.reset()
        rig.faults = faults
        found[name] = story(rig, commands.desktop_state)
    held("desk-state.json", found)
