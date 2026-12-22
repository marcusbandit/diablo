"""An invented desk for the characterisation tests of the desktop side: windows, a pointer, players and sound that
answer the programs voice/ runs. Nothing is run: subprocess is replaced, every command line is written down with its
timeout, what it was fed and whether it got the session's environment, and the clock is a fake one.

The files in tests/golden hold what ran. A change that is meant to change them writes them again:

    DIABLO_GOLDEN=write python -m pytest tests/test_desk_acts.py
"""

import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

GOLDEN = Path(__file__).resolve().parent / "golden"

EDITOR = {"address": "0xa1", "class": "editor", "title": "notes.md", "mapped": True, "at": [0, 0], "size": [1000, 1000],
          "workspace": {"id": 1, "name": "1"}, "monitor": 0, "focusHistoryID": 0, "fullscreen": 0, "fullscreenClient": 0}
BROWSER = {**EDITOR, "address": "0xb2", "class": "firefox", "title": "Ten cats in a box - YouTube", "at": [1000, 0], "size": [2000, 1000],
           "focusHistoryID": 1}
MUSIC = {**EDITOR, "address": "0xc3", "class": "Spotify", "title": "Spotify", "workspace": {"id": 3, "name": "3"}, "focusHistoryID": 2}
TERMINAL = {**EDITOR, "address": "0xd4", "class": "kitty", "title": "shell", "workspace": {"id": 4, "name": "4"}, "focusHistoryID": 3}

SUPER, SHIFT, CTRL = "125", "42", "29"


class Proc:
    """What Popen gives back: a program that runs until it is told to stop."""

    def __init__(self, rig, argv):
        self.rig, self.args, self.pid, self.returncode, self.stdout = rig, argv, 4242, None, None

    def communicate(self, data=None, timeout=None):
        self.rig.log.append(f"  fed {data!r} timeout={timeout}")
        self.returncode = 0
        return b"", b""

    def wait(self, timeout=None):
        self.rig.log.append(f"  waited for timeout={timeout}")
        self.returncode = 0
        return 0

    def poll(self):
        return self.returncode

    def terminate(self):
        self.rig.log.append("  terminated")
        self.returncode = -15

    kill = terminate


class Rig:
    def __init__(self, monkeypatch, tmp_path):
        self.log, self.now = [], 1000.0
        self.faults, self.stubborn, self.answers = {}, False, {}
        self.reset()
        (tmp_path / "hypr" / "live").mkdir(parents=True, exist_ok=True)
        (tmp_path / "hypr" / "live" / ".socket.sock").touch()
        (tmp_path / "wayland-7").touch()
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
        for name in ("WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "YDOTOOL_SOCKET"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(subprocess, "run", self.run)
        monkeypatch.setattr(subprocess, "Popen", self.popen)
        monkeypatch.setattr(time, "sleep", self.sleep)
        monkeypatch.setattr(time, "monotonic", self.monotonic)

    def reset(self, active="0xa1", windows=(EDITOR, BROWSER, MUSIC, TERMINAL), players=None, volume=0.5, muted=False):
        self.windows = [json.loads(json.dumps(w)) for w in windows]
        self.active = active
        self.workspace = next((w["workspace"]["id"] for w in self.windows if w["address"] == active), 1)
        self.cursor = [500, 500]
        self.players = {"spotify": "Playing", "firefox.instance_1_7": "Paused"} if players is None else dict(players)
        self.volume, self.muted = volume, muted
        self.clipboard = ("text/plain", b"before")
        self.log.clear()

    # ---- the clock

    def sleep(self, seconds):
        self.log.append(f"sleep {seconds:g}")
        self.now += seconds

    def monotonic(self):
        self.now += 0.001
        return self.now

    # ---- the programs

    def note(self, how, argv, kwargs):
        line = f"{how} {shlex.join(str(a) for a in argv)}"
        env = kwargs.get("env")
        if env is not None:
            given = [name for name in ("WAYLAND_DISPLAY", "YDOTOOL_SOCKET", "PIPEWIRE_PROPS") if env.get(name) != os.environ.get(name)]
            line += f" env={'+'.join(given) or 'own'}"
        if kwargs.get("timeout") is not None:
            line += f" timeout={kwargs['timeout']:g}"
        if kwargs.get("input") is not None:
            line += f" input={kwargs['input']!r}"
        if how == "start" and kwargs.get("start_new_session"):
            line += " detached"
        self.log.append(line)

    def fault(self, argv, timeout=None):
        """missing, hangs or fails for a program, by its name or by its name and first words."""
        found = next((self.faults[k] for k in (" ".join(argv[:2]), argv[0]) if k in self.faults), None)
        if found == "missing":
            raise FileNotFoundError(2, "No such file or directory", argv[0])
        if found == "hangs":
            raise subprocess.TimeoutExpired(argv, timeout or 0)
        return found == "fails"

    def run(self, argv, **kwargs):
        argv = [str(a) for a in argv]
        self.note("run", argv, kwargs)
        failed = self.fault(argv, kwargs.get("timeout"))
        code, out = (1, "") if failed else self.answer(argv, kwargs)
        err = f"{argv[0]} said no" if code else ""
        if kwargs.get("check") and code:
            raise subprocess.CalledProcessError(code, argv)
        if not kwargs.get("text"):
            out, err = out if isinstance(out, bytes) else out.encode(), err.encode()
        elif isinstance(out, bytes):
            out = out.decode()
        return subprocess.CompletedProcess(argv, code, stdout=out, stderr=err)

    def popen(self, argv, **kwargs):
        argv = [str(a) for a in argv]
        self.note("start", argv, kwargs)
        self.fault(argv)
        return Proc(self, argv)

    def answer(self, argv, kwargs):
        name = argv[0].rsplit("/", 1)[-1]
        if name in self.answers:
            found = self.answers[name]
            return found(argv) if callable(found) else found
        if name == "hyprctl":
            return 0, json.dumps(self.hypr(argv[-1]))
        if name == "ydotool":
            self.input(argv[1:])
        elif name == "wpctl":
            return 0, f"Volume: {self.volume:.2f}{' [MUTED]' if self.muted else ''}\n"
        elif name == "playerctl":
            return self.playerctl(argv[1:])
        elif name == "wl-paste":
            if self.clipboard is None:
                return 1, ""
            return 0, self.clipboard[0] + "\n" if "--list-types" in argv else self.clipboard[1]
        elif name == "busctl":
            return 0, "b false\n"
        return 0, ""

    def client(self, address=None):
        return next((w for w in self.windows if w["address"] == (address or self.active)), None)

    def hypr(self, what):
        if what == "activewindow":
            return self.client() or {}
        if what == "clients":
            return self.windows
        if what == "monitors":
            return [{"id": 0, "name": "DP-1", "x": 0, "y": 0, "width": 3000, "height": 1000, "scale": 1.0, "transform": 0,
                     "focused": True, "activeWorkspace": {"id": self.workspace, "name": str(self.workspace)}}]
        return {"activeworkspace": {"id": self.workspace, "name": str(self.workspace)},
                "cursorpos": {"x": self.cursor[0], "y": self.cursor[1]}, "locked": {"locked": False}}.get(what)

    def playerctl(self, args):
        if "-p" in args:
            name, verb = args[args.index("-p") + 1], args[-1]
            if name not in self.players:
                return 1, ""
            if verb == "status":
                return 0, self.players[name] + "\n"
            self.players[name] = {"play": "Playing", "pause": "Paused"}.get(verb) or (
                "Paused" if self.players[name] == "Playing" else "Playing")
            return 0, ""
        if not self.players:
            return 1, ""
        if "-l" in args:
            return 0, "\n".join(self.players) + "\n"
        flag = "--format" if "--format" in args else "-f"
        shape = args[args.index(flag) + 1] if flag in args else "{{status}}"
        rows = []
        for name, status in self.players.items():
            fields = {"playerInstance": name, "playerName": name.split(".")[0], "status": status, "title": f"song of {name.split('.')[0]}"}
            rows.append(re.sub(r"\{\{([\w:]+)\}\}", lambda m: fields.get(m.group(1), ""), shape))
        return 0, "\n".join(rows) + "\n"

    # ---- what the input does

    def input(self, args):
        if args[0] == "mousemove" and "--wheel" not in args:
            self.cursor = [self.cursor[0] + int(args[args.index("-x") + 1]), self.cursor[1] + int(args[args.index("-y") + 1])]
            here = next((w for w in self.windows if w["workspace"]["id"] == self.workspace
                         and all(w["at"][n] <= self.cursor[n] <= w["at"][n] + w["size"][n] for n in (0, 1))), None)
            self.active = here["address"] if here else self.active
        elif args[0] == "key":
            self.chord([code.split(":")[0] for code in args if code.endswith(":1")])

    def chord(self, codes):
        last, mods = codes[-1], codes[:-1]
        client = self.client()
        if mods == [SUPER] and last == "16" and not self.stubborn:
            self.windows = [w for w in self.windows if w["address"] != self.active]
            self.active = ""
        elif mods == [SUPER] and last == "30" and client:
            client["fullscreen"] = 0 if client["fullscreen"] else 1
        elif mods == [SUPER] and 2 <= int(last) <= 11:
            self.workspace = int(last) - 1
            self.active = next((w["address"] for w in self.windows if w["workspace"]["id"] == self.workspace), "")
        elif mods == [SUPER, SHIFT] and 2 <= int(last) <= 11 and client:
            client["workspace"] = {"id": int(last) - 1, "name": str(int(last) - 1)}
            self.workspace = int(last) - 1
        elif mods == [SUPER, SHIFT] and last == "28" and client:
            other = max((w for w in self.windows if w["workspace"]["id"] == self.workspace), key=lambda w: w["size"][0])
            client["at"], other["at"], client["size"], other["size"] = other["at"], client["at"], other["size"], client["size"]
        elif last == "113":
            self.muted = not self.muted
        elif last in ("114", "115"):
            self.volume = round(min(1.0, max(0.0, self.volume + (0.05 if last == "115" else -0.05))), 2)
        elif last == "164" and self.players:
            name = next(iter(self.players))
            self.players[name] = "Paused" if self.players[name] == "Playing" else "Playing"

    def ran(self):
        return folded(self.log)


def folded(lines):
    """The log with a stretch that repeats at once written once: "3 times" in front of its lines."""
    out, at = [], 0
    while at < len(lines):
        best = (1, 1)
        for size in range(1, 5):
            times = 1
            while lines[at + times * size:at + (times + 1) * size] == lines[at:at + size]:
                times += 1
            if times > 1 and times * size > best[0] * best[1]:
                best = (size, times)
        size, times = best
        if times > 1:
            out.append(f"{times} times:")
            out += [f"  {line}" for line in lines[at:at + size]]
        else:
            out += lines[at:at + 1]
        at += size * times
    return out


def held(name, found):
    """Holds found, a dict of json values, to tests/golden/name, or writes it when DIABLO_GOLDEN says so."""
    path = GOLDEN / name
    found = json.loads(json.dumps(found))
    if os.environ.get("DIABLO_GOLDEN") == "write":
        path.write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    want = json.loads(path.read_text())
    assert list(found) == list(want)
    for key, value in found.items():
        assert value == want[key], key
