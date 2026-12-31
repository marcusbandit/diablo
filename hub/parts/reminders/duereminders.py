"""Due reminders reach him: said aloud at his desk, a card on the desktop, and a ping on his phone.

Found on 2026-12-12: a reminder set by voice at the desk ("remind me again in 10 minutes") came due
mid conversation, the reminder service logged it sent, and it only landed as a line in the app. Nothing
said it, and the app has no notifier of its own, so nothing pinged the phone either.

The reminder service hands every due reminder to POST /v1/notify with kind reminder and a client id
`remind-task-<reminder>-<due>-<claimed>`, with `-now` after it when he asked for it at once. arrive() takes that before the line is stored:

    ledger    one entry per client id (hub/parts/reminders/ledger.py), so a retry or a hub restart never makes a second one
    card      a question in its own conv with Done, In 10 minutes and Dismiss, attached to the stored line, so
              the apps show the same choice; a newer occurrence of a reminder replaces the card before it
    phone     push() sends the phone a notify command (the bedtime nudge's road), at the desk or away

The loop (run) looks every TICK_S seconds at the entries still waiting to be said:

    at desk   ears reporting and not off, screen unlocked, and the desk touched in the last
              proactive.active_min minutes, a spoken turn in that time, or the ears in a conversation
    away      the ears off or the screen locked for AWAY_GRACE_S: the phone ping alone is right
    still     unlocked with the ears on, but nothing moved: typing looks like that too, so a touch within
              STILL_S still gets it said, and after that it counts as away
    card      at the desk the reminder goes up as a card beside the orb that stays until it is done,
              snoozed, dismissed or the question expires (QUESTION_TTL_S)
    spoken    once the ears are asleep (the gap after a conversation), no call, no dictation, no guests,
              unlocked, and at night only while he is plainly working; the ears say it and open the
              question window, so "done", "snooze" or "in ten minutes" answer it right after (reply_choice)

A reminder he set himself skips every nudge limit: no cooldown after a turn, no gap after a check-in,
no daily cap, and a fullscreen window does not hold it. Once he was seen at the desk it is kept until it is
said, answered or its card expires. A reminder that asks for nothing but his creatine goes quiet, card and
pings with it, once the day's creatine is ticked (checkins.creatine_done). The client id goes to the ears as the line's key, and the ears take a
key once, so a timeout, a retry or a hub restart never says it twice.

Found on 2026-12-14: reminders he had dealt with still counted as waiting on him, and the rest were never raised.
Every turn of his now carries the open ones with their ids (open_note), so a late "done" can settle one, one
that only told him to get up clears itself once he is talking, and hub/parts/desktop/waiting.py brings what is left up once
at the desk (bring_back).

Every reminder waits until he is where he can do it (place.py). POST /v1/notify asks that before arrive() is called: while
he is elsewhere it answers that the reminder is held, nothing is stored, shown, said or pinged, and the reminder service asks
again. All the later roads ask too: the card and the line at the desk (tick), the phone ping and its second tries
(ping_again), the ask at the desk (say_again) and what was kept while he slept (elsewhere).

What is said, shown and pinged is worded for what he is doing at that moment (hub/parts/reminders/reminderfit.py): a reminder
that tells him to put the phone down while he watches a video at the desk says to close the video instead. The
stored text never changes, and without a moment to read the words go out as they are.

A reminder is written for the minute it comes due, so its words run out (hub/parts/reminders/moments.py). Found on 2026-12-21: one
for a meeting was read out as still open many hours after it, "in 30 minutes" and all. Every road
that says, shows or pings one now asks the clock first. The time left is counted from now, on something that
stays up it gives way to the clock time, and once the moment has passed the reminder is closed with its card and never
said, shown, pinged or listed again. One about an event or something with a deadline leaves one short question
in the past tense, asked once at the desk ("How was the meeting with Alex?"); any other goes in silence. A chore
that names no moment stays open as before, a repeating one only for the day it came.

What a reminder is for decides whether now is the time for it (judging.py, replan.py). notice() asks before anything reaches him, and speak(),
ping() and say_again() wait when his day has changed since. One whose purpose is known is purposed: the shortcuts by its words
alone, such as the creatine of the day being ticked, are not for it.

A snooze sets a real reminder through the remind CLI (hub/parts/reminders/reminders.py), and every outcome, spoken,
shown, pushed and the answer, stays in the ledger, which list_reminders with include_past reads.
"""

import asyncio
import datetime as dt
import logging
import re
import threading
import time

from ... import athome, deskbox, doors, gatekeeper, loops, needs, origin as origins, owner, parts, personas, settings, snooze, upcoming
from . import conditions, judging, moments, place, promised, reminderfit, reminders
from .ledger import PASSED, entry, load, local_time, parse_client, prune, update

logger = logging.getLogger(__name__)

CONV = "reminders"
KIND = "reminder"
ZONE = owner.zone()

TICK_S = 10
PROBE_S = 20
AWAY_GRACE_S = 180
STILL_S = 15 * 60
REPLY_S = 180
LATE_S = 30 * 60
AWAKE_S = 10 * 60
UP_HOURS = range(3, 14)
NOTE_MOST = 8
NOTE_TEXT = 200
QUESTION_TTL_S = 12 * 3600
CARD_TTL_S = QUESTION_TTL_S
EARS_FRESH_S = 60
EARS_AWAY = ("off", "untrained")
NIGHT_ACTIVE_S = 120
HOUR_RE = re.compile(r"^The hour you named has arrived\.\s*")
PASSED_WHY = "its moment had passed"
FOLLOW_KEEP_S = 12 * 3600
NEXT_RE = re.compile(r"\s+I shall remind you again [^.]*\.\s*$")
SNOOZE_DEFAULT_MIN = 10
PUSH_TEXT = 400
SAID_TOGETHER = 4
GATHERED_MOST_S = 600

LINES = {
    "header": "Reminder",
    "framed": "Reminder: {text}",
    "push_title": "Reminder",
    "done": "Very good, sir.",
    "snoozed": "In {when}, then.",
    "dismissed": "As you wish.",
    "snooze_failed": "I could not reschedule it: {why}",
    "nothing": "I did not catch that.",
    "again": "From earlier: {text}",
    "more": "And {count} more in the app.",
    "note": ("[due reminders still open, by question id: {open}. When this line plainly says one of them is done, or that he "
             "does not want it, withdraw it with cancel_question and that id, however long ago it came due, also when all you "
             "did was log the thing or hide its card. A bare yes, ok or done that could be about something else settles none. "
             "One that told him to get up is over once he has clearly been up a while: withdraw it too, and when it also asked "
             "something else of him, tell him that part once before you do.]"),
}
LABELS = ("Done, tick off the reminder", "Remind me in 10 minutes", "Dismiss the reminder")

TAKE_CREATINE_RE = re.compile(r"\b(?:take|drink|have|tag|drik)\s+(?:(?:your|my|the|some|din|min)\s+)?(?:creatine|kreatin)\b"
                              r"|^\s*(?:creatine|kreatin)\W*$", re.IGNORECASE)
UP_RE = re.compile(r"\b(?:(?:get|getting) (?:yourself )?(?:up|out of bed)|wak(?:e|ing)(?: up)?|out of bed|rise and shine"
                   r"|stå op|vågn(?: op)?)\b")
UP_FILL = {"time", "to", "now", "sir", "please", "it", "is", "it's", "its", "you", "need", "should", "must", "have", "got",
           "the", "a", "day", "already", "and", "good", "morning", "afternoon", "hey", "come", "on", "of", "bed", "your",
           "start", "today", "for"}
CREATINE_LOOK_S = 60
CANCELLED_LOOK_S = 60
PUSH_AGAIN_S = 30
PUSH_AGAIN_MOST_S = 300
NOT_HOME_S = 120


def on(value):
    return settings.is_on(value)


def config():
    manners = deskbox.manners()
    return {
        "speak": on(settings.get("reminders.speak") or settings.DEFAULTS.get("reminders.speak", "on")),
        "active_min": manners["active_min"],
        "night": manners["night"],
    }


def labels_of(found):
    """What he may answer: a promise of his asks only whether he kept it (promises.py)."""
    return promised.LABELS if found.get("promise") else LABELS


def own_rows():
    return reminders.by_id()


def own_row(reminder_id):
    """The reminder as the remind CLI holds it, for its own words and its kind; {} when unread."""
    return own_rows().get(reminder_id, {})


def home_only(found):
    """Whether a reminder is only for when he is home, as it is set now, else as it was when it came due."""
    return bool(own_row(found.get("reminder")).get("home_only", found.get("home_only")))


def out_of_place(found, now, path=None, desk=None):
    """Whether it must stay quiet now because he cannot do it where he is. For the phone (desk None) his phone may be asked where
    it is, once for each reminder. Blocking, so never on the loop."""
    if desk is None and now < float(found.get("not_home_until") or 0):
        return True
    where = gatekeeper.wait_for(place.need_of(found, own_row(found.get("reminder"))), now, ask=desk is None and not found.get("where_asked"), desk=desk)
    if where is None:
        return False
    note(found["client_id"], path, not_home_until=now + NOT_HOME_S, **({"where_asked": True} if where.get("asked") else {}))
    return True


def due_place(told, now):
    """What the hub answers for a due reminder he cannot do where he is, or None when it may come."""
    reminder_id, due = parse_client(told.client_id)
    entry_like = {"text": told.text, "due": due, "home_only": told.home_only, "conditions": told.conditions}
    need = place.need_of(entry_like, own_row(reminder_id))
    if told.client_id.endswith("-now") and not need.only:
        return None
    item = {"text": told.text, "origin": told.origin, "home_only": told.home_only, "conditions": told.conditions} if told.again else None
    held = place.hold(told.client_id, need, told.text, now, item)
    if not need.at_home:
        return None
    row = own_row(reminder_id)
    if row.get("status") == "cancelled":
        place.over(told.client_id)
        return {"skipped": "the reminder was cancelled"}
    return due_place(told, now) if held and place.need_of(entry_like, row) != need else held


def moment_of(found):
    """When a reminder came due: what its words were written for. For a bedtime that waited until he was home, when it came."""
    return float(found.get("moment") or found.get("due") or found.get("at") or 0)


def own_words(found):
    return str(found.get("text") or found.get("said") or "").strip()


def passed(found, now):
    """Whether a reminder's words are over, so none of them may reach him any more."""
    return conditions.over(own_words(found), moment_of(found), now, conditions.of(found)["late"])


def creatine(text):
    """Whether a reminder is about taking his creatine, which has a check-in of its own."""
    checkins = parts.other("desktop", "checkins")
    return bool(checkins) and checkins.creatine_reminder(text)


def only_creatine(found):
    """Whether it goes by the creatine of the day: one that asks for that, with nothing known of why it is there."""
    return creatine(found.get("text")) and not found.get("purposed")


def not_yet(found, now, path=None):
    """Whether it waits for his day to be judged anew before it is said, shown or pinged. Reads the store, so never on the loop."""
    if not judging.unsettled(found, now):
        return False
    if not found.get("unsettled_at"):
        note(found["client_id"], path, unsettled_at=now)
    return True


def after_words(text, due, now, repeats=False, path=None):
    """The one question to ask after a reminder whose moment passed, for its ledger entry: {"follow": {...}}. {} for one
    that needs none, a repeating one, or an event another reminder already leaves the same question about."""
    found = None if repeats or creatine(text) else moments.follow_up(text, due, ZONE)
    if found is None:
        return {}
    question, start = found
    for other in load(path)["entries"].values():
        same = other.get("follow") or {}
        if same.get("text") == question and abs(float(same.get("from") or 0) - start) < FOLLOW_KEEP_S:
            return {}
    until = max(start, due) + FOLLOW_KEEP_S
    return {"follow": {"text": question, "from": start, "until": until}} if now < until else {}


def follow_ups(now=None, path=None):
    """The entries with a question left to ask about what has been, oldest first."""
    now = time.time() if now is None else now
    out = [dict(f) for f in load(path)["entries"].values() if f.get("follow") and not f["follow"].get("closed")
           and float(f["follow"]["from"]) <= now < float(f["follow"]["until"])]
    return sorted(out, key=lambda f: float(f["follow"]["from"]))


def waits_for_reply(now=None):
    """Whether his next line may be the answer to a reminder said just now."""
    return bool(awaiting_reply(now) or just_asked(now))


def goes(question):
    """Every answer to a reminder settles it with no line in the chat, and any conversation may withdraw it."""
    if (question.get("action") or {}).get("kind") == KIND:
        return {"quiet": list(range(len(question.get("options") or []))), "anywhere": True}


def just_asked(now=None, path=None):
    """Whether a question about what has been was put to him so lately that he may be answering it."""
    now = time.time() if now is None else now
    return any(now - float((f.get("follow") or {}).get("asked_at") or 0) <= REPLY_S for f in load(path)["entries"].values())


def still_open(client_id, path=None):
    """The entry while it has no answer and its question is pending, else None."""
    return next((found for found in open_ones(path=path) if found["client_id"] == client_id), None)


def over_by_him(reminder_id, since):
    """Why a reminder that waited need not come any more, as the store has it: he cancelled it, or said after that moment that
    he did it. Else ""."""
    row = own_row(reminder_id)
    if row.get("status") == "cancelled":
        return "the reminder was cancelled"
    return conditions.DONE_WHY if ticked(row, since) else ""


def ticked(row, since):
    return float(row.get("did_at") or 0) > float(since)


def arrive(client_id, said, now=None, path=None, at_home=False, late=False, held_to=None, gathered=False, judged=None):
    """judged: what judging.at_due said of it, with the words it comes in when they are others. held_to: its conditions as the service sent them. gathered: it reaches him in one message with others, and nothing
    is said, shown or pinged before that is out. late: the service says its moment has passed, and said is the question it leaves. A due reminder from the reminder service. Its ledger entry and question, made once per client id:
    a retry or a restart gets the same ones back. None for a notify that is not a due reminder, the word
    about a task that came too late to run among them."""
    from ... import questions

    parsed = parse_client(client_id)
    if parsed is None:
        return None
    now = time.time() if now is None else now
    found = entry(client_id, path)
    if found is not None:
        return found
    reminder_id, due = parsed
    row = own_row(reminder_id)
    if row.get("kind") == "task":
        return None
    judged = judged or {}
    text = judged.get("text") or str(row.get("text") or "").strip() or " ".join(str(said or "").split())
    repeats = str(row.get("repeats") or "once") != "once"
    at_home = bool(row.get("home_only", at_home))
    need = place.need_of({"text": text, "due": due, "home_only": at_home, "conditions": held_to}, row)
    kept_as = {"client_id": str(client_id), "reminder": reminder_id, "due": due, "text": text, "said": str(said or ""), "at": now,
               **({"repeats": True} if repeats else {}), **({"home_only": True} if at_home else {}),
               **({"place": need.place, "critical": need.critical} if need.place else {}),
               **{name: judged[name] for name in ("purposed", "judged", "movable") if judged.get(name)},
               **({"promise": True} if row.get("source") == promised.PROMISE else {})}
    if str(client_id) in place.waiting() and place.bedtime(text) and now - due < place.BED_S:
        kept_as["moment"] = now
    kept_as["conditions"] = row.get("conditions") or held_to or conditions.of(kept_as)
    if late or passed(kept_as, now):
        return arrive_late(kept_as, now, path, asks=late and not row)
    lasting = moments.lasting(text, due, ZONE)
    asked = questions.ask(f"{CONV}-{reminder_id}-{due}", {
        "header": LINES["header"], "question": (lasting if questions.describes(lasting) else LINES["framed"].format(text=lasting))[:300], "allow_text": True, "harmless": True,
        "options": [{"label": label} for label in labels_of(kept_as)], "recommended": None,
    }, now=now, ttl_s=QUESTION_TTL_S, action={"kind": KIND, "client_id": str(client_id)}, origin="reminder")
    made = {**kept_as, "question": asked["id"], "state": "gathered" if gathered else "waiting"}

    def kept(state):
        prune(state, now)
        earlier = state["entries"].get(str(client_id))
        if earlier is not None:
            return earlier
        state["entries"][str(client_id)] = made
        return made

    out = update(kept, path)
    if out is not made:
        questions.cancel(question_id=asked["id"])
        return out
    replace_earlier(made, path)
    return out


def arrive_late(made, now, path=None, asks=False):
    """One whose moment passed before it got here, the Pi down or the reminder held: noted, with nothing to show,
    say or ping but the question it may leave. asks: the reminder could not be read, so what the service sent is
    that question."""
    made = {**made, "question": "", "state": "settled", "answer": PASSED, "why": PASSED_WHY,
            **after_words(made["text"], made["due"], now, made.get("repeats"), path)}
    if asks:
        start = now + moments.SETTLE_S
        made["follow"] = {"text": made["text"], "from": start, "until": start + FOLLOW_KEEP_S}

    def kept(state):
        prune(state, now)
        return state["entries"].setdefault(made["client_id"], made)

    out = update(kept, path)
    if out is made:
        replace_earlier(made, path)
        logger.info("reminder %s came too late to be said: %s", made["reminder"], PASSED_WHY)
    return out


def skipped(found):
    """Whether arrive() took a reminder only to note that it came too late."""
    return bool(found) and found.get("answer") == PASSED and not found.get("question")


def replace_earlier(made, path=None):
    """A repeating reminder keeps one card: the occurrence before, still unanswered, goes."""
    from ... import questions

    for found in load(path)["entries"].values():
        if found["client_id"] == made["client_id"] or found.get("reminder") != made["reminder"] or found.get("answer"):
            continue
        asked = questions.get(found.get("question") or "")
        if asked is None or asked.get("state") != "pending":
            continue
        questions.cancel(question_id=asked["id"])
        fields = {"answer": "unanswered"}
        if found.get("state") == "waiting":
            fields.update(state="settled", why="it came due again before it was said")
        note(found["client_id"], path, **fields)
        if found.get("shown_at"):
            drop_card(found)


def on_question(question, path=None):
    from ... import duty

    if duty.is_standby():
        return
    action = question.get("action") or {}
    if action.get("kind") != KIND or question.get("state") not in ("cancelled", "expired"):
        return
    found = entry(action.get("client_id"), path)
    if found is None or found.get("answer") or found.get("question") != question.get("id"):
        return
    fields = {"answer": "cleared" if question["state"] == "cancelled" else "unanswered"}
    if found.get("state") == "waiting":
        fields.update(state="settled", why=f"the card was {question['state']} before it was said")
    note(found["client_id"], path, **fields)
    if found.get("shown_at"):
        drop_card(found)


def open_ones(now=None, path=None):
    """The due reminders still asking for him, oldest first."""
    from ... import questions

    out = []
    for found in load(path)["entries"].values():
        if found.get("answer"):
            continue
        asked = questions.get(found.get("question") or "", now)
        if asked is not None and asked.get("state") == "pending":
            out.append(dict(found))
    return sorted(out, key=lambda f: float(f.get("at") or 0))


def open_note(now=None, path=None):
    """What a turn is told about them, so a "done" said at any time and on any channel can settle one."""
    now = time.time() if now is None else now
    found = [f for f in open_ones(now, path) if not passed(f, now)][-NOTE_MOST:]
    listed = "; ".join(f'{f["question"]} (came due {local_time(f.get("at") or 0)}): '
                       f'"{" ".join(worded(f, now).split())[:NOTE_TEXT]}"' for f in found)
    return LINES["note"].format(open=listed) if found else ""


def card_question(show, now=None):
    """The question id behind a reminder's card while that question is still open; "" for anything else."""
    from ... import questions

    kind, _, question_id = str(show or "").partition("-")
    if kind != KIND or not question_id:
        return ""
    asked = questions.get(question_id, now)
    return question_id if asked and asked.get("state") == "pending" else ""


def only_up(text):
    """Whether a reminder asks nothing of him but to get up."""
    low = " ".join(str(text or "").replace("’", "'").lower().split())
    rest = UP_RE.sub(" ", low)
    return rest != low and all(word in UP_FILL for word in snooze.WORD_RE.findall(rest))


def gets_up(found):
    """A wake-up: only_up, and due in the hours he wakes, so a "get up" break later in the day stays."""
    return only_up(found.get("text")) and dt.datetime.fromtimestamp(float(found.get("at") or 0), ZONE).hour in UP_HOURS


def still_in_bed(text):
    """A line that says he is not up yet."""
    words = snooze.plain(text)
    return snooze.reply_choice(text)[0] == snooze.SNOOZE or snooze.NOT_YET in set(zip(words, words[1:]))


def close(found, answer, why, now, path=None, **more):
    """Settles a reminder the hub can tell is over, with no line about it."""
    from ... import questions

    fields = {"answer": answer, "answered_at": now, **more}
    if found.get("state") == "waiting":
        fields.update(state="settled", why=why)
    note(found["client_id"], path, **fields)
    questions.cancel(question_id=found["question"], now=now)
    if found.get("shown_at"):
        drop_card(found)


def bring_back(now=None, path=None):
    """The open ones to put to him at the desk once more: never said because he was away, or said LATE_S ago
    with no answer, and after them the questions left by those whose moment has passed. hub/parts/desktop/waiting.py picks the
    moment. A creatine one has the creatine check-in instead."""
    now = time.time() if now is None else now
    out = []
    for found in open_ones(now, path):
        if found.get("again_at") or found.get("promise") or only_creatine(found):
            continue
        if now < float(found.get("not_home_until") or 0):
            continue
        if not gets_up(found) and (passed(found, now) or day_over(found, now)):
            continue
        if gets_up(found) and now - float(found.get("at") or 0) < AWAKE_S:
            continue
        late = found.get("state") == "spoken" and now - float(found.get("spoken_at") or now) >= LATE_S
        if late or found.get("state") == "away":
            out.append(found)
    return out + [f for f in follow_ups(now, path) if now >= float(f.get("not_home_until") or 0)]


def day_over(found, now):
    """A repeating reminder is offered on the day it came and no later: its next time is close."""
    return bool(found.get("repeats")) and conditions.day_counts(found) and moments.day_over(found.get("at") or now, now, ZONE)


def raised(found, now):
    """What bringing one up again is about: its question about what has been, else its own words."""
    if found.get("answer") == PASSED and found.get("follow"):
        return found["follow"]["text"]
    return worded(found, now)


def done_by_now(found, now, path=None):
    """Closes one he has done, wherever he told. Whether it was."""
    why = conditions.done_already(found, now)
    if why:
        close(found, "done", why, now, path)
        gatekeeper.log(gatekeeper.DROP, KIND, own_words(found), why, now)
    return bool(why)


def ask_after(found, now, path=None):
    """Asks the question a passed reminder left, once. No card: what he says to it is a turn like any other, so
    the line goes in the conversation for the brain to read. Let go when he already spoke of it."""
    from ... import deliver

    client_id, follow = found["client_id"], found["follow"]
    if needs.just_talked({"id": client_id, "title": "", "text": follow["text"]}, now, now - float(follow["from"]) + moments.SETTLE_S):
        note(client_id, path, follow=dict(follow, closed="he spoke of it himself"))
        return None
    if home_only(found) and out_of_place(found, now, path, desk=True):
        return None
    said = say(follow["text"], f"{client_id}-after", now)
    if not said.get("ok"):
        logger.info("reminder %s: its question was not asked yet: %s", found.get("reminder"), said.get("why"))
        return False
    note(client_id, path, follow=dict(follow, closed="asked", asked_at=now))
    deliver.store(follow["text"], KIND, meta={"pushed": False, "persona": personas.DIABLO})
    personas.spoke(personas.DIABLO)
    logger.info("reminder %s: asked how it went at the desk", found.get("reminder"))
    return True


def say_again(client_id, now=None, path=None):
    """Says one of bring_back's, with its card. True when said, False when the ears would not, None when it
    is no longer one to say. The reply window opens again, so "done" answers it. A wake-up is closed instead:
    he is at the desk."""
    now = time.time() if now is None else now
    found = next((f for f in bring_back(now, path) if f["client_id"] == client_id), None)
    if found is None:
        return None
    if found.get("answer") == PASSED:
        return ask_after(found, now, path)
    if gets_up(found):
        close(found, "up", "he was already up", now, path)
        return None
    if out_of_place(found, now, path, desk=True):
        return None
    if still_open(client_id, path) is None or done_by_now(found, now, path) or not_yet(found, now, path):
        return None
    again = f"{client_id}-again"
    text, stays = shown_text(found, now, by=again), shown_text(found, now, stays=True, by=again)
    said = say(LINES["again"].format(text=text), again, now, need=place.need_of(found))
    if not said.get("ok"):
        logger.info("reminder %s not said again yet: %s", found.get("reminder"), said.get("why"))
        return False
    show_card(found, stays)
    upcoming.told_him(again, text)
    note(client_id, path, state="spoken", spoken_at=now, again_at=now, shown_at=found.get("shown_at") or now, why=None)
    personas.spoke(personas.DIABLO)
    logger.info("reminder %s brought up again at the desk", found.get("reminder"))
    return True


def question_block(found):
    from ... import questions

    asked = questions.get((found or {}).get("question") or "")
    return questions.public(asked) if asked else None


def note(client_id, path=None, **fields):
    def changed(state):
        found = state["entries"].get(str(client_id))
        if found is None:
            return None
        found.update(fields)
        return dict(found)

    return update(changed, path)


def words(found, now):
    """What to say or ping for an entry. The reminder service closes a repeating one with when it comes next
    ("tomorrow"), true on the day it came due: on a later day that line is worded again, or left out."""
    said = str(found.get("said") or found.get("text") or "")
    if now - moment_of(found) >= LATE_S:
        said = HOUR_RE.sub("", said)
    if day_of(now) == day_of(found.get("at") or now) or not NEXT_RE.search(said):
        return said
    coming = own_row(found.get("reminder")).get("next_words")
    return NEXT_RE.sub("", said) + (f"\n\nI shall remind you again {coming}." if coming else "")


def look_now(now):
    """How the moment is read when the loop has not read it this tick."""
    return lambda: _loop.moment(now)


def worded(found, now, stays=False):
    """The reminder's own words as the clock has them now. stays is for a card, which must hold while time runs."""
    text = moments.lasting(own_words(found), moment_of(found), ZONE) if stays else own_words(found)
    return moments.now_words(text, moment_of(found), now, ZONE)


def shown_text(found, now, look=None, stays=False, by=""):
    """The reminder's own words, true to the clock and fitted to the moment, for the card and the line said again. by: who tells him
    of his first plan with it (hub/upcoming.py), the reminder itself unless named."""
    text = worded(found, now, stays)
    text = text if text == own_words(found) else moments.capital(text)
    return reminderfit.fit_now(text, look or look_now(now), now, by=by or str(found.get("client_id") or ""))


def as_now(found, said, now=None):
    """The line the app keeps, with the reminder's own words as the clock has them when it gets there."""
    text = own_words(found)
    return said.replace(text, worded(found, time.time() if now is None else now), 1) if text and text in said else said


def delivered(found, said, now, look=None):
    """What to say or ping, fitted to the moment. The reminder service wraps the reminder's own words in a
    line of its own, so those words are fitted once and put back in it, and the card says the same."""
    look = look or look_now(now)
    text = str(found.get("text") or "").strip()
    if text and text in said:
        return said.replace(text, shown_text(found, now, look), 1)
    tail = NEXT_RE.search(said)
    body = said[:tail.start()] if tail else said
    body = moments.now_words(body, float(found.get("at") or now), now, ZONE)
    return reminderfit.fit_now(body, look, now, by=str(found.get("client_id") or "")) + (said[tail.start():] if tail else "")


def day_of(at):
    return dt.datetime.fromtimestamp(float(at), ZONE).date()


async def push(client_id, send, path=None):
    """The phone ping: the notify command the bedtime nudge uses, once per entry."""
    found = entry(client_id, path)
    if found is None or found.get("pushed") or passed(found, time.time()):
        return found
    return await ping(found, send, path)


async def ping(found, send, path=None, now=None):
    now = time.time() if now is None else now
    if await asyncio.to_thread(done_by_now, found, now, path):
        return entry(found["client_id"], path)
    if await asyncio.to_thread(not_yet, found, now, path):
        return note(found["client_id"], path, ping_due=True)
    said = await asyncio.to_thread(words, found, now)
    said = await asyncio.to_thread(delivered, found, said, now)
    buttons = {"question": found["question"], "choices": list(labels_of(found))} if found.get("question") else {}
    await notify([found], " ".join(said.split())[:PUSH_TEXT], send, path, buttons)
    return entry(found["client_id"], path)


async def ping_together(found, send, path=None, now=None):
    """One ping for several that reached him together."""
    now = time.time() if now is None else now
    later = [each for each in found if await asyncio.to_thread(out_of_place, each, now, path)]
    for each in later:
        note(each["client_id"], path, pushed=None, ping_due=True)
    found = [each for each in found if each not in later]
    if not found:
        return
    text = await asyncio.to_thread(said_together, found, now)
    await notify(found, text[:PUSH_TEXT], send, path, {})


async def notify(entries, text, send, path, buttons):
    """Sends one notification and keeps with every entry it is for how it went."""
    tries = max(int((found.get("pushed") or {}).get("tries") or 0) for found in entries) + 1
    for found in entries:
        note(found["client_id"], path, pushed={"state": "sending", "at": time.time(), "tries": tries})
    found = entries[0]
    urgent = conditions.wakes_him(conditions.of(found))
    need = place.need_of(found) if len(entries) == 1 else None
    try:
        answer = await gatekeeper.ping({"op": "notify", "title": LINES["push_title"], "text": text, "label": "reminder", **buttons}, KIND,
                                       send=send, urgent=urgent, need=need)
    except Exception as error:
        logger.warning("reminder %s: the phone ping failed: %s", found.get("reminder"), error)
        answer = {"state": "failed", "detail": str(error)[:200]}
    answer = answer if isinstance(answer, dict) else {}
    state = answer.get("state")
    if state == gatekeeper.ELSEWHERE:
        note(found["client_id"], path, pushed=None, ping_due=True, not_home_until=time.time() + NOT_HOME_S)
        return
    if state == "done":
        pushed = "shown"
    elif state == "pending" and answer.get("claimed"):
        pushed = "shown"
    elif state in ("pending", "asleep") or (state == "expired" and not answer.get("claimed")):
        pushed = "queued"
    else:
        pushed = "failed"
    detail = str(answer.get("detail") or "")[:200]
    logger.info("reminder %s: phone ping %s %s", found.get("reminder"), pushed, detail)
    command = {"command": answer["id"]} if pushed == "queued" and answer.get("id") else {}
    for found in entries:
        if pushed == "shown":
            upcoming.told_him(found["client_id"], text)
        note(found["client_id"], path, pushed={"state": pushed, "at": time.time(), "tries": tries, **command,
                                               **({"detail": detail} if detail else {})})


async def ping_again(send, now=None, path=None):
    """The pings no phone picked up, sent again while the reminder is unanswered: an asleep or offline phone
    drops one after seconds, so it would never ring. One the phone took after all counts as shown."""
    from ... import questions

    phone = parts.other("phone", "phone")
    if phone is None:
        return
    now = time.time() if now is None else now
    ready = {}
    for found in load(path)["entries"].values():
        pushed = found.get("pushed") or {}
        if found.get("answer") or pushed.get("state") != "queued":
            if not found.get("answer") and not pushed and found.get("ping_due") and still_open(found["client_id"], path) \
                    and not passed(found, now) and not day_over(found, now) and not await asyncio.to_thread(out_of_place, found, now, path):
                ready[found["client_id"]] = [found]
            continue
        record = phone.queue.get(pushed.get("command"))
        if record is not None and record["claimed"] is not None:
            upcoming.told_him(found["client_id"])
            note(found["client_id"], path, pushed={"state": "shown", "at": float(record["claimed"]), "tries": pushed.get("tries")})
            continue
        if record is not None and now <= record["expires"]:
            continue
        if now - float(pushed.get("at") or 0) < min(PUSH_AGAIN_MOST_S, PUSH_AGAIN_S * 2 ** (int(pushed.get("tries") or 1) - 1)):
            continue
        asked = questions.get(found.get("question") or "", now)
        if asked is None or asked.get("state") != "pending":
            continue
        if passed(found, now) or day_over(found, now):
            continue
        if await asyncio.to_thread(out_of_place, found, now, path):
            note(found["client_id"], path, pushed=dict(pushed, at=now, tries=int(pushed.get("tries") or 1) + 1))
            continue
        if still_open(found["client_id"], path) is not None:
            ready.setdefault(found.get("together") or found["client_id"], []).append(found)
    for group in ready.values():
        await (ping(group[0], send, path, now) if len(group) == 1 else ping_together(group, send, path, now))


def recover(path=None):
    """After a restart, a phone ping that was cut off is kept as unsure and not sent again."""
    def fixed(state):
        for found in state["entries"].values():
            if (found.get("pushed") or {}).get("state") == "sending":
                found["pushed"] = dict(found["pushed"], state="unsure")

    update(fixed, path)


def presence(ctx, cfg, now, last_spoken_s=None):
    """"desk", "away" or "still" (unlocked, the ears on, but no sign of him lately) from what the hub
    knows. A conversation with the ears is the desk, whatever the pointer does."""
    ears, age = ctx.get("ears"), ctx.get("ears_age")
    if age is None or age > EARS_FRESH_S or not ears or ears in EARS_AWAY:
        return "away"
    if ctx.get("screen") == "locked":
        return "away"
    if ears != "asleep":
        return "desk"
    window = cfg["active_min"] * 60
    idle = (ctx.get("desk") or {}).get("idle_s")
    if idle is not None and idle <= window:
        return "desk"
    if last_spoken_s is not None and last_spoken_s <= window:
        return "desk"
    return "still"


def holds(ctx, cfg, now, moment=None):
    """Why the ears may not say a due reminder right now; empty when they may."""
    out = []
    if not cfg["speak"]:
        out.append("spoken reminders are off")
    if ctx.get("guests"):
        out.append("guests are over")
    if ctx.get("streaming"):
        out.append("streamer mode is on")
    if ctx.get("screen") != "unlocked":
        out.append(f"the screen is {ctx.get('screen') or 'unknown'}")
    ears = ctx.get("ears")
    if ears != "asleep":
        out.append(f"the ears are {ears or 'not reporting'}")
    desk = ctx.get("desk") or {}
    if desk.get("call"):
        out.append(f"he is in a call ({desk['call']})")
    if desk.get("dictating"):
        out.append("he is dictating")
    idle = desk.get("idle_s")
    if deskbox.at_night(cfg["night"], moment or dt.datetime.fromtimestamp(now)):
        if idle is None or idle > NIGHT_ACTIVE_S:
            out.append("it is night")
    return out


def card(found, text=None):
    return {"id": f"reminder-{found['question']}", "kind": KIND, "title": LINES["header"], "big": "",
            "lines": [text or found.get("text") or found.get("said") or ""], "ttl": float(CARD_TTL_S),
            "question": found["question"], "choices": list(labels_of(found)),
            **({} if found.get("promise") else {"dismiss": snooze.DISMISS})}


def show_card(found, text=None):
    from ... import events

    events.publish({"kind": "screen", "card": card(found, text), "size": "small"})


def drop_card(found):
    """The desktop card down, in the screen store too, once the reminder is settled."""
    from ... import events

    onscreen = parts.other("desktop", "onscreen")
    card_id = f"reminder-{found.get('question')}"
    try:
        for item in onscreen.items() if onscreen else ():
            full = onscreen.get(item["id"]) or {}
            if str(full.get("show") or "") == card_id:
                onscreen.hide(item["id"])
                return
    except Exception:
        logger.exception("could not find the reminder card in the screen store")
    events.publish({"kind": "screen", "drop": card_id})


def say(line, key, now=None, wakes=False, need=None):
    return gatekeeper.speak(line, KIND, persona="diablo", key=key, urgent=wakes, now=now, need=need)


def last_spoken_s(now):
    """Seconds since his last spoken line at the desk, or None."""
    from ... import db

    try:
        rows = db.messages_since(now - 3600, limit=200)
    except Exception:
        return None
    times = [float(m["ts"]) for m in rows if m.get("source") == "voice" and m.get("role") == "user" and m.get("ts")
             and (((m.get("meta") or {}).get("origin") or {}).get("client") or "ears") == "ears"]
    return max(0.0, now - max(times)) if times else None


class Loop:
    def __init__(self, path=None):
        self.path = path
        self.desk = deskbox.Desk()
        self.probed_at = 0.0
        self.snapshot = {}
        self.recovered = False
        self.looking = {}
        self.creatine_at = 0.0
        self.practice_at = 0.0
        self.cancelled_at = 0.0
        self.last = {}
        self.reading = threading.Lock()

    def context(self, now):
        """What the loop reads of the desk. The tick, a phone ping and a line said again can each ask, from
        their own threads, so one reads at a time."""
        with self.reading:
            return self.read(now)

    def read(self, now):
        from ... import character, lockguard, selfrestart, streamer

        ears = selfrestart.ears_view()
        ctx = {"guests": character.guests(), "streaming": streamer.on(), "ears": ears["state"], "ears_age": ears["age"]}
        if ears["age"] is None or ears["age"] > EARS_FRESH_S or not ears["state"] or ears["state"] in EARS_AWAY:
            return dict(ctx, screen=None, desk={})
        ctx["screen"] = lockguard.screen()
        if now - self.probed_at >= PROBE_S:
            self.snapshot = self.desk.observe(deskbox.call(["probe"]), now, gap_s=3 * PROBE_S)
            self.probed_at = now
        ctx["desk"] = self.snapshot
        return ctx

    def moment(self, now, ctx=None, where=None):
        """The moment a reminder is worded for (reminderfit.scene): the desk only while he is at it."""
        if ctx is None:
            ctx = self.context(now)
        if where is None:
            where = presence(ctx, config(), now, last_spoken_s(now))
        return reminderfit.scene(where, ctx.get("desk"), reminderfit.phone_scene(now))

    def settle(self, waiting, now):
        """Entries whose question was answered elsewhere, or expired, stop waiting."""
        from ... import questions

        left = []
        for found in waiting:
            asked = questions.get(found.get("question") or "", now)
            if asked is not None and asked.get("state") == "pending":
                left.append(found)
                continue
            gone = (asked or {}).get("state") or "gone"
            held = f", held because {found['why']}" if found.get("why") else ""
            note(found["client_id"], self.path, state="settled", why=f"the card was {gone} before it was said{held}")
            if found.get("shown_at"):
                drop_card(found)
        return left

    def tick(self, now=None):
        """Synchronous, in a worker thread. The client id it said, or None."""
        now = time.time() if now is None else now
        if not self.recovered:
            recover(self.path)
            self.recovered = True
        try:
            self.drop_creatine(now)
            self.drop_practised(now)
        except Exception:
            logger.exception("could not check whether the creatine is taken")
        try:
            self.drop_cancelled(now)
        except Exception:
            logger.exception("could not check for cancelled reminders")
        try:
            self.drop_woken(now)
        except Exception:
            logger.exception("could not check for reminders to get up")
        try:
            self.drop_passed(now)
        except Exception:
            logger.exception("could not check for reminders whose moment has passed")
        cfg, elsewhere_now = config(), place.waiting()
        waiting = [dict(f) for f in load(self.path)["entries"].values() if f.get("state") == "waiting"
                   or f.get("state") == "gathered" and now - float(f.get("at") or 0) >= GATHERED_MOST_S and f["client_id"] not in elsewhere_now]
        waiting = self.settle(sorted(waiting, key=lambda f: float(f.get("at") or 0)), now)
        self.last = {"at": now, "waiting": len(waiting)}
        if not waiting:
            return None
        ctx = self.context(now)
        where = presence(ctx, cfg, now, last_spoken_s(now))
        why = holds(ctx, cfg, now)
        self.last.update(where=where, why=why)
        for found in waiting:
            since = self.looking.get(found["client_id"])
            if since is None or since[0] != where:
                since = self.looking[found["client_id"]] = (where, now)
            if where != "desk":
                looked = now - since[1]
                if not found.get("seen_desk_at") and looked > (AWAY_GRACE_S if where == "away" else STILL_S):
                    note(found["client_id"], self.path, state="away", why="he was away from the desk", **({"ping_due": True} if found.get("promise") else {}))
                continue
            if ctx.get("guests") or ctx.get("streaming"):
                note(found["client_id"], self.path, why="guests are over" if ctx.get("guests") else "streamer mode is on")
                continue
            look = lambda: self.moment(now, ctx, where)
            if (not found.get("shown_at") or not why) and out_of_place(found, now, self.path, desk=True):
                continue
            if not found.get("shown_at") and not_yet(found, now, self.path):
                continue
            if not found.get("shown_at"):
                show_card(found, shown_text(found, now, look, stays=True))
                found = note(found["client_id"], self.path, shown_at=now, seen_desk_at=found.get("seen_desk_at") or now)
            elif not found.get("seen_desk_at"):
                found = note(found["client_id"], self.path, seen_desk_at=now)
            if why:
                note(found["client_id"], self.path, why=", ".join(why))
                continue
            group = [f for f in waiting if f.get("together") and f.get("together") == found.get("together")
                     and (f["client_id"] == found["client_id"] or not out_of_place(f, now, self.path, desk=True))]
            if self.speak_together(group, now, look) if len(group) > 1 else self.speak(found, now, look):
                return found["client_id"]
            return None
        return None

    def drop_cancelled(self, now):
        found_open = open_ones(now, self.path)
        if not found_open or now - self.cancelled_at < CANCELLED_LOOK_S:
            return
        self.cancelled_at = now
        rows = own_rows()
        for found in found_open:
            row = rows.get(found.get("reminder"), {})
            if row.get("status") == "cancelled":
                close(found, "cancelled", "the reminder was cancelled", now, self.path)
            elif ticked(row, found.get("at") or now):
                close(found, "done", conditions.DONE_WHY, now, self.path)
            elif row.get("conditions"):
                need = place.need_of(found, row)
                now_so = {"conditions": row["conditions"], "home_only": bool(row.get("home_only")), "place": need.place, "critical": need.critical}
                if any(found.get(name, False if name == "home_only" else None) != value for name, value in now_so.items()):
                    note(found["client_id"], self.path, **now_so)

    def drop_creatine(self, now):
        """Creatine he took after its reminder came due: the reminder is done, whichever voice he told."""
        checkins = parts.other("desktop", "checkins")
        found_open = [f for f in open_ones(now, self.path) if only_creatine(f)]
        if not found_open:
            return
        if all(f.get("state") != "waiting" for f in found_open) and now - self.creatine_at < CREATINE_LOOK_S:
            return
        self.creatine_at = now
        if not checkins.creatine_done(now):
            return
        for found in found_open:
            close(found, "done", checkins.TAKEN_WHY, now, self.path)
            logger.info("reminder %s settled: %s", found.get("reminder"), checkins.TAKEN_WHY)

    def drop_practised(self, now):
        """A reminder to practise is done once today's practice has its tick (hub/parts/practice/daily.py), and one whose purpose is
        known, such as a second round, once he practised after it came due."""
        daily = parts.other("practice", "daily")
        found_open = [f for f in open_ones(now, self.path) if daily and daily.asks_for_it(f.get("text"))]
        if not found_open or all(f.get("state") != "waiting" for f in found_open) and now - self.practice_at < CREATINE_LOOK_S:
            return
        self.practice_at = now
        for found in found_open:
            why = daily.needless(found["text"], now, float(found.get("at") or now) if found.get("purposed") else None)
            if why:
                close(found, "done", why, now, self.path)
                logger.info("reminder %s settled: %s", found.get("reminder"), why)

    def drop_woken(self, now):
        """A wake-up is over once he has said or typed something AWAKE_S or more after it came due."""
        from ... import db

        found_open = [f for f in open_ones(now, self.path) if now - float(f.get("at") or 0) >= AWAKE_S and gets_up(f)]
        if not found_open:
            return
        since = min(float(f["at"]) for f in found_open) + AWAKE_S
        lines = [float(m["ts"]) for m in db.messages_since(since)
                 if m.get("ts") and m["ts"] <= now and m.get("role") == "user" and origins.is_turn(m)
                 and not still_in_bed(m.get("text"))]
        for found in found_open:
            if any(at >= float(found["at"]) + AWAKE_S for at in lines):
                close(found, "up", "he was already up", now, self.path)
                logger.info("reminder %s settled: he is up", found.get("reminder"))

    def drop_passed(self, now):
        """The ones whose moment has passed, and yesterday's of a repeating one, go with their cards. One he can
        still answer by voice stays for that long. What the creatine one asks holds all day."""
        for found in open_ones(now, self.path):
            if found.get("spoken_at") and now - float(found["spoken_at"]) <= REPLY_S:
                continue
            if passed(found, now):
                left = after_words(own_words(found), moment_of(found), now, found.get("repeats"), self.path)
                close(found, PASSED, PASSED_WHY, now, self.path, **left)
            elif day_over(found, now) and not only_creatine(found):
                close(found, PASSED, "its day was over", now, self.path)
            else:
                continue
            logger.info("reminder %s settled: its moment has passed", found.get("reminder"))

    def speak(self, found, now, look=None):
        if passed(found, now) or not self.settle([found], now) or done_by_now(found, now, self.path) or not_yet(found, now, self.path):
            return False
        line = delivered(found, words(found, now), now, look or (lambda: self.moment(now)))
        said = say(line, found["client_id"], now,
                   wakes=conditions.wakes_him(conditions.of(found)), need=place.need_of(found))
        if not said.get("ok"):
            note(found["client_id"], self.path, why=f"the ears refused: {said.get('why')}")
            logger.info("reminder %s not said yet: %s", found.get("reminder"), said.get("why"))
            return False
        upcoming.told_him(found["client_id"], line)
        note(found["client_id"], self.path, state="spoken", spoken_at=now, why=None)
        personas.spoke(personas.DIABLO)
        logger.info("reminder %s said at the desk", found.get("reminder"))
        return True


    def speak_together(self, group, now, look):
        """One line for all that came while he slept, and their cards beside it."""
        left = [f for f in self.settle(group, now) if not passed(f, now) and not done_by_now(f, now, self.path)]
        if not left:
            return False
        if len(left) == 1:
            return self.speak(left[0], now, look)
        line = said_together(left, now, look)
        said = say(line, left[0]["together"], now)
        for found in left:
            if not said.get("ok"):
                note(found["client_id"], self.path, why=f"the ears refused: {said.get('why')}")
                continue
            if not found.get("shown_at"):
                show_card(found, shown_text(found, now, look, stays=True))
            upcoming.told_him(found["client_id"], line)
            note(found["client_id"], self.path, state="spoken", spoken_at=now, shown_at=found.get("shown_at") or now, why=None)
        if said.get("ok"):
            personas.spoke(personas.DIABLO)
            logger.info("%d reminders said together at the desk", len(left))
        return bool(said.get("ok"))


def said_together(found, now, look=None):
    """Several reminders in one line, the rest of a long list counted."""
    texts = [" ".join(shown_text(each, now, look).split()) for each in found]
    texts = [text if text[-1:] in ".!?" else text + "." for text in texts if text]
    more = len(texts) - SAID_TOGETHER
    return " ".join([gatekeeper.LINES["many"], *texts[:SAID_TOGETHER], *([LINES["more"].format(count=more)] if more > 0 else [])])


def awaiting_reply(now=None, path=None, text=""):
    """The question of the reminder said last, while its reply window is open and it is still pending. None
    when he was asked something since, or when text is a bare yes or ok and any other question is open."""
    from ... import questions

    now = time.time() if now is None else now
    spoken = [f for f in load(path)["entries"].values()
              if f.get("spoken_at") and not f.get("answer") and now - float(f["spoken_at"]) <= REPLY_S]
    for found in sorted(spoken, key=lambda f: float(f["spoken_at"]), reverse=True):
        asked = questions.get(found.get("question") or "", now)
        if asked is not None and asked.get("state") == "pending":
            others = [q for q in questions.live(now=now) if (q.get("action") or {}).get("kind") != KIND
                      and not doors.apart(q.get("conv"))]
            if any(questions.stamp(q) > float(found["spoken_at"]) for q in others) or (others and snooze.vague(text)):
                return None
            if found.get("together") and sum(f.get("together") == found["together"] for f in spoken) > 1:
                return None
            return asked
    return None


def read_reply(found, text):
    """What a short line answers to a reminder: (the option, minutes or None), or (None, None)."""
    if not (found or {}).get("promise"):
        return snooze.reply_choice(text)
    return promised.reply_choice(text)


def kept_apart(found, text):
    """The conditions a snoozed reminder takes along, as add_reminder takes them: those a new one with its text would not get."""
    his, usual = conditions.of(found), conditions.defaults(text)
    out = {name: his[name] for name in ("awake", "done") if his[name] != usual[name]}
    return {**({"home_only": True} if home_only(found) else {}), **out, **({"late_minutes": his["late"]} if his["late"] != usual["late"] else {})}


def his_minute(found):
    """The purpose a snoozed reminder takes along. He named the minute himself, so it is never moved, but where he can do it stays."""
    row = own_row(found.get("reminder"))
    before = row.get("purpose") or {}
    where = {name: before[name] for name in ("place", "critical") if before.get("place") and name in before}
    if (row.get("conditions") or conditions.of(found)).get("anywhere"):
        where = {"place": athome.ANYWHERE, "critical": False}
    elif not before.get("why"):
        return {}
    return {"purpose": {"why": before.get("why") or "", "timing": "he asked for it again at this very minute", "room_min": 0, "by": "read", **where}}


def set_again(text, minutes, **kept):
    """A new reminder through the remind CLI. (id or None, the CLI's line). kept: conditions of its own (kept_apart)."""
    said = reminders.call("add_reminder", {"text": text, "due": f"+{int(minutes)}m", **kept})
    if said.startswith("not set"):
        return None, said
    found = re.search(r"#(\d+)", said)
    return (int(found.group(1)) if found else None), said


def answer(question, now=None, path=None, again=None):
    """A pick or words on a reminder's card. The line to say back. Raises questions.Problem for words that
    are no answer and for a snooze that could not be stored, which puts the card back (deliver.answer_action)."""
    from ... import questions

    now = time.time() if now is None else now
    action = question.get("action") or {}
    found = entry(action.get("client_id"), path)
    given = question.get("answer") or {}
    picked = (given.get("choices") or [None])[0]
    minutes = snooze.snooze_minutes(given.get("text"))
    if picked is None and given.get("text"):
        picked, spoken = read_reply(found, given["text"])
        minutes = minutes or spoken
    if found is None:
        raise questions.Problem(410, "that reminder is gone")
    if picked is None:
        raise questions.Problem(422, LINES["nothing"])
    fields = {"answered_at": now}
    if found.get("promise") and picked != snooze.DONE:
        line, fields["answer"] = promised.not_kept(found, minutes, now)
    elif picked == snooze.DONE:
        line, fields["answer"] = LINES["done"], "done"
        settle_creatine(found["text"], now, float(found.get("at") or now))
        settle_practice(found["text"], now, float(found.get("at") or now))
    elif picked == snooze.SNOOZE:
        minutes = int(minutes or SNOOZE_DEFAULT_MIN)
        words_then = moments.now_words(found["text"], moment_of(found), now + minutes * 60, ZONE, anew=True)
        made, said = (again or set_again)(words_then, minutes, **kept_apart(found, words_then), **his_minute(found))
        if made is None and said.startswith("not set"):
            logger.warning("reminder %s could not be snoozed: %s", found.get("reminder"), said)
            raise questions.Problem(503, LINES["snooze_failed"].format(why=said.removeprefix("not set: ")))
        line = LINES["snoozed"].format(when=snooze.minutes_words(minutes))
        fields.update(answer="snoozed", snoozed_min=minutes, snoozed_to=made)
    else:
        line, fields["answer"] = LINES["dismissed"], "dismissed"
    if found.get("state") == "waiting":
        fields.update(state="settled", why="answered before it was said")
    note(found["client_id"], path, **fields)
    if found.get("shown_at"):
        drop_card(found)
    logger.info("reminder %s answered: %s", found.get("reminder"), fields["answer"])
    return line


def settle_creatine(text, now, due):
    """Done on a reminder to take creatine counts as the yes of the day it came due for the creatine
    check-in. One that only names it ("order more creatine") says nothing about that."""
    checkins = parts.other("desktop", "checkins")
    if checkins and TAKE_CREATINE_RE.search(str(text or "")):
        try:
            checkins.creatine_tick("reminder", now, due=due)
        except Exception:
            logger.exception("could not log the creatine reminder's done")


def settle_practice(text, now, due):
    """Done on a reminder to practise is his word that he did, so it ticks the day it came due."""
    daily = parts.other("practice", "daily")
    if daily:
        try:
            daily.reminder_done(text, now, due)
        except Exception:
            logger.exception("could not tick the practice of the day")


def status():
    return _loop.last


_loop = Loop()


_pushes = set()


async def notice(told):
    """What the hub asks before it tells him something (hub/notices.py). A reminder may be held while he sleeps,
    be done already, wait until he can do it where he is or be past its moment. One that goes out gets its card and pings the phone."""
    checkins = parts.other("desktop", "checkins")
    if told.kind != "reminder":
        return None
    ours = parse_client(told.client_id)
    first = bool(ours) and not told.passed and entry(told.client_id) is None
    if first and not told.mirror and not told.again:
        for hook in parts.hooks("reminder"):
            answer = await hook(told)
            if answer is not None:
                return answer
    held_to = told.conditions
    told.urgent = told.urgent or conditions.wakes_him(held_to)
    purposed = bool(ours) and await asyncio.to_thread(judging.reads, ours[0])
    if creatine(told.text) and not purposed and await asyncio.to_thread(checkins.creatine_done):
        logger.info("a creatine reminder stayed quiet: he took it today")
        return {"skipped": checkins.TAKEN_WHY}
    daily = parts.other("practice", "daily")
    practised = await asyncio.to_thread(daily.needless, told.text, time.time()) if daily and not purposed else ""
    if practised:
        logger.info("a reminder to practise stayed quiet: %s", practised)
        return {"skipped": practised}
    if not ours:
        return None
    if first and (told.home_only or not told.mirror):
        answer = await asyncio.to_thread(due_place, told, time.time())
        if answer is not None:
            judging.put_off(told.client_id)
            return {**answer, **({"kept": True} if told.again and answer.get("held") else {})}
    judged = await asyncio.to_thread(judging.at_due, told.client_id, again=told.again) if first and purposed and not told.mirror else {}
    if judged.get("skipped"):
        place.over(told.client_id)
    if judged.get("held") or judged.get("skipped"):
        return {name: judged[name] for name in ("held", "why", "retry_s", "skipped") if name in judged}
    if judged.get("text"):
        told.text = told.text.replace(judged["own"], judged["text"], 1) if judged["own"] in told.text else judged["text"]
    if first and not told.mirror and held_to:
        due_at = ours[1]
        why = await asyncio.to_thread(over_by_him, ours[0], due_at) if told.again else ""
        why = why or await asyncio.to_thread(conditions.done_already, {"client_id": told.client_id, "text": told.text, "due": due_at, "conditions": held_to,
                                                                       "purposed": purposed, "judged": judged.get("judged"), "repeats": judged.get("repeats")},
                                      time.time())
        if why:
            gatekeeper.log(gatekeeper.DROP, KIND, told.text, why)
            place.over(told.client_id)
            return {"skipped": why}
    due = await asyncio.to_thread(arrive, told.client_id, told.text, at_home=told.home_only, late=told.passed, held_to=held_to,
                                  gathered=told.gather, judged=judged)
    if first:
        await asyncio.to_thread(place.over, told.client_id, came=True)
    if skipped(due):
        return {"skipped": due["why"]}
    if due:
        told.text = as_now(due, told.text)
        block = await asyncio.to_thread(question_block, due)
        if block:
            told.objects.append(block)
    if due is not None and not told.mirror and not due.get("promise"):
        told.then.append(lambda: _ping_soon(told.client_id))
    return None


def elsewhere(item):
    """Why a reminder kept while he slept still waits although he is up (hub/gatekeeper.py), or "": he cannot do it where he is,
    or another one that waited came just before it."""
    found = entry(item.get("client_id")) if item.get("kind") == KIND else None
    if found is None or found.get("answer") or passed(found, time.time()) or day_over(found, time.time()):
        return ""
    held = place.hold(found["client_id"], place.need_of(found), own_words(found))
    if held is None:
        place.over(found["client_id"], came=True)
    return (held or {}).get("why", "")


def settled_since(item):
    """Why a reminder kept for a message with others need not be in it (hub/gatekeeper.py), or ""."""
    found = entry(item.get("client_id")) if item.get("kind") == KIND else None
    if found is None:
        return ""
    if found.get("answer"):
        return "it was settled meanwhile"
    why = over_by_him(found.get("reminder"), found["at"])
    if why:
        close(found, "done" if why == conditions.DONE_WHY else "cancelled", why, time.time())
    return why


def by_now(item, now):
    """A reminder kept for later, with the time left counted from now (hub/gatekeeper.py)."""
    found = entry(item.get("client_id")) if item.get("kind") == KIND else None
    return as_now(found, item["text"], now) if found else ""


async def told_together(items):
    """What was kept is out: from now on each is said at the desk and pinged like any other, several of them as one."""
    ids = [item["client_id"] for item in items if item.get("kind") == KIND and entry(item.get("client_id"))]
    if len(ids) <= 1:
        for client_id in ids:
            note(client_id, state="waiting")
            if not entry(client_id).get("promise"):
                _ping_soon(client_id)
        return
    for client_id in ids:
        note(client_id, state="waiting", together=ids[0])
    if ids:
        _soon(lambda phone: ping_together([entry(client_id) for client_id in ids], phone.send))


def _ping_soon(client_id):
    _soon(lambda phone: push(client_id, phone.send))


def _soon(work):
    phone = parts.other("phone", "phone")
    if phone is None:
        return
    pushing = asyncio.create_task(work(phone))
    _pushes.add(pushing)
    pushing.add_done_callback(_pushes.discard)


async def run():
    """What the hub starts: the desk look and the phone's second tries side by side, so a ping that waits
    on the phone never holds up a line."""
    phone = parts.other("phone", "phone")
    await asyncio.gather(
        every_tick(lambda: asyncio.to_thread(_loop.tick), "due reminder look failed"),
        every_tick(place.send_kept, "could not send the reminders that waited until he could do them"),
        *([every_tick(lambda: ping_again(phone.send), "could not ping the phone again")] if phone else ()))


async def every_tick(look, failed):
    while True:
        try:
            await look()
        except Exception:
            logger.exception(failed)
        if not await loops.rest(TICK_S):
            return
