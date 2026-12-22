"""How the room answers. One line of his is answered by whom he names, or by the one best placed. An assistant may ask another one
there with an @. That ends by itself: a line of his sets off REPLIES replies at most and EACH of any one of them, and a new line of
his goes before what they still wanted from each other.

Diablo and Milim answer from a fork of their own session, so each has their own memory, tools and limits, and nothing said here
goes into the one main conversation. On a turn another assistant set off they may only look things up (lockguard.RELAYED)."""

import asyncio
import collections
import logging
import time
from dataclasses import dataclass

from ... import answering, brains, busy, character, events, lockguard, models, owner, personas, questions, sections, settings, streamer, think
from . import book, lines, members, placing
from .words import ADDED, ASKED, PROBLEMS, RELAYED, ROOM, SAID

logger = logging.getLogger(__name__)

CONV = "group"
REPLIES, EACH = 8, 2
REPLY_S = 600
READ_BACK = 40
ANSWER = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"], "additionalProperties": False}
_waiting = collections.deque()
now = {"task": None, "who": None, "words": ""}


@dataclass
class Line:
    """Something said in the room that gets an answer. `origin` is where his line that set it off came from, `by` is the assistant who wrote it, or None for him, `to` who has to
    answer it when that is known, and `note` what goes with it for the brain alone."""

    id: int
    text: str
    origin: str = ""
    by: object = None
    to: str = ""
    note: str = ""


def tell():
    events.publish({"kind": "group"})


def writing():
    """Who is writing now, and what the work is called."""
    who = now["who"]
    return {"id": who.id, "name": who.name, "words": now["words"]} if who else None


async def say(text, origin, source="web", client=""):
    """Takes a line of his. The answers come by themselves."""
    asked = await answers(text, source) if questions.pending(CONV) else None
    line = Line(lines.add(lines.HIM, owner.called(), text, client=client), text, origin)
    if asked is not None:
        settled(line, asked)
    begin(line)


async def answers(text, source):
    """The question of an assistant here that this line answers, as it is recorded, or None."""
    found, verdict = await answering.match(CONV, text)
    if found is None or not verdict.answers:
        return None
    return await asyncio.to_thread(answering.record, found, verdict, text, source)


def settled(line, question):
    """Whoever asked gets the answer, and nobody else."""
    line.to = questions.whose(question)
    line.note = "\n".join([questions.answer_line(question), *questions.run_note(question)])


async def answered(question, choices, text, source, always, origin):
    """The "card answered" hook: a tap on a card an assistant asked here is answered here."""
    if question.get("conv") != CONV:
        return None
    done = await asyncio.to_thread(questions.choose, question, choices, text, source, always=always)
    shown = questions.shown_text(done)
    line = Line(lines.add(lines.HIM, owner.called(), shown), shown, origin)
    settled(line, done)
    begin(line)
    return {"reply": "", "id": 0, "section": sections.MAIN_ID, "user_id": 0, "objects": [], "answered": done["id"], "quiet": True}


def begin(line):
    _waiting.append(line)
    if now["task"] is None or now["task"].done():
        now["task"] = brains.background(work())
    tell()


async def stop():
    """Ends what they are writing and all that waits."""
    _waiting.clear()
    task = now["task"]
    if task is not None and not task.done():
        task.cancel()
    await brains.stop(CONV)
    if task is not None and not task.done():
        await asyncio.wait([task], timeout=10)
    tell()


async def work():
    while _waiting:
        try:
            await answer(_waiting.popleft())
        except Exception:
            logger.exception("the group room could not answer a line")


async def answer(line):
    here = members.listed()
    first = [each for each in here if each.id == line.to] or members.named(line.text, here)
    if not first:
        first = [await asyncio.to_thread(placing.best, line.text, here, last_to_answer())]
    waits, spoke = collections.deque((each, line) for each in first), collections.Counter()
    while waits and sum(spoke.values()) < REPLIES:
        member, asked = waits.popleft()
        if asked.by is not None and _waiting:
            break
        if spoke[member.id] >= EACH:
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
             f"{SAID}\n{said}" if said else "", note, f"{ASKED.format(name=name)}\n{asked.text}"]
    return "\n\n".join(each for each in parts if each)


async def limits(member, asked):
    """(origin, guard) of the turn. One that another assistant set off has none of his rights."""
    if asked.by is not None:
        origin = f"the group room, asked by {asked.by.name}, another assistant"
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
        turn = await brains.run_side(CONV, brains.prefix(origin, notes) + "\n" + read_by(member, asked, asked.note), None, step, origin=origin,
                                     persona=member.id, guard=guard, key=key, recap=asked.text, out_of=brains.MAIN)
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
