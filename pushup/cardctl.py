"""The card's remote: what the card on screen is doing, and commands for it from outside.

The card process writes card.json while it is up: its pid, what kind of card it is, its phase
(ready, countdown, holding, paused, rest, ending) and the id of the last command it answered with
what it did. `pushup card start` (Diablo's ears, the hub over ssh) writes control, a single
command with an id; the card reads it within a quarter second, acts, and answers in card.json.
No GTK here, so the daemon and the CLI read it too.
"""

import json
import os
import time
import uuid
from pathlib import Path

STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "pushup"
CARD = STATE_DIR / "card.json"
CONTROL = STATE_DIR / "control"
COMMANDS = ("start", "countdown", "pause", "resume", "stop", "snooze", "remove", "undo")
FRESH_S = 15
ACK_WAIT_S = 2.0
SNOOZE_DEFAULT = 5
SNOOZE_MAX = 120


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def alive(pid):
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError):
        return False
    return True


def write_state(state):
    try:
        _write(CARD, {**state, "pid": os.getpid(), "at": time.time()})
    except OSError:
        pass


def clear_state(pid=None):
    """Drop card.json, only when it is this card's (or a dead card's)."""
    try:
        held = json.loads(CARD.read_text())
    except (OSError, ValueError):
        return
    if pid is None or held.get("pid") == pid or not alive(held.get("pid")):
        CARD.unlink(missing_ok=True)


def read_state():
    """The card on screen, or None: no file, or its process is gone."""
    try:
        state = json.loads(CARD.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(state, dict) or not alive(state.get("pid")):
        return None
    return state


def send(cmd, minutes=None, now=None):
    if cmd not in COMMANDS:
        raise ValueError(f"no card command {cmd}")
    order = {"id": uuid.uuid4().hex[:12], "ts": time.time() if now is None else now, "cmd": cmd}
    if cmd == "snooze":
        order["minutes"] = max(1, min(SNOOZE_MAX, int(minutes or SNOOZE_DEFAULT)))
    _write(CONTROL, order)
    return order


def take(seen, born, now=None):
    """A command for this card: new since seen, sent after the card came up, and not stale."""
    now = time.time() if now is None else now
    try:
        order = json.loads(CONTROL.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(order, dict) or order.get("id") == seen or order.get("cmd") not in COMMANDS:
        return None
    ts = float(order.get("ts") or 0)
    if ts < born - 1 or now - ts > FRESH_S:
        return None
    return order


def run(cmd, minutes=None, wait=ACK_WAIT_S):
    """Send a command and wait for the card's answer: {"said": code, ...}."""
    if read_state() is None:
        return {"said": "no_card"}
    order = send(cmd, minutes)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        state = read_state()
        if state is None:
            # The card closed on it: a snooze or a stop that ended the card.
            return {"said": "snoozed", "m": order.get("minutes")} if cmd == "snooze" else {"said": "no_card"}
        if state.get("ack") == order["id"]:
            return {"said": state.get("said") or "", **{k: state[k] for k in ("n", "m", "back_at") if k in state},
                    **({"name": state["about"]} if state.get("about") else {})}
        time.sleep(0.05)
    return {"said": "unreachable"}
