"""He began to talk, so what his line needs is made ready before it is here.

The ears say so when they wake and with every word they hear (POST /v1/ears/report, /v1/ears/words), a phone when it
starts to listen. ready() then opens the connections to Jev, asks the desk for its screen lock and brings the waiting
claude session up when it is gone. Nothing waits for any of it, and the line still asks each of them itself: it finds the
answer there, or a call that is already on its way.
"""

import logging

from . import brains, jev, lockguard

logger = logging.getLogger(__name__)

LISTENING = ("waking", "listening")


def ready(desk=False, host=""):
    """desk: he talks at a desk whose lock counts, host's when it is named."""
    try:
        jev.ready()
        if desk:
            lockguard.ahead(host)
        brains.wake()
    except Exception:
        logger.exception("could not make ready for his line")
