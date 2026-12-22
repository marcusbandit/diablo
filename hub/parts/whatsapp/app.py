"""WhatsApp as the page of the chat apps shows it, and how it is set up: the hub becomes one of the linked devices of a number of his.
WhatsApp's own way for programs is not used: it needs an address open to the internet and a business account, it costs money for
each reply, and its terms leave no room for an assistant such as this one."""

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
    left = await line.sign_out()
    keys.put("whatsapp", bridge.ADDRESS, {"number": values["number"], "linked": ""})
    return left


async def leave():
    from . import line

    left = await line.sign_out()
    keys.drop("whatsapp")
    return left


def chat(place):
    from . import line

    return line.own(place)


def pairs():
    from . import line

    return line.pairs()


def mode():
    return settings.get("delivery.whatsapp")


APP = chatapps.App(id="whatsapp", name="WhatsApp", can=CAN, costs=COSTS, steps=STEPS, scan=SCAN, pairs=pairs, connect=connect, leave=leave, chat=chat, mode=mode)


def shown():
    return APP
