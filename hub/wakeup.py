"""The wake routine: he is woken only when he is asleep and has slept enough, and nothing is said into an empty room.

Asked on 2026-12-19, after a fixed 11:00 reminder told him to get up while he had been up on his own for a
while: read whether he sleeps before waking him, hold what comes due while he sleeps, and switch the lamps
off once he has fallen asleep with them on.

Is he asleep (look, judge):

    The watch's sleep records reach the hub only after he wakes: Fitbit writes a night into Health Connect
    once it is over, and the phone hands it on, so the night arrives in one batch, minutes to a day later.
    They cannot say that he sleeps now. What can is the absence of every sign of him being up, read live:

    awake signs   his phone's screen on (a phone command of op front, the bedtime look's road), a line he
                  said or typed to Diablo, the pointer or the window at his desk moving, steps, the end of a
                  sleep the watch recorded, and lamps that came on again after this routine switched them off
    asleep        at home (hub/athome.py), his phone answered with its screen off, and no awake sign for
                  wake.still_min minutes. He fell asleep at the last sign, so slept is the time since it
    unknown       the phone did not answer, home cannot be told, or nothing of him was seen for a day.
                  Unknown never wakes him and never holds a reminder: the old behaviour stands, and it is
                  logged

Every look is kept in STATE with the newest awake sign, so a restart keeps the night. The looks run from
wake.night_from until two hours after wake.latest, every wake.look_min minutes, every wake.recheck_min from
the wake time on.

The morning (plan):

    wake time     wake.time, else the time of his daily reminder that tells him to get up, else 11:00
    awake         he woke on his own: nothing is said, and the morning is kept as woken on his own, when
    asleep        once he has slept wake.min_sleep_h, or at wake.latest whatever he slept, the lamps come on
                  warm and low and grow brighter at each look. wake.escalate_min after that, still asleep,
                  his phone plays wake.playlist (a link such as a Spotify playlist, or a phone recipe's
                  name) and presses play; without one it sets an alarm a minute ahead, and when the phone
                  will not open either, it shows a notification
    too short     not slept enough yet: looked at again until he has, or until wake.latest

Reminders (intercept, from POST /v1/notify):

    wake          his daily reminder to get up is the routine's. Up on his own, it is dropped. Asleep, or
                  being woken, it is held and said once he is up, never before. Unknown, it goes as before
    asleep        any other reminder that comes due while he is asleep at home is held and delivered once
                  he is not (wake.hold_reminders)

Held reminders sit in STATE and go out through the same road as any due reminder, with their own client id,
so the reminder service's ledger and the hub's stay one.

Night (night_step): from wake.night_from until the wake time, asleep at home with a lamp on, every lamp goes
off (wake.lights_off). A lamp on again after that is him, and counts as a sign he is up.

wake.routine off stops all of it. Only the main hub runs it, never the standby.
"""

import asyncio
import datetime as dt
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from . import bedtime, proactive, settings

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_WAKE_STATE") or Path.home() / ".local" / "state" / "diablo" / "wake.json")
COPENHAGEN = ZoneInfo("Europe/Copenhagen")
ASLEEP, AWAKE, AWAY, UNKNOWN = "asleep", "awake", "away", "unknown"
TICK_S = 60
AFTER_CAP_S = 2 * 3600
NO_SIGN_S = 20 * 3600
LOOK_FRESH_S = 15 * 60
OWN_GRACE_S = 180
PLAY_AFTER_S = 5
STEPS_MIN = 20
DEFAULT_WAKE = dt.time(11, 0)
LEVEL_START, LEVEL_STEP, LEVEL_MAX = 15, 15, 70
KELVIN = 2200
MORNINGS_KEPT = 30
HELD_MOST = 50
MESSAGE_SOURCES = ("desktop", "phone", "voice", "telegram", "fleet", "web", "watch", "app")

WAKE_RE = re.compile(r"\b(?:(?:get|getting)\s+(?:yourself\s+)?up|wake\s+up|waking\s+up|rise\s+and\s+shine|out\s+of\s+bed"
                     r"|good\s+morning|stå\s+op|vågn\s+op)\b", re.I)
NOT_WAKE_RE = re.compile(r"\b(?:lights?[\s-]*(?:out|off)|bedtime|(?:go|going|get|head)\s+(?:ready\s+for\s+|to\s+)bed|to\s+sleep)\b",
                         re.I)

LINES = {
    "alarm": "Good morning",
    "title": "Diablo",
    "notify": "Good morning. It is time to wake up.",
}


def _number(key, low=0.0):
    try:
        return max(low, float(settings.get(key) or settings.DEFAULTS[key]))
    except (TypeError, ValueError):
        return float(settings.DEFAULTS[key])


def _clock(text, fallback=None):
    try:
        return dt.datetime.strptime(str(text).strip(), "%H:%M").time()
    except ValueError:
        return fallback


def config():
    return {
        "enabled": proactive.on(settings.get("wake.routine")),
        "time": str(settings.get("wake.time") or ""),
        "min_sleep_h": _number("wake.min_sleep_h"),
        "latest": str(settings.get("wake.latest") or settings.DEFAULTS["wake.latest"]),
        "escalate_min": _number("wake.escalate_min", 1.0),
        "recheck_min": _number("wake.recheck_min", 1.0),
        "look_min": _number("wake.look_min", 1.0),
        "still_min": _number("wake.still_min", 5.0),
        "night_from": str(settings.get("wake.night_from") or settings.DEFAULTS["wake.night_from"]),
        "lights_off": proactive.on(settings.get("wake.lights_off")),
        "hold": proactive.on(settings.get("wake.hold_reminders")),
        "playlist": str(settings.get("wake.playlist") or "").strip(),
    }


def is_wake_text(text):
    """Whether a reminder's text tells him to get up. One about going to bed that only mentions waking is not."""
    text = str(text or "")
    return bool(WAKE_RE.search(text)) and not NOT_WAKE_RE.search(text)


def wake_from(rows):
    """The time of his daily reminder to get up, the earliest counted from 04:00, or None without one."""
    found = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("recurrence") != "daily" or not is_wake_text(row.get("text")):
            continue
        match = bedtime.CLOCK_RE.search(str(row.get("next_local") or ""))
        if match:
            found.append(dt.time(int(match.group(1)), int(match.group(2))))
    if not found:
        return None
    return min(found, key=lambda t: ((t.hour - 4) % 24, t.minute))


def span(moment, wake, cfg):
    """The night this moment belongs to, as {key, night_from, wake, latest, end} with aware datetimes, or None in
    the day between the end of one morning and the next evening."""
    night_from = _clock(cfg["night_from"], dt.time(21, 0))
    latest = _clock(cfg["latest"], dt.time(14, 0))
    if (latest.hour, latest.minute) < (wake.hour, wake.minute):
        latest = wake
    day = moment.date() + dt.timedelta(days=1) if moment.time() >= night_from else moment.date()

    def at(date, clock):
        return dt.datetime.combine(date, clock, tzinfo=moment.tzinfo)

    found = {"key": day.isoformat(), "night_from": at(day - dt.timedelta(days=1), night_from), "wake": at(day, wake),
             "latest": at(day, latest)}
    found["end"] = found["latest"] + dt.timedelta(seconds=AFTER_CAP_S)
    if not found["night_from"] <= moment < found["end"]:
        return None
    return found


def judge(signals, now, cfg):
    """{state, why, onset, slept_s} from one look's signals:

    home     athome's state, phone the op front answer (bedtime.parse_front) or None, signs the awake signs as
             epochs, quiet_until the end of the grace after the routine's own phone action, when a screen it
             lit is no sign of him."""
    signs = [s for s in signals.get("signs") or () if s <= now]
    phone = signals.get("phone")
    if phone is not None and phone["screen_on"] and now >= float(signals.get("quiet_until") or 0):
        signs.append(now)
    onset = max(signs) if signs else None
    found = {"onset": onset, "slept_s": None}
    if signals.get("home") == AWAY:
        return dict(found, state=AWAY, why="his phone is not at home")
    if onset is not None and now - onset < cfg["still_min"] * 60:
        return dict(found, state=AWAKE, why="he was up within the last %d min" % (cfg["still_min"]))
    if phone is None:
        return dict(found, state=UNKNOWN, why="his phone did not answer")
    if signals.get("home") != "home":
        return dict(found, state=UNKNOWN, why="cannot tell whether he is home")
    if onset is None or now - onset > NO_SIGN_S:
        return dict(found, state=UNKNOWN, why="no sign of him for a day")
    return dict(found, state=ASLEEP, slept_s=now - onset, why="asleep at home for %.1f h" % ((now - onset) / 3600))


def plan(morning, look, now, night, cfg):
    """What the morning routine does on this look: wait, lights, brighten, soft_wake, on_own, woken or stale."""
    if now < night["wake"].timestamp() or morning.get("done"):
        return "wait"
    state = look["state"]
    if state == AWAKE:
        return "woken" if morning.get("lights_at") or morning.get("soft_at") else "on_own"
    if state != ASLEEP:
        return "stale"
    if not morning.get("lights_at"):
        enough = look["slept_s"] >= cfg["min_sleep_h"] * 3600
        return "lights" if enough or now >= night["latest"].timestamp() else "wait"
    if not morning.get("soft_at") and now - morning["lights_at"] >= cfg["escalate_min"] * 60:
        return "soft_wake"
    return "brighten"


def night_off(look, lamps_on, now, night, cfg):
    """Whether to switch the lamps off: night, asleep at home, a lamp on."""
    if not cfg["lights_off"] or not lamps_on or look["state"] != ASLEEP:
        return False
    return now < night["wake"].timestamp()


def hold_decision(text, look, morning, now, cfg, in_night=True):
    """What to do with a reminder that comes due: deliver, hold until he is up, or drop as he is already up."""
    if not cfg["enabled"]:
        return "deliver"
    fresh = look is not None and in_night and 0 <= now - look.get("at", 0) <= LOOK_FRESH_S
    state = look["state"] if fresh else UNKNOWN
    morning = morning or {}
    acted = bool(morning.get("lights_at") or morning.get("soft_at"))
    if is_wake_text(text):
        if morning.get("on_own"):
            return "drop"
        if state == ASLEEP or (acted and not morning.get("woke_at")):
            return "hold"
        if state == AWAKE and not acted:
            return "drop"
        return "deliver"
    if cfg["hold"] and state == ASLEEP:
        return "hold"
    return "deliver"


def level_for(morning, now, cfg):
    """How bright the wake light is now: LEVEL_START, one LEVEL_STEP more for each recheck since it came on."""
    lit = morning.get("lights_at") or now
    steps = int(max(0.0, now - lit) // (cfg["recheck_min"] * 60))
    return min(LEVEL_MAX, LEVEL_START + LEVEL_STEP * steps)


def load(path=None):
    try:
        found = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def save(state, path=None):
    path = Path(path or STATE)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)
    except OSError:
        logger.exception("could not keep the wake state")


def awake_signs(now, since):
    """Epochs since then at which something showed him up, from the hub's own records."""
    from . import checkins, db

    signs = []
    try:
        touched = checkins.last_touch()
        if touched:
            signs.append(float(touched))
    except Exception:
        logger.exception("wake: reading the desk failed")
    for message in db.messages_since(since):
        if message.get("role") == "user" and message.get("source") in MESSAGE_SOURCES and message.get("ts"):
            signs.append(float(message["ts"]))
    for row in db.health_records(["sleep", "steps"], since=since, until=now):
        if row["kind"] == "sleep":
            signs.append(float(row["end"]))
        elif float((row.get("data") or {}).get("count") or 0) >= STEPS_MIN:
            signs.append(float(row["end"]))
    return [s for s in signs if since <= s <= now]


def lamps_on():
    from . import hue

    return any(lamp["on"] and lamp.get("reachable", True) for lamp in hue.lamp_states())


def lights(action, level=None):
    from . import hue

    if action == "off":
        return str(hue.hue_light("off", "all"))
    return str(hue.hue_light("on", "all", brightness=level, temperature=KELVIN))


def playlist_spec(value):
    """The phone command that opens the wake playlist: a phone recipe by name, or a link. None without one."""
    from .modules import phone

    value = str(value or "").strip()
    if not value:
        return None
    try:
        if phone.RECIPE_RE.match(value) and value in phone.load_recipes():
            return phone.expand(value)
        return phone.validate_spec({"op": "activity", "action": phone.VIEW, "data": value, "label": "wake-up playlist"})
    except phone.CommandError as error:
        logger.warning("wake: the playlist %r cannot be opened: %s", value, error)
        return None


def opened(answer):
    """Whether a phone command really opened its screen, not only left a notification to tap."""
    if not isinstance(answer, dict) or answer.get("state") != "done":
        return False
    return "notification" not in str(answer.get("detail") or "")


def alarm_spec(now):
    from .modules import phone

    moment = dt.datetime.fromtimestamp(now + 60, COPENHAGEN)
    return phone.expand("alarm", {"hour": moment.hour, "minute": moment.minute, "label": LINES["alarm"]})


def _reminder_rows():
    from .modules import reminders

    return reminders.upcoming()


class Loop:
    """One look at a time. send runs a phone command spec; release delivers a held reminder."""

    def __init__(self, send, release=None, path=None, rows=None, signs=None, home=None, lamps=None, switch=None,
                 sleep=asyncio.sleep):
        from . import athome

        self.send = send
        self.release = release
        self.path = path
        self.rows = rows or _reminder_rows
        self.signs = signs or awake_signs
        self.home = home or (lambda: athome.look()["state"])
        self.lamps = lamps or lamps_on
        self.switch = switch or lights
        self.sleep = sleep
        self.lock = threading.RLock()
        self.wake = None
        self.wake_read = 0.0
        self.last = ""

    def wake_time(self, cfg, now):
        own = _clock(cfg["time"])
        if own:
            return own
        if self.wake is None or now - self.wake_read > bedtime.LIGHTS_TTL_S:
            try:
                self.wake = wake_from(self.rows()) or DEFAULT_WAKE
            except Exception:
                logger.exception("wake: reading the reminders failed")
                self.wake = self.wake or DEFAULT_WAKE
            self.wake_read = now
        return self.wake

    def state(self):
        with self.lock:
            return load(self.path)

    def keep(self, state):
        with self.lock:
            save(state, self.path)

    async def tick(self, now=None):
        now = time.time() if now is None else now
        cfg = config()
        if not cfg["enabled"]:
            self.last = "off"
            await self.release_all(now, "the routine is off")
            return self.last
        wake = await asyncio.to_thread(self.wake_time, cfg, now)
        night = span(dt.datetime.fromtimestamp(now, COPENHAGEN), wake, cfg)
        if night is None:
            self.last = "day"
            await self.release_all(now, "the night is over")
            return self.last
        state = self.state()
        if state.get("night") != night["key"]:
            state = self.new_night(state, night["key"])
        gap = (cfg["recheck_min"] if now >= night["wake"].timestamp() else cfg["look_min"]) * 60
        if now - float((state.get("look") or {}).get("at") or 0) < gap:
            return self.last
        look = await self.look(state, now, cfg)
        morning = state.setdefault("morning", {})
        await self.night_step(state, look, now, night, cfg)
        await self.morning_step(state, morning, look, now, night, cfg)
        self.keep(state)
        if look["state"] != ASLEEP:
            await self.release_all(now, look["why"])
        return self.last

    def new_night(self, state, key):
        old = state.get("morning")
        mornings = list(state.get("mornings") or [])
        if old and state.get("night"):
            mornings = (mornings + [dict(old, day=state["night"])])[-MORNINGS_KEPT:]
        return {"night": key, "morning": {}, "mornings": mornings, "held": state.get("held") or [],
                "last_sign": state.get("last_sign")}

    async def look(self, state, now, cfg):
        since = max(now - NO_SIGN_S, float(state.get("last_sign") or 0) - 1)
        try:
            home = await asyncio.to_thread(self.home)
        except Exception:
            logger.exception("wake: is he home failed")
            home = UNKNOWN
        phone = bedtime.parse_front(await self.send({"op": "front", "label": "sleep look"}))
        try:
            signs = await asyncio.to_thread(self.signs, now, since)
        except Exception:
            logger.exception("wake: reading the signs of him failed")
            signs = []
        if state.get("last_sign"):
            signs.append(float(state["last_sign"]))
        signs += [float(s) for s in state.get("lamp_signs") or ()]
        found = judge({"home": home, "phone": phone, "signs": signs, "quiet_until": state.get("quiet_until")}, now, cfg)
        if found["onset"]:
            state["last_sign"] = found["onset"]
        state["lamp_signs"] = []
        found["at"] = now
        state["look"] = found
        self.last = f"{found['state']}: {found['why']}"
        if found["state"] == UNKNOWN:
            logger.info("wake: cannot tell whether he sleeps, so nothing is done: %s", found["why"])
        else:
            logger.info("wake look: %s", self.last)
        return found

    async def night_step(self, state, look, now, night, cfg):
        if now >= night["wake"].timestamp() or not cfg["lights_off"]:
            return
        try:
            on = await asyncio.to_thread(self.lamps)
        except Exception:
            logger.exception("wake: reading the lamps failed")
            return
        if on and state.get("off_at"):
            state["lamp_signs"] = [now]
            state.pop("off_at", None)
            logger.info("wake: a lamp came on after the lamps went off: he is up")
            return
        if night_off(look, on, now, night, cfg):
            done = await asyncio.to_thread(self.switch, "off")
            state["off_at"] = now
            logger.info("wake: asleep at home with a lamp on, lamps off: %s", done)

    async def morning_step(self, state, morning, look, now, night, cfg):
        step = plan(morning, look, now, night, cfg)
        if step == "wait":
            return
        if step == "stale":
            morning.setdefault("stale", look["why"])
            return
        if step in ("on_own", "woken"):
            woke = look["onset"] or now
            morning.update(done=True, woke_at=woke, on_own=step == "on_own")
            logger.info("wake: he is up at %s, %s", dt.datetime.fromtimestamp(woke, COPENHAGEN).strftime("%H:%M"),
                        "on his own" if step == "on_own" else "after the wake routine")
            self.last = "up on his own" if step == "on_own" else "woken"
            return
        morning["slept_s"] = look["slept_s"]
        if step == "lights":
            morning["lights_at"] = now
        if step in ("lights", "brighten"):
            level = level_for(morning, now, cfg)
            if step == "lights" or level != morning.get("level"):
                done = await asyncio.to_thread(self.switch, "on", level)
                morning["level"] = level
                logger.info("wake: lamps on at %d%%: %s", level, done)
            self.last = f"waking him: lamps at {level}%"
            return
        morning["soft_at"] = now
        state["quiet_until"] = now + OWN_GRACE_S
        how = await self.soft_wake(now, cfg)
        morning["soft"] = how
        self.last = f"waking him: {how}"
        logger.info("wake: soft wake on his phone: %s", how)

    async def soft_wake(self, now, cfg):
        spec = playlist_spec(cfg["playlist"])
        if spec is not None:
            answer = await self.send(spec)
            if opened(answer):
                await self.sleep(PLAY_AFTER_S)
                await self.send({"op": "media_key", "key": "play", "label": "wake-up playlist play"})
                return "playlist"
            logger.info("wake: the playlist did not open: %s", (answer or {}).get("detail"))
        try:
            answer = await self.send(alarm_spec(now))
        except Exception:
            logger.exception("wake: the alarm could not be made")
            answer = None
        if opened(answer):
            return "alarm"
        answer = await self.send({"op": "notify", "title": LINES["title"], "text": LINES["notify"], "label": "wake-up"})
        return "notification" if isinstance(answer, dict) and answer.get("state") == "done" else "nothing reached the phone"

    def intercept(self, client_id, text, home_only=False, origin="", now=None):
        """What POST /v1/notify does with a due reminder: deliver, hold or drop. A held one is kept for release."""
        now = time.time() if now is None else now
        cfg = config()
        state = self.state()
        wake = self.wake_time(cfg, now)
        night = span(dt.datetime.fromtimestamp(now, COPENHAGEN), wake, cfg)
        same = night is not None and state.get("night") == night["key"]
        morning = state.get("morning") if same else {}
        what = hold_decision(text, state.get("look") if same else None, morning, now, cfg, in_night=same)
        if what == "drop":
            morning = state.setdefault("morning", {})
            if not morning.get("woke_at"):
                morning.update(on_own=True, woke_at=(state.get("look") or {}).get("onset") or now)
            morning["dropped"] = client_id
            self.keep(state)
            logger.info("wake: the reminder to get up stays quiet: he was already up")
        elif what == "hold":
            held = [h for h in state.get("held") or [] if h.get("client_id") != client_id]
            held.append({"client_id": client_id, "text": text, "home_only": bool(home_only), "origin": origin or "",
                         "at": now, "wake": is_wake_text(text)})
            state["held"] = held[-HELD_MOST:]
            self.keep(state)
            logger.info("wake: a reminder is held while he sleeps")
        return what

    def held(self, client_id):
        return any(h.get("client_id") == client_id for h in self.state().get("held") or [])

    async def release_all(self, now, why):
        state = self.state()
        held = state.get("held") or []
        if not held:
            return
        state["held"] = []
        self.keep(state)
        on_own = bool((state.get("morning") or {}).get("on_own"))
        for item in held:
            if item.get("wake") and on_own:
                logger.info("wake: a held reminder to get up is dropped: he woke on his own")
                continue
            if self.release is None:
                continue
            try:
                await self.release(item)
            except Exception:
                logger.exception("wake: releasing a held reminder failed")
        logger.info("wake: %d held reminder(s) released: %s", len(held), why)


_loop = None
_lock = threading.Lock()


def loop():
    return _loop


def status():
    return _loop.last if _loop else ""


def intercept(client_id, text, home_only=False, origin=""):
    """For POST /v1/notify: deliver when the routine does not run."""
    if _loop is None:
        return "deliver"
    if _loop.held(client_id):
        return "hold"
    return _loop.intercept(client_id, text, home_only, origin)


async def run(send, release):
    """The loop the hub starts with its phone command sender and the road a held reminder goes out by."""
    global _loop
    with _lock:
        _loop = Loop(send, release)
    while True:
        try:
            await _loop.tick()
        except Exception:
            logger.exception("wake look failed")
        await asyncio.sleep(TICK_S)
