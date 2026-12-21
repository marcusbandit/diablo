"""Diablo and Milim talking to each other directly.

Each persona has a tool for the other: talk_to_milim in Diablo's session, talk_to_diablo in hers
(hub/mcp_server.py). The tool asks the hub (POST /v1/personas/talk), and the hub runs one turn in
the other persona's own brain: a fork of her own claude session, with her own charter and memory,
so the answer is hers and never written from the caller's side. It runs inside the caller's turn,
which already holds the conversation, so it takes no conversation lock.

    quiet       the turn's origin says it is from the other persona, not from the owner. Nothing it
                writes is spoken at the desk or sent to his phone; only a tool she chooses to call
                (notify, send_voice) reaches him.
    history     every exchange is kept whole, for good, in the talks table (hub/history.py), where
                thread_history finds it, so either can answer "what did you two talk about". The
                personas.talks setting holds the newest KEEP, clipped, for the brackets: each
                persona's bracket carries the newest few she was part of (rolling.py).
    loops       one exchange at a time per conversation; the persona being asked cannot ask back
                while she answers (her reply is the answer); one turn sends the other at most
                ROUNDS messages; and a conversation holds at most RATE[0] exchanges in RATE[1]
                seconds, so the two never ping-pong.
"""

import asyncio
import functools
import json
import logging
import re
import threading
import time

from . import history, owner, personas, settings

logger = logging.getLogger(__name__)

LOG_KEY = "personas.talks"
KEEP = 60
ROUNDS = 3
RATE = (8, 600)
TIMEOUT_S = 150
SHOWN = 4
SHOWN_S = 43200
CLIP = 240
TOOLS = {personas.DIABLO: "talk_to_milim", personas.MILIM: "talk_to_diablo"}

ORIGIN = owner.fill("a message from {caller}, your other persona, sent from inside {his} own turn; not from {owner}. "
                    "Nothing you write here is spoken at his desk or sent to his phone")
NOTE = owner.fill("({caller} is talking to you, not {owner}. Answer {him} in your own voice and from your own memory; "
                  "your reply goes straight back to {him} and to nobody else. {owner} hears none of it unless you "
                  "choose to tell him something yourself with notify. Do not call {tool}: your reply is the answer.)")

_lock = threading.Lock()
_active = {}
_rounds = {}
_recent = {}


def tool_for(persona):
    return TOOLS[personas.of(persona)]


def _pronouns(persona):
    return ("her", "her") if personas.of(persona) == personas.MILIM else ("his", "him")


def admit(conv, caller, turn="", now=None):
    """None when the caller may talk to the other one now, and the exchange is booked; else why not."""
    now = time.time() if now is None else now
    caller = personas.of(caller)
    callee = personas.other(caller)
    with _lock:
        busy = _active.get(conv)
        if busy is not None:
            if busy[1] == caller:
                return (f"{personas.name(busy[0])} is talking to you right now and only one talk runs at a time. "
                        f"If you are answering {_pronouns(busy[0])[1]}, your reply is the answer; say it there.")
            return f"You are already talking to {personas.name(busy[1])}; wait for the answer."
        for key, (count, at) in list(_rounds.items()):
            if now - at > 3600:
                del _rounds[key]
        key = (conv, caller, str(turn or ""))
        count = _rounds.get(key, (0, now))[0]
        if turn and count >= ROUNDS:
            return (f"That is {count} messages to {personas.name(callee)} in this turn, the most one turn may "
                    "send. Carry on with what you have.")
        times = [t for t in _recent.get(conv, []) if now - t <= RATE[1]]
        if len(times) >= RATE[0]:
            _recent[conv] = times
            return (f"You and {personas.name(callee)} have talked {len(times)} times in the last "
                    f"{RATE[1] // 60} minutes. That is enough for now; carry on with what you have.")
        _active[conv] = (caller, callee)
        _rounds[key] = (count + 1, now)
        _recent[conv] = times + [now]
    return None


def release(conv):
    with _lock:
        _active.pop(conv, None)


def talks():
    try:
        found = json.loads(settings.get(LOG_KEY) or "[]")
    except ValueError:
        return []
    return [t for t in found if isinstance(t, dict)] if isinstance(found, list) else []


def record(caller, said, reply, error="", now=None):
    entry = {"at": time.time() if now is None else now, "from": personas.of(caller),
             "to": personas.other(caller), "said": str(said or ""), "reply": str(reply or "")}
    if error:
        entry["error"] = str(error)[:200]
    try:
        history.add_talk(entry)
    except Exception:
        logger.exception("could not keep the talk between the personas in the history")
    entry = dict(entry, said=entry["said"][:2000], reply=entry["reply"][:2000])
    try:
        settings.set_setting(LOG_KEY, json.dumps((talks() + [entry])[-KEEP:]))
    except Exception:
        logger.exception("could not keep the talk between the personas")
    return entry


def _clip(text, most=CLIP):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def _age(seconds):
    from . import context

    return context.age_words(max(0, seconds))


def line(entry, persona, now=None):
    """One talk as the persona reads it: who said what to whom, and the answer."""
    now = time.time() if now is None else now
    me = personas.of(persona)
    other = personas.name(personas.other(me))
    asked = entry.get("from") == me
    said, reply = _clip(entry.get("said")), _clip(entry.get("reply"))
    if asked:
        text = f"you said to {other} \"{said}\"; " + (f"{other} answered \"{reply}\"" if reply else f"{other} did not answer")
    else:
        text = f"{other} said to you \"{said}\"; " + (f"you answered \"{reply}\"" if reply else "you did not answer")
    return f"- {_age(now - float(entry.get('at') or 0))}: {text}"


def mine(persona, entries=None):
    persona = personas.of(persona)
    return [t for t in (talks() if entries is None else entries) if persona in (t.get("from"), t.get("to"))]


def recent(persona, now=None, entries=None, most=SHOWN, within=SHOWN_S):
    """The newest talks the persona was part of, oldest first, for her bracket: [] when none."""
    now = time.time() if now is None else now
    return [t for t in mine(persona, entries) if now - float(t.get("at") or 0) <= within][-most:]


def lines(persona, now=None, entries=None):
    now = time.time() if now is None else now
    return [line(t, persona, now) for t in recent(persona, now, entries)]


def head(persona):
    other = personas.name(personas.other(persona))
    return f"Your recent talks with {other}, the two of you alone, {owner.called()} heard none of it:"


WORD = re.compile(r"[a-z0-9']+")
STOP = frozenset((
    "about", "and", "are", "but", "can", "did", "does", "for", "from", "had", "has", "have", "her", "him", "his",
    "how", "said", "say", "says", "she", "talk", "talked", "talking", "talks", "tell", "that", "the", "them",
    "then", "there", "this", "two", "was", "were", "what", "when", "where", "which", "who", "why", "with",
    "you", "your", "diablo", "milim", "ask", "asked",
))


def search(query, persona, limit=4, now=None, entries=None):
    """thread_history's lines for talks with the other persona, newest first: the ones whose words
    match the query's content words; when none match and the query asks about their talks at all
    (names the other one or says talk), the newest few."""
    query = str(query or "").lower()
    wanted = {w for w in WORD.findall(history.fold(query)) if len(w) > 2 and w not in STOP}
    asks_about_talks = bool(personas.SAID[personas.other(persona)].search(query)) or "talk" in query
    kept = history.talks(personas.of(persona)) if entries is None else mine(persona, entries)
    newest = list(reversed(kept))
    found = [t for t in newest if wanted & set(WORD.findall(history.fold(f"{t.get('said', '')} {t.get('reply', '')}")))]
    if not found and asks_about_talks:
        found = newest
    return [line(t, persona, now) for t in found[:limit]]


async def brain_turn(conv, caller, callee, text, under=None):
    """The other persona's reply, from a fork of her own session: (text, error)."""
    from . import brains

    if brains.backend() != "claude":
        return "", f"{personas.name(callee)} can only be asked on the claude brain"
    his, him = _pronouns(caller)
    origin = ORIGIN.format(caller=personas.name(caller), his=his)
    note = NOTE.format(caller=personas.name(caller), him=him, tool=tool_for(callee))
    notes = [note] + ([head(callee)] + lines(callee) if lines(callee) else [])
    message = brains.prefix(origin, notes) + "\n" + text
    turn = await brains.run_side(conv, message, None, None, origin=origin, persona=callee, under=under, recap=text)
    return turn.text or "", turn.error or ""


async def exchange(conv, caller, text, turn="", run=None, now=None, under=None):
    """One message from a persona to the other and the other's reply. Returns {"reply", "from"} on
    an answer, {"refused"} when a loop guard said no, {"error"} when the other one could not answer."""
    caller = personas.valid(caller)
    text = str(text or "").strip()
    if caller is None:
        return {"refused": "unknown persona"}
    if not text:
        return {"refused": f"Say what to tell {personas.name(personas.other(caller))}."}
    conv = str(conv or "main")
    refused = admit(conv, caller, turn, now)
    if refused:
        logger.info("%s to %s refused: %s", caller, personas.other(caller), refused)
        return {"refused": refused}
    callee = personas.other(caller)
    run = run or functools.partial(brain_turn, under=under)
    reply, error = "", ""
    try:
        reply, error = await asyncio.wait_for(run(conv, caller, callee, text), timeout=TIMEOUT_S)
    except asyncio.TimeoutError:
        error = f"{personas.name(callee)} did not answer within {TIMEOUT_S // 60} minutes"
    except Exception as failed:
        logger.exception("%s could not answer %s", callee, caller)
        error = str(failed)[:200]
    finally:
        release(conv)
    record(caller, text, reply, "" if reply else error)
    logger.info("%s talked to %s: %r -> %r", caller, callee, text[:80], reply[:80])
    if reply:
        return {"reply": reply, "from": callee}
    return {"error": error or f"{personas.name(callee)} gave no answer", "from": callee}
