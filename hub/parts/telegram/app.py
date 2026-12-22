"""Telegram as the page of the chat apps shows it (hub/parts/chats). It is set up with `diablo setup`."""

from ... import chatapps
from . import copies


def state():
    from . import bot

    return chatapps.State("on" if bot._app is not None else "off")


def owned():
    from . import bot

    return bool(bot.owner())


APP = chatapps.App(id="telegram", name="Telegram", state=state, owned=owned, mode=copies.mode)


def shown():
    return APP
