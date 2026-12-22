"""Booting his desktop on a plain order: no brain in it, and a line in the app when it is up (hub/quick.py)."""

import asyncio
import logging
import re
import time

from ... import context, route
from . import boot
from ...quick import Done, Quick

logger = logging.getLogger(__name__)

BOOT_VERB = (r"(?:boot|wake|start|turn on|power on|switch on|fire up|tænd(?: for)?|start(?:e)?|væk(?:ke)?|boot(?:e)?)"
             r"(?: up| op)?")
BOOT_NOUNS = r"pc|computer|desktop|machine|pc'en|pcen|computeren|maskinen|desktoppen"
BOOT_TAIL = r"(?:\s+(?:up|on|op|now|please|sir|nu|tak|for mig))*"
BOOT_ASK = r"(?:(?:hey\s+)?(?:diablo|m(?:i|ee|e|y)l{1,2}(?:i|y|ee)m{1,2}),?\s+|please\s+|can you\s+|could you\s+|kan du\s+|vil du\s+|gider du\s+)*"
BOOT_WORDS = 10
BOOT_REPLIES = {
    "up": ("checked the desktop: already up, sent nothing", "Your PC is already up, sir.", True),
    "no_host": ("could not boot the desktop: no host set", "I do not know which machine your PC is, sir. "
                "DIABLO_DESKTOP_HOST is missing on the hub.", False),
    "no_packet": ("could not send the wake packet to the desktop", "I could not send the wake packet to your PC, sir. "
                  "The MAC or wakeonlan is missing on the hub.", False),
    "sent": ("sent the wake packet to the desktop", "Waking your PC, sir. I will say when it answers.", True),
    "waking": ("the desktop is already waking, sent nothing", "Already waking your PC, sir. I will say when it answers.",
               True),
}
_booting = []


def _boot_nouns():
    name = boot.host()
    return BOOT_NOUNS + ("|" + re.escape(name) if name else "")


def boot_command(text):
    """Whether the line is plainly one order to boot his desktop, in English or Danish. The desktop's
    own host name counts as a name for it."""
    text = str(text or "").strip()
    if len(text.split()) > BOOT_WORDS:
        return False
    thing = rf"(?:(?:my|the|min|mit)\s+)?(?:{_boot_nouns()})"
    pattern = (rf"^\s*{BOOT_ASK}(?:{BOOT_VERB}\s+{thing}|turn\s+{thing}\s+on|power\s+{thing}\s+on)"
               rf"{BOOT_TAIL}\s*[.!?]*\s*$")
    return bool(re.match(pattern, text, re.I))


def picks(decision, text, answer, images, event, needs_context):
    """A boot order runs direct: the phrase match alone, or Jev sure of it on a short line that names the machine."""
    phrase = boot_command(text)
    if images or decision.explicit or (decision.direct and not phrase):
        return None
    words = len(str(text or "").split())
    sure = bool(answer) and answer.get("action") == "boot_pc" and \
        answer.get("action_confidence", 0) >= route.threshold("route.direct_threshold", 0.9)
    named = re.search(rf"\b(?:{_boot_nouns()})\b", str(text or ""), re.I)
    if not (phrase or (sure and words <= BOOT_WORDS and named)):
        return None
    decision.adjusted.append("direct boot of the desktop")
    return {}


async def confirm_boot(conv, origin, said=""):
    """Waits for the desktop to answer on the tailnet, then tells the owner in the app whether it came up."""
    from ... import deliver

    try:
        seconds = await asyncio.to_thread(boot.wait_up)
    finally:
        _booting.clear()
    line = boot.outcome_line(seconds)
    context.record(conv, said, "the desktop came up" if seconds is not None else "the desktop did not come up",
                   via="direct")
    try:
        await deliver.deliver(line, kind="report", origin=origin)
    except Exception:
        logger.exception("could not tell the owner how the boot went: %s", line)


async def run(text, order, event=None):
    """Boots the desktop from the hub with no model: nothing sent when it already answers or a wake is pending,
    else the packet and a check. The desk's lock does not apply: a desktop that is up gets nothing sent, and one
    that is off cannot be driven by anyone in the room."""
    state = "waking" if _booting else await asyncio.to_thread(boot.start)
    did, reply, ok = BOOT_REPLIES[state]
    if state == "sent":
        _booting.append(time.time())
    return Done(did=did, reply=reply, model="boot", ok=ok, after=confirm_boot if state == "sent" else None)


QUICK = Quick(
    kind="boot",
    about="booting his PC",
    topic="booting his PC",
    actions={"boot_pc": "boot, wake, start or turn on his PC or desktop computer, also by its name"},
    picks=picks,
    run=run,
    first=True,
    shown="'boot my PC', 'tænd min computer', or jev boot_pc   # wake-on-LAN from the Pi, then tailnet pings",
    order=20,
)
