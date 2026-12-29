"""Due reminders worded for what he is doing when they reach him.

Found on 2026-12-18: a lights out reminder whose text said to finish the chapter and put the phone down
was said aloud while he sat at the desk watching a video in the browser, with the phone unused. The
reminder's own words assume a moment; the moment it comes due can be another.

Before hub/parts/reminders/duereminders.py says a due reminder at the desk, puts its card up or pings the phone, fit()
words the line for what the hub already knows:

    desk      presence() from the due reminder loop, the focused window's class and title and the
              windows in view from voice/quiet.py's probe, and which apps play sound
    phone     the phone's last report (phone.report) while it is fresh: screen on or off, and the app
              in front when the bedtime look read it lately (hub/parts/phone/bedtime.py keeps it in its state)

Fast and cheap, in three steps:

    cues      the reminder's words are read for what they assume (the phone, a chapter, a video, a game,
              the computer). A reminder that assumes nothing goes out as it is, with no look and no model.
    clash     a cue that does not match what he is doing now. Nothing known about the moment, or nothing
              clashing, keeps the text as it is.
    rewrite   one Opus call through the claude CLI (threads.Quick, medium effort, never Haiku) gets the text
              and the moment and words it again with the same intent, or says it stands. Slow, down or odd,
              a bedtime reminder gets its clashing sentences swapped for one line that fits (BED_LINES) and
              anything else goes out as it is.

The stored reminder text never changes: only the delivered words do. A line is fitted once per moment and
kept for CACHE_S, so the card, the spoken line and the ping agree. reminders.fit off sends every reminder as
written.

A reminder about going to bed also ends on the first thing planned for the morning and how much sleep that
leaves (hub/upcoming.py, evening_words), so lights out at 03:15 with a call at 09:45 says so. That part needs
no moment and no model, and holds with reminders.fit off too. Once one of them told him, the next ones of the evening leave it out.
"""

import asyncio
import logging
import re
import threading
import time

from ... import parts, settings, upcoming

logger = logging.getLogger(__name__)

FIT_S = 10
CACHE_S = 300
CACHE_MOST = 64
PHONE_FRESH_S = 600
FRONT_FRESH_S = 600
TEXT_MOST = 400
TITLE_MOST = 120
VISIBLE_MOST = 6
STAND = "SAME"

CUES = {
    "phone": re.compile(r"\b(?:phones?|mobile|smartphone)\b", re.I),
    "reading": re.compile(r"\b(?:chapters?|manhwa|manhua|manga|webtoons?|comics?|reading|scrolling|doomscroll\w*)\b", re.I),
    "video": re.compile(r"\b(?:videos?|youtube|episodes?|netflix|twitch|anime|series)\b", re.I),
    "game": re.compile(r"\b(?:games?|gaming)\b", re.I),
    "computer": re.compile(r"\b(?:computer|pc|desktop|monitors?|laptop|keyboard)\b", re.I),
}
ACTIVITIES = {"reading", "video", "game"}
THE = r"(?:(?:the|this|that|your|a|an|my)\s+)?"
ASSUME_RE = re.compile(
    rf"\b(?:(?:finish|wrap\s+up|end|close|stop|leave|pause|quit|exit)\s+{THE}(?:chapters?|videos?|episodes?|games?|"
    rf"reading|scrolling|watching|gaming|manhwa|manga|webtoons?|comics?|youtube|series)"
    rf"(?:\s+(?:you'?re|you\s+are)\s+on)?"
    rf"|(?:put|set|lay|turn|switch|lock)\s+{THE}(?:phone|mobile)\s+(?:down|away|off)"
    rf"|(?:put|set|lay|turn|switch|lock)\s+(?:it\s+)?(?:down|away|off)\s+{THE}(?:phone|mobile)"
    rf"|(?:get|step|come)\s+(?:off|away\s+from)\s+{THE}(?:phone|mobile|computer|pc|desk|screen))\b",
    re.I)
BED_RE = re.compile(r"\b(?:lights?[\s-]*(?:out|off)|bed|bedtime|sleep|asleep)\b", re.I)
SENTENCE_RE = re.compile(r"[^.!?]+[.!?]*")

VIDEO_TITLE_RE = re.compile(r"youtube|twitch|netflix|crunchyroll|disney\+|prime video|vimeo|jellyfin|plex|hbo max", re.I)
VIDEO_CLASSES = re.compile(r"^(?:mpv|vlc|celluloid|haruna|io\.github\.celluloid_player\.celluloid|org\.jellyfin\.\w+|"
                           r"(?:[\w-]+\.)*anibeam(?:\.dev)?|totem|smplayer|freetube)$", re.I)
GAME_CLASSES = re.compile(r"^(?:steam_app_\d+|gamescope|.*\.exe|minecraft.*|retroarch|dolphin-emu|pcsx2.*|rpcs3|yuzu|ryujinx)$", re.I)
VIDEO_APPS = re.compile(r"youtube|netflix|twitch|crunchyroll|disney|primevideo|vimeo|jellyfin|plex|\bmx\b|vlc|mpv", re.I)

BED_LINES = {
    "desk_video": "Close the video and head to bed, sir.",
    "desk_game": "Step away from the game and go to bed.",
    "desk_reading": "Leave the chapter, close the tab, and go to bed.",
    "desk": "Leave the desk and head to bed.",
    "phone_reading": "Stop reading, set the phone down, and head to bed.",
    "phone_video": "Pause the video, lock the phone, and go to bed.",
    "phone": "Put the phone down and go to bed, sir.",
}

SYSTEM = (
    "You word a due reminder for the moment it reaches him. You get the reminder as he wrote it and what the "
    "house can see he is doing right now. Keep its intent, its asks and any times or amounts exactly. Change "
    "only words that assume what he is doing and do not match now: a reminder that says to put the phone "
    "down while he is at his computer watching a video says to close the video instead. Something the "
    "reminder asks him to do with a thing, such as charging the phone, is its intent and stays. Keep its "
    "length and its voice, address him as you, write plain English with no dashes, no quotes and no "
    "emoji. Answer with the reminder's new words and nothing else, or with the single word SAME when it "
    "already fits."
)

_lock = threading.Lock()
_cache = {}
_gates = {}
_quick = None


def on():
    return settings.is_on(settings.get("reminders.fit") or settings.DEFAULTS.get("reminders.fit", "on"))


def cues(text):
    """The kinds of moment a reminder's words assume, as a set of CUES keys."""
    text = str(text or "")
    return {name for name, found in CUES.items() if found.search(text)}


def window_kind(cls, title):
    """video, game, reading or None for one desktop window."""
    bedtime = parts.other("phone", "bedtime")
    cls, title = str(cls or ""), str(title or "")
    if VIDEO_CLASSES.match(cls) or VIDEO_TITLE_RE.search(title):
        return "video"
    if GAME_CLASSES.match(cls):
        return "game"
    if bedtime and bedtime.READER_RE.search(title):
        return "reading"
    return None


def focused_class(window):
    """The class from the probe's window key, which is the address and the class."""
    parts = str(window or "").split(" ", 1)
    return parts[1] if len(parts) > 1 else ""


def desk_scene(desk):
    """What he does at the desk from a probe snapshot: {"app", "title", "doing", "visible"}."""
    desk = desk if isinstance(desk, dict) else {}
    cls = focused_class(desk.get("window"))
    title = " ".join(str(desk.get("title") or "").split())[:TITLE_MOST]
    visible = [w for w in desk.get("visible") or [] if isinstance(w, dict)][:VISIBLE_MOST]
    doing = window_kind(cls, title)
    if doing is None and desk.get("sound"):
        doing = next((kind for kind in (window_kind(w.get("class"), w.get("title")) for w in visible) if kind == "video"), None)
    if doing is None and desk.get("fullscreen") and GAME_CLASSES.match(cls):
        doing = "game"
    return {"app": cls, "title": title, "doing": doing,
            "visible": [{"class": str(w.get("class") or ""), "title": " ".join(str(w.get("title") or "").split())[:TITLE_MOST]}
                        for w in visible]}


def phone_scene(now, report=None, received=None, front=None):
    """The phone as the hub last heard it: {"screen": "on" | "off" | None, "app", "doing"}."""
    bedtime = parts.other("phone", "bedtime")
    reports = parts.other("phone", "reports")
    if report is None and reports:
        report, received = reports.last(), reports.received()
    screen = None
    reported = isinstance(report, dict) and report.get("screen_on") is not None and now - float(received or 0) <= PHONE_FRESH_S
    if reported:
        screen = "on" if report.get("screen_on") else "off"
    if front is None:
        front = (bedtime and bedtime.load() or {}).get("front")
    app, doing = "", None
    looked = float(front.get("at") or 0) if isinstance(front, dict) else 0.0
    if looked and now - looked <= FRONT_FRESH_S and (not reported or looked >= float(received or 0)):
        if front.get("screen_on") is False:
            screen = "off"
        elif front.get("screen_on"):
            screen = "on"
            app = str(front.get("label") or front.get("package") or "")
            kind = bedtime and bedtime.kind_of(front, True)
            if kind == "reader":
                doing = "reading"
            elif VIDEO_APPS.search(f"{front.get('package') or ''} {front.get('label') or ''}"):
                doing = "video"
    return {"screen": screen, "app": app, "doing": doing}


def scene(where, desk=None, phone=None):
    """The moment as one dict: where he is ("desk", "phone" or None when the hub cannot tell), what he does
    there, and the kinds of moment that hold (a set of CUES keys)."""
    titled = isinstance(desk, dict) and desk.get("title") is not None
    desk = desk_scene(desk) if where == "desk" else None
    phone = phone or {"screen": None, "app": "", "doing": None}
    holds, unsure = set(), set()
    at = None
    if desk is not None:
        at = "desk"
        holds.add("computer")
        if desk["doing"]:
            holds.add(desk["doing"])
        elif not titled:
            unsure |= ACTIVITIES
    if phone["screen"] == "on" and (at is None or phone["app"]):
        at = at or "phone"
        holds.add("phone")
        if phone["doing"]:
            holds.add(phone["doing"])
        elif at == "phone":
            unsure |= ACTIVITIES
    elif phone["screen"] == "on":
        unsure.add("phone")
    return {"at": at, "desk": desk, "phone": phone, "holds": holds, "unsure": unsure}


def clash(text, moment):
    """The cues in the text that the moment plainly does not hold; empty when nothing is known or nothing
    clashes. What he does on a screen the hub cannot read is never a clash."""
    if not moment or not moment.get("at"):
        return set()
    return cues(text) - moment["holds"] - set(moment.get("unsure") or ())


def described(moment):
    """The moment in plain lines for the rewrite."""
    lines = []
    desk, phone = moment.get("desk"), moment.get("phone") or {}
    if desk is not None:
        lines.append("He is at his computer, using it now.")
        if desk["app"] or desk["title"]:
            lines.append(f"The focused window is {desk['app'] or 'an app'}" + (f", titled {desk['title']}" if desk["title"] else "") + ".")
        if desk["doing"]:
            lines.append(f"He is {DOING[desk['doing']]} there.")
        others = [w for w in desk["visible"] if w["title"] and w["title"] != desk["title"]]
        if others:
            lines.append("Also in view: " + "; ".join(f"{w['class']}, {w['title']}" for w in others) + ".")
    else:
        lines.append("He is away from his computer, or it is locked.")
    if phone.get("screen") == "on":
        lines.append("His phone screen is on" + (f", with {phone['app']} in front" if phone.get("app") else "") + ".")
        if phone.get("doing"):
            lines.append(f"He is {DOING[phone['doing']]} on the phone.")
    elif phone.get("screen") == "off":
        lines.append("He is not using his phone.")
    elif desk is not None:
        lines.append("Nothing says he is on his phone.")
    return "\n".join(lines)


DOING = {"video": "watching a video", "game": "playing a game", "reading": "reading a comic or manhwa"}


def prompt(text, moment):
    return f"Reminder:\n{text}\n\nRight now:\n{described(moment)}"


def bed_line(moment):
    """The fixed closing line for a bedtime reminder in this moment."""
    at = moment["at"]
    doing = (moment["desk"] or {}).get("doing") if at == "desk" else (moment["phone"] or {}).get("doing")
    return BED_LINES.get(f"{at}_{doing}") or BED_LINES[at]


def only_assumes(sentence, clashing):
    """Whether a clashing sentence only tells him to stop what it assumed he was doing, so the bedtime line
    can stand in for it. One that also asks for something with that thing, such as charging the phone,
    does not."""
    rest = ASSUME_RE.sub(" ", sentence)
    return not cues(rest) & clashing


def by_rules(text, moment, clashing):
    """The rule rewrite: a bedtime reminder keeps its sentences that fit, drops those that only assumed
    another moment, and ends on one line that fits this one. None when it is no bedtime reminder or a
    clashing sentence asks for something more."""
    if not BED_RE.search(text):
        return None
    kept = []
    for sentence in (s.strip() for s in SENTENCE_RE.findall(text)):
        if not sentence:
            continue
        if cues(sentence) & clashing:
            if not only_assumes(sentence, clashing):
                return None
            continue
        kept.append(sentence if sentence[-1] in ".!?" else sentence + ".")
    return " ".join(kept + [bed_line(moment)])


def clean(answer, text):
    """The model's words when they are a usable reminder, None to keep the text, raising when odd."""
    from ...replycheck import undash

    answer = str(answer or "").strip().strip('"').strip()
    if "\n" in answer:
        raise ValueError("the rewrite is no reminder")
    answer = " ".join(answer.split())
    if not answer or answer.upper().rstrip(".") == STAND:
        return None
    if len(answer) > max(2 * len(text), 160):
        raise ValueError("the rewrite is no reminder")
    return undash(answer)


async def ask_model(text, moment):
    global _quick
    from ... import threads

    if _quick is None:
        _quick = threads.Quick(SYSTEM, effort="medium")
    return await asyncio.wait_for(_quick.ask(prompt(text, moment)), FIT_S)


def key_of(text, moment):
    desk, phone = moment.get("desk") or {}, moment.get("phone") or {}
    return (text, moment.get("at"), desk.get("app"), desk.get("doing"), phone.get("screen"), phone.get("doing"))


def cached(key, now):
    with _lock:
        found = _cache.get(key)
        if found and now - found[0] <= CACHE_S:
            return found[1]
    return None


def gate_of(key):
    """The lock that lets one fit of a reminder and moment run at a time."""
    with _lock:
        for old in [k for k, gate in _gates.items() if k != key and k not in _cache and not gate.locked()]:
            _gates.pop(old)
        return _gates.setdefault(key, threading.Lock())


def keep(key, words, now):
    with _lock:
        _cache[key] = (now, words)
        while len(_cache) > CACHE_MOST:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]))


async def fit(text, look, now=None, model=None, by=""):
    """The reminder's words for this moment, and for a bedtime one the morning's first plan after them. by names the reminder."""
    text = str(text or "").strip()
    return await asyncio.to_thread(ahead, await fit_moment(text, look, now, model), text, now, by)


def ahead(words, text, now=None, by=""):
    """A bedtime reminder's words with the sentence on the morning's first plan added; any other as it is."""
    if not words or not upcoming.about_sleep(text):
        return words
    extra = upcoming.evening_words(by, now)
    return f"{words} {extra}" if extra and extra not in words else words


async def fit_moment(text, look, now=None, model=None):
    """The reminder's words for this moment. look() gives the moment (scene()), and is only called when the
    words assume one; text comes back unchanged when they assume nothing, nothing is known, nothing clashes,
    reminders.fit is off, or every rewrite failed outside bedtime."""
    if not text or not cues(text) or not on():
        return text
    now = time.time() if now is None else now
    try:
        moment = await asyncio.to_thread(look)
    except Exception:
        logger.exception("could not read the moment for a reminder")
        return text
    clashing = clash(text, moment)
    if not clashing:
        return text
    key = key_of(text, moment)
    found = cached(key, now)
    if found is not None:
        return found
    gate = gate_of(key)
    if not await asyncio.to_thread(gate.acquire, True, FIT_S + 2):
        return text
    try:
        return await fitted(text, moment, clashing, key, now, model)
    finally:
        gate.release()


async def fitted(text, moment, clashing, key, now, model):
    """One rewrite per moment: whoever waited on the gate finds the first answer kept."""
    found = cached(key, now)
    if found is not None:
        return found
    words = text
    try:
        better = clean(await (model or ask_model)(text[:TEXT_MOST], moment), text)
        words = better or text
        how = "reworded" if better else "kept"
    except Exception as error:
        logger.info("the reminder rewrite failed: %s", error.__class__.__name__)
        words = by_rules(text, moment, clashing) or text
        how = "reworded by rule" if words != text else "kept"
    logger.info("a due reminder %s for the moment (%s, clashing %s)", how, moment["at"], ", ".join(sorted(clashing)))
    keep(key, words, now)
    return words


def fit_now(text, look, now=None, model=None, by=""):
    """fit() from a worker thread, such as the due reminder loop's tick."""
    try:
        return asyncio.run(fit(text, look, now, model, by))
    except Exception:
        logger.exception("could not fit a reminder to the moment")
        return str(text or "").strip()
