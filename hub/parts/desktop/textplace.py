"""Where the desktop puts his text: beside his orb, or in one fixed panel at the top of the screen.

mode `beside` is the default: status and answer cards grow out of the orb. mode `panel` gives them one
home at the top of the monitor in use, in the corner kept here, and what he points at stays marked until
it is closed or cleared. The desktop reads it from the `onscreen` event (hub/parts/desktop/onscreen.py) and draws it
(presence/TextPlace.qml, presence/TextPanel.qml). `at` is the stamp of the last change, which tells the
desktop a change made here from one it knows already."""

import json
import threading
import time

from ... import settings

KEY = "screen.text"
MODES = ("beside", "panel")
CORNERS = ("top-left", "top", "top-right")

_lock = threading.RLock()


def get(conn=None):
    """{mode, corner, at}. With conn it reads over that connection, for a caller that holds the database lock."""
    if conn is None:
        value = settings.get(KEY)
    else:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
        value = row["value"] if row else ""
    try:
        kept = json.loads(str(value or "{}"))
    except ValueError:
        kept = {}
    kept = kept if isinstance(kept, dict) else {}
    at = kept.get("at")
    return {"mode": kept["mode"] if kept.get("mode") in MODES else "beside",
            "corner": kept["corner"] if kept.get("corner") in CORNERS else "top",
            "at": float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else 0.0}


def fixed(conn=None):
    return get(conn)["mode"] == "panel"


def put(mode=None, corner=None):
    """Keeps a new mode, corner or both. A corner alone turns the panel on, since it means nothing beside
    the orb. Raises ValueError, saying what is allowed, on one that does not exist."""
    mode, corner = str(mode or "").lower(), str(corner or "").lower()
    if mode and mode not in MODES:
        raise ValueError("mode is " + " or ".join(MODES))
    if corner and corner not in CORNERS:
        raise ValueError("corner is one of " + ", ".join(CORNERS))
    with _lock:
        now = get()
        if not mode and not corner:
            return now
        settings.set_setting(KEY, json.dumps({"mode": mode or "panel", "corner": corner or now["corner"],
                                              "at": max(time.time(), now["at"] + 0.001)}))
        return get()
