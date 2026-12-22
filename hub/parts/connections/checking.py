"""Looks at his connections in the background, so no turn ever waits to learn what one offers."""

import asyncio
import logging
import time

from ... import deliver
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
    return now - last >= (AGAIN_S if connection["problem"] in servers.DOWN else EVERY_S)


async def keep_signed_in(connection):
    """Renews its token before it ends. When the service signed him out, he hears of it once."""
    try:
        await asyncio.to_thread(signin.access, connection, wire.Deadline(servers.CHECK_S), servers.transport, early=signin.EARLY_S)
        return
    except wire.Problem as problem:
        about = keyring.about(connection["id"], connection["address"])
        if problem.code != "signed_out" or not about or about.get("told"):
            return
    keyring.note(connection["id"], told=True)
    store.change(connection["id"], problem="signed_out")
    servers.changed_now()
    await deliver.deliver(SIGN_IN["out"].format(name=connection["name"]))


async def look(now=None):
    now = time.time() if now is None else now
    servers.drop_idle()
    await asyncio.to_thread(store.forget_calls, now - asking.KEEP_S)
    for connection in await asyncio.to_thread(store.every):
        if connection["enabled"] and connection["auth"] == signin.OAUTH:
            await keep_signed_in(connection)
        if due(connection, now):
            try:
                await asyncio.to_thread(servers.check, connection["id"])
            except Exception:
                logger.exception("could not look at the connection %s", connection["id"])


async def run():
    await asyncio.sleep(FIRST_S)
    while True:
        try:
            await look()
        except Exception:
            logger.exception("could not look at the connections")
        await asyncio.sleep(ROUND_S)
