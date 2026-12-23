"""He never hears the same thing twice: what is said later only adds to what he heard before.

The owner often says a second line while the first is still being worked on, or right after its answer.
Each spoken line is registered here while its turn runs (begin, end), so the next one to the same
persona finds it (earlier). What happens then depends on how far the first one got:

    still being worked on    the new line goes into the running claude turn (brains.join_turn). The
                             words of that turn are held until it has read the new line, so the one
                             answer covers both, and it is stored once, as the reply to the first
                             line; the second carries its id in meta.answered_by.
    written, not yet said    the ears name the answers they have not said yet (unsaid in /v1/chat).
                             The new turn gets the unsaid one in its bracket and covers it, and the
                             ears drop it when the new answer is in ({"covers"} on the stream).
    said, or being said      the new turn's bracket quotes what he heard of it, up to where he cut
                             it off (heard_note), and it says only what is new.

A typed turn has a Line too, but never in `lines`, so no spoken one finds it. It is how his Stop finds the
turn it was meant for (hub/lineup.py, stop), and how a typed line he wants in that reply gets there (join). A
line said to the phone after its wake word has its own for the Stop.

A line about something else runs beside the busy turn when Jev is sure of it, as before
(brains.runs_beside), and gets a full answer of its own. Where Jev is wrong or unsure the notes let
the main brain decide, and tell it to answer both in full, so a wrong guess loses nothing.
"""

import asyncio
import collections
import re
import time

from . import cutoffs, db, heard, personas

HEARD_S = 300
HEARD_CHARS = 1500
CAUGHT_CHARS = 4000
LINE_CHARS = 300
COVER_WITHIN_S = 4.0
REPLY_WAIT_S = 10.0
SCAN = 20
SILENT_BACKENDS = ("direct", "coach", "interview")

lines = collections.defaultdict(list)


class Line:
    """One spoken line whose turn runs. session() is the claude session answering it, once it runs."""

    def __init__(self, conv, said, persona, message_id=None, place=""):
        self.conv = conv
        self.said = str(said or "")
        self.persona = personas.of(persona)
        self.message_id = message_id
        self.place = str(place or "")
        self.guard = None
        self.session = None
        self.into = None
        self.started = False
        self.stopped = False
        self.threads = []
        self.over = asyncio.Event()
        self.replied = asyncio.Event()
        self.reply_id = None

    def working(self):
        """The line whose turn answers this one: its own, or the one it joined."""
        return self if self.into is None else self.into.working()

    def stored(self, reply_id):
        """The reply to this line is in the messages table, or with None there will be none. The first word counts."""
        if not self.replied.is_set():
            self.reply_id = reply_id
            self.replied.set()

    async def reply(self, wait=REPLY_WAIT_S):
        try:
            await asyncio.wait_for(self.replied.wait(), wait)
        except asyncio.TimeoutError:
            return None
        return self.reply_id


def begin(conv, said, persona, message_id=None, place="", line=None):
    """place: the client and device he said it to, as the turn's bracket names them. line: one made already, for a
    turn his Stop has to find before this, or one that stands here since its settle (hub/headstart.py)."""
    line = line or Line(conv, said, persona, message_id, place)
    if line not in lines[conv]:
        lines[conv].append(line)
    return line


def end(line):
    line.session = None
    line.over.set()
    if line in lines[line.conv]:
        lines[line.conv].remove(line)
    if not lines[line.conv]:
        del lines[line.conv]


def before(line):
    """The lines before this one that the same persona still works on, oldest first."""
    out = []
    for each in lines.get(line.conv, ()):
        if each is line:
            break
        if each.persona == line.persona:
            out.append(each)
    return out


def earlier(line):
    """The newest of them said to the same device, or None: an answer is only ever said where its line
    was, so a line from elsewhere never joins it."""
    return next((each for each in reversed(before(line)) if each.place == line.place), None)


def goes_on(line, message_id, unsaid=()):
    """What he went straight on from, for a line sent with `continues`: the line of that message while it is
    worked on, else None, and the unsaid answers to it, its own or the one its turn joined."""
    if line is None or not message_id:
        return None, []
    running = next((each for each in before(line) if each.message_id == message_id and each.place == line.place), None)
    answered = ((db.get_message(message_id) or {}).get("meta") or {}).get("answered_by")
    return running, [pair for pair in unsaid or () if pair[0] and pair[0]["id"] == message_id or answered and pair[1]["id"] == answered]


def working_on(line):
    """What he said before this line that the same persona still works on, wherever he said it."""
    return [each.said for each in before(line) if each.said]


def others(line):
    """Whether another line to the same persona, said to the same device, is being worked on: its ears then say
    no quick line for this one. A line to the other one is a conversation of its own (voice/burst.py)."""
    return any(each is not line and each.place == line.place and each.persona == line.persona for each in lines.get(line.conv, ()))


def same_limits(one, other):
    """Whether two turns run under the same screen lock limits, so one may take the other's line in."""
    return one is not None and other is not None and \
        (one.restricted, one.kind, one.screen, one.host) == (other.restricted, other.kind, other.screen, other.host)


def clip(text, limit):
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[:limit - 3].rstrip() + "..."


ONE_ANSWER = ("Give one final answer. Where his new line corrects, continues or asks about the same thing, answer the two as one, "
              "the way he now wants it, and say each thing once. Where it is about something else, answer both in full. Nothing you "
              "already did is done again, and how it came out is in your answer.")


STARTED = ("(You already read this line in the turn before, which failed. What you did for it then still stands: check it, never do "
           "it twice, and say how it came out.)")


CARRIES_ON = "He paused to think and then talked straight on, so read the two as one line. "


def join_note(line, carries_on=False):
    """Above a line that goes into the turn still working on the one before it."""
    return (f"(He said this while you were still working on \"{clip(line.said, LINE_CHARS)}\". {CARRIES_ON if carries_on else ''}No answer to that has been said aloud: "
            f"anything you wrote for it was held back, and he heard at most the quick line. {ONE_ANSWER})")


def join_note_typed(line):
    """The same for a line he typed and asked to have added to the reply being written."""
    return (f"(He wrote this while you were still working on \"{clip(line.said, LINE_CHARS)}\" and wants it answered in the same reply. "
            f"{ONE_ANSWER})")


def caught_note(words):
    """For a line he said after the ears crashed in the middle of another: what they caught of that one, which never
    reached the brain. His new line is a message of its own; the caught one is never glued onto it and never parked."""
    return (f"(Just before this line the ears crashed while he was talking, and what he said then never reached you. What they "
            f"caught of it: \"{clip(words, CAUGHT_CHARS)}\". The ears asked him whether to go on with it. His new line is a message "
            "of its own: answer it on its own. If he asks what you caught or what you heard, tell him from this. If he says to go "
            "on with it, or his line is plainly the rest of it, carry it out as one request. Otherwise do nothing it asks yet, and "
            "end by asking in one short sentence whether to go on with it.)")


def questions_in(reply):
    """The ids of the questions a reply asks."""
    blocks = [o for o in (reply["meta"] or {}).get("objects") or [] if isinstance(o, dict)]
    return [o["id"] for o in blocks if o.get("kind") == "question" and o.get("id")]


def unsaid_rows(client_ids, persona, section, continues=None):
    """[(his line or None, the reply)] for the answers of this persona the ears hold unsaid, oldest first.
    One that asks him something is left out: the ears ask it themselves and wait for his pick. The one to the
    line he goes on from (the client id continues) stays in: what he says now may well be what it asks."""
    out = []
    for client_id in [each for each in client_ids or [] if each][:8]:
        his, reply = db.by_client_id(client_id, section)
        if reply is None or personas.of_message(reply) != personas.of(persona):
            continue
        meta = reply["meta"] or {}
        asks = any(isinstance(o, dict) and o.get("kind") == "question" for o in meta.get("objects") or [])
        if meta.get("backend") in SILENT_BACKENDS or asks and client_id != continues:
            continue
        if heard.aloud(meta) not in (None, "none") or isinstance(meta.get("cut_off"), dict):
            continue
        out.append((his, reply))
    return sorted(out, key=lambda pair: pair[1]["id"])


def unheard(client_ids, section):
    """The ids of every stored reply the ears still hold unsaid, whoever wrote it and whatever it asks."""
    replies = (db.by_client_id(client_id, section)[1] for client_id in [each for each in client_ids or [] if each])
    return {reply["id"] for reply in replies if reply is not None}


def unsaid_note(pairs, carries_on=False):
    """For a turn that takes over answers he has not heard: they are dropped, so this one says it all."""
    told = []
    for his, reply in pairs:
        did = str((reply["meta"] or {}).get("did") or "").strip()
        about = f"to \"{clip(his['text'], LINE_CHARS)}\" " if his else ""
        told.append(f"your answer {about}was \"{clip(reply['text'], HEARD_CHARS)}\"" + (f" (done for it: {clip(did, LINE_CHARS)})" if did else ""))
    return (f"(He said this before he heard what you last wrote, and he will not hear that now: {'; '.join(told)}. "
            f"Your reply is the only one he hears. {CARRIES_ON if carries_on else ''}{ONE_ANSWER})")


def waiting_note(pairs):
    """For a turn about something else than an answer he is about to hear."""
    told = "; ".join(f"\"{clip(his['text'] if his else reply['text'], LINE_CHARS)}\"" for his, reply in pairs)
    return f"(Your answer to {told} is written and is said to him on its own. Answer only his new line.)"


def beside_note(said):
    """For a turn that runs beside the busy one."""
    told = "; ".join(f"\"{clip(each, LINE_CHARS)}\"" for each in said)
    return (f"(You are also still working on {told}, in a turn of its own that gives its own answer. "
            "Answer only his new line here, and do none of that other work.)") if told else ""


def first_words(text, count):
    """The text up to its count-th spoken word (hub/heard.py counts the same ones)."""
    seen = 0
    for found in re.finditer(r"\S+", str(text or "")):
        seen += len(heard.words(found.group()))
        if seen >= count:
            return text[:found.end()]
    return str(text or "")


def heard_words(reply):
    """What he heard of a reply, as a bracket says it, or "" when it was never meant to be said."""
    meta = reply["meta"] or {}
    state = heard.aloud(meta)
    cut = meta.get("cut_off") if state != "all" else None
    sent = " ".join(str(row.get("text") or "") for row in reply.get("voiced") or [] if isinstance(row, dict))
    if isinstance(cut, dict):
        whole, part = " ".join(cut.get("heard") or []), str(cut.get("cut_in") or "")
        if not whole and not part:
            return "he stopped it before he heard any of it, so he does not know what it says"
        said = f"he heard \"{clip(whole, HEARD_CHARS)}\"" if whole else "he heard almost none of it"
        return said + (f" and stopped you in the middle of \"{clip(part, cutoffs.LINE_CHARS)}\"" if part else " and stopped you there") + \
            "; he never heard the rest"
    if state == "none":
        return "it was never said aloud, so he has heard none of it"
    if state == "shown":
        return f"it was shown to him, not said: \"{clip(reply['text'], HEARD_CHARS)}\""
    if state == "short":
        return f"he heard only this short version: \"{clip(sent, HEARD_CHARS)}\"" if sent else "he heard only a short version of it"
    if state in ("part", "cut"):
        place = meta.get("voice_place") or {}
        got = first_words(reply["text"], int(place.get("word") or 0)) if place.get("word") else sent
        return f"he heard only \"{clip(got, HEARD_CHARS)}\"" if got else "he heard only the start of it"
    whole = f"\"{clip(reply['text'], HEARD_CHARS)}\""
    return f"he heard all of it: {whole}" if state == "all" else f"it is being said to him now, before yours: {whole}"


def last_spoken(persona, now=None, skip=(), rows=None):
    """The newest reply of this persona that was meant for his ears, within HEARD_S, or None. skip holds
    the ids of replies the turn already has a note about."""
    now = time.time() if now is None else now
    for row in reversed(db.get_messages(SCAN) if rows is None else rows):
        meta = row["meta"] if isinstance(row.get("meta"), dict) else {}
        if row["role"] != "assistant" or meta.get("pushed") or meta.get("superseded_by") or meta.get("backend") in SILENT_BACKENDS \
                or personas.of_message(row) != personas.of(persona):
            continue
        if meta.get("stopped") and not isinstance(meta.get("cut_off"), dict) and heard.aloud(meta) in (None, "none"):
            continue
        if row["id"] in skip or now - (row["ts"] or 0) > HEARD_S:
            return None
        return row if row["source"] == "voice" or heard.aloud(meta) else None
    return None


def heard_note(persona, now=None, skip=(), rows=None):
    """What he heard of the last answer, for the next spoken turn, so it only adds to it. None when there
    is none fresh enough."""
    reply = last_spoken(persona, now, skip, rows)
    if reply is None:
        return None
    return (f"(Your last answer to him: {heard_words(reply)}. If his new line continues, corrects or asks about the same thing, "
            "say only what is new or different, in a few words when nothing is, and never repeat or rephrase what he heard, unless "
            "he asks to hear it again. Anything else he asks gets its own full answer.)")
