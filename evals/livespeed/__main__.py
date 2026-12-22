"""How long a live session's hands take for each kind of order, from the moment the order is handed to them to the
moment they are done, with nothing on the real desktop.

    .venv-voice/bin/python -m evals.livespeed [--runs N] [--out results.json]

The real code of voice/modules/live/live.py's Eye runs every step. Only the programs it calls are replaced: hyprctl, ydotool, wtype,
playerctl and busctl answer from an invented browser window and take the time they take on the desktop box, which is
measured there and kept below. ydotool's own waits between key events are slept for real, so a slower key costs here what
it costs there. A walk of the browser's accessibility tree takes TREE_S, the median the real sessions spent before the first
key of a search, and one question to Jev takes JEV_S, its median in the session log. Any other program is refused, so
nothing can reach his screen. docs/skydive.md has the numbers before and after."""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HYPRCTL_S = 0.004
SPAWN_S = 0.001
PLAYERCTL_S = 0.0095
BUSCTL_S = 0.004
TREE_S = 0.6
JEV_S = 0.18
CLICK_S = 0.05
AUTOPLAY_S = 1.0
KEYS = {37: "k", 33: "f", 53: "slash", 164: "playpause", 28: "Return", 1: "Escape", 20: "t", 38: "l", 30: "a", 14: "BackSpace"}


class World:
    """One browser window with a video site in it, a search box, three videos and one player."""

    def __init__(self, page="watch", playing=True):
        self.cursor = [400, 900]
        self.page = page
        self.players = [{"player": "firefox.instance_1", "status": "Playing" if playing else "Paused", "artist": "Example Creator",
                         "title": "Example video one", "url": "https://www.youtube.com/watch?v=one"}] if page == "watch" else []
        self.fullscreen = False
        self.held = set()
        self.events = []
        self.lock = threading.Lock()
        self.timers = []

    def client(self):
        title = "Example video one - YouTube" if self.page == "watch" else "Example creator - YouTube"
        return {"address": "0xa", "mapped": True, "class": "zen", "initialClass": "zen", "title": f"{title} \u2014 Zen Browser", "pid": 4242,
                "at": [0, 0], "size": [1920, 1080], "monitor": 0, "workspace": {"id": 1, "name": "1"}, "floating": False,
                "fullscreen": 2 if self.fullscreen else 0, "fullscreenClient": 2 if self.fullscreen else 0, "focusHistoryID": 0}

    def hypr(self, what):
        if what == "activewindow":
            return self.client()
        if what == "clients":
            return [self.client()]
        if what == "monitors":
            return [{"id": 0, "name": "DP-1", "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.0, "transform": 0, "focused": True,
                     "activeWorkspace": {"id": 1, "name": "1"}, "specialWorkspace": {"id": 0, "name": ""}}]
        if what == "activeworkspace":
            return {"id": 1, "name": "1"}
        if what == "cursorpos":
            return {"x": self.cursor[0], "y": self.cursor[1]}
        if what == "locked":
            return {"locked": False}
        return None

    def key(self, code, down):
        if down:
            self.held.add(code)
            name = KEYS.get(code, str(code))
            mods = sorted(KEYS.get(c, str(c)) for c in self.held if c != code)
            self.events.append(("key", "+".join([*mods, name]), time.monotonic()))
            if code in (37, 164) and not ({29, 125, 56} & self.held) and self.players:
                player = self.players[0]
                player["status"] = "Paused" if player["status"] == "Playing" else "Playing"
            if code == 33 and not self.held - {33} and self.page == "watch":
                self.fullscreen = not self.fullscreen
        else:
            self.held.discard(code)

    def click(self):
        self.events.append(("click", tuple(self.cursor), time.monotonic()))
        if self.page == "results" and self.cursor[1] > 300:
            def play():
                self.page = "watch"
                self.players = [{"player": "firefox.instance_1", "status": "Playing", "artist": "Example Creator", "title": "Example video two",
                                 "url": "https://www.youtube.com/watch?v=two"}]
            timer = threading.Timer(AUTOPLAY_S, play)
            timer.start()
            self.timers.append(timer)

    def run(self, cmd, **_):
        cmd = [str(c) for c in cmd]
        name = os.path.basename(cmd[0])
        out, code = "", 0
        if name == "hyprctl":
            time.sleep(HYPRCTL_S)
            out = json.dumps(self.hypr(cmd[-1]))
        elif name == "busctl":
            time.sleep(BUSCTL_S)
            out = "b true"
        elif name == "playerctl":
            time.sleep(PLAYERCTL_S)
            out = "\n".join("|".join((p["player"], p["status"], p["artist"], p["title"], p["url"])) for p in self.players)
        elif name == "ydotool":
            time.sleep(SPAWN_S)
            self.ydotool(cmd[1:])
        elif name == "wtype":
            time.sleep(SPAWN_S)
            self.events.append(("wtype", " ".join(cmd[1:]), time.monotonic()))
        else:
            raise RuntimeError(f"the bench refuses to run {name}")
        return subprocess.CompletedProcess(cmd, code, out, "")

    def ydotool(self, args):
        verb, rest = args[0], args[1:]
        if verb == "mousemove":
            if "--wheel" in rest:
                return
            dx, dy = int(rest[rest.index("-x") + 1]), int(rest[rest.index("-y") + 1])
            self.cursor = [self.cursor[0] + dx, self.cursor[1] + dy]
        elif verb == "click":
            time.sleep(CLICK_S)
            self.click()
        elif verb == "key":
            delay = int(rest[rest.index("-d") + 1]) / 1000 if "-d" in rest else 0.012
            for part in (p for p in rest if ":" in p):
                code, down = part.split(":")
                self.key(int(code), down == "1")
                time.sleep(delay)
        elif verb == "type":
            text = rest[-1]
            time.sleep(len(text) * 0.04)
            self.events.append(("type", text, time.monotonic()))


class FakeNode:
    def __init__(self, kind, name, box, states=()):
        self.kind, self.name, self.box, self.states, self.acc, self.role = kind, name, box, list(states), None, kind
        self.value = self.text = self.id = None


def fake_controls(world):
    controls = [FakeNode("field", "Search", [700, 20, 500, 40])]
    if world.page == "results":
        return controls + [FakeNode("link", f"Example video {name} by Example Creator 3 days ago 12:0{n}", [300, 300 + n * 180, 600, 120])
                           for n, name in enumerate(("two", "three", "four"))]
    playing = world.players and world.players[0]["status"] == "Playing"
    return controls + [FakeNode("button", "Pause (k)" if playing else "Play (k)", [40, 980, 40, 40]),
                       FakeNode("button", "Full screen (f)", [1840, 980, 40, 40])]


def fake_tree(world):
    class Tree:
        def __init__(self, client, monitors, max_nodes=0, seconds=0.0):
            time.sleep(TREE_S)
            self.client, self.monitors = client, monitors
            self.controls = fake_controls(world)
            self.texts, self.items, self.truncated, self.hint = [], [], False, None
    return Tree


ORDERS = [
    ("search", "results", True, {"do": "search", "query": "example creator"}),
    ("open a site in a new tab", "results", True, {"do": "open_url", "url": "https://example.com", "new_tab": True}),
    ("go to a site's home", "results", True, {"do": "open_url", "url": "https://www.youtube.com", "new_tab": False}),
    ("pause", "watch", True, {"do": "key_cmd", "cmd": "pause"}),
    ("resume", "watch", False, {"do": "key_cmd", "cmd": "resume"}),
    ("play a video", "results", False, {"do": "play_video", "creator": "Example Creator"}),
    ("fullscreen the video", "watch", True, {"do": "fullscreen", "target": "auto"}),
    ("next tab", "watch", True, {"do": "key_cmd", "cmd": "next tab"}),
]


def bench(runs):
    os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="livespeed-")
    os.environ.pop("DIABLO_JEV_URL", None)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from voice import clean, hands, liveaudit, shortcuts, speakers
    from voice.modules.live import live

    real_run, real_popen = subprocess.run, subprocess.Popen
    out = {}
    try:
        subprocess.Popen = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the bench refuses to start a process"))
        clean.let_through = lambda seconds=1.5: None
        speakers.drop_pause = lambda player=None: None

        def asked_jev(action, options, info, timeout=1.0):
            time.sleep(JEV_S)
            return "keyboard"
        shortcuts.jev_choose = asked_jev
        eye = live.Eye()
        for (name, page, playing, clause), looked in ((order, looked) for order in ORDERS for looked in (False, True)):
            times, events, oks = [], [], []
            for _ in range(runs):
                world = World(page, playing)
                subprocess.run = world.run
                hands.Tree = fake_tree(world)
                if looked:
                    seen = hands.Tree.__new__(hands.Tree)
                    seen.client, seen.monitors, seen.texts, seen.items = world.client(), [], [], []
                    seen.controls = fake_controls(world)
                    eye.seen = (seen, time.monotonic())
                at = time.monotonic()
                done = eye._clause(dict(clause), lambda: True)
                times.append(round((time.monotonic() - at) * 1000))
                oks.append(bool(done.get("ok")))
                events.append(len([e for e in world.events if e[0] != "wtype" or "-k" in e[1] or "-M" in e[1]]) + sum(1 for e in world.events if e[0] == "wtype"))
                for timer in world.timers:
                    timer.cancel()
            out[name + (", just looked" if looked else "")] = {"median_ms": statistics.median(times), "max_ms": max(times), "ok": sum(oks), "runs": runs, "inputs": statistics.median(events)}
    finally:
        subprocess.run, subprocess.Popen = real_run, real_popen
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m evals.livespeed")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    got = bench(args.runs)
    width = max(len(k) for k in got)
    for name, row in got.items():
        print(f"{name:<{width}}  {row['median_ms']:>6} ms  max {row['max_ms']:>6}  inputs {row['inputs']:>4}  ok {row['ok']}/{row['runs']}")
    if args.out:
        Path(args.out).write_text(json.dumps(got, indent=1))


if __name__ == "__main__":
    main()
