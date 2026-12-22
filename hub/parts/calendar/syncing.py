"""Keeps the copy of his calendars fresh, so no question of his waits for the network."""

import asyncio
import logging
import time

from ... import deliver, loops
from . import accounts, signing, store, telling
from .words import OUT

logger = logging.getLogger(__name__)

FIRST_S, ROUND_S, EVERY_S = 5, 60, 5 * 60
FEED_EVERY_S = 15 * 60


def due(account, now):
    return now - (account["checked"] or 0) >= (FEED_EVERY_S if account["kind"] == accounts.ICS else EVERY_S)


def look(now=None):
    """Reads what is due. The names of the accounts that turn out only now to have signed him out."""
    now = time.time() if now is None else now
    accounts.feed_there()
    out = []
    looked = [account for account in store.accounts() if due(account, now)]
    for account in looked:
        try:
            if accounts.look(account["id"]) == "signed_out" and account["kind"] in signing.DOORS and signing.told(account):
                out.append(account["name"])
        except Exception:
            logger.exception("could not read the calendar account %s", account["id"])
            store.change_account(account["id"], problem="strange", checked=now)
    if looked:
        accounts.changed_now()
    return out


async def run():
    if not await loops.rest(FIRST_S):
        return
    while True:
        try:
            for name in await asyncio.to_thread(look):
                await deliver.deliver(OUT.format(name=name))
        except Exception:
            logger.exception("could not look at the calendars")
        await telling.round()
        if not await loops.rest(ROUND_S):
            return
