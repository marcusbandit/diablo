"""Where the owner is, and whether he can do what a reminder asks there (hub/gatekeeper.py asks for everything that goes out).

Home is DIABLO_HOME_AT=lat,lon in this box's local.env, never in the repo. known() goes by what his phone reported last and never
wakes it. The first of these that can tell decides:

    Wi-Fi     his phone was on the network at home within FRESH_S. DIABLO_HOME_WIFI names that network. Without it the hub
              learns it, a network seen at home SEEN_MOST times, and believes a fresh location over it
    location  one from the last FRESH_S: home within RADIUS_M, with the fix's own error allowed for, else away. Whoever moves
              (moving()) only passes by
    desk      a line he said or typed at his desk, or the pointer or the focused window moving, in the last few minutes with the
              screen unlocked. The ears being awake is no such sign, since a noise or a line of Diablo's own does that too
    last seen away, when that was where his phone was last, up to LAST_S ago
    unknown   anything else. Nothing here is ever taken for home by default

look() asks the phone for a new report first, but only when what it reported is too old to tell. It waits for the phone, so it runs
in a worker thread. An answer serves for KEEP_S, so several reminders due together ask once.

A Need is what a reminder takes: a place, and whether it has to come at its minute wherever he is (critical). wait_for() holds one
against where he is. Coordinates and network names stay out of every answer and every log line.
"""

import json
import logging
import math
import threading
import time
from dataclasses import dataclass

from . import clock, localenv, parts, settings

logger = logging.getLogger(__name__)

KEY = "DIABLO_HOME_AT"
WIFI_KEY = "DIABLO_HOME_WIFI"
NETWORKS = "home.networks"
HOME, AWAY, UNKNOWN = "home", "away", "unknown"
DESK, SHOP, OUT, ANYWHERE = "desk", "shop", "out", "anywhere"
PLACES = (HOME, DESK, SHOP, OUT, ANYWHERE)
RADIUS_M = 200
ROUGH_M = 300
NO_ERROR_M = 100
FRESH_S = 5 * 60
AHEAD_S = 60
WAIT_S = 15
KEEP_S = 45
LAST_S = 12 * 3600
ASK_GAP_S = 10 * 60
MOVING_MPS = 3
TRAIL_S = (20, 5 * 60)
SEEN_MOST = 3
SURE_M = 100
EARTH_M = 6371000

_lock = threading.Lock()
_last = {}
_asked = {"at": 0.0}
_trail = []
_learned = {"sent": None}


@dataclass(frozen=True)
class Need:
    """What it takes to do what a reminder asks. critical: it is worthless later, so it comes wherever he is. only: he said himself
    that it is for when he is home, which holds whatever else is known."""

    place: str = ""
    critical: bool = False
    only: bool = False

    @property
    def at_home(self):
        return self.only or self.place in (HOME, DESK) and not self.critical


def forget():
    """Clears what is kept in memory."""
    _last.clear()
    _trail.clear()
    _asked["at"], _learned["sent"] = 0.0, None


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


def sent_at(report):
    return clock.epoch(report.get("ts")) if isinstance(report, dict) else None


def network(report):
    """The name of the Wi-Fi the phone reported, or ""."""
    found = report.get("network") if isinstance(report, dict) else None
    return str(found.get("ssid") or "") if isinstance(found, dict) and found.get("type") == "wifi" else ""


def networks():
    """What the hub saw of each network at home: {name: {"seen", "elsewhere"}}."""
    try:
        found = json.loads(settings.get(NETWORKS) or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def is_home_network(name):
    named = [each.strip() for each in localenv.get(WIFI_KEY).split(",") if each.strip()]
    if not name or named:
        return name in named
    found = networks().get(name) or {}
    return found.get("seen", 0) >= SEEN_MOST and found.get("elsewhere", 0) < SEEN_MOST


def learn(report):
    """Notes the network of a report that came with a location of its own. One that goes along with him, such as a hotspot, is
    seen away from home as often and never counts."""
    from . import duty

    sent, name = sent_at(report), network(report)
    if not name or sent is None or sent == _learned["sent"] or localenv.get(WIFI_KEY) or duty.is_standby():
        return
    _learned["sent"] = sent
    state, _ = judge(report, sent)
    before = networks()
    found = before.get(name) or {"seen": 0}
    if state == AWAY and found["seen"] and found.get("elsewhere", 0) < SEEN_MOST:
        after = {**found, "elsewhere": found.get("elsewhere", 0) + 1}
    elif state == HOME and close_by(report) and found["seen"] < SEEN_MOST:
        after = {**found, "seen": found["seen"] + 1}
    else:
        return
    settings.set_setting(NETWORKS, json.dumps({**before, name: after}))


def close_by(report):
    """Whether a location is so near home that the network around it is the one at home."""
    location = report["location"]
    error = number(location.get("accuracy_m"))
    return error is not None and metres(home(), point(location["lat"], location["lon"])) + error <= SURE_M


def speed(location, now):
    """How fast the phone moves by its newest location: its own word, or the way from the one before it. None when neither tells."""
    found, taken = point(location.get("lat"), location.get("lon")), clock.epoch(location.get("ts"))
    if found is None or taken is None or not -AHEAD_S <= now - taken <= FRESH_S:
        return None
    error = number(location.get("accuracy_m")) or NO_ERROR_M
    if not _trail or taken > _trail[-1][1]:
        _trail[:] = [*_trail[-1:], (found, taken, error)]
    own = number(location.get("speed_mps"))
    if own is not None:
        return own
    if len(_trail) < 2 or _trail[-1][1] != taken:
        return None
    (before, then, rough), _ = _trail
    return max(0.0, metres(before, found) - error - rough) / (taken - then) if TRAIL_S[0] <= taken - then <= TRAIL_S[1] else None


def moving(report, now):
    """Whether he is on his way somewhere: the phone moves faster than he walks, navigates, or is connected to a car."""
    location = report.get("location")
    if isinstance(location, dict) and (speed(location, now) or 0) >= MOVING_MPS:
        return True
    in_car = any(isinstance(each, dict) and each.get("kind") == "car" for each in report.get("bluetooth") or ())
    return in_car and fresh(sent_at(report), now, FRESH_S) or bool(parts.ask("under way", now))


def fresh(at, now, most):
    return at is not None and -AHEAD_S <= now - at <= most


def last_seen_away(report, now):
    """Whether an older location still says he is out: it was away from home, and no report since came from the network there."""
    location = report.get("location")
    taken = clock.epoch(location.get("ts")) if isinstance(location, dict) else None
    return fresh(taken, now, LAST_S) and judge(report, taken)[0] == AWAY and not is_home_network(network(report))


def by_phone(report, now):
    """{state, why, moving, sure} from one report. sure is off for what was only last seen."""
    report = report if isinstance(report, dict) else {}
    learn(report)
    state, why = judge(report, now)
    on_wifi = fresh(sent_at(report), now, FRESH_S) and is_home_network(network(report))
    if on_wifi and (state != AWAY or localenv.get(WIFI_KEY)):
        return {"state": HOME, "why": "his phone is on the Wi-Fi at home", "moving": False, "sure": True}
    goes = moving(report, now)
    if goes and state != AWAY:
        state, why = AWAY, "he is on the move"
    if state == UNKNOWN and last_seen_away(report, now):
        return {"state": AWAY, "why": "his phone was last seen away from home", "moving": False, "sure": False}
    return {"state": state, "why": why, "moving": goes, "sure": state != UNKNOWN}


def with_desk(found, now, desk=None):
    """The same, with what he does at his desk where his phone cannot tell. desk: whoever asks saw himself whether he is there."""
    if found["sure"]:
        return found
    try:
        here = any(there(now) for there in parts.hooks("at desk")) if desk is None else desk
    except Exception:
        logger.exception("could not tell whether he is at his desk")
        here = False
    return {"state": HOME, "why": f"{found['why']}, but he is at his desk", "moving": False, "sure": True} if here else found


def known(now=None, desk=None):
    """{state, why, moving, sure} by what is there already. The phone is not asked for anything."""
    now = time.time() if now is None else now
    return with_desk(by_phone(parts.ask("last phone report"), now), now, desk)


def look(now=None, gap_s=0):
    """The same for right now, asking the phone when its last report cannot tell, and asked, whether it was. Blocks for up to
    WAIT_S. gap_s: not when it was asked that lately."""
    with _lock:
        if _last and 0 <= time.time() - _last["at"] <= KEEP_S:
            return dict(_last)
        at = time.time() if now is None else now
        found, asked = by_phone(parts.ask("last phone report"), at), False
        if not found["sure"] and configured() and time.time() - _asked["at"] >= gap_s:
            _asked["at"], asked = time.time(), True
            report = (parts.ask("phone report", WAIT_S) or (None,))[0]
            at = time.time() if now is None else now
            found = by_phone(report, at)
        found = with_desk(found, at)
        _last.clear()
        _last.update(found, at=time.time(), asked=asked)
        logger.info("is he home: %s, %s", found["state"], found["why"])
        return dict(_last)


def configured():
    """Whether this box was told where home is."""
    return home() is not None or bool(localenv.get(WIFI_KEY))


def can_tell():
    """Whether it can ever be known where he is. A hub without a home or a phone holds nothing back on a guess."""
    return configured() and bool(parts.ask("last phone report"))


def wait_for(need, now=None, ask=False, desk=None):
    """Why a reminder has to wait where he is now, as known() has it, or None when he can do it. An errand never waits: at home
    it sends him out, and out is where he does it. ask lets the phone be asked for a new report, at most once every ASK_GAP_S."""
    if not need.at_home or not need.only and not can_tell():
        return None
    found = look(gap_s=ASK_GAP_S) if ask else known(now, desk)
    return None if found["state"] == HOME else found


def phone_says(fresh=False, now=None):
    """{state, why} by his phone alone, for the room guard (docs/room-guard.md). look() also takes a hand at
    the desk for him, and the guard is there for the hand that is not his. `fresh` asks the phone for a new
    report first, which blocks for up to WAIT_S."""
    report = None
    if home():
        report = (parts.ask("phone report", WAIT_S) or (None,))[0] if fresh else parts.ask("last phone report")
    state, why = judge(report, time.time() if now is None else now)
    return {"state": state, "why": why}
