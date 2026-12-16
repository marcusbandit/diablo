from contextlib import contextmanager
import json
import logging
import math
import os
import subprocess
import threading
import time

log = logging.getLogger("diablo.desktop")


class InputOnlyViolation(RuntimeError):
    pass


_EVENTS = threading.local()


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


def mouse_move_smooth(x, y, start=None, steps=None, duration=0.12, sleep=time.sleep):
    tx, ty = int(round(x)), int(round(y))
    origin = start if start is not None else (_cursorpos() or (0, 0))
    path = motion_path(origin, (tx, ty), steps=steps)
    gap = duration / max(1, len(path)) if duration and len(path) > 1 else 0.0
    for idx, (px, py) in enumerate(path):
        said = _run(["mousemove", "--absolute", "-x", str(px), "-y", str(py)])
        if said != "ok":
            return said
        if gap > 0 and idx + 1 < len(path):
            sleep(gap)
    _log_event("mouse_move", origin=[int(origin[0]), int(origin[1])], target=[tx, ty], steps=path)
    return "ok"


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
    said = _run(["key", "-d", "60", *sequence])
    if said == "ok":
        _log_event("key", combo=str(combo).strip())
    return said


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
