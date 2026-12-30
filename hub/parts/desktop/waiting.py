"""What waits on the owner, asked out loud at his desk, one thing at a time, until he has answered it.

Found on 2026-12-13: the count on the orb said something waited on him and nothing ever asked him.
hub/needs.py is the one list of it. What the hub asks aloud is items(): the questions and cards of that list, and
the due reminders he has not answered.

hub/parts/desktop/checkins.py runs the asking in its own loop and behind its own gate. look() brings the records up to
date and says what may be asked now, saw() folds in a look at the desk, holds() gives the reasons only
these asks have, speak() asks one. A record per item in STATE keeps what became of it:

    answered    the item is gone from the list, and so is its record
    replaced    a newer question of Diablo's came before he could answer: next in line once he speaks
    unanswered  no line of his within ANSWER_S: he was not there. Nothing more is asked until he is back
    passed      he talked about something else: quiet for PASSED_S, then at his next return
    later       he said so: quiet for as long as he named, or LATER_S, then at his next return

He is back when he says or types a line at the desk, when the pointer or window moves after the looks at it
saw nothing move for IDLE_S, or when the screen is unlocked. A return is an event, never a timer, so nothing
is asked again only because time went by, and time nobody looked at the desk never counts as him being away.
"""

import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from ... import athome, gatekeeper, needs, origin as origins, parts, personas, questions, snooze
from . import choices, interview, t3ask
from .deskcards import CONV, KIND, PICK_WORDS, pick_choice, plain, reply_choice as yes_or_no, short

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_WAITING_STATE") or Path.home() / ".local" / "state" / "diablo" / "waiting.json")
ENABLED_KEY = "asks.desk"
T3, OWN = needs.T3, needs.OWN
SWITCHES = (T3, OWN)
ANSWER_S = 150
IDLE_S = 600
SLACK_S = 90
RETRY_S = 300
TURN_S = 30
DESK_S = 900
LOOK_BACK_S = 3600
KEEP_S = 36 * 3600
PASSED_S = 3600
DAY_S = 24 * 3600
TOMORROW_S = 12 * 3600
LATER_S = (3 * 3600, 12 * 3600, DAY_S)
AGAIN_S = (0, 3600, 3 * 3600)
CARD_TTL_S = 600
CARD_CONV = "card"
DESK_CLIENTS = ("ears", "desktop", "launcher")
BACKEND = "waiting"

LINES = {
    "t3_asks": "{title} in T3 asks: {question}",
    "t3_title": "{title} in T3",
    "untitled": "A task",
    "no_step": "no word on what it needs",
    "t3_approval": "{title} in T3 needs your approval, which can only be given there. Will you look, or shall I ask later?",
    "t3_multi": "{title} in T3 asks for more than one choice and must be answered there. Will you look, or shall I ask later?",
    "t3_many": "{title} in T3 has too many options to read aloud and must be answered there. Will you look, or shall I ask later?",
    "t3_unread": "{title} in T3 has a question I could not read, so it must be answered there. Will you look, or shall I ask later?",
    "card": "{title} is waiting on you. {question}",
    "card_bare": "{title} is waiting on you: {step}. Shall I tell you more, or let it go?",
    "again": "Still open from earlier.",
    "later": "Very well, I will ask again later.",
    "later_at": "Very well, I will ask again in {when}.",
    "look": "Very well, I will leave it for you in T3.",
    "step_answered": "You answered: {label}",
}
LABELS = {"look": "I will look in T3", "later": "Ask me again later", "more": "Tell me more about it", "let_go": questions.LET_GO}

LEAD = r"(?:(?:no|nope|ok|okay|maybe|please|sir|just|well|thanks|thank you) )*"
TAIL = r"(?: (?:please|thanks|thank you|sir|for now|then))*"
LATER_RE = re.compile(
    LEAD + r"(?:not (?:right )?now|not at the moment|(?:maybe )?later(?: on| today| tonight)?|(?:some )?(?:an)?other time"
    r"|(?:ask|remind|tell) me(?: again)?(?: about (?:it|this|that))? (?:later|tomorrow|another time)"
    r"|i(?:'ll| will) (?:answer|decide|do|look at) (?:it |that |this )?later|leave (?:it|that) for later)" + TAIL)
DELAY_RE = re.compile(r"\b(?:ask|remind|tell|snooze|postpone|wait|again|now|yet|moment)\b")
WHEN_RE = re.compile(r"\b(?:today|tonight|tomorrow)\b")
NO_RE = re.compile(r"\b(?:no|not|never|nor|but|except|instead|without|nej|ikke)\b|n't\b")
LOOK_WORDS = {"look", "myself", "check", "see", "yes", "yeah", "sure", "ok", "okay"}

_lock = threading.RLock()


def enabled():
    from ... import settings

    return settings.is_on(settings.get(ENABLED_KEY) or settings.DEFAULTS[ENABLED_KEY])


def change(on):
    from ... import settings

    settings.set_setting(ENABLED_KEY, "on" if on else "off")


def load(path=None):
    try:
        found = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        found = {}
    found = found if isinstance(found, dict) else {}
    if not isinstance(found.get("items"), dict):
        found["items"] = {}
    for key in ("back_at", "gone_at", "moved_at", "still_at", "locked_at"):
        found[key] = float(found.get(key) or 0)
    return found


def save(state, path=None):
    path = Path(path or STATE)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)
    except OSError:
        logger.exception("could not keep what waits on him")


def words(text):
    return " ".join(personas.words(text))


def is_later(text):
    """(whether the whole line puts the question off, the minutes it names or None)."""

    picked, minutes = snooze.reply_choice(text)
    if picked == snooze.SNOOZE:
        return True, minutes
    return bool(LATER_RE.fullmatch(words(text))), None


def names_a_time(text):
    """Whether a line that could put a question off may as well answer it: "in an hour", "later tonight"."""
    return (is_later(text)[1] is not None or bool(WHEN_RE.search(words(text)))) and not DELAY_RE.search(words(text))


def items(now=None):
    """Everything to ask him aloud, oldest first: what waits on him, and the reminders whose moment has passed."""
    duereminders = parts.other("reminders", "duereminders")
    now = time.time() if now is None else now
    due = [{"key": f"{duereminders.KIND}:{found['client_id']}", "id": found.get("question") or found["client_id"], "kind": duereminders.KIND, "switch": OWN,
            "title": duereminders.LINES["header"], "text": duereminders.raised(found, now),
            "since": float(found["at"]), "client_id": found["client_id"]} for found in (duereminders.bring_back(now) if duereminders else ())]
    return sorted(needs.items(now) + due, key=lambda item: (item["since"], item["id"]))


def asked_aloud():
    return load()["items"]


def desk_lines(now):
    """When he said or typed something at the desk in the last hour, oldest first. A line from a client on
    another computer names that computer and does not count."""
    from ... import db, devices

    out, desk = [], devices.desk_host()
    for message in db.messages_since(now - LOOK_BACK_S):
        if message.get("role") != "user" or message.get("ts") is None or message["ts"] > now:
            continue
        came = (message.get("meta") or {}).get("origin") or {}
        client = came.get("client") or ("ears" if message.get("source") == "voice" else "")
        device = str(came.get("device") or "").lower()
        if client in DESK_CLIENTS and (not device or desk in device):
            out.append(float(message["ts"]))
    return sorted(out)


def moved_on(question):
    """Whether anything else was said since he was asked this, so a bare yes may be meant for that."""
    from ... import db, questions

    at = questions.stamp(question)
    return any(float(message.get("ts") or 0) > at and origins.is_turn(message) for message in db.messages_since(at))


def rest(record, until):
    record.update(settled=True, quiet_until=float(until))


def later_s(record):
    count = int(record.get("later") or 0)
    record["later"] = count + 1
    return LATER_S[min(count, len(LATER_S) - 1)]


def answer_window(asked_at, lines):
    """(when the window after an ask ends, whether he said anything in it). Each line of his opens it anew."""
    end, talked = asked_at + ANSWER_S, False
    for at in lines:
        if asked_at < at <= end:
            end, talked = at + ANSWER_S, True
    return end, talked


def settle(record, item, lines, state, now):
    """What became of the last ask of an item that still waits."""
    from ... import brains, questions

    if not record.get("asked_at") or record.get("settled"):
        return
    asked_at = float(record["asked_at"])
    question = questions.get(record.get("question") or "", now) or {}
    if question.get("state") == "answered":
        if item["kind"] == "card":
            if now - float((question.get("answer") or {}).get("at") or 0) < TURN_S or brains.any_busy():
                return
            card_answered(item, question, record, now)
        else:
            rest(record, now + PASSED_S)
        return
    end, talked = answer_window(asked_at, lines)
    if question.get("state") == "superseded":
        rest(record, asked_at)
    elif question.get("state") == "cancelled":
        rest(record, now + (PASSED_S if talked else later_s(record)))
    elif now > end:
        if talked:
            rest(record, now + PASSED_S)
        else:
            rest(record, asked_at + AGAIN_S[min(max(int(record.get("asks") or 1), 1), len(AGAIN_S)) - 1])
            state["gone_at"] = max(state["gone_at"], asked_at)
        drop(record)


def card_answered(item, question, record, now):
    """The card moves on with his answer, unless the turn that got it already moved it. Only once that turn is
    over, since a failed one puts the question back."""
    from ... import tasks

    answer = question.get("answer") or {}
    labels = answer.get("labels") or []
    label = ", ".join(labels) or answer.get("text") or ""
    if label == LABELS["more"]:
        rest(record, now + later_s(record))
        return
    record["settled"] = True
    record["quiet_until"] = now + PASSED_S
    if questions.lets_go(label) or (not labels and needs.is_let_go(label)):
        tasks.save(item["id"], {"state": "done", "step": tasks.LET_GO}, now)
    else:
        tasks.save(item["id"], {"state": "working", "step": LINES["step_answered"].format(label=label)}, now)


def drop(record):
    """The ask is over, so the question that only stood in for the item goes; one of Diablo's own stays."""
    from ... import questions

    question = questions.get(record.get("question") or "")
    if question and question["state"] == "pending" and (question.get("action") or question.get("about")):
        questions.cancel(question_id=question["id"])


def first(item, now):
    """A fresh record. A question asked on a turn from his desk was put to him there and then."""
    record = {"first_at": min(now, item["since"]), "asks": 0}
    question = item.get("question")
    if question and choices.from_desk(question):
        record.update(asks=1, asked_at=float(question["created"]), question=question["id"])
    return record


def may_ask(record, state, now):
    if now < float(record.get("retry_at") or 0):
        return False
    if not record.get("asks"):
        return not state["gone_at"] or state["back_at"] > state["gone_at"]
    return bool(record.get("settled")) and state["back_at"] > max(float(record.get("quiet_until") or 0), state["gone_at"])


def look(now=None, path=None):
    """Brings the records up to date with the stores and his lines. What may be asked now, the one asked
    least and waiting longest first."""
    from ... import questions

    now = time.time() if now is None else now
    found = items(now)
    lines = desk_lines(now)
    with _lock:
        state = load(path)
        records = state["items"]
        for key in set(records) - {item["key"] for item in found}:
            drop(records.pop(key))
        for item in found:
            if item["key"] not in records:
                records[item["key"]] = first(item, now)
            if item["kind"] == "question":
                questions.keep(item["question"], item["question"]["created"] + KEEP_S, now)
            settle(records[item["key"]], item, lines, state, now)
        if lines:
            state["back_at"] = max(state["back_at"], lines[-1])
        save(state, path)
        ready = [item for item in found if may_ask(records[item["key"]], state, now)]
        ready.sort(key=lambda item: (int(records[item["key"]].get("asks") or 0), item["since"]))
    needs.announce(now)
    return ready


def saw(ctx, now, path=None):
    """One look at the desk: whether he came back to it since the last one."""
    with _lock:
        state = load(path)
        screen, idle = ctx.get("screen"), (ctx.get("desk") or {}).get("idle_s")
        if screen == "locked":
            state["locked_at"] = now
        elif screen == "unlocked" and state["locked_at"]:
            state.update(locked_at=0.0, back_at=now)
        if idle is not None and now - idle <= state["moved_at"] + SLACK_S:
            state["still_at"] = now
        elif idle is not None:
            moved, last = now - idle, state["moved_at"]
            if last and moved - last >= IDLE_S and state["still_at"] - last >= IDLE_S - SLACK_S:
                state["back_at"] = max(state["back_at"], moved)
            state["moved_at"] = moved
        save(state, path)


def any_left(path=None):
    """Whether anything waited at the last look."""
    return bool(load(path)["items"])


def open_ask(now=None, path=None):
    """The record of the ask he may still be answering, or None."""
    from ... import questions

    now = time.time() if now is None else now
    asked = [r for r in load(path)["items"].values() if r.get("asked_at") and not r.get("settled")]
    for record in sorted(asked, key=lambda r: r["asked_at"], reverse=True):
        question = questions.get(record.get("question") or "", now)
        if question and question["state"] == "pending" and now <= answer_window(float(record["asked_at"]), desk_lines(now))[0]:
            return record
    return None


def settled(question_id, path=None):
    """Whether an ask of this question is over for now, so it holds nothing else up."""
    return any(r.get("question") == question_id and r.get("settled") for r in load(path)["items"].values())


def busy(now=None, path=None):
    """Whether he has a question in front of him already: an offer, a check-in, an interview, a due reminder
    just said or one of these."""
    from ... import questions

    return bool(interview.asking() or questions.pending(CONV, now) or open_ask(now, path)
                or parts.ask("reply awaited", now))


def waiting_on_him(now=None):
    """A question already waits on him: Diablo's own in the main conversation, unless he let it rest,
    or anything he is being asked aloud."""
    from ... import brains, questions

    return any(not settled(q["id"]) for q in questions.live(brains.MAIN)) or busy(now)


def holds(item, ctx, now):
    """Why this one waits though the moment is clear for a check-in."""
    duereminders = parts.other("reminders", "duereminders")
    out = []
    if duereminders and item["kind"] == duereminders.KIND and not duereminders.config()["speak"]:
        out.append("spoken reminders are off")
    desk, lines = ctx.get("desk") or {}, desk_lines(now)
    idle = desk.get("idle_s")
    here = desk.get("fullscreen") or (idle is not None and idle <= DESK_S) or (lines and now - lines[-1] <= DESK_S)
    if not here:
        out.append("he is not at the desk")
    if needs.just_talked(item, now):
        out.append("he was just talking about it")
    return out


def askable(question):
    """Whether a question written elsewhere can be put to him as it is: in everyday words, not a command or a tool call."""
    from ... import questions

    try:
        questions.plain_question(question)
    except ValueError:
        return False
    return True


def prepare(item, now):
    """(line, question) to ask an item with, or None when it was settled meanwhile. A line about T3 or a card
    gets a question of its own, which says no more than the item and goes when the item does."""
    from ... import questions

    if item["kind"] == "question":
        return questions.spoken_text(item["question"]), item["question"]
    title, card = short(item["title"] or "A task", 60), item["card"]
    if questions.technical(title):
        title = LINES["untitled"]
    ask = card.get("ask") or {}
    if item["kind"] == "card":
        about = {"task": item["id"], "title": item["title"]}
        labels = ask.get("options") or []
        line = ""
        if ask and questions.fits([o["label"] for o in labels]) and askable(questions.framed(ask["question"], title)):
            body = {"question": questions.framed(ask["question"], title), "header": ask.get("header") or "Waiting", "options": labels,
                    "recommended": next((i + 1 for i, o in enumerate(labels) if o.get("recommended")), None), "multi": ask.get("multi")}
        else:
            step = str(ask.get("question") or card.get("step") or "").rstrip(" .")
            step = step if step and not questions.technical(step) else LINES["no_step"]
            line = LINES["card_bare"].format(title=title, step=step)
            if ask and askable(ask["question"]):
                line = LINES["card"].format(title=title, question=ask["question"])
            body = {"question": line, "header": "Waiting", "options": [{"label": LABELS["more"]}, {"label": LABELS["let_go"]}]}
            about["let_go"] = True
        question = questions.ask(f"{CARD_CONV}-{item['id']}", body, now=now, about=about, persona="diablo")
        if not line:
            line = LINES["card"].format(title=title, question=questions.spoken_text(question)) if body["question"] == ask["question"] else questions.spoken_text(question)
        return line, question
    base = {"kind": KIND, "env": card.get("machine") or "", "thread_id": item["id"], "title": title}
    held = questions.framed(ask.get("question"), LINES["t3_title"].format(title=title)) if item["kind"] == "held" else ""
    if held and questions.fits([o.get("label") or "" for o in ask.get("options") or []]) and askable(held):
        question = questions.ask(CONV, {"question": questions.framed(ask["question"], LINES["t3_title"].format(title=title)), "header": "T3", "allow_text": False,
                                        "options": [{"label": o["label"]} for o in ask["options"]]},
                                 now=now, ttl_s=CARD_TTL_S, action=dict(base, checkin="t3_held"), origin="checkin")
        return question["question"], question
    request_id, found = t3ask.read_request(base["env"], item["id"]) if not held else (None, "unread")
    if request_id is None and found == "gone":
        return None
    if request_id is not None and not all(questions.fits(q["labels"]) and askable(questions.framed(q["question"], title)) for q in found):
        request_id, found = None, "many" if any(len(q["labels"]) > questions.OPTIONS_MAX for q in found) else "unread"
    if request_id is not None:
        line, block = t3ask.pick_block(dict(base, request_id=request_id, questions=found, answers={}, desk=True), 0, now=now)
        intro = LINES["t3_asks"].format(title=title, question=found[0]["question"])
        return t3ask.read_out(found[0], intro), questions.get(block["id"], now)
    line = LINES[f"t3_{found}"].format(title=title)
    question = questions.ask(CONV, {"question": line, "header": "T3", "allow_text": False, "harmless": True,
                                    "options": [{"label": LABELS["look"]}, {"label": LABELS["later"]}]},
                             now=now, ttl_s=CARD_TTL_S, action=dict(base, checkin="t3_look"), origin="checkin")
    return line, question


def speak(item, now, path=None):
    """Asks one item: the ears say it, then its cards come up on the desktop. True when he was asked, False
    when the ears would not say it, None when this one cannot be put to him now and the next one may go."""
    from ... import deliver, personas, questions

    duereminders = parts.other("reminders", "duereminders")
    if duereminders and item["kind"] == duereminders.KIND:
        return duereminders.say_again(item["client_id"], now)
    try:
        made = prepare(item, now)
    except Exception as error:
        logger.info("what waits: %s could not be read: %s", item["key"], error)
        made = None
    if made is None:
        with _lock:
            state = load(path)
            state["items"].setdefault(item["key"], first(item, now))["retry_at"] = now + RETRY_S
            save(state, path)
        return None
    line, question = made
    own = item["kind"] == "question"
    record = load(path)["items"].get(item["key"]) or first(item, now)
    asks = int(record.get("asks") or 0)
    if asks:
        line = f"{LINES['again']} {line}"
    persona = (questions.asked_by(question) if own else None) or personas.DIABLO
    said = gatekeeper.speak(line, "question", persona=persona, key=f"{item['key']}-{asks}-{int(record.get('asked_at') or 0)}", now=now,
                             need=athome.Need(athome.DESK))
    if not said.get("ok"):
        if not own:
            questions.cancel(question_id=question["id"], now=now)
        logger.info("what waits: %s not said: %s", item["key"], said.get("why"))
        return False
    question = questions.put_again(question, now) or question
    with _lock:
        state = load(path)
        state["items"][item["key"]] = dict(record, asks=asks + 1, asked_at=now, question=question["id"], settled=False, quiet_until=0)
        save(state, path)
    if not own:
        deliver.store(line, KIND, [questions.public(question)], meta={"pushed": False, "persona": persona})
    personas.spoke(persona)
    choices.show(question)
    logger.info("what waits: asked %s (%s), time %d", item["key"], short(item["title"], 60), asks + 1)
    return True


def let_go(thread_id, now=None):
    quiet(thread_id, PASSED_S, time.time() if now is None else now)


def quiet(thread_id, seconds, now, path=None, later=False):
    """The open asks about one thread stay quiet for a while."""
    with _lock:
        state = load(path)
        keys = {item["key"] for item in items(now) if item["id"] == thread_id}
        for key in keys:
            record = state["items"].setdefault(key, {"first_at": now, "asks": 1})
            rest(record, now + (later_s(record) if later else seconds))
        save(state, path)


def reply_choice(question, text):
    """A short spoken answer to a T3 card of these, as its option index, or None for the brain."""
    action = question.get("action") or {}
    said = plain(text)
    if not said or len(said) > PICK_WORDS or str(text).strip().endswith("?"):
        return None
    labels = [o.get("label") or "" for o in question.get("options") or []]
    if action.get("checkin") == "t3_look":
        if is_later(text)[0] or needs.is_let_go(text):
            return 1
        return 0 if LOOK_WORDS.intersection(said) and not NO_RE.search(" ".join(said)) else None
    if needs.is_let_go(text):
        return next((index for index, label in enumerate(labels) if questions.lets_go(label)), None)
    if NO_RE.search(" ".join(said)):
        return None
    picked = pick_choice(text, labels)
    if picked is None and "let it go" not in str(question.get("question") or "").lower():
        picked = 0 if yes_or_no(text) == 0 else None
    return picked


def answer(question, now, path=None):
    """His pick on a T3 card of these. The line to say back."""
    t3settle = parts.other("t3", "t3settle")
    action = question.get("action") or {}
    picked = ((question.get("answer") or {}).get("choices") or [0])[0]
    if action.get("checkin") == "t3_look":
        quiet(action["thread_id"], 0, now, path, later=True)
        return LINES["look"] if picked == 0 else LINES["later"]
    if t3settle is None:
        return LINES["later"]
    line = t3settle.answer(action["thread_id"], question["options"][picked]["label"])
    quiet(action["thread_id"], PASSED_S, now, path)
    return line


def put_off(text, now=None, path=None, to=None):
    """(the line to say, the persona who asked) when he answers an open ask with later, else None. A question of
    Diablo's stays open in the apps; the card of anything else comes down. to is who he said it to, when that
    is known: what the other one asked stays as it is."""
    from ... import personas, questions

    now = time.time() if now is None else now
    asked = open_ask(now, path)
    if asked is None:
        return None
    question = questions.get(asked["question"], now)
    if not questions.theirs(question, to):
        return None
    if questions.parse_reply(question, text) is not None or moved_on(question) \
            or (question.get("allow_text") and names_a_time(text)):
        return None
    later, minutes = is_later(text)
    if not later and not (needs.is_let_go(text) and (question.get("action") or {}).get("checkin") == "t3_pick"):
        return None
    with _lock:
        state = load(path)
        for record in state["items"].values():
            if record.get("question") == question["id"]:
                rest(record, now + (DAY_S if not later else minutes * 60 if minutes else
                                    TOMORROW_S if "tomorrow" in words(text) else later_s(record)))
        save(state, path)
    if question.get("action") or question.get("about"):
        questions.cancel(question_id=question["id"], now=now)
    if not later:
        return None
    line = LINES["later_at"].format(when=snooze.minutes_words(minutes)) if minutes else LINES["later"]
    return line, questions.asked_by(question) or personas.DIABLO


def keeps(card, now, path=None):
    """Whether a waiting card is still to be asked, so it may not expire yet."""
    record = load(path)["items"].get(needs.card_key(card))
    return bool(record) and now - float(record.get("first_at") or now) < KEEP_S
