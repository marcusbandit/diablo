"""What the ears say when the hub can't be reached, from what the desktop saw of it last.

presence/busy.py keeps hub-load.json in the state dir: the hub's last load snapshot and when it
came, the restart the hub announced on its event stream, and whether the hub is away right now
and since when. The likeliest cause picks the line: a restart it announced, the level of the last
snapshot before it went away, or nothing to go by.
"""

import json
import os
import time
from pathlib import Path

STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "diablo"
FILE = STATE_DIR / "hub-load.json"
SNAPSHOT_FRESH_S = 10 * 60
RESTART_S = 2 * 60

SPOKEN = {
    "restarting": "I am restarting after an update. I will be back in a moment.",
    "overloaded": "My hub is overloaded at the moment. It should recover soon.",
    "busy": "My hub is very busy and not answering right now.",
    "calm": "I can't reach my hub. It may be down, or the network is out.",
    "unknown": "I can't reach my hub right now, sir.",
}


def cause(watch, now):
    """restarting, overloaded, busy, calm or unknown for a hub that did not answer at `now`."""
    watch = watch if isinstance(watch, dict) else {}
    away = watch.get("down_since") or now
    note = watch.get("restarting") or {}
    at = note.get("at") if isinstance(note, dict) else None
    if isinstance(at, (int, float)) and away - at <= RESTART_S and now - at <= RESTART_S:
        return "restarting"
    snapshot = watch.get("snapshot") or {}
    checked = watch.get("checked_at")
    if not isinstance(snapshot, dict) or not isinstance(checked, (int, float)) or away - checked > SNAPSHOT_FRESH_S:
        return "unknown"
    level = snapshot.get("level")
    return level if level in ("overloaded", "busy") else "calm"


def read(path=None):
    try:
        return json.loads(Path(path or FILE).read_text())
    except (OSError, ValueError):
        return {}


def line(path=None, now=None):
    return SPOKEN[cause(read(path), time.time() if now is None else now)]
