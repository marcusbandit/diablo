"""What the workout answers at once (hub/hisline.py)."""

import asyncio

from ... import brains, personas, questions, selfrestart
from . import cardwords, workout

EARS_FRESH_S = 60


async def carded(line):
    """ "Start the timer", "pause", "snooze this for five minutes" while the workout card is up on
    the desk: sent to the card (cardwords.py). None when no card is up, a question waits for its
    answer, or the desk's ears have gone quiet (the desk is likely off, so the line goes to the brain
    without waiting on ssh)."""
    if not line.alone or line.written is not None or line.quiet or line.conv != brains.MAIN or cardwords.command(line.text) is None or questions.live(line.conv):
        return None
    age = selfrestart.ears_view().get("age")
    if age is None or age > EARS_FRESH_S:
        return None
    said = await asyncio.to_thread(workout.card_turn, line.text)
    return None if said is None else line.reply(said, "workout", personas.of(line.picked))


def awaits(line):
    """Whether the line is a word for the card of a workout."""
    return cardwords.command(line.text) is not None
