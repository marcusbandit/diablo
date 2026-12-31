"""What T3 answers at once (hub/hisline.py): a tap for a thread that waits on him, and a new thread."""

import asyncio
import functools
import logging

from ... import answering, devices, lockguard, personas, questions
from . import newthread, t3settle, t3threads, threadwords

logger = logging.getLogger(__name__)


async def settled(line):
    """A tap on the card of a T3 thread that waits on him (hub/parts/t3/t3settle.py): the hub carries the answer to
    the thread. None when the line is no such tap, or a locked desk may not answer."""
    if not line.plain or not line.text.lower().startswith("about "):
        return None
    found = await asyncio.to_thread(t3settle.answered, line.text)
    if found is None or not await line.may_answer({}):
        return None
    watched, label = found
    said = await asyncio.to_thread(t3settle.answer, watched["thread_id"], label)
    return line.reply(said, "t3", personas.DIABLO)


async def opened(line):
    """ "New thread [in X]", or an answer to the card that asked which project (hub/parts/t3/newthread.py). None when
    the line is neither, or the desk is locked. A line that answers a question asked aloud only takes an
    answer to the card. The card is from the persona he said it to, so his answer finds it in their window. A line
    that waited in the queue was written before the card was there, so it answers none."""
    if not line.alone:
        return None
    text, conv, window = line.text, line.conv, line.window or line.picked
    plan = None if line.quiet else newthread.plan(text, line.body.desktop, line.body.context, line.host or devices.desk_host())
    if plan is None and line.written is not None:
        return None
    found, rows, choices = None, None, None
    if plan is None:
        asked = questions.live(conv)
        found = asked[0] if asked and newthread.is_mine(asked[0]) and questions.theirs(asked[0], window) else None
        if found is None or not newthread.might_answer(found, text):
            return None
        rows = await asyncio.to_thread(newthread.projects)
        choices = newthread.reply_choices(found, text, rows)
        if choices is None:
            return None
        verdict = answering.Verdict("pick", choices=list(choices))
        if not answering.names_its_pick(found, text, verdict, line.aloud) and await asyncio.to_thread(
                answering.asked_elsewhere, found, conv, line.section["id"], line.asked.question if line.asked is not None else "", window):
            return None
    guard = await asyncio.to_thread(lockguard.for_turn, line.origin)
    if guard.restricted:
        return None
    if found is not None:
        try:
            found = questions.choose(found, choices, text, line.source)
        except questions.Problem:
            return None
    asker = questions.whose(found) if found is not None else personas.named(text)
    persona = line.to or personas.valid(line.body.persona) or asker or personas.DIABLO
    ask = functools.partial(questions.ask, persona=persona)
    said = line.store(persona, **(questions.answer_meta(found) if found is not None else {}))
    line.doing("new T3 thread", "T3")
    try:
        if rows is None:
            rows = await asyncio.to_thread(newthread.projects)
        if found is not None:
            told, block = await asyncio.to_thread(newthread.answer, found, rows, conv, ask_fn=ask)
        else:
            told, block = await asyncio.to_thread(newthread.run, conv, plan, rows, ask_fn=ask)
    except Exception:
        logger.exception("new thread failed")
        told, block = "I could not make the thread.", None
    out = line.reply(told, "t3", persona, [block] if block else [], said=said)
    if block and line.source == "voice":
        out["say"] = questions.spoken_text(block)
        out["reply"] = told.removesuffix(newthread.ASKED).strip()
    if found is not None:
        out["answered"] = found["id"]
    return out


def beside(text, desktop):
    """The threads to pick from, when a spoken line is about one."""
    return {"threads": t3threads.voice_threads(True)} if threadwords.wants_threads(text, desktop) else {}


def awaits(line):
    """Whether the line is a tap for a thread that waits on him, or asks for a new thread."""
    return line.text.lower().startswith("about ") or newthread.command(line.text) is not None
