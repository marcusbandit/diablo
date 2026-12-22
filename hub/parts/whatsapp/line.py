"""His line to WhatsApp: the bridge runs as a linked device, and what is written to it comes in here. On a spare number he writes
to that number and nobody else is answered. On his own number only his chat with himself is read. Groups are never read."""

import asyncio
import base64
import logging
import re
from pathlib import Path

import httpx

from ... import chatapps, personas
from ..chats import keeping, keys, marks, program, store, talk
from . import bridge
from .words import PROBLEMS

logger = logging.getLogger(__name__)

LINK_S = 300
SIGNS_IN_S = 60
OWN = "own"
PICTURES = {"image/jpeg": "image", "image/png": "image", "image/webp": "image"}
SENT = {"image": ("picture.jpg", "image/jpeg"), "video": ("video.mp4", "video/mp4"), "audio": ("voice.ogg", "audio/ogg"),
        "document": ("file", ""), "sticker": ("sticker.webp", "image/webp"), "video_note": ("video.mp4", "video/mp4")}
now = {"bridge": None, "me": "", "own": False}


class WhatsApp(talk.Talk):
    app, name = "whatsapp", "WhatsApp"
    limit = 4000
    bold = "*"

    def _signed(self, text):
        """In his chat with himself every line looks like his own, so each of these says whose it is."""
        return f"*{personas.name(personas.DIABLO)}*\n{text}" if now["own"] else text

    async def _send(self, kind, **sent):
        made = await now["bridge"].send(kind, self.chat, **sent)
        if made:
            talk.twice(self.app, made)
        return made

    async def post(self, text):
        return await self.plain(marks.starred(text))

    async def plain(self, text):
        return await self._send("message", message=self._signed(text))

    async def picture(self, path, name, media_type, caption):
        await self._file(PICTURES.get(media_type, "file"), path, name, media_type, caption)

    async def file(self, path, name, media_type, caption):
        await self._file("file", path, name, media_type, caption)

    async def _file(self, kind, path, name, media_type, caption):
        data = await asyncio.to_thread(Path(path).read_bytes)
        await self._send(kind, name=name, data=data, media_type=media_type, caption=self._signed(marks.starred(caption or "")).strip())

    async def typing(self):
        await now["bridge"].call("POST", "/send/chat-presence", json={"phone": self.chat, "action": "start"})

    async def speak(self, audio):
        await self._send("audio", name="voice.ogg", data=audio, media_type="audio/ogg", ptt="true")


def own(place):
    return WhatsApp(place) if now["bridge"] else None


def configured():
    held = keys.of("whatsapp", bridge.ADDRESS)
    if not held.get("number"):
        bridge.forget()
        return None
    return held["number"], held.get("linked") or ""


def pairs():
    """Whether a code says which account is his. On his own number that is known."""
    return keys.of("whatsapp", bridge.ADDRESS).get("number") != OWN


async def sign_out():
    """Takes the hub off the linked devices of the number, so it does not stay there. It is gone for good either way."""
    open_ = now["bridge"]
    if open_ is not None and now["me"]:
        try:
            await open_.call("POST", f"/devices/{bridge.DEVICE}/logout")
        except (bridge.Problem, httpx.HTTPError):
            logger.warning("WhatsApp did not hear that the hub signs out")


async def run():
    await keeping.keep("whatsapp", "WhatsApp", configured, session)


async def session(given):
    """The bridge from its start to its end. With nothing linked yet it first shows the code he scans."""
    number, linked = given
    talk.here()
    try:
        async with bridge.opened(fresh=not linked) as opened:
            me = await signed_in(opened) if linked else await link(opened, number)
            now.update(bridge=opened, me=me, own=number == OWN)
            try:
                digits = me.split("@")[0]
                keeping.say("whatsapp", "on", name=f"+{digits}", link=f"https://wa.me/{digits}")
                await listen(opened)
            finally:
                now.update(bridge=None, me="")
    except program.Full:
        raise keeping.Later(PROBLEMS["memory"])
    except program.Missing as error:
        logger.warning("the WhatsApp program is not here: %s", error)
        raise keeping.Later(PROBLEMS["program"])


def bare(jid):
    """An account without which of its devices it was."""
    return re.sub(r"[:.]\d+@", "@", str(jid or ""))


async def signed_in(opened):
    """Whose number it is, once the bridge is connected again."""
    try:
        async with asyncio.timeout(SIGNS_IN_S):
            while True:
                on, me = await opened.status()
                if on and me:
                    return bare(me)
                await waited(opened, 1)
    except TimeoutError:
        raise keeping.Later(PROBLEMS["away"])


async def link(opened, number):
    """Shows a QR code, and a fresh one each time it runs out, until he scanned one. Whose number it is then."""
    loop = asyncio.get_running_loop()
    ends = loop.time() + LINK_S
    while loop.time() < ends:
        picture, good_s = await opened.code()
        keeping.say("whatsapp", "starting", scan="data:image/png;base64," + base64.b64encode(picture).decode())
        event = await waited(opened, min(good_s, ends - loop.time()))
        if event == "device.paired" or (await opened.status())[1]:
            keeping.say("whatsapp", "starting")
            return await linked(opened, number)
    keys.drop("whatsapp")
    raise chatapps.Refused(PROBLEMS["late"])


async def linked(opened, number):
    me = await signed_in(opened)
    keys.put("whatsapp", bridge.ADDRESS, {"number": number, "linked": me})
    if number == OWN:
        store.bind("whatsapp", me, f"+{me.split('@')[0]}", me)
    return me


async def waited(opened, seconds):
    """The name of the next thing the bridge tells, or nothing when it is quiet for so long. What ends the line is raised."""
    try:
        event = await asyncio.wait_for(opened.events.get(), seconds)
    except TimeoutError:
        return ""
    return heard(event)


async def listen(opened):
    while heard(await opened.events.get()) != "device.disconnected":
        pass


def heard(event):
    """Hands a message on beside the line. The name of what it was; raises when the line is over."""
    kind, given = event.get("event"), event.get("payload") or {}
    if event is bridge.GONE:
        raise bridge.Problem(0, "it stopped")
    if kind == "device.logged_out":
        keys.drop("whatsapp")
        raise chatapps.Refused(PROBLEMS["out"])
    if kind == "device.temporary_ban":
        raise chatapps.Refused(PROBLEMS["banned"])
    if kind == "device.disconnected":
        return "" if given.get("auto_reconnect", True) else kind
    if kind == "message" and now["me"]:
        line = read(given)
        if line is not None and not talk.twice("whatsapp", line.id):
            talk.later(talk.heard(WhatsApp(line.chat), line))
    return str(kind or "")


def read(message):
    """The message as every chat app has it, or None for one that is nobody's line to him."""
    chat, sender, mine = bare(message.get("chat_id")), bare(message.get("from")), bool(message.get("is_from_me"))
    if not message.get("id") or not sender.endswith(("@s.whatsapp.net", "@lid")) or not chat.endswith(("@s.whatsapp.net", "@lid")):
        return None
    if mine != now["own"] or mine and chat not in (now["me"], sender):
        return None
    if mine:
        sender = now["me"]
    message_id = str(message["id"])
    found = [piece(kind, message[kind], message_id, sender) for kind in SENT if message.get(kind)]
    spoken = found[0] if found and message.get("audio") else None
    replied = str(message.get("replied_to_id") or "") or None
    return talk.Line(id=message_id, sender=sender, chat=sender, text=str(message.get("body") or "").strip(), name=str(message.get("from_name") or ""),
                     pieces=() if spoken else tuple(found), voice=spoken, said=chatapps.Said(id=message_id, replies_to=replied, replied=str(message.get("quoted_body") or "")))


def piece(kind, given, message_id, phone):
    name, media_type = SENT[kind]
    if isinstance(given, dict):
        name = Path(str(given.get("filename") or name)).name
    return talk.Piece(lambda: now["bridge"].fetch(message_id, phone), name, media_type)
