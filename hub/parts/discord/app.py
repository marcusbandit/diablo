"""Discord as the page of the chat apps shows it, and how it is set up: a bot of his own, never his own account. The bot opens
its line to Discord from here, so nothing of this hub is open to the outside."""

from ... import chatapps, settings
from ..chats import keys
from .words import CAN, COMMANDS, COSTS, PROBLEMS, STEPS

PORTAL = "https://discord.com/developers/applications"
MAY = 1 << 10 | 1 << 11 | 1 << 14 | 1 << 15 | 1 << 16 | 1 << 38 | 1 << 46
"""See a channel, write in it, embed links, attach files, read back what was said, write in threads and send voice notes."""


def invite(app_id):
    return f"https://discord.com/oauth2/authorize?client_id={app_id}&scope=bot+applications.commands&permissions={MAY}"


def steps(app_id=""):
    made, asked = STEPS
    return (
        chatapps.Step(do=made["do"], link=PORTAL, fields=(chatapps.Field("bot_token", made["label"]),)),
        chatapps.Step(do=asked["do"], link=invite(app_id) if app_id else PORTAL),
    )


async def look(token):
    """What is known of the bot this token is for, or Refused with why it cannot be used."""
    from . import wire

    if not token.isascii():
        raise chatapps.Refused(PROBLEMS["token"])
    try:
        known = await wire.who(token)
        if not known.get("bot"):
            raise chatapps.Refused(PROBLEMS["person"])
        return {**known, "app": await wire.application(token)}
    except wire.Problem as problem:
        raise chatapps.Refused(PROBLEMS["token" if problem.status == 401 else "away"])
    except wire.Away:
        raise chatapps.Refused(PROBLEMS["away"])


async def check(values):
    return steps((await look(values["bot_token"]))["app"])


async def connect(values):
    from . import wire

    token = values["bot_token"]
    known = await look(token)
    try:
        await wire.offer(token, known["app"], COMMANDS)
    except (wire.Problem, wire.Away):
        raise chatapps.Refused(PROBLEMS["away"])
    keys.put("discord", wire.ADDRESS, {"bot_token": token})


async def leave():
    keys.drop("discord")


def chat(place):
    from . import line

    return line.own(place)


def mode():
    return settings.get("delivery.discord")


APP = chatapps.App(id="discord", name="Discord", can=CAN, costs=COSTS, steps=steps, check=check, connect=connect, leave=leave, chat=chat, mode=mode)


def shown():
    return APP
