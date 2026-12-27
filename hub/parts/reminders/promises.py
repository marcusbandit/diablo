"""What he says he will do soon, asked about once.

"I'll do it in a bit" to either persona is no order to be reminded, so nothing is said about it. The hub works out for itself
when it should be done by, and once that time is up asks whether he did it or forgot.

A look (run) goes over his new lines since the last one, both personas and every room. Few of them speak of the future at all
(MAYBE_RE), and only those are read by the model, once the reply to them is in, so a reminder that reply set is known and
nothing is asked twice. It says whether he promised something, what, when to ask, and whether that is a due reminder still open:
then that card goes, since he has answered it.

The question is a row in the reminder store with the source "promise" (reminders/README.md), so it survives every restart and comes
due once. From there it goes the road of any due reminder (duereminders.py), its conditions with it: he is awake, he has not said
that he did it, and it is not promised.LATE_MIN past its time. It differs in that it reaches him once, said at the desk or pinged on his
phone when he is not there, and is never brought up again. "I forgot" ends it, and a time he names asks again then.

STATE holds the last line read, so a restart takes up where the hub was, and what was asked lately.
"""

import asyncio
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from ... import character, gatekeeper, loops, models, origin as origins, think
from . import duereminders, promised, reminders

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_PROMISES_STATE") or Path.home() / ".local" / "state" / "diablo" / "promises.json")
TICK_S = 20
SETTLE_S = 90
OLD_S = 2 * 3600
SOONEST_MIN, LATEST_MIN = 5, 12 * 60
TALK_S = 3600
TALK_MOST = 14
LINE_CHARS = 500
SPEECH_CHARS = 600
ANSWER_S = 900
KEPT = 30
TRIES = 3

MAYBE_RE = re.compile(
    r"\b(?:i['’]?ll|i will|i['’]?m (?:going to|gonna|about to|on it)|i am (?:going to|about to|on it)|gonna|let me|on it|will do"
    r"|soon|later|shortly|in a (?:bit|minute|moment|sec|second|while)|in \w+ (?:minutes?|hours?)|right after|after (?:this|that|lunch|dinner|work)"
    r"|jeg (?:skal nok|gør|tager|ordner|vil|går)|om lidt|snart|senere|lige om|efter (?:maden|det her))\b", re.I)
TIME_RE = re.compile(r"\d|\b(?:minutes?|hours?|half|quarter|minutter|time[r]?|tonight|tomorrow|i aften|i morgen)\b", re.I)

SYSTEM = """You read one line a man said to his assistants and decide whether he promised to do something himself, soon.

A promise is something he will do with his own hands or in person, today, that is worth asking about afterwards: a chore, an
errand, a call, a meal, a pill, a workout. "I'll do it soon" about what was just spoken of counts, and what he means is in the
talk above it.

No promise: an order or a question to the assistant, a plan for another day, something he does this very moment in the talk itself
("I'll take the second one", "let me think"), idle talk, a joke, a quote, words meant for somebody else, something he only
might do, something about how the assistant should work, or work on a computer project. Nor is it one when a reminder already
set, or a question already waiting, covers it. When in doubt it is no promise.

what       the thing in two to six words, as he would say it: "take out the trash"
question   one short, natural question that asks whether he did it, in the past tense, that names the thing and stands on its own:
           "Did you take out the trash?" No greeting, no name, no dash
minutes    how long after his line it is fair to ask. A time he named, plus a few minutes. Else what such a thing really takes him
           from "soon": 20 to 30 for something quick at home, an hour or two for an errand or "later", the evening for "tonight"
about      the number of the due reminder in the list that he answers with it, or 0"""

SCHEMA = {
    "type": "object",
    "properties": {
        "promise": {"type": "boolean"},
        "what": {"type": "string"},
        "question": {"type": "string"},
        "minutes": {"type": "integer"},
        "about": {"type": "integer"},
    },
    "required": ["promise", "what", "question", "minutes", "about"],
}

_lock = threading.Lock()


def load():
    try:
        found = json.loads(STATE.read_text())
    except (OSError, ValueError):
        found = {}
    found = found if isinstance(found, dict) else {}
    return {"read": found.get("read"), "kept": found.get("kept") or [], "tries": found.get("tries") or {}}


def save(state):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(STATE)
    except OSError:
        logger.exception("could not keep where the promises were read to")


def his(message):
    """A line of his own that may hold a promise."""
    text = str(message.get("text") or "")
    return message.get("role") == "user" and origins.is_turn(message) and len(text) <= SPEECH_CHARS and bool(MAYBE_RE.search(text))


def answers_one(message, kept):
    """Whether a line comes right after such a question and names no time: "I'll do it soon" to that asks for no second one."""
    at = float(message["ts"])
    return not TIME_RE.search(message["text"]) and any(0 <= at - float(each["at"]) <= ANSWER_S for each in asked(kept))


def asked(kept):
    """What has been asked of what was kept, with when it was."""
    entries = {found.get("reminder"): found for found in duereminders.load()["entries"].values() if found.get("promise")}
    out = []
    for each in kept:
        found = entries.get(each.get("reminder"))
        if found:
            out.append({**each, "at": float(found.get("spoken_at") or (found.get("pushed") or {}).get("at") or found["at"])})
    return out


def prompt(message, lines, open_now, rows, kept):
    clock = duereminders.local_time
    talk = "\n".join(f"{clock(m['ts'])} {'He' if m['role'] == 'user' else 'Assistant'}: {' '.join(str(m.get('text') or '').split())[:LINE_CHARS]}"
                     for m in lines if m["id"] != message["id"] and float(m["ts"]) <= float(message["ts"]))
    after = "\n".join(f"Assistant: {' '.join(str(m.get('text') or '').split())[:LINE_CHARS]}"
                      for m in lines if float(m["ts"]) > float(message["ts"]) and m["role"] == "assistant")
    due = "\n".join(f"{n}. {found['text']}" for n, found in enumerate(open_now, 1))
    ahead = "\n".join(f"- {row.get('next') or ''}: {row.get('text')}" for row in rows[:20])
    waits = "\n".join(f"- {each['question']}" for each in kept)
    return "\n\n".join([
        f"The talk before it:\n{talk or 'nothing'}",
        f"His line, at {clock(message['ts'])}:\n{' '.join(message['text'].split())}",
        f"What the assistant said to it:\n{after or 'nothing yet'}",
        f"Due reminders still open:\n{due or 'none'}",
        f"Reminders set:\n{ahead or 'none'}",
        f"Questions already waiting:\n{waits or 'none'}"])


def read(message, kept, now, ask=None):
    """What the model makes of one line, or None for no promise. Raises what think.ask raises."""
    from ... import db

    lines = [m for m in db.messages_since(float(message["ts"]) - TALK_S) if origins.is_turn(m)]
    before = [m for m in lines if float(m["ts"]) <= float(message["ts"])][-TALK_MOST:]
    after = [m for m in lines if float(m["ts"]) > float(message["ts"])][:2]
    open_now = [found for found in duereminders.open_ones(now) if not found.get("promise")]
    found = (ask or think.ask)(SYSTEM, prompt(message, before + after, open_now, reminders.upcoming() or [], kept), SCHEMA, models.OPUS, "medium", 90)
    question = " ".join(str(found.get("question") or "").split())
    if not found.get("promise") or not question:
        return None
    about = int(found.get("about") or 0)
    minutes = max(SOONEST_MIN, min(LATEST_MIN, int(found.get("minutes") or 30)))
    return {"question": question, "what": " ".join(str(found.get("what") or "").split()),
            "due": max(now + 60, float(message["ts"]) + minutes * 60), "about": open_now[about - 1] if 0 < about <= len(open_now) else None}


def tick(now=None, ask=None):
    """One look at his new lines. The questions it set. Blocking."""
    from ... import db

    now = time.time() if now is None else now
    with _lock:
        state = load()
        if state["read"] is None:
            state["read"] = now
            save(state)
            return []
        fresh = [m for m in db.messages_since(max(float(state["read"]), now - OLD_S)) if float(m["ts"]) > float(state["read"])]
        out = []
        for message in fresh:
            if not his(message):
                continue
            if now - float(message["ts"]) < SETTLE_S:
                break
            pending = [each for each in state["kept"] if each["due"] > now]
            if character.guests() or answers_one(message, state["kept"]):
                state["read"] = message["ts"]
                continue
            made = None
            try:
                found = read(message, pending, now, ask)
                if found:
                    made = promised.set_question(found["question"], found["due"], now)
                    if made is None:
                        raise RuntimeError("the reminder store took no question")
            except Exception as error:
                tries = int(state["tries"].get(str(message["id"])) or 0) + 1
                logger.warning("what he said he would do could not be kept: %s", error)
                state["tries"] = {str(message["id"]): tries}
                if tries < TRIES:
                    break
                found = None
            state["read"] = message["ts"]
            if found is None:
                continue
            state["kept"] = [*state["kept"], {"reminder": made, "question": found["question"], "due": found["due"]}][-KEPT:]
            save(state)
            if found["about"]:
                duereminders.close(found["about"], "promised", "he said he would do it soon", now)
            gatekeeper.log("hold", promised.PROMISE, found["question"], f"he said he would, so it is asked at {duereminders.local_time(found['due'])}", now)
            out.append(found["question"])
        else:
            state["read"] = max([float(state["read"]), *(float(m["ts"]) for m in fresh)])
        save(state)
        return out


async def run():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logger.exception("could not look for what he said he would do")
        if not await loops.rest(TICK_S):
            return
