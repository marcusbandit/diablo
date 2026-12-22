"""His quiet hours: nothing a standing order brings makes a sound in them."""

import datetime as dt
import time

from ... import deskbox, owner, parts

STEP_S = 900


def after(now=None):
    """The first moment from now on outside his quiet hours."""
    now = time.time() if now is None else now
    box = parts.other("mail", "mailbox")
    if box is not None:
        return box.out_of_quiet(now)
    night = deskbox.manners()["night"]
    return next((at for at in range(int(now), int(now) + 86400, STEP_S) if not deskbox.at_night(night, dt.datetime.fromtimestamp(at, owner.zone()))), now)
