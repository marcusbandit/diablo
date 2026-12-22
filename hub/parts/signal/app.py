"""Signal as the page of the chat apps shows it, and how it is set up: the hub becomes one of the linked devices of a number of his."""

from ... import chatapps, settings
from ..chats import keys, program
from .words import CAN, CHOOSE, COSTS, NUMBERS, PROBLEMS, SCAN

STEPS = (chatapps.Step(do=CHOOSE, fields=(chatapps.Field("number", choices=NUMBERS),)),)


async def connect(values):
    from . import bridge, line

    try:
        program.fits(bridge.PROGRAM)
    except program.Full:
        raise chatapps.Refused(PROBLEMS["memory"])
    left = line.left()
    keys.put("signal", bridge.ADDRESS, {"number": values["number"], "linked": ""})
    return left


async def leave():
    from . import line

    left = line.left()
    keys.drop("signal")
    return left


def chat(place):
    from . import line

    return line.own(place)


def pairs():
    from . import line

    return line.pairs()


def mode():
    return settings.get("delivery.signal")


APP = chatapps.App(id="signal", name="Signal", can=CAN, costs=COSTS, steps=STEPS, scan=SCAN, pairs=pairs, connect=connect, leave=leave, chat=chat, mode=mode)


def shown():
    return APP
