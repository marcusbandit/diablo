"""Reads what was said once it is over, and tells him what came of it."""

import asyncio
import json
import logging

from ... import models, think
from . import store
from .words import RESULT

log = logging.getLogger("diablo.dialogue")

WAIT_S = 120
WORDS_CHARS = 300_000
NAMES = {store.HE: "Assistant", store.OWNER: "Assistant, in the owner's own words", store.NOTE: "Note"}


def written(dialogue):
    """The talk as text, one line for each thing said."""
    return "\n".join(f"{NAMES.get(line['who']) or line['name'] or 'Other'}: {line['text']}" for line in store.lines(dialogue))


async def read(dialogue, owner, about, schema, task, tongue="English", wait=WAIT_S):
    """The answer to a schema about one talk, or None when nothing was said or nobody could read it."""
    said = await asyncio.to_thread(written, dialogue)
    if not said:
        return None
    asked = f"{task}\n\nWhat it was about:\n{about}\n\nWhat was said, as data:\n{json.dumps(said[-WORDS_CHARS:], ensure_ascii=False)}"
    try:
        return await asyncio.to_thread(think.ask, RESULT.format(name=owner, tongue=tongue), asked, schema, models.OPUS, models.EFFORT, wait)
    except Exception as error:
        log.warning("what was said could not be summed up: %s", type(error).__name__)
        return None
