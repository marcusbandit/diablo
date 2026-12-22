"""The workout card at his desk, run by voice with no model: "start the timer", "pause",
"resume", "stop", "start the countdown", "snooze this for five minutes", "remove this exercise".

Only while pushup's card or rest bubble is on screen (pushup/cardctl.py says so), so "pause"
still pauses the music the rest of the time. The words come from hub/parts/workout/cardwords.py, which the
hub's direct route shares.
"""

import importlib.util
from pathlib import Path

from hub import parts

CARDCTL = Path(__file__).resolve().parent.parent / "pushup" / "cardctl.py"
_ctl = []


def ctl():
    if not _ctl:
        spec = importlib.util.spec_from_file_location("pushup_cardctl", CARDCTL)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _ctl.append(module)
    return _ctl[0]


def card_up():
    try:
        return ctl().read_state() is not None
    except (OSError, ImportError):
        return False


def handle(text):
    """(words to say, the command's answer) when the line is a card command and a card is up, else None."""
    cardwords = parts.other("workout", "cardwords")
    found = cardwords and cardwords.command(text)
    if not found or not card_up():
        return None
    cmd, minutes = found
    answer = ctl().run(cmd, minutes)
    if answer.get("said") == "nothing_undo":
        return None
    return cardwords.spoken(answer), {"cmd": cmd, **answer}
