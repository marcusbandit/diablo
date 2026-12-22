"""His line to Signal: the bridge runs as a linked device, and what is written to it comes in here. On a spare number he writes to
that number and nobody else is answered. On his own number only Note to Self is read. Groups are never read."""

import asyncio
import base64
import logging
from pathlib import Path
from urllib.parse import quote

from ... import chatapps, personas
from ..chats import keeping, keys, marks, program, store, talk
from . import bridge
from .words import PROBLEMS

logger = logging.getLogger(__name__)

LINK_S = 300
OWN = "own"
now = {"bridge": None, "account": "", "me": "", "own": False}


class Signal(talk.Talk):
    app, name = "signal", "Signal"
    limit = 2000
    bold = ""

    def older(self, one, other):
        return int(one) < int(other)

    async def _send(self, text="", **more):
        """In Note to Self every line looks like his own, so each of these says whose it is."""
        to = {"recipient": [self.chat]}
        if now["own"]:
            name = personas.name(personas.DIABLO)
            to, text = {"noteToSelf": True}, f"{name}\n{text}".strip()
            more["textStyle"] = [f"0:{len(name)}:BOLD"]
        made = await now["bridge"].call("send", account=now["account"], message=text, **to, **more)
        return str((made or {}).get("timestamp") or "")

    async def post(self, text):
        return await self.plain(marks.bare(text))

    async def plain(self, text):
        return await self._send(text)

    async def picture(self, path, name, media_type, caption):
        await self.file(path, name, media_type, caption)

    async def file(self, path, name, media_type, caption):
        data = await asyncio.to_thread(Path(path).read_bytes)
        await self._send(marks.bare(caption or ""), attachments=[packed(data, name, media_type)])

    async def typing(self):
        if not now["own"]:
            await now["bridge"].call("sendTyping", account=now["account"], recipient=[self.chat])

    async def speak(self, audio):
        await self._send(attachments=[packed(audio, "voice.ogg", "audio/ogg")], voiceNote=True)


def packed(data, name, media_type):
    return f"data:{media_type or 'application/octet-stream'};filename={quote(bridge.file_name(name))};base64,{base64.b64encode(data).decode()}"


def own(place):
    return Signal(place) if now["bridge"] else None


def configured():
    held = keys.of("signal", bridge.ADDRESS)
    if not held.get("number"):
        bridge.forget()
        return None
    return held["number"], held.get("linked") or "", held.get("id") or ""


def pairs():
    """Whether a code says which account is his. On his own number that is known."""
    return keys.of("signal", bridge.ADDRESS).get("number") != OWN


async def run():
    await keeping.keep("signal", "Signal", configured, session)


async def session(given):
    """The bridge from its start to its end. With nothing linked yet it first shows the code he scans."""
    number, account, me = given
    talk.here()
    try:
        async with bridge.opened(fresh=not account) as opened:
            if account:
                await known(opened, account)
            else:
                account, me = await link(opened, number)
            now.update(bridge=opened, account=account, me=me, own=number == OWN)
            try:
                keeping.say("signal", "on", name=account, link="" if now["own"] else f"https://signal.me/#p/{account}")
                while True:
                    heard(await opened.events.get())
            finally:
                now.update(bridge=None, account="", me="")
    except program.Full:
        raise keeping.Later(PROBLEMS["memory"])
    except program.Missing as error:
        logger.warning("the Signal program is not here: %s", error)
        raise keeping.Later(PROBLEMS["program"])


async def known(opened, account):
    """Raises when the program could not open the account: he took the hub off his devices, or Signal is away."""
    if account in await opened.accounts():
        return
    while not opened.events.empty():
        heard(opened.events.get_nowait())
    raise keeping.Later(PROBLEMS["away"])


async def link(opened, number):
    """Shows a QR code, and a fresh one each time it runs out, until he scanned one. (his number, his id there) then."""
    loop = asyncio.get_running_loop()
    ends, failed = loop.time() + LINK_S, 0
    while (left := ends - loop.time()) > 0:
        try:
            code = str((await opened.call("startLink") or {}).get("deviceLinkUri") or "")
            keeping.say("signal", "starting", scan=code)
            made = await opened.call("finishLink", wait_s=left, deviceLinkUri=code, deviceName=personas.name(personas.DIABLO))
        except bridge.Problem as problem:
            if opened.process.returncode is not None or problem.code == "it stopped":
                raise
            failed += 1
            await asyncio.sleep(max(0, min(failed, 5, ends - loop.time())))
            continue
        keeping.say("signal", "starting")
        account, me = str(made["number"]), str(made["aci"])
        keys.put("signal", bridge.ADDRESS, {"number": number, "linked": account, "id": me})
        if number == OWN:
            store.bind("signal", me, account, me)
        return account, me
    keys.drop("signal")
    raise chatapps.Refused(PROBLEMS["late"])


def heard(event):
    """Hands a message on beside the line. Raises when the line is over."""
    if event is bridge.GONE:
        raise bridge.Problem("it stopped")
    if event is bridge.OUT:
        keys.drop("signal")
        raise chatapps.Refused(PROBLEMS["out"])
    given = event.get("params") or {}
    if event.get("method") != "receive" or not now["bridge"] or not isinstance(given.get("envelope"), dict):
        return
    line = read(given["envelope"])
    if line is None or not talk.his("signal", line.sender) and line.pieces + ((line.voice,) if line.voice else ()):
        now["bridge"].drop(attached(given["envelope"]))
    if line is not None and not talk.twice("signal", (line.sender, line.id)):
        talk.later(talk.heard(Signal(line.chat), line))


def message_of(envelope):
    """What was written: to this number, or by himself to himself. The second also says whose it was."""
    sent = (envelope.get("syncMessage") or {}).get("sentMessage")
    return (sent, True) if isinstance(sent, dict) else (envelope.get("dataMessage"), False)


def attached(envelope):
    message = message_of(envelope)[0] or {}
    return [str(each["id"]) for each in message.get("attachments") or [] if isinstance(each, dict) and each.get("id")]


def read(envelope):
    """The message as every chat app has it, or None for one that is nobody's line to him."""
    message, mine = message_of(envelope)
    sender = str(envelope.get("sourceUuid") or "")
    if not isinstance(message, dict) or not sender or message.get("groupInfo") or mine != now["own"]:
        return None
    if (sender != now["me"] or str(message.get("destinationUuid") or "") != now["me"]) if mine else sender == now["me"]:
        return None
    text, found = str(message.get("message") or "").strip(), [each for each in message.get("attachments") or [] if isinstance(each, dict) and each.get("id")]
    if not text and not found:
        return None
    pieces = [talk.Piece(lambda id=str(each["id"]): now["bridge"].fetch(id), bridge.file_name(each.get("filename") or each["id"]),
                         str(each.get("contentType") or "").split(";")[0], int(each.get("size") or 0)) for each in found]
    spoken = pieces[0] if found and found[0].get("isVoiceNote") else None
    message_id, replied = str(message.get("timestamp") or envelope.get("timestamp") or ""), message.get("quote") or {}
    return talk.Line(id=message_id, sender=sender, chat=sender, text=text, name=str(envelope.get("sourceName") or ""), pieces=() if spoken else tuple(pieces), voice=spoken,
                     said=chatapps.Said(id=message_id, replies_to=str(replied["id"]) if replied.get("id") else None, replied=str(replied.get("text") or "")))
