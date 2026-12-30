"""The wake routine: he is woken only when he is asleep and has slept enough, and nothing is said into an empty room.

Asked on 2026-12-19, after a fixed 11:00 reminder told him to get up while he had been up on his own for a
while: read whether he sleeps before waking him, hold what comes due while he sleeps, and switch the lamps
off once he has fallen asleep with them on.

Is he asleep (look, judge):

    The watch's sleep records reach the hub only after he wakes: Fitbit writes a night into Health Connect
    once it is over, and the phone hands it on, so the night arrives in one batch, minutes to a day later.
    They cannot say that he sleeps now. What can is the absence of every sign of him being up, read live:

    awake signs   his phone's screen on (a phone command of op front, the bedtime look's road) unless a clock
                  app is in front or the routine lit it itself, a line he said or typed to Diablo, the pointer
                  or the window at his desk moving, steps, the end of a sleep the watch recorded, and lamps
                  that came on again after this routine switched them off
    asleep        at home (hub/athome.py), his phone answered with its screen off, and no awake sign for
                  wake.still_min minutes. He fell asleep at the last sign, so slept is the time since it
    unknown       the phone did not answer, home cannot be told, or nothing of him was seen for a day.
                  Unknown never wakes him, and it is logged. It does not end a night either: once he was seen
                  asleep he counts as asleep until a sign of him, or until the wake time

Every look is kept in STATE with the newest awake sign, so a restart keeps the night. The looks run from
wake.night_from until two hours after wake.latest, every wake.look_min minutes, every wake.recheck_min from
the wake time on. Asleep only acts from an hour before lights out (bedtime's, from his reminders), so a
quiet evening without the phone is never taken for the night.

The morning (plan):

    wake time     wake.time, else the time of his daily reminder that tells him to get up, else 11:00
    awake         he woke on his own: nothing is said, and the morning is kept as woken on his own, when
    asleep        once he has slept wake.min_sleep_h, or at wake.latest whatever he slept, the lamps come on
                  warm and low and grow brighter at each look. wake.escalate_min after that, still asleep,
                  his phone plays wake.playlist (a link such as a Spotify playlist, or a phone recipe's
                  name) and presses play; without one it sets an alarm a minute or two ahead, and when the
                  phone will not open either, it shows a notification
    too short     not slept enough yet: looked at again until he has, or until wake.latest

Reminders (intercept, from POST /v1/notify):

    wake          his daily reminder to get up, known by its id, is the routine's. Up on his own, it is
                  dropped. Asleep, or being woken, it is held and said once he is up, never before. Unknown,
                  it goes as before
    wakes him     any other reminder that may wake him (its awake condition is off) goes out at its minute
    asleep        the rest that comes due while he is asleep at home is held and delivered once
                  he is not (wake.hold_reminders). One about going to bed is dropped: he is there already

Held reminders sit in STATE and go out through the same road as any due reminder, with their own client id,
so the reminder service's ledger and the hub's stay one. They are gathered into one message with whatever else
was kept overnight (hub/gatekeeper.py, which asks asleep() here before it lets anything through). One he cannot do where he is
then waits with the reminders (hub/parts/reminders/place.py). Any other the hub still holds is given up after GIVE_UP_S.

Night (night_step): from an hour before lights out until the wake time, asleep at home with a lamp on, every
lamp goes off (wake.lights_off). A lamp on again after they really went off is him, and counts as a sign he
is up.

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
from ... import gatekeeper, loops, origin as origins, owner, parts, settings
from . import bedtime

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_WAKE_STATE") or Path.home() / ".local" / "state" / "diablo" / "wake.json")
ZONE = owner.zone()
ASLEEP, AWAKE, AWAY, UNKNOWN = "asleep", "awake", "away", "unknown"
TICK_S = 60
AFTER_CAP_S = 2 * 3600
NO_SIGN_S = 20 * 3600
LOOK_FRESH_S = 15 * 60
BED_EARLY_S = 3600
RING_S = 60
PLAY_AFTER_S = 5
STEPS_MIN = 20
GIVE_UP_S = 14 * 3600
EARLY_S = 15 * 60
RETRY_S = 300
DEFAULT_WAKE = dt.time(11, 0)
LEVEL_START, LEVEL_STEP, LEVEL_MAX = 15, 15, 70
KELVIN = 2200
MORNINGS_KEPT = 30
HELD_MOST = 50
MESSAGE_SOURCES = ("desktop", "phone", "voice", "telegram", "fleet", "web", "watch", "app")
MORNING_KEYS = ("on_own", "woke_at", "dropped")

WAKE_RE = re.compile(r"\b(?:(?:get|getting)\s+(?:yourself\s+)?up|wake\s+up|waking\s+up|rise\s+and\s+shine|out\s+of\s+bed"
                     r"|good\s+morning|stå\s+op|vågn\s+op)\b", re.I)
BED_RE = re.compile(r"\b(?:lights?[\s-]*(?:out|off)|bedtime|(?:go|going|get|getting|head)\s+(?:ready\s+for\s+|to\s+)bed"
                    r"|to\s+sleep|winding\s+down|wind\s+down)\b", re.I)
CLOCK_APP_RE = re.compile(r"clock|alarm", re.I)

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
        "enabled": settings.is_on(settings.get("wake.routine")),
        "time": str(settings.get("wake.time") or ""),
        "min_sleep_h": _number("wake.min_sleep_h"),
        "latest": str(settings.get("wake.latest") or settings.DEFAULTS["wake.latest"]),
        "escalate_min": _number("wake.escalate_min", 1.0),
        "recheck_min": _number("wake.recheck_min", 1.0),
        "look_min": _number("wake.look_min", 1.0),
        "still_min": _number("wake.still_min", 5.0),
        "night_from": str(settings.get("wake.night_from") or settings.DEFAULTS["wake.night_from"]),
        "lights_off": settings.is_on(settings.get("wake.lights_off")),
        "hold": settings.is_on(settings.get("wake.hold_reminders")),
        "playlist": str(settings.get("wake.playlist") or "").strip(),
    }


def is_wake_text(text):
    """Whether a reminder's text tells him to get up. One about going to bed that only mentions waking is not."""
    text = str(text or "")
    return bool(WAKE_RE.search(text)) and not BED_RE.search(text)


def is_bed_text(text):
    return bool(BED_RE.search(str(text or "")))


def wake_from(rows):
    """His daily reminder to get up as (time, reminder id), the earliest counted from 04:00, or None without one."""
    found = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("recurrence") != "daily" or not is_wake_text(row.get("text")):
            continue
        match = bedtime.CLOCK_RE.search(str(row.get("next_local") or ""))
        if match:
            found.append((dt.time(int(match.group(1)), int(match.group(2))), row.get("id")))
    if not found:
        return None
    return min(found, key=lambda item: ((item[0].hour - 4) % 24, item[0].minute))


def reminder_id(client_id):
    found = re.match(r"^remind-task-(\d+)-", str(client_id or ""))
    return int(found.group(1)) if found else None


def is_wake(client_id, text, wake_id):
    """Whether this due reminder is his daily one to get up: by its id when the reminders could be read."""
    if wake_id is not None:
        return reminder_id(client_id) == wake_id
    return is_wake_text(text)


def span(moment, wake, cfg, lights_out=None):
    """The night this moment belongs to, as {key, night_from, bed, wake, latest, end} with aware datetimes, or None
    in the day between the end of one morning and the next evening. Asleep only acts from bed on."""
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
    found["bed"] = found["night_from"]
    if lights_out is not None:
        out = at(day - dt.timedelta(days=1) if lights_out.hour >= 12 else day, lights_out)
        found["bed"] = min(max(found["night_from"], out - dt.timedelta(seconds=BED_EARLY_S)), found["wake"])
    if not found["night_from"] <= moment < found["end"]:
        return None
    return found


def judge(signals, now, cfg):
    """{state, why, onset, slept_s} from one look's signals:

    home     athome's state, phone the op front answer (bedtime.parse_front) or None, signs the awake signs as
             epochs, quiet_until the end of the grace after the routine's own phone action, when a screen it
             lit is no sign of him. A clock app in front is an alarm ringing, not him."""
    signs = [s for s in signals.get("signs") or () if s <= now]
    phone = signals.get("phone")
    ringing = phone is not None and bool(CLOCK_APP_RE.search(f"{phone.get('package') or ''} {phone.get('label') or ''}"))
    if phone is not None and phone["screen_on"] and not ringing and now >= float(signals.get("quiet_until") or 0):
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
    """Whether to switch the lamps off: from bed until the wake time, asleep at home, a lamp on."""
    if not cfg["lights_off"] or not lamps_on or look["state"] != ASLEEP:
        return False
    return night["bed"].timestamp() <= now < night["wake"].timestamp()


def hold_decision(wake, text, look, morning, now, cfg, night=None):
    """What to do with a reminder that comes due: deliver, hold until he is up, or drop. wake says it is his daily
    reminder to get up; night is the span now is in, or None."""
    if not cfg["enabled"] or night is None:
        return "deliver"
    fresh = look is not None and 0 <= now - look.get("at", 0) <= LOOK_FRESH_S
    state = look["state"] if fresh else UNKNOWN
    morning = morning or {}
    acted = bool(morning.get("lights_at") or morning.get("soft_at"))
    if wake:
        if morning.get("on_own"):
            return "drop"
        if state == ASLEEP or (acted and not morning.get("woke_at") and state == AWAKE):
            return "hold"
        if state == AWAKE and not acted:
            return "drop"
        return "deliver"
    if state != ASLEEP or now < night["bed"].timestamp():
        return "deliver"
    if is_bed_text(text):
        return "drop"
    return "hold" if cfg["hold"] else "deliver"


def settled(look, sure, night, now):
    """The look to go by between bed and the wake time: when it says nothing, or is old, what the last one that did say
    something said, if that was asleep."""
    fresh = look is not None and 0 <= now - look.get("at", 0) <= LOOK_FRESH_S
    if night is None or fresh and look["state"] != UNKNOWN or now >= night["wake"].timestamp():
        return look
    return dict(look or {}, state=ASLEEP, at=now) if (sure or {}).get("state") == ASLEEP else look


def level_for(morning, now, cfg):
    """How bright the wake light is now: LEVEL_START, one LEVEL_STEP more for each recheck since it came on."""
    lit = morning.get("lights_at") or now
    steps = int(max(0.0, now - lit) // (cfg["recheck_min"] * 60))
    return min(LEVEL_MAX, LEVEL_START + LEVEL_STEP * steps)


def own_grace(now, cfg):
    """Until when a screen the routine lit itself is no sign of him: past the next look, with the ring."""
    return now + 2 * cfg["recheck_min"] * 60 + RING_S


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
    from ... import db

    signs = []
    try:
        checkins = parts.other("desktop", "checkins")
        touched = checkins and checkins.last_touch()
        if touched:
            signs.append(float(touched))
    except Exception:
        logger.exception("wake: reading the desk failed")
    for message in db.messages_since(since):
        if message.get("role") == "user" and (message.get("source") in MESSAGE_SOURCES or origins.from_chat_app((message.get("meta") or {}).get("origin") or {})) and message.get("ts"):
            signs.append(float(message["ts"]))
    for row in [row for hook in parts.hooks("health records") for row in hook(["sleep", "steps"], since=since, until=now)]:
        if row["kind"] == "sleep":
            signs.append(float(row["end"]))
        elif float((row.get("data") or {}).get("count") or 0) >= STEPS_MIN:
            signs.append(float(row["end"]))
    return [s for s in signs if since <= s <= now]


def lamps_on():
    hue = parts.other("hue", "hue")
    return bool(hue) and any(lamp["on"] and lamp.get("reachable", True) for lamp in hue.lamp_states())


def lights(action, level=None):
    """(whether every lamp did it, what the bridge said)."""
    hue = parts.other("hue", "hue")
    if hue is None:
        return False, "this hub has no lamps"
    if action == "off":
        done = hue.hue_light("off", "all")
    else:
        done = hue.hue_light("on", "all", brightness=level, temperature=KELVIN)
    return not done.failed() and not done.missed, str(done)


def playlist_spec(value):
    """The phone command that opens the wake playlist: a phone recipe by name, or a link. None without one."""
    from . import phone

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


def alarm_moment(now):
    """The minute the soft alarm rings: at least a minute ahead, so the phone never sets it for tomorrow."""
    return dt.datetime.fromtimestamp(now + 120, ZONE).replace(second=0, microsecond=0)


def alarm_spec(now):
    from . import phone

    moment = alarm_moment(now)
    return phone.expand("alarm", {"hour": moment.hour, "minute": moment.minute, "label": LINES["alarm"]})


def _reminder_rows():
    reminders = parts.other("reminders", "reminders")
    return reminders.upcoming() if reminders else []


class Loop:
    """One look at a time. send runs a phone command spec; release hands a held reminder on and returns the answer, and
    flush sends what was handed on, as one message."""

    flush = None

    def __init__(self, send, release=None, path=None, rows=None, signs=None, home=None, lamps=None, switch=None,
                 sleep=asyncio.sleep):
        from ... import athome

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
        self.known = None
        self.known_at = 0.0
        self.last = ""

    def reminders(self, now):
        """{wake, wake_id, lights_out} read from his reminders, kept for bedtime.LIGHTS_TTL_S."""
        if self.known is None or now - self.known_at > bedtime.LIGHTS_TTL_S:
            try:
                rows = self.rows()
            except Exception:
                logger.exception("wake: reading the reminders failed")
                rows = None
            if rows is not None or self.known is None:
                found = wake_from(rows)
                self.known = {"wake": found[0] if found else None, "wake_id": found[1] if found else None,
                              "lights_out": bedtime.lights_out_from(rows)}
            self.known_at = now
        return self.known

    def night_of(self, cfg, now):
        known = self.reminders(now)
        wake = _clock(cfg["time"]) or known["wake"] or DEFAULT_WAKE
        lights_out = known["lights_out"] or _clock(settings.get("bedtime.lights_out"))
        return span(dt.datetime.fromtimestamp(now, ZONE), wake, cfg, lights_out), known["wake_id"]

    def state(self):
        with self.lock:
            return load(self.path)

    def keep(self, state):
        with self.lock:
            save(state, self.path)

    def keep_look(self, state):
        """Saves a look's state without undoing what intercept or a release wrote while the look ran."""
        with self.lock:
            disk = load(self.path)
            state["held"] = disk.get("held") or []
            if disk.get("night") == state.get("night"):
                theirs = disk.get("morning") or {}
                mine = state.setdefault("morning", {})
                for key in MORNING_KEYS:
                    if key in theirs and key not in mine:
                        mine[key] = theirs[key]
            save(state, self.path)

    async def tick(self, now=None):
        now = time.time() if now is None else now
        cfg = config()
        if not cfg["enabled"]:
            self.last = "off"
            await self.release_all(now, "the routine is off")
            return self.last
        night, _ = await asyncio.to_thread(self.night_of, cfg, now)
        if night is None:
            self.last = "day"
            await self.release_all(now, "the night is over")
            return self.last
        state = self.state()
        if state.get("night") != night["key"]:
            state = self.new_night(state, night["key"])
            self.keep_look(state)
        gap = (cfg["recheck_min"] if now >= night["wake"].timestamp() else cfg["look_min"]) * 60
        if now - float((state.get("look") or {}).get("at") or 0) < gap:
            if state.get("held") and not self.sleeps(state, night, now):
                await self.release_all(now, "he is not asleep")
            return self.last
        look = await self.look(state, now, cfg)
        morning = state.setdefault("morning", {})
        await self.night_step(state, look, now, night, cfg)
        await self.morning_step(state, morning, look, now, night, cfg)
        self.keep_look(state)
        if not self.sleeps(state, night, now):
            await self.release_all(now, look["why"])
        return self.last

    def sleeps(self, state, night, now):
        look = settled(state.get("look"), state.get("sure"), night, now)
        return (look or {}).get("state") == ASLEEP

    def asleep(self, now=None):
        """Whether he sleeps now, by the newest look and by any line of his since."""
        now = time.time() if now is None else now
        cfg = config()
        if not cfg["enabled"] or not cfg["hold"]:
            return False
        night, _ = self.night_of(cfg, now)
        state = self.state()
        if night is None or state.get("night") != night["key"] or now < night["bed"].timestamp():
            return False
        look = settled(state.get("look"), state.get("sure"), night, now)
        if hold_decision(False, "", look, state.get("morning"), now, cfg, night) != "hold":
            return False
        return not said_since(float((state.get("look") or {}).get("at") or now), now)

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
        if found["state"] != UNKNOWN:
            state["sure"] = {"state": found["state"], "at": now}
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
            ok, said = await asyncio.to_thread(self.switch, "off")
            if ok:
                state["off_at"] = now
            logger.info("wake: asleep at home with a lamp on, lamps off%s: %s", "" if ok else " failed", said)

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
            logger.info("wake: he is up at %s, %s", dt.datetime.fromtimestamp(woke, ZONE).strftime("%H:%M"),
                        "on his own" if step == "on_own" else "after the wake routine")
            self.last = "up on his own" if step == "on_own" else "woken"
            return
        morning["slept_s"] = look["slept_s"]
        if step == "lights":
            morning["lights_at"] = now
        if step in ("lights", "brighten"):
            level = level_for(morning, now, cfg)
            if step == "lights" or level != morning.get("level"):
                ok, said = await asyncio.to_thread(self.switch, "on", level)
                morning["level"] = level
                logger.info("wake: lamps on at %d%%%s: %s", level, "" if ok else " failed", said)
            self.last = f"waking him: lamps at {level}%"
            return
        morning["soft_at"] = now
        state["quiet_until"] = own_grace(now, cfg)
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
        answer = await gatekeeper.ping({"op": "notify", "title": LINES["title"], "text": LINES["notify"], "label": "wake-up"},
                                       "wake-up", send=self.send, urgent=True)
        return "notification" if isinstance(answer, dict) and answer.get("state") == "done" else "nothing reached the phone"

    def intercept(self, client_id, text, home_only=False, origin="", now=None, conditions=None):
        """What POST /v1/notify does with a due reminder: deliver, hold or drop. A held one is kept for release. One set to wake
        him goes out at its minute unless it is the daily one the routine stands in for, and one well before the routine's own
        time is not that, whatever its words."""
        now = time.time() if now is None else now
        cfg = config()
        night, wake_id = self.night_of(cfg, now)
        wake = is_wake(client_id, text, wake_id)
        early = wake_id is None and night is not None and now < night["wake"].timestamp() - EARLY_S
        if (early or not wake) and (conditions or {}).get("awake") is False:
            return "deliver"
        with self.lock:
            if any(h.get("client_id") == client_id for h in load(self.path).get("held") or []):
                return "hold"
            state = load(self.path)
            same = night is not None and state.get("night") == night["key"]
            morning = state.get("morning") if same else {}
            look = settled(state.get("look"), state.get("sure"), night, now) if same else None
            what = hold_decision(wake, text, look, morning, now, cfg,
                                 night if same else None)
            if what == "drop":
                if wake:
                    morning = state.setdefault("morning", {})
                    if not morning.get("woke_at"):
                        morning.update(on_own=True, woke_at=(state.get("look") or {}).get("onset") or now)
                    morning["dropped"] = client_id
                save(state, self.path)
                logger.info("wake: a due reminder stays quiet: %s", "he was already up" if wake else "he is in bed already")
            elif what == "hold":
                held = list(state.get("held") or [])
                held.append({"client_id": client_id, "text": text, "home_only": bool(home_only), "origin": origin or "",
                             "at": now, "wake": wake, **({"conditions": conditions} if conditions else {})})
                state["held"] = held[-HELD_MOST:]
                save(state, self.path)
                logger.info("wake: a reminder is held while he sleeps")
        return what

    async def release_all(self, now, why):
        if self.release is None:
            return
        with self.lock:
            state = load(self.path)
            held = state.get("held") or []
            due = [h for h in held if float(h.get("retry_at") or 0) <= now]
            if not due:
                return
            state["held"] = [h for h in held if h not in due]
            save(state, self.path)
        on_own = bool((state.get("morning") or {}).get("on_own"))
        back, sent = [], 0
        for item in due:
            if item.get("wake") and on_own:
                logger.info("wake: a held reminder to get up is dropped: he woke on his own")
                continue
            try:
                answer = await self.release(item)
            except Exception:
                logger.exception("wake: releasing a held reminder failed, kept for the next look")
                back.append(dict(item, retry_at=now + RETRY_S))
                continue
            if isinstance(answer, dict) and answer.get("kept"):
                continue
            if isinstance(answer, dict) and answer.get("held"):
                if now - float(item.get("at") or now) >= GIVE_UP_S:
                    logger.info("wake: a held reminder for when he is home is given up: he was not home in time")
                    continue
                back.append(dict(item, retry_at=now + float(answer.get("retry_s") or RETRY_S)))
                continue
            sent += 1
        if back:
            with self.lock:
                state = load(self.path)
                state["held"] = (list(state.get("held") or []) + back)[-HELD_MOST:]
                save(state, self.path)
        if sent and self.flush is not None:
            await self.flush(now)
        logger.info("wake: %d held reminder(s) released, %d kept: %s", sent, len(back), why)

    async def let_go(self):
        """Its part goes off, and nothing looks at what is held any more: all of it goes out now, wherever he is."""
        with self.lock:
            state = load(self.path)
            state["held"] = [dict(item, retry_at=0, home_only=False) for item in state.get("held") or []]
            save(state, self.path)
        await self.release_all(time.time(), "the part is off")


_loop = None
_lock = threading.Lock()


def loop():
    return _loop


def status():
    return _loop.last if _loop else ""


def asleep(now=None):
    """For the gatekeeper: whether he sleeps now. A hub that does not run the routine never knows."""
    return _loop is not None and _loop.asleep(now)


def said_since(at, now):
    from ... import db

    return any(m.get("role") == "user" and origins.is_turn(m) and at < float(m.get("ts") or 0) <= now for m in db.messages_since(at))


def intercept(client_id, text, home_only=False, origin="", conditions=None):
    """For POST /v1/notify: deliver when the routine does not run."""
    if _loop is None:
        return "deliver"
    return _loop.intercept(client_id, text, home_only, origin, conditions=conditions)


async def due(notice):
    """What a reminder that comes due asks first: nothing when it may go out, or why it does not."""
    what = await asyncio.to_thread(intercept, notice.client_id, notice.text, notice.home_only, notice.origin, notice.conditions)
    return {"drop": {"skipped": "he was already up"}, "hold": {"asleep": True}}.get(what)


async def release(item):
    """A reminder the routine held while he slept goes out the way it would have when it came due. An answer
    of held keeps it with the routine for later, one of kept says that the reminders part has it."""
    from ... import notices

    return await notices.send(notices.Notice(text=item["text"].strip(), kind="reminder", origin=item.get("origin") or "",
                                             client_id=item["client_id"], home_only=bool(item.get("home_only")), conditions=item.get("conditions"),
                                             again=True, gather=True))


async def run():
    """The loop the hub starts."""
    global _loop
    from . import phone

    with _lock:
        _loop = Loop(phone.send, release)
        _loop.flush = gatekeeper.flush
    while True:
        try:
            await _loop.tick()
        except Exception:
            logger.exception("wake look failed")
        if not await loops.rest(TICK_S):
            await _loop.let_go()
            return
