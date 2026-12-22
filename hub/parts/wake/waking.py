"""Waking his desktop for work that only runs there."""

import json
import os
import time

from ... import doors, fleet, owner, settings
from ..t3 import t3link
from . import boot

DESKTOP = fleet.by_role("desktop") or "the desktop"

TOOLS = owner.fill_all([
    {
        "name": "wake_desktop",
        "description": f"Wake {DESKTOP}, his desktop, when project work needs a project that only exists there and t3_where says it is down. The hub sends wake-on-LAN, waits for its T3 to come up, then gives you a new turn with the order in then, where the t3-{DESKTOP} tools are loaded. Tell {{owner}} you are waking it and end your turn.",
        "inputSchema": {
            "type": "object",
            "properties": {"then": {"type": "string", "description": f"the full order to carry on with once {DESKTOP} is up: project, what to do, which model"}},
            "required": ["then"],
        },
    },
])

WAKE_KEY = "wake.pending"


def send_wake():
    return boot.send_wake()


def wake(arguments):
    desktop = fleet.by_role("desktop")
    then = str(arguments.get("then") or "").strip()
    if not then:
        return f"say what to carry on with once {desktop or 'the desktop'} is up"
    if not desktop:
        return "no desktop in DIABLO_FLEET to wake"
    if t3link.is_up(desktop, fresh=True):
        return f"{desktop} is already up; t3-{desktop} tools load on your next turn if they are missing now"
    if not send_wake():
        return "could not send the wake-on-LAN packet from this hub"
    conv = doors.lasting(os.environ.get("DIABLO_CONVERSATION"))
    pending = json.loads(settings.get(WAKE_KEY) or "[]")
    pending.append({"then": then[:2000], "conv": conv, "created": time.time()})
    settings.set_setting(WAKE_KEY, json.dumps(pending[-5:]))
    return f"wake packet sent; you get a new turn when {desktop}'s T3 is up (usually 1 to 2 minutes). Tell {owner.called()} and end your turn."
