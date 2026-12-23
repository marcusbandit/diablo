"""The lines the hub began to answer before he was known to be done, and which of them the turn running now goes on with.

hub/headstart.py begins and settles them. They stand here, below hub/brains.py, so a turn can find its own start and send
another one away without knowing how one is made.
"""

import contextvars

CURRENT = contextvars.ContextVar("head_start", default=None)
"""The start the turn running now goes on with, once it was kept."""

starts = {}


async def make_way(conv):
    """Another line begins: a start nobody settled yet gives its place up, so his own words never wait for it."""
    mine = CURRENT.get()
    for start in [each for each in starts.values() if each is not mine and each.line.conv == conv]:
        start.settle("gone")
        if start.holding:
            await start.task
