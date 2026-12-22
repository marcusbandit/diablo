"""What the Linux input is made of (docs/platform.md): the mouse and the keys through ydotool, and a paste through the
Wayland clipboard. voice/platform/linux_hyprland.py puts it behind the input and clipboard seams. A function says "ok" or
what went wrong; paste says (ok, why)."""

from contextlib import contextmanager
import json
import logging
import math
import os
import re
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("diablo.desktop")


class InputOnlyViolation(RuntimeError):
    pass


_EVENTS = threading.local()
REACHED_PX = 2
CORRECTIONS = 14
STILL_MOST = 4
SETTLE_S = 0.06
SETTLE_POLL_S = 0.002
GAIN_LEAST, GAIN_MOST = 0.1, 8.0
KEY_GAP_MS = 12


@contextmanager
def record_input():
    stack = getattr(_EVENTS, "stack", None)
    if stack is None:
        stack = _EVENTS.stack = []
    bucket = []
    stack.append(bucket)
    try:
        yield bucket
    finally:
        stack.pop()


def _log_event(kind, **fields):
    stack = getattr(_EVENTS, "stack", None)
    if not stack:
        return
    event = {"kind": kind, "at": time.monotonic(), **fields}
    for bucket in stack:
        bucket.append(event)


def forbid_non_input(route, detail=""):
    why = f": {detail}" if detail else ""
    raise InputOnlyViolation(f"computer control requires real user input only, blocked {route}{why}")


KEYCODES = {
    "super": 125, "ctrl": 29, "control": 29, "leftctrl": 29, "rightctrl": 97,
    "alt": 56, "leftalt": 56, "rightalt": 100, "altgr": 100,
    "shift": 42, "leftshift": 42, "rightshift": 54,
    "enter": 28, "return": 28, "esc": 1, "escape": 1, "space": 57, "tab": 15,
    "backspace": 14, "delete": 119, "up": 103, "down": 108, "left": 105, "right": 106,
    "home": 102, "end": 107, "pageup": 104, "pagedown": 109,
    "grave": 41, "minus": 12, "equal": 13, "slash": 53, "dot": 52, "period": 52,
    "comma": 51, "semicolon": 39, "apostrophe": 40, "leftbrace": 26, "rightbrace": 27,
    "backslash": 43,
    "mute": 113, "volumedown": 114, "volumeup": 115,
    "xf86audiomute": 113, "xf86audiolowervolume": 114, "xf86audioraisevolume": 115,
    "nextsong": 163, "playpause": 164, "previoussong": 165, "stopcd": 166,
    "xf86audionext": 163, "xf86audioplay": 164, "xf86audiopause": 164, "xf86audioprev": 165,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
    "f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
    "a": 30, "b": 48, "c": 46, "d": 32, "e": 18, "f": 33, "g": 34, "h": 35,
    "i": 23, "j": 36, "k": 37, "l": 38, "m": 50, "n": 49, "o": 24, "p": 25,
    "q": 16, "r": 19, "s": 31, "t": 20, "u": 22, "v": 47, "w": 17, "x": 45,
    "y": 21, "z": 44,
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
}

BUTTONS = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}


def _socket():
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return os.environ.get("YDOTOOL_SOCKET") or f"{runtime}/.ydotool_socket"


def _run(args, timeout=15):
    env = {**os.environ, "YDOTOOL_SOCKET": _socket()}
    try:
        done = subprocess.run(
            ["ydotool", *args], env=env, capture_output=True, text=True, timeout=timeout
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        return f"ydotool failed: {error}"
    if done.returncode != 0:
        return f"ydotool failed: {done.stderr.strip()[:200]}"
    return "ok"


def _cursorpos():
    try:
        done = subprocess.run(["hyprctl", "-j", "cursorpos"], capture_output=True, text=True, timeout=3)
        if done.returncode != 0:
            return None
        at = json.loads(done.stdout or "{}")
        return int(at["x"]), int(at["y"])
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def motion_path(start, end, steps=None):
    sx, sy = int(round(start[0])), int(round(start[1]))
    tx, ty = int(round(end[0])), int(round(end[1]))
    dist = math.hypot(tx - sx, ty - sy)
    if dist < 1:
        return [[tx, ty]]
    count = int(steps) if steps is not None else max(4, min(20, int(round(dist / 35.0)) + 2))
    count = max(2, count)
    points = []
    for i in range(1, count + 1):
        t = i / count
        ease = t * t * (3.0 - 2.0 * t)
        px = int(round(sx + (tx - sx) * ease))
        py = int(round(sy + (ty - sy) * ease))
        if not points or points[-1] != [px, py]:
            points.append([px, py])
    if points[-1] != [tx, ty]:
        points.append([tx, ty])
    if len(points) == 1 and dist >= 2:
        points.insert(0, [int(round((sx + tx) / 2.0)), int(round((sy + ty) / 2.0))])
    return points


def _settled(before, read, sleep):
    """Where the pointer is once a motion has arrived. ydotool sends each axis as a motion of its own."""
    last, until = before, time.monotonic() + SETTLE_S
    while time.monotonic() < until:
        at = read()
        if at is None:
            return None
        if at != before and at == last:
            return at
        last = at
        sleep(SETTLE_POLL_S)
    return last


def _learned(gain, sent, moved):
    """How far the pointer goes for one unit sent, from what the last motion did. A motion the other way, a tiny one or one
    the edge of the screen swallowed says nothing."""
    if abs(sent) < 4 or moved == 0 or (sent > 0) != (moved > 0):
        return gain
    return max(GAIN_LEAST, min(GAIN_MOST, moved / sent))


def mouse_move_smooth(x, y, steps=None, duration=0.12, sleep=time.sleep):
    """Moves the real pointer to a place on the screens and sees to it that it gets there.

    ydotool has only relative motion: the compositor speeds it up, and its "absolute" one starts from the corner of the
    outermost monitor. So every motion is sent as a distance, and the pointer is read again after it. Anything but "ok" says where
    it stopped instead."""
    target = [int(round(x)), int(round(y))]
    origin = at = _cursorpos()
    if at is None:
        return "the pointer cannot be read, so it was not moved"
    path = motion_path(origin, target, steps=steps)
    gap = duration / len(path) if duration else 0.0
    gain, been = [1.0, 1.0], []
    points = iter(path[:-1])
    point, tries, still = next(points, target), 0, 0
    while max(abs(target[0] - at[0]), abs(target[1] - at[1])) > REACHED_PX and tries < len(path) + CORRECTIONS and still < STILL_MOST:
        tries += 1
        while point != target and math.dist(point, target) >= math.dist(at, target):
            point = next(points, target)
        left = [point[n] - at[n] for n in (0, 1)]
        sent = [int(round(left[n] / gain[n])) or (left[n] > 0) - (left[n] < 0) for n in (0, 1)]
        if any(sent):
            said = _run(["mousemove", "-x", str(sent[0]), "-y", str(sent[1])])
            if said != "ok":
                return said
            now = _settled(at, _cursorpos, sleep)
            if now is None:
                return "the pointer cannot be read any more"
            gain = [_learned(gain[n], sent[n], now[n] - at[n]) for n in (0, 1)]
            still = still + 1 if now == at else 0
            at = now
            been.append(list(at))
        point = next(points, target)
        if gap and point != target:
            sleep(gap)
    reached = max(abs(target[0] - at[0]), abs(target[1] - at[1])) <= REACHED_PX
    _log_event("mouse_move", origin=list(origin), target=target, steps=been, at_end=list(at), reached=reached)
    return "ok" if reached else f"the pointer stopped at {at[0]},{at[1]} and did not reach {target[0]},{target[1]}"


def mouse_move(x, y):
    return mouse_move_smooth(x, y)


def mouse_click(button="left", times=1):
    code = BUTTONS.get(button or "left")
    if code is None:
        return f"unknown button {button}"
    count = max(1, min(int(times), 3))
    said = _run(["click", *([code] * count)])
    if said == "ok":
        _log_event("mouse_click", button=button or "left", times=count)
    return said


def mouse_scroll(clicks):
    """Positive is down. To the kernel, and so to ydotool, a wheel turned up is the positive one."""
    clicks = max(-15, min(15, int(clicks)))
    said = _run(["mousemove", "--wheel", "-x", "0", "-y", str(-clicks)])
    if said == "ok":
        _log_event("mouse_scroll", dx=0, dy=clicks)
    return said


def mouse_scroll_xy(dx=0, dy=0):
    dx = max(-15, min(15, int(dx)))
    dy = max(-15, min(15, int(dy)))
    said = _run(["mousemove", "--wheel", "-x", str(dx), "-y", str(-dy)])
    if said == "ok":
        _log_event("mouse_scroll", dx=dx, dy=dy)
    return said


def type_text(text):
    text = str(text)
    if not text:
        return "nothing to type"
    if len(text) > 2000:
        return "too long for one keystroke burst"
    said = _run(["type", "-D", "10", text])
    if said == "ok":
        _log_event("type", text=text, device="ydotool")
    return said


def press_key(combo):
    parts = [p.strip().lower() for p in str(combo).split("+") if p.strip()]
    if not parts:
        return "empty combo"
    codes = []
    for part in parts:
        code = KEYCODES.get(part)
        if code is None and part.isdigit():
            code = int(part)
        if code is None:
            return f"unknown key {part}"
        codes.append(code)
    sequence = []
    for code in codes[:-1]:
        sequence.extend([f"{code}:1"])
    sequence.append(f"{codes[-1]}:1")
    sequence.append(f"{codes[-1]}:0")
    for code in reversed(codes[:-1]):
        sequence.append(f"{code}:0")
    said = _run(["key", "-d", str(KEY_GAP_MS), *sequence])
    if said == "ok":
        _log_event("key", combo=str(combo).strip())
    return said


# Terminals paste with ctrl+shift+v: gvoice's own list, one regex per line.
TERMINALS = Path.home() / ".config" / "gvoice" / "terminal-classes"
TERMINAL_DEFAULT = r"kitty|alacritty|foot|wezterm|ghostty|konsole|terminal"


def _terminal(window_class):
    patterns = [TERMINAL_DEFAULT]
    try:
        patterns += [line.strip() for line in TERMINALS.read_text().splitlines()
                     if line.strip() and not line.lstrip().startswith("#")]
    except OSError:
        pass
    for pattern in patterns:
        try:
            if re.search(pattern, window_class or "", re.I):
                return True
        except re.error:
            continue
    return False


def clipboard():
    """(mime, bytes) on the clipboard now, or None."""
    from . import window

    try:
        env = window.session_env()
        types = subprocess.run(["wl-paste", "--list-types"], capture_output=True, text=True, timeout=2,
                               env=env).stdout.split()
        if not types:
            return None
        data = subprocess.run(["wl-paste", "--no-newline", "--type", types[0]], capture_output=True, timeout=3,
                              env=env).stdout
        return types[0], data
    except (OSError, subprocess.SubprocessError):
        return None


def _chord(cmd, env):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=4, env=env)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)[:160]
    return done.returncode == 0, ((done.stdout or "") + (done.stderr or "")).strip()


def paste(text):
    """(ok, why): puts text into the focused window as one paste, then gives the clipboard back.

    Typed key by key with wtype, a dictation lost the last letter and the full stop of every
    sentence in T3 (2026-11-11). A paste is one keystroke and carries every character, as
    gvoice does it. Terminals get ctrl+shift+v."""
    from . import window

    text = str(text or "")
    if not text:
        return True, ""
    shift = _terminal(str((window._json("activewindow", timeout=4) or {}).get("class") or ""))
    held = clipboard()
    env = window.session_env()
    try:
        subprocess.run(["wl-copy", "--", text], check=True, timeout=5, env=env)
    except (OSError, subprocess.SubprocessError) as error:
        log.warning("wl-copy failed: %s", str(error)[:200])
        return False, "the clipboard could not be reached"
    chords = ([["wtype", "-M", "ctrl", "-M", "shift", "-k", "v", "-m", "shift", "-m", "ctrl"],
               ["ydotool", "key", "29:1", "42:1", "47:1", "47:0", "42:0", "29:0"]] if shift else
              [["wtype", "-M", "ctrl", "-k", "v", "-m", "ctrl"], ["ydotool", "key", "29:1", "47:1", "47:0", "29:0"]])
    pasted, why = False, ""
    for chord in chords:
        ok, why = _chord(chord, env)
        if ok:
            pasted = True
            break
    if not pasted:
        # The words stay on the clipboard, so a paste by hand still gets them.
        log.warning("the paste keys failed: %s", why[:200])
        return False, "the paste keys did not go through, so the words are on the clipboard"
    # The app reads the clipboard after the keystroke lands; give it that moment first.
    time.sleep(0.35)
    try:
        if held is None:
            subprocess.run(["wl-copy", "--clear"], timeout=3, env=env)
        else:
            subprocess.run(["wl-copy", "--type", held[0]], input=held[1], timeout=5, env=env)
    except (OSError, subprocess.SubprocessError):
        pass
    return True, ""


def list_windows():
    done = subprocess.run(
        ["hyprctl", "-j", "clients"], capture_output=True, text=True, timeout=10
    )
    if done.returncode != 0:
        return f"hyprctl failed: {done.stderr[:200]}"
    lines = []
    for client in json.loads(done.stdout or "[]"):
        if client.get("mapped"):
            lines.append(
                f"{client.get('class', '?')} | {client.get('title', '?')[:60]}"
                f" | ws {client.get('workspace', {}).get('id', '?')}"
            )
    return "\n".join(lines) or "(no mapped windows)"
