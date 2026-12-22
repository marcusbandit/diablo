"""His line to Discord: the gateway, which the hub opens itself. A message to the bot, a mention in a server, a tap on a button and
a / command come in over it. The bot does not ask to read what a server says without its name (the message content intent)."""

import asyncio
import base64
import json
import logging
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from ... import chatapps
from ..chats import keeping, keys, talk
from . import wire
from .words import COMMANDS, PROBLEMS

logger = logging.getLogger(__name__)

SERVER_MESSAGES, DIRECT_MESSAGES = 1 << 9, 1 << 12
WORDS_OF_HIS = (0, 19)
DEAD = {4004, 4010, 4011, 4012, 4013, 4014}
LOST = {4007, 4009}
GO_ON = 4000
ROW, ROWS = 5, 5
SECONDS = 48000
AGAIN_S = (1, 5)
HELLO_S = 20
MARKUP = re.compile(r"(?<!\S)(https?://[\w./:?=&%#+,;@!$'-]+)(?!\S)|([\\*_~`|>#<\[\]()\-])")
"""What Discord would draw as something else. An address stays whole only when it stands alone and none of its signs could hide what is around it."""
now = {"token": "", "me": ""}


@dataclass
class Place:
    """Where the line was, so the next one goes on there and nothing said in between is lost."""

    token: str = ""
    session: str = ""
    address: str = ""
    seq: object = None


_place = Place()


class Discord(talk.Talk):
    app, name = "discord", "Discord"
    limit = 2000
    most = 4
    buttons = True

    def __init__(self, chat, shared=False, under=None, by=""):
        super().__init__(chat, shared)
        self.under = under
        self.by = by

    def older(self, one, other):
        return int(one) < int(other)

    def _reply(self):
        under, self.under = self.under, None
        return {"message_reference": {"message_id": under, "fail_if_not_exists": False}} if under else {}

    def literal(self, text):
        return MARKUP.sub(lambda found: found[1] or "\\" + found[2], text)

    async def post(self, text):
        return await wire.post(now["token"], self.chat, {"content": text, "flags": wire.NO_PREVIEWS, **self._reply()})

    async def card(self, question):
        *first, last = self._card(question)
        for piece in first:
            await self.post(piece)
        return await wire.post(now["token"], self.chat, {"content": last, "components": rows(question), "flags": wire.NO_PREVIEWS})

    async def recard(self, question, message):
        await wire.change(now["token"], self.chat, message, {"content": self._card(question)[-1], "components": rows(question), "flags": wire.NO_PREVIEWS})

    def _card(self, question):
        return list(talk.pieces(talk.card_text(question, True, self.literal), self.limit))

    async def picture(self, path, name, media_type, caption):
        await self.file(path, name, media_type, caption)

    async def file(self, path, name, media_type, caption):
        data = await asyncio.to_thread(Path(path).read_bytes)
        body = {"content": caption[:self.limit], "attachments": [{"id": 0, "filename": Path(name).name}], **self._reply()}
        return await wire.post(now["token"], self.chat, body, (Path(name).name, data, media_type or "application/octet-stream"))

    async def called(self, sender):
        return self.by or sender

    async def typing(self):
        await wire.typing(now["token"], self.chat)

    async def speak(self, audio):
        note = {"id": 0, "filename": "voice-message.ogg", "duration_secs": lasts(audio), "waveform": shape(audio)}
        await wire.post(now["token"], self.chat, {"flags": wire.VOICE, "attachments": [note]}, ("voice-message.ogg", audio, "audio/ogg"))


def pages(audio):
    """(the samples up to its end, its size) of each page of an Ogg file."""
    at = audio.find(b"OggS")
    while at >= 0:
        after = audio.find(b"OggS", at + 4)
        yield int.from_bytes(audio[at + 6:at + 14], "little", signed=True), (after if after >= 0 else len(audio)) - at
        at = after


def lasts(audio):
    """How many seconds the voice note is."""
    return round(max((samples for samples, _ in pages(audio)), default=0) / SECONDS, 2) or 1.0


def shape(audio):
    """The bars Discord draws for the note: how full each page is, which follows how much is said in it."""
    sizes = [size for samples, size in pages(audio) if samples > 0][:256] or [1]
    return base64.b64encode(bytes(max(8, 255 * size // max(sizes)) for size in sizes)).decode()


def rows(question):
    """A button for each option while the question waits, five to a row."""
    pressed = [{"type": 2, "style": 2, "label": label[:80], "custom_id": data} for label, data in talk.buttons_of(question)][:ROW * ROWS]
    return [{"type": 1, "components": pressed[at:at + ROW]} for at in range(0, len(pressed), ROW)]


def own(place):
    return Discord(place) if now["token"] else None


def configured():
    token = keys.of("discord", wire.ADDRESS).get("bot_token")
    if not token:
        now.update(token="", me="")
    return token or None


async def run():
    await keeping.keep("discord", "Discord", configured, session)


async def session(token):
    """One line from its start to its end. The next one goes on where it stopped."""
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, InvalidHandshake

    talk.here()
    if _place.token != token:
        forget(token)
    try:
        known = await wire.who(token)
        address = _place.address or await wire.gateway(token)
    except wire.Problem as problem:
        if problem.status == 401:
            raise chatapps.Refused(PROBLEMS["revoked"])
        raise
    now.update(token=token, me=str(known["id"]))
    try:
        async with connect(f"{address}/?v=10&encoding=json", max_size=8 * 1024 * 1024, ping_interval=None) as socket:
            try:
                await listen(socket, token, known)
            finally:
                await socket.close(GO_ON)
    except ConnectionClosed as closed:
        code = closed.rcvd.code if closed.rcvd else 0
        if code in LOST or code in DEAD:
            forget(token)
        if code in DEAD:
            raise chatapps.Refused(PROBLEMS["revoked"])
        raise
    except (OSError, TimeoutError, InvalidHandshake):
        _place.address = ""
        raise


def forget(token):
    global _place
    _place = Place(token=token)


async def listen(socket, token, known):
    hello = json.loads(await asyncio.wait_for(socket.recv(), HELLO_S))
    beats = Beats(socket, hello["d"]["heartbeat_interval"] / 1000)
    beating = asyncio.create_task(beats.run())
    try:
        await socket.send(json.dumps(opening(token)))
        async for raw in socket:
            frame = json.loads(raw)
            kind = frame.get("op")
            if kind == 0:
                _place.seq = frame.get("s")
                taken(frame.get("t"), frame.get("d") or {}, known)
            elif kind == 1:
                await beats.beat()
            elif kind == 11:
                beats.heard = True
            elif kind == 7:
                return
            elif kind == 9:
                if not frame.get("d"):
                    forget(token)
                await asyncio.sleep(random.uniform(*AGAIN_S))
                return
    finally:
        await keeping.ended(beating)


def opening(token):
    if _place.session:
        return {"op": 6, "d": {"token": token, "session_id": _place.session, "seq": _place.seq}}
    return {"op": 2, "d": {"token": token, "intents": SERVER_MESSAGES | DIRECT_MESSAGES, "properties": {"os": "linux", "browser": "hub", "device": "hub"}}}


@dataclass
class Beats:
    """The sign of life Discord wants every so often. One it does not answer means the line is dead, and the next is opened."""

    socket: object
    every: float
    heard: bool = field(default=True)

    async def run(self):
        await asyncio.sleep(self.every * random.random())
        while self.heard:
            self.heard = False
            await self.beat()
            await asyncio.sleep(self.every)
        await self.socket.close(GO_ON)

    async def beat(self):
        await self.socket.send(json.dumps({"op": 1, "d": _place.seq}))


def taken(kind, given, known):
    """What came in, handed on beside the line."""
    if kind == "READY":
        _place.session, _place.address = given["session_id"], given["resume_gateway_url"].rstrip("/")
    if kind in ("READY", "RESUMED"):
        keeping.say("discord", "on", name=known.get("username") or "", link=f"https://discord.com/users/{known['id']}")
    elif kind == "MESSAGE_CREATE":
        line = read(given)
        if line is not None and not talk.twice("discord", line.id):
            talk.later(talk.heard(Discord(line.chat, line.shared, line.id if line.shared else None, line.name), line))
    elif kind == "INTERACTION_CREATE":
        talk.later(tapped(given) if given.get("type") == 3 else ordered(given))


def called(user):
    return str(user.get("global_name") or user.get("username") or "")


def read(message):
    """The message as every chat app has it, or None for one that is nobody's line to him."""
    author = message.get("author") or {}
    sender, shared = str(author.get("id") or ""), bool(message.get("guild_id"))
    if not sender or sender == now["me"] or author.get("bot") or message.get("webhook_id") or message.get("type", 0) not in WORDS_OF_HIS:
        return None
    text = str(message.get("content") or "")
    named = [each for each in message.get("mentions") or [] if isinstance(each, dict)]
    for each in named:
        word = " " if str(each.get("id")) == now["me"] else f"@{called(each)}"
        text = text.replace(f"<@{each.get('id')}>", word).replace(f"<@!{each.get('id')}>", word)
    if shared and not any(str(each.get("id")) == now["me"] for each in named):
        return None
    found = [talk.Piece(lambda url=each["url"]: wire.fetch(url), str(each.get("filename") or "file"), str(each.get("content_type") or "").split(";")[0],
                        int(each.get("size") or 0)) for each in message.get("attachments") or [] if isinstance(each, dict) and each.get("url")]
    spoken = bool(int(message.get("flags") or 0) & wire.VOICE) and found
    replied = (message.get("message_reference") or {}).get("message_id") if message.get("type") == 19 else None
    return talk.Line(id=str(message["id"]), sender=sender, chat=str(message.get("channel_id") or ""), text=text.strip(), name=called(author),
                     pieces=() if spoken else tuple(found), voice=found[0] if spoken else None, shared=shared,
                     said=chatapps.Said(id=str(message["id"]), replies_to=str(replied) if replied else None,
                                        replied=str((message.get("referenced_message") or {}).get("content") or "")))


def presser(given):
    return str((given.get("user") or (given.get("member") or {}).get("user") or {}).get("id") or "")


async def tapped(given):
    """A tap on a button. His cards are only in his own chat, so one from a server is nobody's."""
    if given.get("guild_id") or not talk.his("discord", presser(given)):
        return
    chat = Discord(str(given.get("channel_id") or ""))
    await wire.receipt(given, 6)

    async def toast(text):
        if text and text != chatapps.WORDS["taken"]:
            await chat.say(text)

    await chatapps.tap(chat, chatapps.Said(), (given.get("data") or {}).get("custom_id"), toast)


async def ordered(given):
    """One of the / commands. Only he sees what it says."""
    name = (given.get("data") or {}).get("name")
    if given.get("type") != 2 or name not in COMMANDS or not talk.his("discord", presser(given)):
        return
    await wire.receipt(given, 5, flags=wire.ONLY_HIM)
    await wire.finish(given, next(talk.pieces(await talk.command(f"/{name}"), Discord.limit)))
