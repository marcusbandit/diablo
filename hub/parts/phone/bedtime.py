"""Bedtime reading: Milim tells him to finish the chapter and sleep when he reads in bed past lights out.

The owner asked on 2026-12-11: "remind me on my phone if you can see that I'm reading manhwa for a long
time ... I enjoy your presence everywhere, so why not just use that presence."

Lights out is read from his reminders: the daily one whose text says lights out (reminder text such as
"Lights out. Finish the chapter..."), so the nudge follows the schedule when he moves it. Without one,
bedtime.lights_out holds the time. From lights out until the never window (bedtime.never, 11:00-02:00)
begins, the hub asks his phone which app is in front and since when, a phone command of op front
answered by Diablo next from Android's usage events (Usage access, which he grants once). The look comes
every bedtime.poll_min minutes while the screen was on at the last look and every bedtime.idle_min while
it was off or the phone did not answer.

A reader is a manga, manhwa or webtoon app (READERS and READER_RE), or a browser while bedtime.browsers is
on, since which site a browser shows cannot be read without accessibility access. Once a reader has been
in front with the screen on for bedtime.after_min minutes counted from lights out, Milim sends one push to
his phone (a phone command of op notify), and the same line lands in the main conversation as hers. At
most one more comes bedtime.again_min minutes later while he still reads; then nothing more that night.
The night's nudges are kept in STATE, so a restart never sends a third. A nudge the phone claimed counts even
when its answer comes late; one the phone refuses (notifications off) stops the nudges for that night.

When something is planned for the morning (hub/upcoming.py), a nudge ends on it and on how much sleep it
leaves, unless he was told this evening already, and the line that promises a late morning is picked only when the morning is known to be free.

Each answer is kept in STATE as front with when it came, so a due reminder at that hour is worded for the app
in front (hub/parts/reminders/reminderfit.py).

bedtime.reading turns it off; it shows under On his own in the central card's Settings. Only the main
hub runs it, never the standby.
"""

import asyncio
import datetime as dt
import json
import logging
import os
import random
import re
import threading
import time
from pathlib import Path
from ... import athome, deskbox, gatekeeper, loops, owner, parts, personas, settings, upcoming

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_BEDTIME_STATE") or Path.home() / ".local" / "state" / "diablo" / "bedtime.json")
ZONE = owner.zone()
KIND = "bedtime"
TICK_S = 30
LIGHTS_TTL_S = 900
MAX_NUDGES = 2

LIGHTS_RE = re.compile(r"\blights?[\s-]*(?:out|off)\b", re.I)
CLOCK_RE = re.compile(r"T(\d{2}):(\d{2})")
READERS = {
    "com.naver.linewebtoon", "com.naver.webtoon", "com.lezhin.comics", "com.kakao.page", "com.kakaoent.kakaowebtoon",
    "com.tappytoon.tappytoon", "com.tapastic", "net.manta.comic", "com.webcomics.manga", "com.mangadex",
    "eu.kanade.tachiyomi", "eu.kanade.tachiyomi.sy", "eu.kanade.tachiyomi.j2k", "app.mihon", "app.komikku",
    "org.koitharu.kotatsu", "xyz.jmir.tachiyomi.mi", "xyz.nulldev.manhwa", "com.dark.animetailv2", "com.dark.animetail",
    "xyz.secozzi.aniyomi", "com.pocketcomics.android", "com.comikey.comikey", "com.shueisha.mangaplus",
    "jp.co.shueisha.mangaplus",
}
READER_RE = re.compile(r"manga|manhwa|manhua|webtoon|comic|tachiyomi|mihon|kotatsu|komikku|aniyomi|animetail|"
                       r"tapas|lezhin|manta\b|kakaopage", re.I)
BROWSERS = {
    "com.android.chrome", "com.chrome.beta", "com.chrome.dev", "com.chrome.canary", "org.mozilla.firefox",
    "org.mozilla.firefox_beta", "org.mozilla.fenix", "org.mozilla.focus", "com.brave.browser",
    "com.sec.android.app.sbrowser", "com.opera.browser", "com.opera.gx", "com.microsoft.emmx",
    "com.duckduckgo.mobile.android", "com.kiwibrowser.browser", "com.vivaldi.browser", "app.vanadium.browser",
    "org.chromium.chrome", "org.bromite.bromite", "com.cromite.cromite", "io.github.forkmaintainers.iceraven",
}
BROWSER_RE = re.compile(r"\bbrowser\b", re.I)

LINES = {
    "first": ("Good chapter? Finish this one, then get some sleep.",
              "Past lights out. Wrap up the chapter you're on and go to sleep."),
    "free": ("Finish this chapter and sleep. You'll wake up fresh at eleven.",),
    "again": ("That was more than one chapter. Phone down now and get some sleep.",
              "The next chapter can wait. Put the phone down now and go to sleep."),
}
TITLE = "Milim"


def _number(key, low=0.0):
    try:
        return max(low, float(settings.get(key) or settings.DEFAULTS[key]))
    except (TypeError, ValueError):
        return float(settings.DEFAULTS[key])


def config():
    return {
        "enabled": settings.is_on(settings.get("bedtime.reading")),
        "browsers": settings.is_on(settings.get("bedtime.browsers")),
        "after_min": _number("bedtime.after_min", 1.0),
        "again_min": _number("bedtime.again_min", 1.0),
        "poll_min": _number("bedtime.poll_min", 0.5),
        "idle_min": _number("bedtime.idle_min", 0.5),
        "never": str(settings.get("bedtime.never") or ""),
        "lights_out": str(settings.get("bedtime.lights_out") or ""),
    }


def view():
    return {"reading": config()["enabled"]}


def change(on):
    if isinstance(on, bool):
        settings.set_setting("bedtime.reading", "on" if on else "off")
    return view()


def _clock(text):
    try:
        return dt.datetime.strptime(str(text).strip(), "%H:%M").time()
    except ValueError:
        return None


def lights_out_from(rows):
    """The lights out time from his reminders: a daily one whose text says lights out. With several,
    the latest in the night (counted from noon), so the last word of the evening wins. One that was moved for a day counts at its
    own time. None without one."""
    found = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("recurrence") != "daily" or not LIGHTS_RE.search(str(row.get("text") or "")):
            continue
        slot = (row.get("plan") or {}).get("slot")
        match = CLOCK_RE.search(f"T{dt.datetime.fromtimestamp(slot, ZONE):%H:%M}" if slot else str(row.get("next_local") or ""))
        if match:
            found.append(dt.time(int(match.group(1)), int(match.group(2))))
    if not found:
        return None
    return max(found, key=lambda t: ((t.hour - 12) % 24, t.minute))


def window(moment, lights, never):
    """The night this moment belongs to as (lights out, end), both aware datetimes, or None when it is
    not a time to nudge: before lights out, or once the never window has begun after it."""
    begin = moment.replace(hour=lights.hour, minute=lights.minute, second=0, microsecond=0)
    if begin > moment:
        begin -= dt.timedelta(days=1)
    try:
        start = dt.datetime.strptime(str(never).split("-", 1)[0].strip(), "%H:%M").time()
    except ValueError:
        start = dt.time(11, 0)
    end = begin.replace(hour=start.hour, minute=start.minute)
    if end <= begin:
        end += dt.timedelta(days=1)
    if not begin <= moment < end or deskbox.at_night(never, moment):
        return None
    return begin, end


def kind_of(app, browsers=True):
    """reader, browser or None for an app in front ({"package", "label"})."""
    package = str((app or {}).get("package") or "")
    label = str((app or {}).get("label") or "")
    if not package:
        return None
    if package in READERS or READER_RE.search(package) or READER_RE.search(label):
        return "reader"
    if browsers and (package in BROWSERS or BROWSER_RE.search(label)):
        return "browser"
    return None


def parse_front(answer):
    """The phone's answer to op front as {"screen_on", "package", "label", "since"}, or None when it did not run."""
    if not isinstance(answer, dict) or answer.get("state") != "done":
        return None
    try:
        found = json.loads(answer.get("detail") or "")
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    since = found.get("since")
    return {"screen_on": found.get("screen_on") is True, "package": str(found.get("package") or ""),
            "label": str(found.get("label") or ""),
            "since": float(since) if isinstance(since, (int, float)) and not isinstance(since, bool) else None}


def decide(front, nudges, begin_ts, now, cfg):
    """Which nudge to send now, "first" or "again", or the reason for none, as (line kind, why)."""
    if len(nudges) >= MAX_NUDGES:
        return None, "done for the night"
    if front is None:
        return None, "the phone did not say what is in front"
    if not front["screen_on"]:
        return None, "the screen is off"
    kind = kind_of(front, cfg["browsers"])
    if kind is None:
        return None, f"{front['label'] or front['package'] or 'nothing'} is not a reader"
    if nudges:
        if now - nudges[-1] < cfg["again_min"] * 60:
            return None, "waiting before the second nudge"
        return "again", f"still reading in {front['label'] or front['package']}"
    if front["since"] is None:
        return None, "the phone did not say since when"
    reading = now - max(front["since"], begin_ts)
    if reading < cfg["after_min"] * 60:
        return None, f"reading for {int(reading // 60)} min"
    return "first", f"reading in {front['label'] or front['package']} for {int(reading // 60)} min"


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
        logger.exception("could not keep the bedtime state")


class Loop:
    """One look at a time; send runs a phone command spec and returns the queue's answer."""

    def __init__(self, send, path=None, rows=None, store=None, rng=random, plan=None):
        self.send = send
        self.path = path
        self.plan = plan or (lambda now: upcoming.evening_words(f"nudge {now}", now))
        self.rows = rows or _reminder_rows
        self.store = store or _store
        self.rng = rng
        self.lights = None
        self.lights_at = 0.0
        self.last = ""

    def lights_out(self, cfg, now):
        if self.lights is None or now - self.lights_at > LIGHTS_TTL_S:
            try:
                found = lights_out_from(self.rows())
            except Exception:
                logger.exception("bedtime: reading the reminders failed")
                found = None
            self.lights = found or _clock(cfg["lights_out"]) or dt.time(3, 15)
            self.lights_at = now
        return self.lights

    async def tick(self, now=None):
        now = time.time() if now is None else now
        cfg = config()
        if not cfg["enabled"]:
            self.last = "off"
            return self.last
        lights = await asyncio.to_thread(self.lights_out, cfg, now)
        moment = dt.datetime.fromtimestamp(now, ZONE)
        night = window(moment, lights, cfg["never"])
        if night is None:
            self.last = "not the night"
            return self.last
        key = night[0].date().isoformat()
        state = load(self.path)
        if state.get("night") != key:
            state = {"night": key, "nudges": [], "looked": 0.0, "screen_on": False}
        nudges = [float(n) for n in state.get("nudges") or []]
        if len(nudges) >= MAX_NUDGES or state.get("refused"):
            self.last = state.get("refused") or "done for the night"
            return self.last
        gap = (cfg["poll_min"] if state.get("screen_on") else cfg["idle_min"]) * 60
        if now - float(state.get("looked") or 0.0) < gap:
            return self.last
        state["looked"] = now
        front = parse_front(await self.send({"op": "front", "label": "bedtime look"}))
        state["screen_on"] = bool(front and front["screen_on"])
        if front is not None:
            state["front"] = dict(front, at=now)
        which, why = decide(front, nudges, night[0].timestamp(), now, cfg)
        self.last = why
        if which:
            line = await asyncio.to_thread(nudge_line, which, now, self.plan, self.rng)
            answer = await gatekeeper.ping({"op": "notify", "title": TITLE, "text": line, "label": "bedtime nudge"}, "bedtime",
                                           send=self.send, up=True, need=athome.Need(athome.HOME), ask=state.get("where_asked") != len(nudges))
            state["where_asked"] = len(nudges)
            answer = answer if isinstance(answer, dict) else {}
            if answer.get("state") == "failed":
                state["refused"] = f"the phone would not show the nudge tonight: {answer.get('detail') or 'no reason given'}"
                self.last = state["refused"]
            elif answer.get("state") == "done" or (answer.get("state") == "pending" and answer.get("claimed")):
                state["nudges"] = nudges + [now]
                await asyncio.to_thread(upcoming.told_him, f"nudge {now}")
                self.last = f"nudged: {why}"
                try:
                    await asyncio.to_thread(self.store, line)
                except Exception:
                    logger.exception("bedtime: keeping the nudge in the conversation failed")
            else:
                self.last = f"the nudge did not reach the phone: {answer.get('detail') or 'no answer'}"
        save(state, self.path)
        return self.last


def nudge_line(which, now, plan, rng=random):
    """The nudge, ending on the morning's first plan when there is one. A late morning is promised only when
    the morning is known to be free: plan() gives "" for that and None when it could not tell."""
    try:
        morning = plan(now)
    except Exception:
        logger.exception("bedtime: reading the morning's plan failed")
        morning = None
    choices = LINES[which] + (LINES["free"] if morning == "" and which == "first" else ())
    return " ".join(part for part in (rng.choice(choices), morning) if part)


def _reminder_rows():
    reminders = parts.other("reminders", "reminders")
    return reminders.upcoming() if reminders else []


def _store(line):
    from ... import deliver

    deliver.store(line, KIND, meta={"pushed": False, "persona": personas.MILIM})
    personas.spoke(personas.MILIM)


_loop = None
_lock = threading.Lock()


def status():
    return _loop.last if _loop else ""


async def run():
    """The loop the hub starts."""
    global _loop
    from . import phone

    with _lock:
        _loop = Loop(phone.send)
    while True:
        try:
            await _loop.tick()
        except Exception:
            logger.exception("bedtime look failed")
        if not await loops.rest(TICK_S):
            return
