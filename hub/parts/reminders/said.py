"""What the reminders answer at once (hub/hisline.py)."""

import asyncio

from fastapi import HTTPException

from ... import answering, deliver, personas, questions
from . import duereminders
from ...origin import LINE_ORIGIN


async def reminded(line):
    """ "Done", "snooze" or "in ten minutes" right after a due reminder was said at the desk
    (hub/parts/reminders/duereminders.py)."""
    if not line.plain or not line.own:
        return None
    found = await asyncio.to_thread(duereminders.awaiting_reply, None, None, line.text)
    if found is None:
        return None
    choice, minutes = duereminders.read_reply(duereminders.entry((found.get("action") or {}).get("client_id")), line.text)
    out = await line.settle(found, choice, f"in {minutes} minutes" if minutes else "")
    return out and dict(out, backend="reminder", threads=[], persona=personas.spoke(personas.DIABLO))


async def carded(line):
    """A short yes or no to the card of a schedule, the way a tap on it is."""
    if not line.plain:
        return None
    found, choice = await asyncio.to_thread(answering.card_said, line.text, line.to, room=line.section["id"])
    if found is None or not await line.may_answer(found, [choice]):
        return None
    try:
        out = await deliver.answer_action(found, [choice], "", line.source, line.body.client_id, origin=LINE_ORIGIN.get())
    except questions.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail) from None
    return dict(out, backend=found["action"]["kind"], threads=[], persona=personas.spoke(found.get("persona")))


def awaits(line):
    """Whether a reminder said just now waits for his word, or the line answers the card of a schedule."""
    return duereminders.waits_for_reply() or answering.card_said(line.text, line.to, room=line.section["id"])[0] is not None
