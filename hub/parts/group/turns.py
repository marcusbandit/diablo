"""How the room answers. One line of his is answered by whom he names, or by the one best placed. An assistant may ask another one
there with an @. That ends by itself: a line of his sets off REPLIES replies at most and EACH of any one of them, and a new line of
his goes before what they still wanted from each other.

Diablo and Milim answer from a fork of their own session, so each has their own memory, tools and limits, and nothing said here
goes into the one main conversation. On a turn another assistant set off they may only look things up (lockguard.RELAYED).
What one of them reads from outside counts for all who read the room after it, and his line is what a turn may do then (hub/outside.py)."""

import asyncio
import collections
import logging
import time
from dataclasses import dataclass, field

from ... import answering, brains, busy, character, doors, events, hisline, lockguard, models, outside, owner, personas, questions, sections, settings, streamer, think
from . import book, lines, members, placing
from .words import ADDED, ASKED, PROBLEMS, RELAYED, ROOM, SAID

logger = logging.getLogger(__name__)

CONV = f"{doors.ROOM}group"
REPLIES, EACH = 8, 2
REPLY_S = 600
READ_BACK = 40
ANSWER = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"], "additionalProperties": False}
_waiting = collections.deque()
now = {"task": None, "who": None, "words": ""}


@dataclass
class Line:
    """Something said in the room that gets an answer. `origin` is where his line that set it off came from, `at` when he wrote it, `by` the assistant
    who wrote it, or None for him, `to` who has to answer it when that is known, and `note` what the brain of `asker` alone is told with it."""

    id: int
    text: str
    origin: str = ""
    by: object = None
    to: str = ""
    note: str = ""
    asker: str = ""
    source: str = "web"
    at: float = field(default_factory=time.time)


def tell():
    events.publish({"kind": "group"})


def writing():
    """Who is writing now, and what the work is called."""
    who = now["who"]
    return {"id": who.id, "name": who.name, "words": now["words"]} if who else None


async def say(text, origin, source="web", client=""):
    """Takes a line of his. The answers come by themselves."""
    begin(Line(lines.add(lines.HIM, owner.called(), text, client=client), text, origin, source=source))


async def answers(line, named):
    """Records his line as the answer when it answers a card he could see here when he wrote it. A name in it leaves only the cards of
    that one, and with cards of several open a line that names none of them answers none. A locked desk answers nothing that matters."""
    shown = {which for which, at in lines.cards().items() if at <= line.at}
    waiting = [each for each in questions.pending(CONV) if each["id"] in shown]
    asked = {questions.whose(each) for each in waiting} & {each.id for each in named or members.listed()}
    if len(asked) != 1:
        return
    said = members.said(line.text, members.listed())
    who = asked.pop()
    since = min((at for each in waiting if questions.whose(each) == who for at in [lines.cards().get(each["id"], 0)]), default=0)
    later = [each["text"] for each in lines.last() if since < each["at"] <= line.at and each["who"] != lines.HIM]
    found, verdict = await answering.match(CONV, said, window=who, later=later)
    if found is None or found["id"] not in shown:
        return
    if verdict.answers and await hisline.may_answer(found, line.origin):
        done = await asyncio.to_thread(answering.record, found, verdict, said, line.source)
        if done is not None:
            return settled(line, done)
    line.note, line.asker = answering.still_open_note(found, verdict) or "", questions.whose(found)


def settled(line, question):
    """Whoever asked gets the answer, and nobody else."""
    line.to = line.asker = questions.whose(question)
    line.note = "\n".join([questions.answer_line(question), *questions.run_note(question)])


async def answered(question, choices, text, source, always, origin):
    """The "card answered" hook: a tap on a card an assistant asked here is answered here."""
    if question.get("conv") != CONV:
        return None
    if questions.by_machine.get():
        raise questions.Problem(403, PROBLEMS["device"])
    done = await asyncio.to_thread(questions.choose, question, choices, text, source, always=always)
    shown = questions.shown_text(done)
    line = Line(lines.add(lines.HIM, owner.called(), shown), shown, origin)
    settled(line, done)
    begin(line)
    return {"reply": "", "id": 0, "section": sections.MAIN_ID, "user_id": 0, "objects": [], "answered": done["id"], "quiet": True}


def begin(line):
    _waiting.append(line)
    go()
    tell()


def go():
    if _waiting and (now["task"] is None or now["task"].done()):
        now["task"] = brains.background(work())


async def stop():
    """Ends what they are writing and all that waits. A line he wrote while it ended is answered."""
    await halt()
    go()
    tell()


async def clear():
    """Empties the room, with the cards nobody would see any more."""
    await halt()
    while now["task"] is not None:
        await halt()
    _waiting.clear()
    withdraw()
    lines.clear()
    tell()


def withdraw(who=None, turn=None):
    """Takes back the open cards of the room, those of one assistant, or those a turn asked and no line shows, as when it was stopped."""
    for question in questions.pending(CONV):
        if (who is None or questions.whose(question) == who) and (turn is None or question.get("turn") == turn and not question.get("claimed")):
            questions.cancel(CONV, question["id"])


async def halt():
    _waiting.clear()
    task = now["task"]
    if task is not None and not task.done():
        task.cancel()
    await brains.stop(CONV)
    if task is not None and not task.done():
        await asyncio.wait([task], timeout=10)
    if now["task"] is task:
        now["task"] = None


async def work():
    while _waiting:
        try:
            await answer(_waiting.popleft())
        except Exception:
            logger.exception("the group room could not answer a line")


async def answer(line):
    here = members.listed()
    named = members.named(line.text, here)
    if not line.to and questions.pending(CONV):
        await answers(line, named)
    first = [each for each in here if each.id == line.to] if line.to else named
    if not first and not line.to:
        first = [await asyncio.to_thread(placing.best, line.text, here, last_to_answer())]
    waits, spoke = collections.deque((each, line) for each in first), collections.Counter()
    while waits and sum(spoke.values()) < REPLIES:
        member, asked = waits.popleft()
        if asked.by is not None and _waiting:
            break
        here = members.listed()
        if spoke[member.id] >= EACH or member.id not in {each.id for each in here}:
            continue
        spoke[member.id] += 1
        said = await reply(member, asked)
        if said is None:
            continue
        for other in members.tagged(said.text, here):
            if other.id != member.id and all(other.id != each.id for each, _ in waits):
                waits.append((other, said))


def last_to_answer():
    return next((each["who"] for each in reversed(lines.last(10)) if each["who"] != lines.HIM), "")


async def reply(member, asked):
    """One assistant's answer to a line, kept in the room. The Line it is, or None when nothing came."""
    now.update(who=member, words="")
    tell()
    text, objects, problem = "", [], ""
    try:
        async with asyncio.timeout(REPLY_S):
            text, objects, problem = await (from_session(member, asked) if member.own else from_words(member, asked))
    except TimeoutError:
        problem = PROBLEMS["late"]
    except Exception as error:
        logger.exception("%s could not answer in the group room", member.id)
        problem = f"{PROBLEMS['silent']} {str(error)[:200]}".strip()
    finally:
        now.update(who=None, words="")
        if member.id not in {each.id for each in members.listed()}:
            withdraw(member.id)
        tell()
    if not text and not objects:
        problem = problem or PROBLEMS["silent"]
    made = lines.add(member.id, member.name, text, objects, problem)
    tell()
    return Line(made, text, asked.origin, by=member) if text else None


def read_by(member, asked, note=""):
    """What an assistant is given: who is there, what was said before, and the line to answer."""
    others = ", ".join(each.name for each in members.listed() if each.id != member.id)
    before = [each for each in lines.last(READ_BACK) if each["id"] != asked.id and not (each["who"] == lines.HIM and each["id"] > asked.id)]
    name = asked.by.name if asked.by else owner.called()
    said = book.written(before)
    parts = [ROOM.format(owner=owner.called(), others=others), RELAYED.format(name=name, owner=owner.called()) if asked.by else "",
             f"{SAID}\n{said}" if said else "", note, f"{ASKED.format(name=name)}\n{f'{name}: {book.set_in(asked.text)}' if asked.by else asked.text}"]
    return "\n\n".join(each for each in parts if each)


async def limits(member, asked):
    """(origin, guard) of the turn. One that another assistant set off has none of his rights."""
    if asked.by is not None:
        origin = f"{asked.origin}, in the group room, asked by {asked.by.name}, another assistant"
        return origin, lockguard.Guard(kind=lockguard.RELAYED, restricted=True, origin=origin)
    origin = f"{asked.origin}, in the group room"
    return origin, await asyncio.to_thread(lockguard.for_turn, origin)


async def from_session(member, asked):
    """Diablo or Milim, from a fork of the session they have in the main conversation: (text, objects, problem)."""
    if brains.backend() != "claude":
        return "", [], PROBLEMS["brain"]
    origin, guard = await limits(member, asked)
    lined = guard.line if asked.by is None else ""
    notes = [each for each in (lined, character.guest_line(asked.origin), streamer.line(lockguard.kind_of(asked.origin))) if each]
    key, began = brains.side_key(), time.time()
    shown = busy.start(CONV, origin, member.id)
    brains.inflight[CONV] += 1

    async def step(label):
        busy.step(shown, label)
        now["words"] = busy.words(label)
        tell()

    try:
        turn = await brains.run_side(CONV, brains.prefix(origin, notes) + "\n" + read_by(member, asked, asked.note if member.id == asked.asker else ""), None, step, origin=origin,
                                     persona=member.id, guard=guard, key=key, recap=asked.text, out_of=brains.MAIN,
                                     order="" if asked.by else asked.text, untrusted=outside.told_him(brains.MAIN), writes=asked.by is None)
    except BaseException:
        withdraw(turn=key)
        raise
    finally:
        busy.end(shown)
        brains.inflight[CONV] -= 1
        if brains.inflight[CONV] <= 0:
            del brains.inflight[CONV]
    brains.usage_log(turn, CONV, origin, began)
    brains.refresh_panels(turn)
    cards = questions.claim(CONV, began, key)
    text = questions.put((turn.text or "").strip(), cards)
    return text, [*turn.objects, *cards, *brains.shown_in_turn(CONV, began, key)], "" if text else str(turn.error or "")[:200]


async def from_words(member, asked):
    """An assistant he added: it reads the room and answers, with no tools and nothing else of his."""
    system = ADDED.format(name=member.name, owner=owner.called(), brief=member.brief)
    model, effort = str(settings.get("group.model") or models.OPUS), str(settings.get("group.effort") or models.EFFORT)
    said = await asyncio.to_thread(think.ask, system, read_by(member, asked), ANSWER, model, effort)
    return str(said.get("reply") or "").strip(), [], ""
