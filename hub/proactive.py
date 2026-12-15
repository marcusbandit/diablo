"""Proactive goals: Diablo acts on a goal Marcus saved without being asked, by offering, never nagging.

Marcus asked on 2026-12-07: "If I say I would like to listen to music more, you are supposed to just
start." A goal here is three parts:

    trigger     when the desk shows the moment for it, read from a desk snapshot
    question    one short spoken line, and the same question as a card with a yes and a no
    action      what a yes does on the desk

A goal only runs while a saved fact carries its tag (music: goal/music), so saying the goal is what
turns it on and letting the fact go turns it off. The loop (run) looks at the desk every
proactive.poll_s seconds through voice/quiet.py over ssh and keeps a little memory of it: when the
pointer or the focused window last moved (he is at the desk), and when sound last played (the
start of the quiet stretch).

Every offer passes the same blockers first: the setting is off, the screen is locked or unknown,
he has not touched the desk lately, he is in a call, a window is fullscreen, he is dictating or
talking to Diablo, a turn is running, guests are over, a question already waits on him, it is
night (proactive.night), or he talked with either persona in the last proactive.after_turn_min
minutes on any client (talk, which reads the stored conversation). Then the limits: one offer per
quiet stretch, proactive.cooldown_min after a no or an offer left unanswered, and
proactive.daily_cap offers a day.

An offer is a question in its own conversation (CONV) with an action of kind proactive, so it never
replaces a question Diablo asked himself. The ears say the line (voice/quiet.py say, then the
question window opens); when they cannot, the question is withdrawn and nothing counts. A tap runs
the action through hub/deliver.py; a short spoken or typed yes or no reaches it through
reply_choice in the chat path, with no brain turn.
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
from dataclasses import dataclass
from pathlib import Path

from . import settings

logger = logging.getLogger(__name__)

CONV = "proactive"
KIND = "proactive"
STATE = Path(os.environ.get("DIABLO_PROACTIVE_STATE") or Path.home() / ".local" / "state" / "diablo" / "proactive.json")
OFFER_TTL_S = 600
DESK_TIMEOUT_S = 15
PLAY_TIMEOUT_S = 40
QUIET_CHOICES = (10, 20, 30)
EARS_FREE = ("asleep",)
REPLY_WORDS = 6
YES = set("""yes yeah yep yup yea sure please ok okay alright go ahead do it play music some put on that
sounds good great lovely absolutely definitely ja gerne course of let's lets the a would love then""".split())
NO = set("""no nope nah not now later don't dont stop skip nej ikke thanks thank you maybe another time pass
i'm im fine good it's its quiet is""".split())
YES_KEYS = {"yes", "yeah", "yep", "yup", "yea", "sure", "please", "ok", "okay", "alright", "absolutely",
            "definitely", "ja", "gerne", "play", "go"}
NO_KEYS = {"no", "nope", "nah", "not", "later", "don't", "dont", "stop", "skip", "nej", "ikke", "pass"}
WORD_RE = re.compile(r"[a-zæøå']+")
WAKE_RE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+)?(?:diablo|dia)\b[\s,.!:]*")


@dataclass
class Goal:
    key: str
    tag: str
    header: str
    question: str
    lines: tuple
    yes: str
    no: str
    started: str
    failed: str
    declined: str
    trigger: object = None
    act: object = None


def music_trigger(desk, cfg):
    """Silence long enough: nothing has played for proactive.quiet_min minutes."""
    if desk.get("sound") is None:
        return "the sound could not be read"
    if desk["sound"]:
        return "sound is playing"
    quiet = desk.get("quiet_s")
    if quiet is None or quiet < cfg["quiet_min"] * 60:
        return "not quiet for long enough yet"
    return None


def music_act():
    found = desk_call(["play"], PLAY_TIMEOUT_S)
    return bool(found.get("ok")), str(found.get("why") or "")


GOALS = {
    "music": Goal(
        key="music", tag="goal/music", header="Music",
        question="Since it has been quiet, shall I put some music on?",
        lines=("It has been rather quiet. Shall I put some music on?",
               "Quite still at your desk. Would you care for some music?",
               "You have been sitting in silence. May I play some music?",
               "Not a sound in here. Would you like some music?"),
        yes="Yes, play music", no="Not now",
        started="Your music is playing. Much better.",
        failed="My apologies, the music would not start.",
        declined="Very well. Silence it is.",
        trigger=music_trigger, act=music_act,
    ),
}


def _number(key, low=0.0):
    try:
        return max(low, float(settings.get(key) or settings.DEFAULTS[key]))
    except (TypeError, ValueError):
        return float(settings.DEFAULTS[key])


def on(value):
    return str(value or "").strip().lower() not in ("0", "off", "false", "no", "")


def config():
    """The proactive.* settings as numbers, with their defaults."""
    return {
        "enabled": on(settings.get("proactive.enabled")),
        "quiet_min": _number("proactive.quiet_min", 1.0),
        "active_min": _number("proactive.active_min", 1.0),
        "cooldown_min": _number("proactive.cooldown_min"),
        "daily_cap": int(_number("proactive.daily_cap")),
        "night": str(settings.get("proactive.night") or ""),
        "poll_s": _number("proactive.poll_s", 15.0),
        "after_turn_min": _number("proactive.after_turn_min"),
    }


TOPICS = {
    "meal": {
        "noun": "meals",
        "tools": ("meal_status", "meal_log", "meal_kind", "meal_remove", "food_delivery_options", "pizza_size", "health_status", "health_query"),
        "words": re.compile(r"\b(?:eat|ate|eaten|eating|food|meal|meals|lunch|dinner|breakfast|brunch|supper|snack|"
                            r"snacks|hungry|starving|kcal|calories|spise|spist|aftensmad|frokost|morgenmad)\b", re.IGNORECASE),
        "speakers": ("user", "milim"),
    },
    "creatine": {
        "noun": "creatine",
        "tools": (),
        "words": re.compile(r"\b(?:creatine|kreatin)\b", re.IGNORECASE),
        "speakers": ("user",),
    },
}


MACHINE_SOURCES = ("schedule",)


def is_turn(message):
    """A line of real conversation: something he said, or a reply to it. Lines either persona said on
    her own (check-ins, offers, mail news, T3 events) carry a kind or a t3_event and do not count, and
    neither does a scheduled task's prompt."""
    meta = message.get("meta") or {}
    if message.get("source") in MACHINE_SOURCES or meta.get("t3_event"):
        return False
    if message.get("role") == "user":
        return True
    return message.get("role") == "assistant" and not meta.get("kind")


def step_tool(step):
    label = str((step or {}).get("step") or "") if isinstance(step, dict) else str(step or "")
    return label.partition(":")[0].partition(" on ")[0].strip()


def speaker(message):
    if message.get("role") == "user":
        return "user"
    return str((message.get("meta") or {}).get("persona") or "diablo")


def mentions(message, topic):
    """Whether a turn touched the topic: its words, said by him or by the persona who owns the topic, or
    one of its tools in a reply's steps. Diablo's coding replies are full of words like eat and lunch."""
    found = TOPICS[topic]
    if speaker(message) in found["speakers"] and found["words"].search(str(message.get("text") or "")):
        return True
    return any(step_tool(step) in found["tools"] for step in (message.get("meta") or {}).get("steps") or [])


def talk(now, window_s, topics=()):
    """What the recent conversation, every client and both personas, says about speaking up unprompted:
    {"last_turn_s": seconds since the newest turn or None, "topics": the topics that came up}. window_s is
    how far back to look."""
    from . import db

    try:
        rows = [m for m in db.messages_since(now - window_s) if m.get("ts") is None or m["ts"] <= now]
        practised = db.coach_last_line() or 0.0
    except Exception:
        logger.exception("could not read the recent conversation")
        return {"last_turn_s": 0.0, "topics": set(topics), "unread": True}
    turns = [m for m in rows if is_turn(m)]
    last = max((float(m["ts"]) for m in turns if m.get("ts") is not None), default=None)
    if now - window_s <= practised <= now:
        last = max(last or 0.0, practised)
    return {"last_turn_s": None if last is None else max(0.0, now - last),
            "topics": {topic for topic in topics if any(mentions(m, topic) for m in turns)}}


def talk_blockers(found, after_turn_min, topic=None):
    """Why the recent conversation holds an unprompted line back, in words."""
    out = []
    found = found or {}
    if found.get("unread"):
        return ["the recent conversation could not be read"]
    since = found.get("last_turn_s")
    if since is not None and since < after_turn_min * 60:
        out.append(f"he spoke with us {round(since)} s ago")
    if topic and topic in (found.get("topics") or ()):
        out.append(f"{(TOPICS.get(topic) or {}).get('noun', topic)} came up in the conversation lately")
    return out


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


def blockers(desk, cfg, now, screen="unlocked", ears=None, busy=False, guests=False, waiting=False, moment=None,
             talked=None):
    """Every reason not to speak up right now, in words; empty when the moment is clear. talked is what
    talk() found in the recent conversation."""
    out = []
    if not cfg["enabled"]:
        out.append("proactive offers are off")
    if screen != "unlocked":
        out.append(f"the screen is {screen}")
    idle = desk.get("idle_s")
    if idle is None or idle > cfg["active_min"] * 60:
        out.append("he has not touched the desk lately")
    if desk.get("call"):
        out.append(f"he is in a call ({desk['call']})")
    if desk.get("fullscreen"):
        out.append("a window is fullscreen")
    if desk.get("dictating"):
        out.append("he is dictating")
    state = ears if ears is not None else desk.get("ears")
    if state not in EARS_FREE:
        out.append(f"the ears are {state or 'not reporting'}")
    if busy:
        out.append("a turn is running")
    if guests:
        out.append("guests are over")
    if waiting:
        out.append("a question already waits on him")
    if at_night(cfg["night"], moment or dt.datetime.fromtimestamp(now)):
        out.append("it is night")
    out += talk_blockers(talked, cfg.get("after_turn_min", 0))
    return out


def day_of(now):
    return dt.datetime.fromtimestamp(now).date().isoformat()


def limits(record, cfg, now, stretch):
    """Why the limits hold this goal back, or None. record is the goal's stored state."""
    record = record or {}
    if record.get("question"):
        return "an offer is still open"
    if stretch and record.get("stretch") == stretch:
        return "already offered in this quiet stretch"
    declined = float(record.get("declined_at") or 0)
    if declined and now - declined < cfg["cooldown_min"] * 60:
        return "he said not now a short while ago"
    if record.get("day") == day_of(now) and int(record.get("count") or 0) >= cfg["daily_cap"]:
        return "today's offers are used up"
    return None


def counted(record, now, stretch, question_id):
    """The record after an offer went out."""
    record = dict(record or {})
    today = day_of(now)
    record["count"] = (int(record.get("count") or 0) if record.get("day") == today else 0) + 1
    record.update(day=today, offered_at=now, stretch=stretch, question=question_id)
    return record


def settle(record, question, now):
    """The record once its open offer is known: an answer closes it, an offer that expired, was
    withdrawn or replaced unanswered counts as a no for the cooldown."""
    record = dict(record or {})
    if not record.get("question"):
        return record
    state = (question or {}).get("state")
    if state == "pending":
        return record
    answer = (question or {}).get("answer") or {}
    if state != "answered" or (answer.get("choices") or [0])[0] != 0:
        record["declined_at"] = max(float(record.get("declined_at") or 0),
                                    float(answer.get("at") or (question or {}).get("updated") or now))
    record.pop("question", None)
    return record


def reply_choice(text):
    """0 for a short yes, 1 for a short no, None for anything else, which goes to the brain as usual."""
    low = WAKE_RE.sub("", " ".join(str(text or "").replace("’", "'").lower().split()), count=1)
    words = WORD_RE.findall(low)
    if not words or len(words) > REPLY_WORDS:
        return None
    joined = " ".join(words)
    if re.search(r"\bwhy not\b", joined):
        rest = WORD_RE.findall(re.sub(r"\bwhy not\b", " ", joined))
        return 0 if all(w in YES for w in rest) else None
    if NO_KEYS.intersection(words) and all(w in NO or w in YES for w in words):
        return 1
    if YES_KEYS.intersection(words) and all(w in YES for w in words):
        return 0
    return None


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
        logger.exception("could not keep the proactive state")


_state_lock = threading.Lock()


def update(change, path=None):
    """Reads the stored state, lets change(state) edit it and writes it back, under one lock, so a
    look at the desk and an answer never write over each other."""
    with _state_lock:
        state = load(path)
        state.setdefault("goals", {})
        change(state)
        save(state, path)
        return state


def desk_call(args, timeout=DESK_TIMEOUT_S, persona=None, key=None):
    """voice/quiet.py on the desktop box: its JSON answer, or {"ok": False, "why"} when it failed.
    persona names the voice a said line is spoken in; left out, the ears keep whoever spoke last. key
    marks a line to say: the ears take each key once, so asking again never says it twice."""
    from . import desktop

    env = [f"DIABLO_SAY_AS={persona}"] if persona else []
    env += [f"DIABLO_SAY_KEY={key}"] if key else []
    voice = ["env", *env] if env else []
    try:
        done = desktop.desktop_run([*voice, "python3", "-m", "voice.quiet", *args], timeout)
    except desktop.Unreachable as error:
        return {"ok": False, "why": str(error)}
    line = desktop.last_json(done.stdout)
    if not line:
        return {"ok": False, "why": (done.stderr or "no answer").strip()[-200:]}
    try:
        found = json.loads(line)
    except ValueError:
        return {"ok": False, "why": "an answer that was not JSON"}
    return found if isinstance(found, dict) else {"ok": False, "why": "an odd answer"}


def wanted(goal):
    """Whether he saved this goal: a kept fact carries its tag."""
    from . import db

    try:
        return bool(db.get_facts_tagged(goal.tag, 1))
    except Exception:
        logger.exception("could not read the %s goal", goal.key)
        return False


def is_mine(question):
    return isinstance(question, dict) and (question.get("action") or {}).get("kind") == KIND


def waiting_on_him():
    """A question already waits on him: Diablo's own in the main conversation, unless he let it rest
    (hub/waiting.py), or anything he is being asked aloud."""
    from . import brains, questions, waiting

    return any(not waiting.settled(q["id"]) for q in questions.live(brains.MAIN)) or waiting.busy()


class Loop:
    """One look at the desk and, when every check passes, one offer."""

    def __init__(self, goals=None, path=None, rng=None):
        self.goals = goals or GOALS
        self.path = path
        self.desk = Desk()
        self.rng = rng or random.Random()
        self.last = {}

    def tick(self, now=None):
        """Synchronous: runs in a worker thread. The goal it offered, or None."""
        from . import character, lockguard, questions, selfrestart, brains

        now = time.time() if now is None else now
        cfg = config()

        def settled(state):
            for key, record in list(state["goals"].items()):
                if record.get("question"):
                    state["goals"][key] = settle(record, questions.get(record["question"]), now)

        goals = update(settled, self.path)["goals"]
        live = [goal for goal in self.goals.values() if wanted(goal)]
        if not cfg["enabled"] or not live:
            self.last = {"why": ["proactive offers are off"] if not cfg["enabled"] else ["no goal is saved"]}
            return None
        snapshot = self.desk.observe(desk_call(["probe"]), now, gap_s=3 * cfg["poll_s"])
        ears = selfrestart.ears_view()
        ears_state = ears["state"] if ears["age"] is not None and ears["age"] <= 60 else snapshot.get("ears")
        why = blockers(snapshot, cfg, now, screen=lockguard.screen(), ears=ears_state, busy=brains.any_busy(),
                       guests=character.guests(), waiting=waiting_on_him(),
                       talked=talk(now, cfg["after_turn_min"] * 60))
        self.last = {"at": now, "why": why, "desk": {k: snapshot.get(k) for k in ("idle_s", "quiet_s", "sound", "call")}}
        if why:
            return None
        for goal in live:
            reason = goal.trigger(snapshot, cfg) or limits(goals.get(goal.key), cfg, now, snapshot["stretch"])
            if reason:
                self.last.setdefault("goals", {})[goal.key] = reason
                continue
            asked = self.offer(goal, now)
            if asked is not None:
                def offered(state, key=goal.key, stretch=snapshot["stretch"], question=asked["id"]):
                    state["goals"][key] = counted(state["goals"].get(key), now, stretch, question)

                update(offered, self.path)
                return goal.key
        return None

    def offer(self, goal, now):
        """Asks: the card first, then the ears say it. The question, or None when the ears could not."""
        from . import deliver, questions

        line = self.rng.choice(goal.lines)
        asked = questions.ask(CONV, {
            "header": goal.header, "question": goal.question, "allow_text": False, "harmless": True,
            "options": [{"label": goal.yes}, {"label": goal.no}], "recommended": None,
        }, now=now, ttl_s=OFFER_TTL_S, action={"kind": KIND, "goal": goal.key, "decisions": ["yes", "no"]},
            origin="proactive")
        said = desk_call(["say", line], persona="diablo")
        if not said.get("ok"):
            questions.cancel(question_id=asked["id"])
            logger.info("proactive %s offer not said: %s", goal.key, said.get("why"))
            self.last.setdefault("goals", {})[goal.key] = f"the ears could not say it: {said.get('why')}"
            return None
        deliver.store(line, KIND, [questions.public(asked)], meta={"pushed": False})
        logger.info("proactive %s offer said", goal.key)
        return asked


def answer(question, now=None, path=None):
    """A yes or a no on an offer: a yes runs the goal's action. The line to say back."""
    now = time.time() if now is None else now
    action = question.get("action") or {}
    if action.get("checkin"):
        from . import checkins

        return checkins.answer(question, now)
    goal = GOALS.get(action.get("goal"))
    picked = (question.get("answer") or {}).get("choices") or []
    if goal is None or not picked:
        return "That did nothing."
    yes = picked[0] == 0

    def answered(state):
        record = dict(state["goals"].get(goal.key) or {})
        record.pop("question", None)
        record["accepted_at" if yes else "declined_at"] = now
        state["goals"][goal.key] = record

    update(answered, path)
    if not yes:
        return goal.declined
    ok, why = goal.act()
    if not ok:
        logger.warning("proactive %s action failed: %s", goal.key, why)
    return goal.started if ok else goal.failed


def reply_for(question, text):
    """A short reply to an open offer or check-in, as its option index, or None."""
    if (question.get("action") or {}).get("checkin"):
        from . import checkins

        return checkins.reply_choice(question, text)
    return reply_choice(text)


def watched():
    """When this loop last looked at the desk and when it last saw him touch it, 0 for never."""
    return _loop.desk.looked_at, _loop.desk.moved_at


def pending_offer():
    from . import questions

    found = questions.pending(CONV)
    return found[0] if found and is_mine(found[0]) else None


def withdraw():
    """He said something else while an offer was open: he moved on, so the offer goes, and the
    cooldown counts it as a no. A question that waits on him stays (hub/waiting.py)."""
    from . import questions

    found = pending_offer()
    if found is None or str((found.get("action") or {}).get("checkin") or "").startswith("t3_"):
        return None
    return questions.cancel(question_id=found["id"])


def view():
    """The settings the central card shows, and why the last look did not offer. mail is the new mail
    announcements' two switches (hub/mailnews.py), checkins the spoken check-ins' (hub/checkins.py), asks the
    one for his open questions and task cards (hub/waiting.py) and bedtime the bedtime reading nudge's
    (hub/bedtime.py), which sit in the same section."""
    from . import bedtime, checkins, mailnews, waiting

    cfg = config()
    return {"enabled": cfg["enabled"], "quiet_min": int(cfg["quiet_min"]), "choices": list(QUIET_CHOICES),
            "last": _loop.last, "mail": mailnews.view(), "checkins": checkins.view(), "checkins_last": checkins.status(),
            "asks": waiting.enabled(),
            "bedtime": bedtime.view(), "bedtime_last": bedtime.status()}


def change(enabled=None, quiet_min=None, mail=None, mail_spoken=None, checkins=None, bedtime=None, asks=None):
    from . import bedtime as reading, checkins as spoken, mailnews, waiting

    if checkins:
        spoken.change(checkins)
    if asks is not None:
        waiting.change(asks)
    if bedtime is not None:
        reading.change(bedtime)

    if enabled is not None:
        settings.set_setting("proactive.enabled", "on" if enabled else "off")
    if quiet_min is not None:
        settings.set_setting("proactive.quiet_min", str(max(1, min(240, int(quiet_min)))))
    if mail is not None or mail_spoken is not None:
        mailnews.change(mail, mail_spoken)
    return view()


_loop = Loop()


def idle(now):
    """Seconds since the pointer or the focused window at the desk last moved, from the offers' own last look,
    or None when that look is old or saw nothing."""
    at, seen = float(_loop.last.get("at") or 0), (_loop.last.get("desk") or {}).get("idle_s")
    if seen is None or not 0 <= now - at <= 3 * config()["poll_s"]:
        return None
    return now - at + seen


async def run():
    """The loop the hub starts: one look every proactive.poll_s seconds, never two at once."""
    while True:
        try:
            await asyncio.to_thread(_loop.tick)
        except Exception:
            logger.exception("proactive look failed")
        await asyncio.sleep(config()["poll_s"])
