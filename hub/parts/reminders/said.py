"""What the reminders answer at once (hub/hisline.py)."""

import asyncio

from ... import duereminders, personas, snooze


async def reminded(line):
    """ "Done", "snooze" or "in ten minutes" right after a due reminder was said at the desk
    (hub/duereminders.py)."""
    if not line.plain or not line.own:
        return None
    found = await asyncio.to_thread(duereminders.awaiting_reply, None, None, line.text)
    if found is None:
        return None
    choice, minutes = snooze.reply_choice(line.text)
    out = await line.settle(found, choice, f"in {minutes} minutes" if minutes else "")
    return out and dict(out, backend="reminder", threads=[], persona=personas.spoke(personas.DIABLO))
