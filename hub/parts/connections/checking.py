"""Looks at his connections in the background, so no turn ever waits to learn what one offers."""

import asyncio
import logging
import time

from ... import deliver, loops
from . import asking, keyring, servers, signin, store, wire
from .words import SIGN_IN

logger = logging.getLogger(__name__)

FIRST_S = 20
ROUND_S = 60
EVERY_S = 30 * 60
AGAIN_S = 5 * 60


def due(connection, now):
    """A program is not started just to look at it, unless nothing is known of it yet."""
    if not connection["enabled"]:
        return False
    last = connection["checked"] or 0
    if connection["kind"] == store.STDIO:
        return not last
    return now - last >= (AGAIN_S if connection["problem"] in (*servers.DOWN, "no_renew") else EVERY_S)


async def keep_signed_in(connection):
    """Renews its token before it ends. When the service signed him out, he hears of it once."""
    if await asyncio.to_thread(signed_out, connection):
        servers.changed_now()
        await deliver.deliver(SIGN_IN["out"].format(name=connection["name"]))


def signed_out(connection):
    """Renews the token of a connection when it is time. Whether it turns out only now that this sign in is over."""
    about = keyring.about(connection["id"], connection["address"])
    try:
        signin.access(connection, wire.Deadline(servers.CHECK_S), servers.transport, ahead=True)
        return False
    except wire.Problem as problem:
        if problem.code != "signed_out" or about.get("told"):
            return False
    with store.changing:
        told = keyring.note(connection["id"], about.get("grant"), told=True)
        if told:
            store.change(connection["id"], problem="signed_out")
    return told


async def look(now=None):
    now = time.time() if now is None else now
    servers.drop_idle()
    await asyncio.to_thread(store.forget_calls, now - asking.KEEP_S)
    for connection in await asyncio.to_thread(store.every):
        try:
            if connection["enabled"] and connection["auth"] == signin.OAUTH:
                await keep_signed_in(connection)
            if due(connection, now):
                await asyncio.to_thread(servers.check, connection["id"])
        except Exception:
            logger.exception("could not look at the connection %s", connection["id"])


async def run():
    if not await loops.rest(FIRST_S):
        return
    while True:
        try:
            await look()
        except Exception:
            logger.exception("could not look at the connections")
        if not await loops.rest(ROUND_S):
            return
