"""Plain words to the real thing: "that one where I bounce on my toes" to Pogo hops.

A field in the app sends what he typed or said; the hub answers with what he most likely meant,
a few other things he might have meant, and how sure it is. A name the library knows answers at
once. Anything vaguer goes to Jev (hub/jev.py), who picks from the exercise list. When he is not sure or
nothing in the list fits, one Opus call through the claude CLI (threads.Quick) reads it with the
whole list in its fixed system prompt, and when that fails
or is slow, the plain name search answers instead. docs/api.md, Plain words.
"""

import asyncio
import json
import re
import time

from ... import jev, threads
from ...modules import exercises, workout

KINDS = ("exercise",)
TIMEOUT_S = 12
CACHE_S = 600
CACHE_MAX = 200
TEXT_MAX = 200
ALSO_MAX = 3
JEV_SURE = 0.7
NONE = "none"


def _catalog():
    rows = []
    for ident, name, group, timed, aliases in exercises.LIBRARY:
        extra = f" (also {', '.join(aliases)})" if aliases else ""
        rows.append(f"{ident} | {name}{extra} | {group}{' | timed hold' if timed else ''}")
    return "\n".join(rows)


SYSTEM = (
    "You turn a person's vague words for a bodyweight or gym exercise into the exercise they mean. "
    "They may describe the movement, the feeling, the gear, or only half remember it: \"the thing with "
    "the thing\", \"that one where I bounce on my toes\", \"hanging knees thing\". Pick the most likely "
    "exercise from the list below by its id. Lean on the exercises they did lately when the words are "
    "too vague to place on their own. When nothing in the list fits but you know the exercise, give its "
    "usual name in sentence case instead of an id.\n\n"
    "Answer with one JSON object and nothing else: "
    "{\"id\": \"<id from the list or empty>\", \"name\": \"<usual name when no id fits, else empty>\", "
    "\"group\": \"<push, pull, legs, core or cardio, for a name>\", \"timed\": <true for a hold, for a name>, "
    "\"also\": [\"<up to 3 other ids they might mean>\"], \"sure\": <0 to 1>}\n\n"
    "The list, one per line as id | name (other names) | group:\n" + _catalog()
)

_quick = None
_cache = {}


def quick():
    global _quick
    if _quick is None:
        _quick = threads.Quick(SYSTEM)
    return _quick


def clean(text):
    return " ".join(str(text or "").split())[:TEXT_MAX]


def card(ident):
    """What the app shows for one exercise: id, name, group, timed and the point when there is one."""
    got = exercises.entry(ident)
    if not got:
        return None
    out = {"id": got["id"], "name": got["name"], "group": got.get("group") or "", "timed": bool(got.get("timed")), "known": True}
    if got.get("point"):
        out["point"] = got["point"]
    return out


def new_card(name, group=None, timed=None):
    """An exercise the library does not hold yet, under its usual name rather than his words."""
    shown = exercises.display_name(name)
    return {"id": exercises.clean_id(name), "name": shown,
            "group": group if group in exercises.GROUPS else exercises.infer_group(shown),
            "timed": timed if isinstance(timed, bool) else exercises.infer_timed(shown), "known": False}


def parse(raw):
    """The JSON object in a model's answer, or None."""
    found = re.search(r"\{.*\}", str(raw or ""), re.S)
    if not found:
        return None
    try:
        out = json.loads(found.group(0))
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def answer(text, picked, also=(), sure=0.0, by="name"):
    seen = {picked["id"]} if picked else set()
    others = []
    for ident in also:
        got = card(exercises.resolve(ident) or ident) if isinstance(ident, str) else None
        if got and got["id"] not in seen:
            seen.add(got["id"])
            others.append(got)
        if len(others) >= ALSO_MAX:
            break
    return {"kind": "exercise", "text": text, "match": picked, "also": others,
            "sure": round(max(0.0, min(1.0, float(sure))), 2), "by": by}


def searched(text):
    """The plain name search's answer, for when the model is not there."""
    hits = [h for h in exercises.search(text, ALSO_MAX + 1) if h]
    if not hits:
        return answer(text, None, by="search")
    return answer(text, card(hits[0]["id"]), [h["id"] for h in hits[1:]], 0.4, "search")


def from_model(text, got):
    if not got:
        return None
    ident = str(got.get("id") or "").strip()
    picked = card(exercises.resolve(ident) or ident) if ident else None
    if picked is None and str(got.get("name") or "").strip():
        name = clean(got["name"])
        known = exercises.resolve(name)
        picked = card(known) if known else new_card(name, got.get("group"), got.get("timed"))
    if picked is None:
        return None
    also = got.get("also") if isinstance(got.get("also"), list) else []
    try:
        sure = float(got.get("sure") or 0)
    except (TypeError, ValueError):
        sure = 0.0
    return answer(text, picked, also, sure, "diablo")


def picked(text):
    """Jev's pick from the library, or None when he is not sure or it holds nothing like it."""
    means = {row[0]: row[1] + (f" (also {', '.join(row[4][:3])})" if row[4] else "") for row in exercises.LIBRARY}
    found = jev.choose(f"A person describes an exercise in vague words: \"{text}\"", {"exercise": {
        "type": "choice", "criteria": {**means, NONE: "none of these"}, "instructions": "Which exercise the words most likely mean"}},
        origin="jev words")
    ident = jev.sure(found, "exercise", JEV_SURE)
    if ident not in means:
        return None
    return answer(text, card(ident), [hit["id"] for hit in exercises.search(text, ALSO_MAX + 1) if hit], found["exercise_confidence"], "diablo")


def recent_line():
    try:
        have = workout.recent(limit=8)
    except Exception:
        return ""
    names = [e["name"] for e in have if e]
    return ("Exercises they did lately, newest first: " + ", ".join(names) + ".\n") if names else ""


async def resolve(kind, text, ask=None, now=None):
    """What he meant by `text`, as {kind, text, match, also, sure, by}. match is None when nothing fits."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    text = clean(text)
    if not text:
        raise ValueError("empty text")
    now = time.time() if now is None else now
    exact = exercises.resolve(text)
    if exact and card(exact):
        return answer(text, card(exact), sure=1.0, by="name")
    key = (kind, text.lower())
    held = _cache.get(key)
    if held and now - held[0] < CACHE_S:
        return held[1]
    out = await asyncio.to_thread(picked, text) if ask is None else None
    if out is None:
        try:
            raw = await asyncio.wait_for((ask or quick().ask)(recent_line() + "Their words: " + text), TIMEOUT_S)
        except Exception:
            raw = None
        out = from_model(text, parse(raw)) or searched(text)
    if out["by"] == "diablo":
        if len(_cache) >= CACHE_MAX:
            _cache.pop(next(iter(_cache)))
        _cache[key] = (now, out)
    return out
