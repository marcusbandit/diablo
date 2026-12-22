import logging

from ... import coach

logger = logging.getLogger(__name__)


def needed(text, machine, state):
    """The Japanese rules come with a [japanese] note and while coach mode is on."""
    try:
        coaching = coach.coaching()
    except Exception:
        logger.exception("could not read coach mode")
        coaching = False
    return ["japanese"] if coaching or "japanese" in state.get("noted", ()) else []
