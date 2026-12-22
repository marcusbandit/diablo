"""The two window verbs, focus and stage, the only way Diablo moves between windows.

focus: focus the window (Hyprland switches workspace for it), then put the cursor in its middle.
It never stages, centers or resizes anything.

stage: what Super+Shift+Enter does in his stage layout (hypr-config, lua/stage.lua), done to the
named window: focus it, call that bind's own put_on_stage, then put the cursor in its middle.
The staging itself stays in hypr-config; nothing here lays windows out.

thread: open a t3code://threads/... link in T3 Code and focus its window, for a thread the hub
just made ("new thread in Anibeam").

Run over ssh from the hub as `python -m voice.window focus|stage <app or title>` or
`python -m voice.window thread <t3code link>`; it prints one line and exits 0 when done. No target, or "it" or "this", means the focused window. The voice
side calls focus() and stage() with an address.
"""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import desktop

FOCUSED = ("", "it", "this", "that", "this window", "that window", "the window", "this one")
SPECIAL_BINDS = {
    "special:communication": "super+grave",
    "special:music": "super+tab",
    "special:torrents": "super+t",
}
STAGE_KEY = "super+shift+enter"
FULLSCREEN_KEY = "super+a"
FOCUS_WAIT_S = 0.08


def _newest(paths):
    found = []
    for path in paths:
        try:
            found.append((path.stat().st_mtime, path))
        except OSError:
            continue
    return max(found)[1] if found else None


def fill_session(env):
    """Fills in the desktop session's WAYLAND_DISPLAY and HYPRLAND_INSTANCE_SIGNATURE from the
    runtime dir when the process did not get them (ssh, or a service started before the
    compositor exported them), or when the ones it has point at a compositor that is gone.
    Changes env in place and returns the names it changed."""
    runtime = env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    changed = []
    display = env.get("WAYLAND_DISPLAY")
    if not display or not Path(runtime, display).exists():
        socket = _newest(p for p in Path(runtime).glob("wayland-*") if not p.name.endswith(".lock"))
        if socket is not None and socket.name != display:
            env["WAYLAND_DISPLAY"] = socket.name
            changed.append("WAYLAND_DISPLAY")
    signature = env.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not signature or not Path(runtime, "hypr", signature, ".socket.sock").exists():
        socket = _newest(Path(runtime, "hypr").glob("*/.socket.sock"))
        if socket is not None and socket.parent.name != signature:
            env["HYPRLAND_INSTANCE_SIGNATURE"] = socket.parent.name
            changed.append("HYPRLAND_INSTANCE_SIGNATURE")
    return changed


def session_env():
    """This process's env with the session read fresh: a compositor restart makes new sockets,
    and a value read once at start would point at the old ones."""
    env = dict(os.environ)
    fill_session(env)
    return env


def _env():
    return session_env()


def _json(*args, timeout=10, instance=None):
    """One hyprctl answer, parsed, or None. instance asks the compositor at that place in hyprctl's own list."""
    where = [] if instance is None else ["-i", str(instance)]
    try:
        done = subprocess.run(["hyprctl", *where, "-j", *args], capture_output=True, text=True, timeout=timeout, env=_env())
        return json.loads(done.stdout or "null") if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def clients():
    rows = _json("clients")
    return [c for c in rows if c.get("mapped")] if isinstance(rows, list) else None


def find(target):
    """(client, why): the open window whose class, then title, holds the words; "it" is the focused one."""
    words = " ".join(str(target or "").lower().split())
    if words in FOCUSED:
        active = _json("activewindow") or {}
        return (active, "") if active.get("address") else (None, "no window has focus")
    rows = clients()
    if rows is None:
        return None, "hyprctl gave no window list"
    squashed = words.replace(" ", "")
    for field in ("class", "initialClass", "title"):
        for c in rows:
            value = str(c.get(field) or "").lower()
            if words in value or squashed in value.replace(" ", ""):
                return c, ""
    return None, f"no window matching {target}; open: " + ", ".join(sorted({str(c.get('class') or '?') for c in rows}))


def _client_by_address(address):
    return next((c for c in clients() or [] if c.get("address") == address), None)


def _move_to_client(client):
    if not client:
        return False, "window not found"
    (x, y), (w, h) = client.get("at") or (0, 0), client.get("size") or (0, 0)
    if w <= 0 or h <= 0:
        return False, "window has no box"
    said = desktop.mouse_move_smooth(int(x + w / 2), int(y + h / 2))
    return (True, "") if said == "ok" else (False, said)


def _warp(address):
    """Smoothly moves the cursor to the middle of the window via real input events."""
    _move_to_client(_client_by_address(address))
    return True, ""


def _workspace_key(ws_id):
    return f"super+{ws_id % 10}" if isinstance(ws_id, int) and 1 <= ws_id <= 10 else ""


def _step_toward(active, target):
    (ax, ay), (aw, ah) = active.get("at") or (0, 0), active.get("size") or (0, 0)
    (tx, ty), (tw, th) = target.get("at") or (0, 0), target.get("size") or (0, 0)
    dx = (tx + tw / 2) - (ax + aw / 2)
    dy = (ty + th / 2) - (ay + ah / 2)
    if abs(dx) >= abs(dy):
        return "super+right" if dx >= 0 else "super+left"
    return "super+down" if dy >= 0 else "super+up"


def bring(address):
    """(ok, why): focus the window using only real user input (workspace keybind, un-fullscreening covering window, smooth pointer move, directional keys)."""
    active = _json("activewindow") or {}
    if active.get("address") == address:
        return True, ""
    target = _client_by_address(address)
    if target is None:
        return False, "that window is not open"
    ws = target.get("workspace") or {}
    ws_id = ws.get("id")
    ws_name = str(ws.get("name") or "")
    active_ws = active.get("workspace") or {}
    active_ws_name = str(active_ws.get("name") or "")
    if active_ws_name.startswith("special:") and active_ws_name != ws_name:
        dismiss = SPECIAL_BINDS.get(active_ws_name)
        if dismiss:
            desktop.press_key(dismiss)
            time.sleep(FOCUS_WAIT_S)
    if ws_name.startswith("special:"):
        combo = SPECIAL_BINDS.get(ws_name)
        if not combo:
            return False, f"no keybind for {ws_name}"
        said = desktop.press_key(combo)
        if said != "ok":
            return False, said
        time.sleep(FOCUS_WAIT_S)
    elif isinstance(ws_id, int) and 1 <= ws_id <= 10:
        cur_ws = (_json("activeworkspace") or {}).get("id")
        if cur_ws != ws_id:
            said = desktop.press_key(_workspace_key(ws_id))
            if said != "ok":
                return False, said
            time.sleep(FOCUS_WAIT_S)
    active = _json("activewindow") or {}
    if active.get("address") == address:
        return True, ""
    if active.get("fullscreen") and active.get("address") != address:
        active_ws_id = (active.get("workspace") or {}).get("id")
        if active_ws_id == ws_id or active_ws_id is None:
            desktop.press_key(FULLSCREEN_KEY)
            time.sleep(FOCUS_WAIT_S)
            if ((_json("activewindow") or {}).get("address")) == address:
                return True, ""
    target = _client_by_address(address) or target
    ok, why = _move_to_client(target)
    if ok:
        time.sleep(FOCUS_WAIT_S)
        if ((_json("activewindow") or {}).get("address")) == address:
            return True, ""
    for _ in range(4):
        active = _json("activewindow") or {}
        if active.get("address") == address:
            return True, ""
        if not active.get("size"):
            break
        said = desktop.press_key(_step_toward(active, target))
        if said != "ok":
            break
        time.sleep(FOCUS_WAIT_S)
    if ((_json("activewindow") or {}).get("address")) == address:
        return True, ""
    return False, "that window would not come forward"


def focus(address):
    """(ok, why): focus using real user input, then move the cursor smoothly into the window."""
    ok, why = bring(address)
    return _warp(address) if ok else (ok, why)


def holder(address):
    """The address holding the widest central slot on this window's workspace, read-only from clients."""
    rows = clients() or []
    target = next((c for c in rows if c.get("address") == address), None)
    if target is None:
        return ""
    ws_id = (target.get("workspace") or {}).get("id")
    same = [c for c in rows if (c.get("workspace") or {}).get("id") == ws_id and not c.get("floating")]
    if len(same) < 2:
        return target.get("address") or ""
    widest = max(same, key=lambda c: ((c.get("size") or [0, 0])[0], (c.get("size") or [0, 0])[1]))
    widths = sorted(((c.get("size") or [0, 0])[0] for c in same), reverse=True)
    return widest.get("address") or "" if widths[0] > widths[1] else ""


def stage(address):
    """(ok, why): focus, press Super+Shift+Enter to put on stage, then move the cursor smoothly to the window."""
    ok, why = bring(address)
    if not ok:
        return ok, why
    before = _client_by_address(address)
    if holder(address) != address:
        said = desktop.press_key(STAGE_KEY)
        if said != "ok":
            return False, f"staging failed: {said}"
        time.sleep(FOCUS_WAIT_S)
        after = _client_by_address(address)
        same_box = before and after and before.get("at") == after.get("at") and before.get("size") == after.get("size")
        if holder(address) != address and same_box:
            return False, "the stage layout is not on here"
    return _warp(address)


T3_CLASS = "t3code"
THREAD_LINK = re.compile(r"^t3code://threads/[\w%.:-]+/[\w%.:-]+$")
THREAD_WAIT_S = 6


def t3_window():
    """The T3 Code window, or None."""
    for c in clients() or []:
        if T3_CLASS in str(c.get("class") or c.get("initialClass") or "").lower().replace(".", ""):
            return c
    return None


def thread(link, launch=None, wait=None, sleep=None):
    """(ok, why): opens the thread link in T3 Code, then focuses T3 Code with focus(). A T3 Code
    that is not running yet gets a few seconds to show its window."""
    import time

    if not THREAD_LINK.match(str(link or "")):
        return False, "that is not a T3 Code thread link"
    try:
        (launch or subprocess.Popen)(["xdg-open", link], start_new_session=True, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_env())
    except OSError as error:
        return False, f"xdg-open failed: {error}"
    deadline = time.monotonic() + (THREAD_WAIT_S if wait is None else wait)
    while True:
        c = t3_window()
        if c is not None:
            return focus(c["address"])
        if time.monotonic() >= deadline:
            return False, "T3 Code did not open"
        (sleep or time.sleep)(0.25)


def main(argv):
    if argv and argv[0] == "thread":
        ok, why = thread(argv[1] if len(argv) > 1 else "")
        print("opened the thread in T3 Code" if ok else why)
        return 0 if ok else 1
    if not argv or argv[0] not in ("focus", "stage"):
        print("usage: python -m voice.window focus|stage [app or title] | thread <t3code link>")
        return 2
    client, why = find(" ".join(argv[1:]))
    if client is None:
        print(why)
        return 1
    ok, why = (focus if argv[0] == "focus" else stage)(client["address"])
    name = client.get("class") or "the window"
    print((f"focused {name}" if argv[0] == "focus" else f"staged {name}") if ok else f"{name}: {why}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
