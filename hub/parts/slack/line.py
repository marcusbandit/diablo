"""His line to Slack: socket mode, which the hub opens itself. A message to the bot, a mention in a channel, a tap on a button
and the /diablo command come in over it."""

import asyncio
import json
import logging
from pathlib import Path

from ... import chatapps
from ..chats import keeping, keys, talk
from . import wire
from .words import PROBLEMS

logger = logging.getLogger(__name__)

SAID = (None, "file_share", "thread_broadcast")
now = {"token": "", "me": "", "team": ""}


class Slack(talk.Talk):
    app, name = "slack", "Slack"
    limit = 11000
    buttons = True

    def __init__(self, chat, thread=None, shared=False):
        super().__init__(chat, shared)
        self.thread = thread

    def _where(self):
        return {"channel": self.chat, **({"thread_ts": self.thread} if self.thread else {})}

    async def post(self, text):
        return (await wire.call(now["token"], "chat.postMessage", **self._where(), markdown_text=tame(text), unfurl_links=False, unfurl_media=False))["ts"]

    async def card(self, question):
        return (await wire.call(now["token"], "chat.postMessage", **self._where(), text=tame(question.get("question")), blocks=blocks(question)))["ts"]

    async def recard(self, question, message):
        await wire.call(now["token"], "chat.update", channel=self.chat, ts=message, text=tame(question.get("question")), blocks=blocks(question))

    async def code(self, text):
        block = {"type": "rich_text", "elements": [{"type": "rich_text_preformatted", "elements": [{"type": "text", "text": text}]}]}
        await wire.call(now["token"], "chat.postMessage", **self._where(), text=tame(text)[:self.limit], blocks=[block])

    async def picture(self, path, name, media_type, caption):
        await self.file(path, name, media_type, caption)

    async def file(self, path, name, media_type, caption):
        data = await asyncio.to_thread(Path(path).read_bytes)
        return await wire.upload(now["token"], self.chat, name, data, tame(caption), self.thread)

    async def called(self, sender):
        try:
            return str(((await wire.form(now["token"], "users.info", user=sender)).get("user") or {}).get("real_name") or sender)
        except wire.Problem:
            return sender

    async def speak(self, audio):
        await wire.upload(now["token"], self.chat, "reply.ogg", audio, thread=self.thread)


def tame(text):
    """The text with no call to everyone in it, whatever he quotes."""
    return str(text or "").replace("<!", "< !")


def blocks(question):
    """The card: its words as they are, with no markup read in them, and a button for each option while it waits."""
    elements = []
    for kind, text in talk.card_lines(question, buttons=True):
        if kind == "quote":
            elements.append({"type": "rich_text_quote", "elements": [{"type": "text", "text": text}]})
            continue
        if not elements or elements[-1]["type"] != "rich_text_section":
            elements.append({"type": "rich_text_section", "elements": []})
        elements[-1]["elements"].append({"type": "text", "text": text + "\n", **({"style": {"bold": True}} if kind == "title" else {})})
    drawn = [{"type": "rich_text", "elements": elements}]
    pressed = talk.buttons_of(question)
    if pressed:
        drawn.append({"type": "actions", "elements": [
            {"type": "button", "action_id": f"a{index}", "value": data, "text": {"type": "plain_text", "text": label[:75], "emoji": False}}
            for index, (label, data) in enumerate(pressed)]})
    return drawn


def own(place):
    return Slack(place) if now["token"] else None


def configured():
    held = keys.of("slack", wire.ADDRESS)
    tokens = held.get("app_token"), held.get("bot_token")
    if not all(tokens):
        now.update(token="", me="", team="")
        return None
    return tokens


async def run():
    await keeping.keep("slack", "Slack", configured, session)


async def session(tokens):
    """One line from its start to its end. Slack ends each after some hours, and the next one is opened at once."""
    from websockets.asyncio.client import connect

    app_token, bot_token = tokens
    talk.here()
    try:
        known = await wire.who(bot_token)
        url = await wire.socket(app_token)
    except wire.Problem as problem:
        if problem.error in wire.DEAD:
            raise chatapps.Refused(PROBLEMS["revoked"])
        raise
    now.update(token=bot_token, me=known["user_id"], team=known.get("team_id") or "")
    async with connect(url, max_size=4 * 1024 * 1024, ping_interval=30, ping_timeout=30) as socket:
        async for raw in socket:
            frame = json.loads(raw)
            if frame.get("envelope_id"):
                await socket.send(json.dumps({"envelope_id": frame["envelope_id"]}))
            kind = frame.get("type")
            if kind == "hello":
                keeping.say("slack", "on", name=known.get("user") or "", link=door(app_token, now["team"]))
            elif kind == "disconnect":
                if frame.get("reason") == "link_disabled":
                    raise chatapps.Refused(PROBLEMS["socket"])
                return
            else:
                taken(kind, frame.get("payload") or {})


def door(app_token, team):
    """Where he writes to the bot."""
    app = wire.app_of(app_token)
    return f"https://slack.com/app_redirect?app={app}&team={team}" if app and team else ""


def taken(kind, payload):
    """What came in, handed on beside the line."""
    if kind == "events_api":
        line = read(payload.get("event") or {})
        if line is not None and not talk.twice("slack", (line.chat, line.id)):
            talk.later(arrived(line))
    elif kind == "interactive" and payload.get("type") == "block_actions":
        talk.later(tapped(payload))
    elif kind == "slash_commands":
        talk.later(ordered(payload))


def read(event):
    """The message as every chat app has it, or None for one that is nobody's line to him."""
    kind, sender = event.get("type"), str(event.get("user") or "")
    direct = kind == "message" and event.get("channel_type") == "im"
    if not (direct or kind == "app_mention") or event.get("bot_id") or not sender or sender == now["me"] or event.get("subtype") not in SAID:
        return None
    text = str(event.get("text") or "").replace(f"<@{now['me']}>", " ")
    for raw, sign in (("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&")):
        text = text.replace(raw, sign)
    ts, thread = str(event.get("ts") or ""), event.get("thread_ts")
    voice, pieces = None, []
    for file in event.get("files") or []:
        if not isinstance(file, dict) or file.get("is_external") or not file.get("url_private"):
            continue
        piece = talk.Piece(lambda url=file["url_private"], token=now["token"]: wire.fetch(token, url), str(file.get("name") or "file"),
                           str(file.get("mimetype") or ""), int(file.get("size") or 0))
        if file.get("subtype") == "slack_audio" and voice is None:
            voice = piece
        else:
            pieces.append(piece)
    replied = thread if thread and thread != ts else None
    return talk.Line(id=ts, sender=sender, chat=str(event.get("channel") or ""), text=text.strip(), pieces=tuple(pieces), voice=voice, shared=not direct,
                     said=chatapps.Said(id=ts, replies_to=replied))


async def arrived(line):
    replied = line.said.replies_to
    chat = Slack(line.chat, (replied or line.id) if line.shared else replied, line.shared)
    await talk.heard(chat, line)


async def tapped(payload):
    sender, place = str((payload.get("user") or {}).get("id") or ""), str((payload.get("channel") or {}).get("id") or "")
    action = next(iter(payload.get("actions") or []), {})
    if not place or not talk.his("slack", sender):
        return
    chat = Slack(place)

    async def toast(text):
        if text and text != chatapps.WORDS["taken"]:
            await chat.say(text)

    await chatapps.tap(chat, chatapps.Said(), action.get("value"), toast)


async def ordered(payload):
    if not talk.his("slack", payload.get("user_id")):
        return
    place = str(payload.get("channel_id") or "")
    said = await talk.command("/" + (str(payload.get("text") or "").strip() or "help"))
    chat = Slack(place, shared=True).alone()
    if chat is not None:
        await chat.say(said or await talk.command("/help"))
