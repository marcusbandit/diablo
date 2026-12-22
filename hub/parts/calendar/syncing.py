"""Keeps the copy of his calendars fresh, so no question of his waits for the network."""

import asyncio
import logging
import time

from ... import loops
from . import accounts, store

logger = logging.getLogger(__name__)

FIRST_S, ROUND_S, EVERY_S = 5, 60, 5 * 60
FEED_EVERY_S = 15 * 60


def due(account, now):
    return now - (account["checked"] or 0) >= (FEED_EVERY_S if account["kind"] == accounts.ICS else EVERY_S)


def look(now=None):
    now = time.time() if now is None else now
    accounts.feed_there()
    looked = [account for account in store.accounts() if due(account, now)]
    for account in looked:
        try:
            accounts.look(account["id"])
        except Exception:
            logger.exception("could not read the calendar account %s", account["id"])
            store.change_account(account["id"], problem="strange", checked=now)
    if looked:
        accounts.changed_now()


async def run():
    if not await loops.rest(FIRST_S):
        return
    while True:
        try:
            await asyncio.to_thread(look)
        except Exception:
            logger.exception("could not look at the calendars")
        if not await loops.rest(ROUND_S):
            return
