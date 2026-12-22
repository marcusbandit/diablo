"""His desktop box: commands run in Diablo's checkout there, over ssh, or through bash when this is that box,
and whether a line may be said to him at it now.

The window verbs, the hands tools and pointing all reach the desktop this way, and everything the hub says to
him on its own at the desk asks moment() or free() first. Standard library only at the top, so hub/parts/desktop/pointing.py
can use it on the desktop without the hub's packages.
"""

import datetime as dt
import json
import logging
import shlex
import socket
import subprocess
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

DEFAULT_REPO = "Projects/diablo"
TIMEOUT_S = 15
EARS_FRESH_S = 60
EARS_FREE = ("asleep",)
EARS_AWAY = ("off", "untrained")
MANNERS = {"active_min": 5.0, "after_turn_min": 5.0, "night": "23:00-09:00"}


class Unreachable(Exception):
    pass


def repo_path():
    """The checkout on the desktop box, relative to its home: DIABLO_DESKTOP_REPO, else Projects/diablo."""
    from . import localenv

    return (localenv.get("DIABLO_DESKTOP_REPO") or DEFAULT_REPO).removeprefix("~/")


def host_name():
    """The desktop box: the desktop.host setting, else the host the screen lock is read on."""
    from . import settings

    return str(settings.get("desktop.host") or "").strip() or settings.lock_host()


def run(argv, timeout, host=None, repo=None, connect=8, run=None):
    """argv run in the desktop checkout, as a CompletedProcess with text output. It goes through
    bash when this machine is the desktop box and over ssh otherwise. Raises Unreachable, naming
    the box, when the command cannot start or runs past timeout seconds."""
    host = host or host_name()
    command = f"cd {shlex.quote(repo or repo_path())} && " + " ".join(shlex.quote(str(a)) for a in argv)
    if socket.gethostname() == host:
        full = ["bash", "-c", command]
    else:
        full = ["ssh", "-o", f"ConnectTimeout={connect}", "-o", "BatchMode=yes", host, command]
    try:
        return (run or subprocess.run)(full, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unreachable(f"could not reach {host}: {error}") from error


def last_json(text):
    """The last line of text that holds a JSON object, or "" when none does."""
    lines = [line for line in str(text or "").splitlines() if line.strip().startswith("{")]
    return lines[-1] if lines else ""


def call(args, timeout=TIMEOUT_S, persona=None, key=None):
    """voice/quiet.py on the desktop box: its JSON answer, or {"ok": False, "why"} when it failed.
    persona names the voice a said line is spoken in; left out, the ears keep whoever spoke last. key
    marks a line to say: the ears take each key once, so asking again never says it twice."""
    from . import streamer

    held = streamer.holds_desk(args)
    if held:
        return {"ok": False, "why": held}
    env = [f"DIABLO_SAY_AS={persona}"] if persona else []
    env += [f"DIABLO_SAY_KEY={key}"] if key else []
    voice = ["env", *env] if env else []
    try:
        done = run([*voice, "python3", "-m", "voice.quiet", *args], timeout)
    except Unreachable as error:
        return {"ok": False, "why": str(error)}
    line = last_json(done.stdout)
    if not line:
        return {"ok": False, "why": (done.stderr or "no answer").strip()[-200:]}
    try:
        found = json.loads(line)
    except ValueError:
        return {"ok": False, "why": "an answer that was not JSON"}
    return found if isinstance(found, dict) else {"ok": False, "why": "an odd answer"}


def at_night(spec, moment):
    """Whether moment (a datetime) falls in a "HH:MM-HH:MM" span, which may run past midnight. A span
    that cannot be read counts as no night."""
    try:
        begin, end = (dt.datetime.strptime(part.strip(), "%H:%M").time() for part in str(spec).split("-", 1))
    except ValueError:
        return False
    now = moment.time()
    if begin == end:
        return False
    if begin < end:
        return begin <= now < end
    return now >= begin or now < end


@dataclass
class Desk:
    """What the loop remembers between looks: when he last moved, when sound last played."""
    cursor: object = None
    window: object = None
    moved_at: float = 0.0
    sound_at: float = 0.0
    seen: bool = False
    looked_at: float = 0.0

    def observe(self, probe, now, gap_s=None):
        """Folds one probe into the memory and returns the snapshot the triggers read: the probe plus
        idle_s (since the pointer or focused window last changed, None until a change is seen) and
        quiet_s (since sound last played, counted from the first look). A look after more than gap_s
        without one starts the memory over, and a look that could not read the sound counts as
        sound, so time nobody watched never counts as quiet."""
        probe = probe if isinstance(probe, dict) else {}
        if gap_s is not None and self.seen and now - self.looked_at > gap_s:
            self.cursor, self.window, self.moved_at, self.seen = None, None, 0.0, False
        self.looked_at = now
        cursor, window = probe.get("cursor"), probe.get("window")
        if self.seen and cursor is not None and window is not None and (cursor, window) != (self.cursor, self.window):
            self.moved_at = now
        if cursor is not None and window is not None:
            self.cursor, self.window = cursor, window
        sound = probe.get("sound")
        if sound or sound is None or not self.seen:
            self.sound_at = now
        self.seen = True
        snapshot = dict(probe)
        snapshot["idle_s"] = now - self.moved_at if self.moved_at else None
        snapshot["quiet_s"] = now - self.sound_at if sound is not None else None
        snapshot["stretch"] = self.sound_at
        return snapshot


def talk(now, window_s, topics=None):
    """What the recent conversation, every client and both personas, says about speaking up unprompted:
    {"last_turn_s": seconds since the newest turn or None, "topics": the topics that came up}. window_s is
    how far back to look, topics says by name what tells that a message is about one."""
    from . import db, origin, parts

    topics = topics or {}
    try:
        rows = [m for m in db.messages_since(now - window_s) if m.get("ts") is None or m["ts"] <= now]
        practised = max((at for at in (hook() for hook in parts.hooks("last heard")) if at), default=0.0)
    except Exception:
        logger.exception("could not read the recent conversation")
        return {"last_turn_s": 0.0, "topics": set(topics), "unread": True}
    turns = [m for m in rows if origin.is_turn(m)]
    last = max((float(m["ts"]) for m in turns if m.get("ts") is not None), default=None)
    if now - window_s <= practised <= now:
        last = max(last or 0.0, practised)
    return {"last_turn_s": None if last is None else max(0.0, now - last),
            "topics": {topic for topic, about in topics.items() if any(about(m) for m in turns)}}


def talk_blockers(found, after_turn_min):
    """Why the recent conversation holds an unprompted line back, in words."""
    out = []
    found = found or {}
    if found.get("unread"):
        return ["the recent conversation could not be read"]
    since = found.get("last_turn_s")
    if since is not None and since < after_turn_min * 60:
        out.append(f"he spoke with us {round(since)} s ago")
    return out


def manners():
    """When a line of the hub's own may be said, as the part that speaks up at the desk has it set."""
    from . import parts

    return parts.ask("speaking up") or MANNERS


def moment(now=None):
    """free, busy or away: whether he can be spoken to at his desk right now."""
    from . import brains, character, lockguard, needs, selfrestart, streamer

    now = time.time() if now is None else now
    if character.guests():
        return "away", "guests are over"
    if streamer.on():
        return "away", "streamer mode is on"
    ears = selfrestart.ears_view()
    state = ears["state"]
    if ears["age"] is None or ears["age"] > EARS_FRESH_S or not state or state in EARS_AWAY:
        return "away", f"the ears are {state or 'not reporting'}"
    screen = lockguard.screen()
    if screen != "unlocked":
        return "away", f"the screen is {screen or 'unknown'}"
    if state not in EARS_FREE:
        return "busy", f"the ears are {state}"
    if brains.any_busy():
        return "busy", "a turn is running"
    if needs.asked():
        return "busy", "a question waits on him"
    after = manners()["after_turn_min"]
    held = talk_blockers(talk(now, after * 60), after)
    if held:
        return "busy", held[0]
    probe = call(["probe"])
    if "call" not in probe:
        return "busy", f"the desk could not be read: {probe.get('why') or 'no answer'}"
    if probe.get("call"):
        return "busy", f"he is in a call ({probe['call']})"
    if probe.get("dictating"):
        return "busy", "he is dictating"
    if probe.get("fullscreen"):
        return "busy", "a window is fullscreen"
    return "free", ""


def free():
    """He is at the desk and free to hear a line: screen unlocked, ears idle, not night."""
    from . import lockguard, selfrestart

    if at_night(manners()["night"], dt.datetime.now()):
        return False
    if selfrestart.ears_view()["state"] not in EARS_FREE:
        return False
    return lockguard.screen() == "unlocked"
