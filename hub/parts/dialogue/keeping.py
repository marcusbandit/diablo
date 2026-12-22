"""Looks after what was said with others: closes what a restart cut off, and takes old words away."""

import asyncio
import logging
import time

from ... import loops
from . import store, talk

log = logging.getLogger("diablo.dialogue")
EVERY_S = 3600


def close_cut(now=None):
    """Closes the talks a restart cut off. The part that held one says what came of it (hub/parts/calls)."""
    cut = [each for each in store.left_open() if each["id"] not in talk.live]
    for each in cut:
        store.note(each["id"], state=store.OVER, ended=time.time() if now is None else now, why=each["why"] or "cut")
    return cut


async def run():
    await asyncio.to_thread(close_cut)
    while True:
        try:
            await asyncio.to_thread(store.tidy)
        except Exception:
            log.exception("could not look after what was said")
        if not await loops.rest(EVERY_S):
            return


def restart_reasons():
    return ["he is talking with somebody"] if talk.live else []
