"""The card a schedule goes up on before it is set from chat. What will run without him there, a new schedule or new
words or a new cadence, waits for his yes; every other change is done at once.

Each card is a question in a conversation of its own, so no later question takes its place and several can wait. It is
posted in his room by itself. His tap comes through hub/deliver.py, and a short yes or no in the chat through said().
"""

import datetime as dt
import time
import uuid

from . import brains, deliver, owner, personas, proactive, questions, schedules, schedulewords
from .schedules import KINDS, Problem, coming, create, edit, options_of, title_of

KIND = "schedule"
WHAT_RUNS = ("text", "repeat")
FIELDS = ("text", "due", "repeat", "name", "model", "effort", "lands", "notify")
CLEARED = ("name", "model", "effort")
AS_SHOWN = ("text", "anchor_local", "recurrence")
CARD_S = 7 * 24 * 3600
SAID_S = 15 * 60


def propose(draft, number=None, origin="", persona=None):
    """What Diablo wants to schedule. Returns {"question"} for a card, or {"schedule"} for what was done. Raises Problem."""
    draft = {name: value for name, value in draft.items() if name in FIELDS + ("kind",) and value is not None
             and (value != "" or number is not None and name in CLEARED)}
    row = schedules._row(number) if number is not None else None
    if row is None and draft.get("kind") not in KINDS:
        raise Problem(400, "kind must be message or task")
    draft.update(schedules._checked(draft))
    if row is not None:
        draft.pop("kind", None)
        if not any(name in draft for name in WHAT_RUNS):
            return {"schedule": edit(number, **draft)}
    text = schedules._words(draft.get("text") or (row or {}).get("text"))
    if row is None or "due" in draft or "repeat" in draft:
        repeat = str(draft.get("repeat") or (row or {}).get("recurrence") or "none")
        times = coming(draft.get("due"), repeat, 1, number)
        draft["repeat"] = times["recurrence"]
        draft.pop("due", None)
        if times["recurrence"] != "manual" and not times["recurrence"].startswith("cron "):
            # The very time the card shows, however long he takes to tap it.
            draft["due"] = times["time"]
        repeats, first = times["repeats"], next(iter(times["next"]), "")
    else:
        repeats, first = row["repeats"], row.get("next_due_utc") or ""
    kind = draft.get("kind") or row["kind"]
    options = options_of({**((row or {}).get("options") or {}), **draft})
    said, new = schedulewords.CARD, row is None
    single = repeats == "once"
    fields = [(said[f"field_{kind}"], title_of(options, text)),
              (said["field_when"], local_words(first) if single else repeats),
              (said["field_next"], "" if single else local_words(first)),
              (said["field_model"], " ".join(part for part in (options["model"], options["effort"]) if part)),
              (said["field_answer"], schedulewords.HISTORY if options["lands"] == "history" else ""),
              (said["field_notify"], said["notify"] if options["notify"] else "")]
    for old in cards():
        if old["action"]["id"] == number and (number is not None or old["action"]["draft"].get("text") == draft["text"]):
            questions.cancel(question_id=old["id"])
    asked = questions.ask(f"schedule-card-{uuid.uuid4().hex[:12]}", {
        "header": said["header"], "question": said["question_new" if new else "question_change"],
        "options": [{"label": said["yes_new" if new else "yes_change"]}, {"label": said["no"]}], "allow_text": False,
        "approval": {"fields": [{"label": label, "value": value} for label, value in fields if value], "body": text, "approve": 0},
    }, ttl_s=CARD_S, action={"kind": KIND, "id": number, "draft": draft, "was": as_shown(row)}, origin=origin, turn="",
        persona=persona or None)
    blocks = [questions.public(asked)]
    if (asked.get("approval") or {}).get("cut"):
        blocks.append({"kind": "code", "title": said["whole"], "lang": "text", "code": text, "question": asked["id"]})
    deliver.store(asked["question"], KIND, blocks, meta={"pushed": False, "persona": personas.of(persona)})
    return {"question": asked}


def as_shown(row):
    return {name: str(row.get(name) or "") for name in AS_SHOWN} if row else None


def told(question):
    """What the brain hears of a card that went up."""
    return (f"A card for this is up in his room (question {question['id']}). Nothing is set yet: the hub sets it when he taps yes or "
            "answers yes, and no new turn comes from that. End with one short line that it waits for his yes; do not repeat the card.")


def answer(question):
    """His answer to the card: the line to show him. Raises Problem when the service will not have it."""
    action, said = question["action"], schedulewords.CARD
    if ((question.get("answer") or {}).get("choices") or [1])[0] != 0:
        return said["left"]
    new = action.get("id") is None
    if new:
        done = create(source="diablo", **action["draft"])
    else:
        schedules.sync()
        if as_shown(schedules._row(action["id"])) != action["was"]:
            raise Problem(409, said["changed_since"])
        done = edit(action["id"], **action["draft"])
    when = done["repeats"] if done["recurrence"] != "none" else local_words(done["next"])
    return said["done_new" if new else "done_change"].format(title=done["title"], when=when)


def cards(now=None):
    """The cards that wait for him, newest first."""
    return [each for each in questions.pending(now=now) if (each.get("action") or {}).get("kind") == KIND]


def said(text, to=None, now=None):
    """(the card, the choice) for a short yes or no right after one went up, else (None, None). A question he was asked
    since goes first, and with several cards up only a tap can say which."""
    now = time.time() if now is None else now
    waiting = [each for each in cards(now) if questions.theirs(each, to)]
    fresh = [each for each in waiting if now - questions.stamp(each) <= SAID_S]
    if len(waiting) != 1 or not fresh or any(questions.stamp(each) > questions.stamp(fresh[0]) for each in questions.live(brains.MAIN, now)):
        return None, None
    choices, _ = questions.parse_answer(fresh[0], text)
    choice = choices[0] if choices else proactive.reply_choice(text)
    return (fresh[0], choice) if choice in (0, 1) else (None, None)


def local_words(stamp):
    """"Thursday 24 December at 09:00" for a time in UTC, in his zone, with its weekday."""
    if not stamp:
        return ""
    at = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(owner.zone())
    return f"{at:%A} {at.day} {at:%B} at {at:%H:%M}"
