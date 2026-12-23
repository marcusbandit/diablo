"""Whether the owner is home, for a reminder that is only for then (hub/parts/reminders/duereminders.py).

Home is DIABLO_HOME_AT=lat,lon in this box's local.env, never in the repo. look() asks the phone for a new
report, the way his phone's panel does, and judges its location:

    home      within RADIUS_M of home, with the fix's own error allowed for
    away      outside that, however wrong the fix may be
    unknown   no location from the last FRESH_S, one too rough to tell, or no home set

While the phone cannot tell, a sign of him at his desk counts as home: a line he said or typed there, or the
pointer or the focused window moving, in the last few minutes, with the screen unlocked. The
ears being awake is no such sign, since a noise or a line of Diablo's own does that too.
Nothing here is ever taken for home by default. Coordinates stay out of every answer and every log line.

look() waits for the phone, so it runs in a worker thread. An answer serves for KEEP_S, so several
reminders due together ask the phone once.
"""

import logging
import math
import threading
import time

from . import clock, localenv, parts

logger = logging.getLogger(__name__)

KEY = "DIABLO_HOME_AT"
HOME, AWAY, UNKNOWN = "home", "away", "unknown"
RADIUS_M = 200
ROUGH_M = 300
NO_ERROR_M = 100
FRESH_S = 5 * 60
AHEAD_S = 60
WAIT_S = 15
KEEP_S = 45
RETRY_S = {AWAY: 300, UNKNOWN: 120}
EARTH_M = 6371000

_lock = threading.Lock()
_last = {}


def number(value):
    try:
        found = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return found if math.isfinite(found) else None


def point(lat, lon):
    lat, lon = number(lat), number(lon)
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def home():
    """(lat, lon) of home, or None when this box has none."""
    parts = localenv.get(KEY).split(",")
    return point(*parts) if len(parts) == 2 else None


def metres(one, other):
    lat, lon, to_lat, to_lon = (math.radians(x) for x in (*one, *other))
    half = math.sin((to_lat - lat) / 2) ** 2 + math.cos(lat) * math.cos(to_lat) * math.sin((to_lon - lon) / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(min(1.0, half)))


def judge(report, now):
    """(home, away or unknown, why) from one phone report."""
    where = home()
    if where is None:
        return UNKNOWN, f"{KEY} is not set on the hub"
    location = report.get("location") if isinstance(report, dict) else None
    location = location if isinstance(location, dict) else {}
    found, taken = point(location.get("lat"), location.get("lon")), clock.epoch(location.get("ts"))
    if found is None or taken is None:
        return UNKNOWN, "his phone sent no location"
    if not -AHEAD_S <= now - taken <= FRESH_S:
        return UNKNOWN, "his phone has no fresh location"
    error = number(location.get("accuracy_m"))
    error = NO_ERROR_M if error is None or error < 0 else error
    off = metres(where, found)
    if off - error > RADIUS_M:
        return AWAY, "his phone is not at home"
    if error > ROUGH_M:
        return UNKNOWN, "the location of his phone is too rough"
    return HOME, "his phone is at home"


def look(now=None):
    """{state, why} for right now, asking the phone first. Blocks for up to WAIT_S."""
    with _lock:
        if _last and 0 <= time.time() - _last["at"] <= KEEP_S:
            return dict(_last)
        report = (parts.ask("phone report", WAIT_S) or (None,))[0] if home() else None
        now = time.time() if now is None else now
        state, why = judge(report, now)
        if state == UNKNOWN:
            try:
                if any(there(now) for there in parts.hooks("at desk")):
                    state, why = HOME, f"{why}, but he is at his desk"
            except Exception:
                logger.exception("could not tell whether he is at his desk")
        _last.clear()
        _last.update(state=state, why=why, at=time.time())
        logger.info("is he home: %s, %s", state, why)
        return dict(_last)


def phone_says(fresh=False, now=None):
    """{state, why} by his phone alone, for the room guard (docs/room-guard.md). look() also takes a hand at
    the desk for him, and the guard is there for the hand that is not his. `fresh` asks the phone for a new
    report first, which blocks for up to WAIT_S."""
    report = None
    if home():
        report = (parts.ask("phone report", WAIT_S) or (None,))[0] if fresh else parts.ask("last phone report")
    state, why = judge(report, time.time() if now is None else now)
    return {"state": state, "why": why}


def is_home():
    return look()["state"] == HOME
