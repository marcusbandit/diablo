"""After every restart of the hub he shows up at the desk by himself: the orb beside the cursor, the listening chime, and
the next words taken without the name (docs/ears.md, Back after a restart).

The owner asked on 2026-12-31: "Every time you restart you want to show up back here listening so that I know that you're
back." It covers the restarts he orders and the ones after an update. The ears do the rest with the window they reopen after
a spoken question (voice.quiet open, ears.open_up).

look() answers with one of three for as long as WAIT_S after the start:

    WAIT   not ready yet, or something short is in the way: the ears or the orb have not come back to this hub, no brain is
           up, a turn runs, he dictates, or nothing shows that he is at the desk
    STOP   not this time: the screen is locked, he sleeps, guests, a stream, a call or a recording, a fullscreen window, practice,
           the quiet hours, he talks to him already, or he was shown a moment ago
    OPEN   everything is there

The ears count as back once they have reported to this very process, and the orb once its event stream is open here
(events.orbs), so what he says then has somewhere to go. The ears look once more themselves before the mic opens.

One he ordered (selfrestart.ASKED_KEY) opens in the quiet hours too, since he was just there to order it, and however short ago
he was shown. Others within GAP_S of the last one stay quiet, so several updates in a row open it once.
"""

import asyncio
import datetime as dt
import logging
import time

from ... import brains, character, deskbox, devices, events, gatekeeper, lockguard, loops, parts, selfrestart, settings, streamer
from . import proactive, waiting

logger = logging.getLogger(__name__)

ENABLED_KEY = "restart.listen"
SHOWN_KEY = "restart.shown_at"
GAP_S = 10 * 60
WAIT_S = 120
HOLD_S = 45
LOOK_S = 1.0
PROBE_S = 3.0
OPENED_S = 6.0
WAIT, STOP, OPEN = "wait", "stop", "open"
AWAY = "nothing shows that he is at the desk"
HIS_TURN = ("waking", "listening", "thinking")
TALKING = (*HIS_TURN, "speaking")

_now = {"ran": False, "looking": False, "since": 0.0, "why": "", "opened_at": 0.0}


def stamp(key):
    try:
        return float(settings.get(key) or 0)
    except ValueError:
        return 0.0


def ordered(now):
    """Whether he told him to restart, and has not seen him come back from that one yet."""
    at = stamp(selfrestart.ASKED_KEY)
    return at > stamp(SHOWN_KEY) and 0 <= now - at <= selfrestart.ANNOUNCE_MAX_AGE_S


def listens():
    """Whether the ears take a line without the name at all: a 0 in one of these keeps the window after a question shut."""
    for key in ("ears.follow_s", "ears.question_follow_s"):
        try:
            if float(settings.get(key) or 1) <= 0:
                return False
        except ValueError:
            continue
    return True


class Back:
    """One start of the hub, and what was seen of the desk since."""

    def __init__(self, began=None):
        self.began = time.time() if began is None else began
        self.desk = deskbox.Desk()
        self.probed_at = self.asked_at = 0.0
        self.seen = {}

    def look(self, now=None):
        """(WAIT, STOP or OPEN, why). Blocking, so off the loop."""
        now = time.time() if now is None else now
        asked = ordered(now)
        for check in (self.wanted, self.ready, self.quiet):
            verdict = check(now, asked)
            if verdict:
                return verdict
        return self.at_desk(now)

    def wanted(self, now, asked):
        if not settings.is_on(settings.get(ENABLED_KEY)):
            return STOP, f"it is switched off in the setting {ENABLED_KEY}"
        if not listens():
            return STOP, "listening without the name is switched off"
        if not asked and 0 <= now - stamp(SHOWN_KEY) < GAP_S:
            return STOP, "he was shown a moment ago"

    def ready(self, now, asked):
        ears = selfrestart.ears_view()
        if ears["age"] is None or ears["age"] > deskbox.EARS_FRESH_S or not ears["state"]:
            return WAIT, "the ears have not come back to this hub"
        if ears["state"] in HIS_TURN or any(at > self.began for at in waiting.desk_lines(now)):
            return STOP, "he talks to him already"
        if ears["state"] not in deskbox.EARS_FREE:
            return WAIT, f"the ears are {ears['state']}"
        if not events.orb_on(devices.desk_host()):
            return WAIT, "the orb has not come back to this hub"
        if selfrestart.scheduled():
            return WAIT, "another restart is coming"
        if not brains.up():
            return WAIT, "no brain is up yet"
        if brains.any_busy():
            return WAIT, "a turn is running"

    def quiet(self, now, asked):
        if character.guests():
            return STOP, "guests are over"
        if streamer.on():
            return STOP, "streamer mode is on"
        if gatekeeper.asleep(now):
            return STOP, gatekeeper.ASLEEP
        if not asked and deskbox.at_night(deskbox.manners()["night"], dt.datetime.fromtimestamp(now)):
            return STOP, "it is night"
        daily = parts.other("practice", "daily")
        if daily is not None and daily.going():
            return STOP, "practice is running"
        screen = lockguard.screen()
        if screen != "unlocked":
            return (STOP if screen == "locked" else WAIT), f"the screen is {screen or 'unknown'}"
        if now - self.probed_at >= PROBE_S:
            self.seen, self.probed_at = self.desk.observe(deskbox.call(["probe"]), now), now
        if "call" not in self.seen:
            return WAIT, "the desk could not be read"
        if self.seen["call"]:
            return STOP, "he is in a call or a recording"
        if self.seen.get("fullscreen"):
            return STOP, "a window is fullscreen"
        if self.seen.get("dictating"):
            return WAIT, "he is dictating"

    def at_desk(self, now):
        here = max([self.desk.moved_at, proactive.watched()[1], *waiting.desk_lines(now)])
        if 0 <= now - here <= proactive.config()["active_min"] * 60:
            return OPEN, ""
        return WAIT, AWAY

    def open(self, now=None):
        """Has the ears open the mic, once more PROBE_S after they refused: look() goes first every time. The key stays the
        same, so an answer that got lost never opens it twice."""
        now = time.time() if now is None else now
        if now - self.asked_at < PROBE_S:
            return WAIT, _now["why"]
        found = deskbox.call(["open"], key=f"back-{self.began:.0f}")
        if found.get("ok"):
            _now["opened_at"] = now
            settings.set_setting(SHOWN_KEY, str(now))
            return OPEN, ""
        self.asked_at = now
        return WAIT, str(found.get("why") or "the ears did not say why")

    def step(self, now=None):
        verdict, why = self.look(now)
        return self.open(now) if verdict == OPEN else (verdict, why)


def holds():
    """Whether the line in the app about the restart still waits: he is about to be listened to, or is being. Somebody who is
    not at the desk is told at once, and a desk that has not come back within HOLD_S, such as one that is switched off, holds
    nothing."""
    if _now["looking"]:
        return _now["why"] != AWAY and time.time() - _now["since"] < HOLD_S
    if time.time() - _now["opened_at"] < OPENED_S:
        return True
    ears = selfrestart.ears_view()
    return ears["age"] is not None and ears["age"] <= deskbox.EARS_FRESH_S and ears["state"] in TALKING


async def run():
    """Once per start of the hub, also when his desk is switched off and on again: shows him at the desk as soon as that is
    right, or writes down why not."""
    if _now["ran"]:
        return
    back, until = Back(), time.monotonic() + WAIT_S
    _now.update(ran=True, looking=True, since=time.time(), why="")
    try:
        while True:
            try:
                verdict, why = await asyncio.to_thread(back.step)
            except Exception:
                logger.exception("could not look whether to show up at the desk")
                verdict, why = WAIT, "the look failed"
            if verdict == WAIT and why != _now["why"]:
                logger.info("back after a restart, not listening yet: %s", why)
            _now["why"] = why
            if verdict == OPEN:
                selfrestart.record("listening", "back after a restart", brains.MAIN, f"{time.time() - back.began:.0f} s after the start")
                return
            if verdict == STOP or time.monotonic() >= until:
                selfrestart.record("quiet", "back after a restart", brains.MAIN, why)
                return
            if not await loops.rest(LOOK_S):
                return
    finally:
        _now["looking"] = False
