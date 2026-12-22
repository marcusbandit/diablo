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
LOOKS_S = 300
LONG_TEXT = "text/x-signal-plain"
SAYS_S = 0.5
OWN = "own"
NOTE = "Note to Self"
UNTRUSTED = "UntrustedIdentityException"
now = {"bridge": None, "me": "", "own": False}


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
        made = await now["bridge"].call("send", account=now["me"], message=text, **to, **more)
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
            await now["bridge"].call("sendTyping", account=now["me"], recipient=[self.chat])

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
    return held["number"], held.get("linked") or ""


def pairs():
    """Whether a code says which account is his. On his own number that is known."""
    return keys.of("signal", bridge.ADDRESS).get("number") != OWN


async def run():
    await keeping.keep("signal", "Signal", configured, session)


def left():
    """What he still has to do himself when the hub leaves: a linked device cannot take itself off the list."""
    return PROBLEMS["stays"] if keys.of("signal", bridge.ADDRESS).get("linked") else ""


async def session(given):
    """The bridge from its start to its end. With nothing linked yet it first shows the code he scans. An account goes by its id,
    which stays the same when its number changes."""
    number, account = given
    talk.here()
    try:
        async with bridge.opened(fresh=not account) as opened:
            if account:
                phone = await known(opened, account)
            else:
                account, phone = await link(opened, number)
            now.update(bridge=opened, me=account, own=number == OWN)
            try:
                keeping.say("signal", "on", name=phone, link=f"https://signal.me/#p/{phone}" if phone and not now["own"] else "")
                await listen(opened, account)
            finally:
                now.update(bridge=None, me="")
    except chatapps.Refused:
        bridge.clear()
        raise
    except program.Full:
        raise keeping.Later(PROBLEMS["memory"])
    except program.Missing as error:
        logger.warning("the Signal program is not here: %s", error)
        raise keeping.Later(PROBLEMS["program"])


async def known(opened, account):
    """The number of the account. Raises when the program could not open it: he took the hub off his devices, or Signal is away."""
    accounts = await opened.accounts()
    if account in accounts:
        return accounts[account]
    await asyncio.sleep(SAYS_S)
    if not opened.out:
        raise keeping.Later(PROBLEMS["away"])
    keys.drop("signal")
    raise chatapps.Refused(PROBLEMS["out"])


async def listen(opened, account):
    """Hands on what comes in. Now and then, and after a complaint, it looks whether the program still has the account: when he takes
    the hub off his devices the program goes on without it. The next start then says why."""
    while True:
        try:
            event = await asyncio.wait_for(opened.events.get(), LOOKS_S)
        except TimeoutError:
            event = bridge.LOOK
        if event is bridge.LOOK:
            if account not in await opened.accounts():
                raise bridge.Problem("the account is gone")
        else:
            heard(event)
        opened.sweep()


async def link(opened, number):
    """Shows a QR code, and a fresh one each time it runs out, until he scanned one. (the id of his account, its number) then."""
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
        account, phone = str(made["aci"]), str(made.get("number") or "")
        keys.put("signal", bridge.ADDRESS, {"number": number, "linked": account})
        if number == OWN:
            store.bind("signal", account, phone or NOTE, account)
        return account, phone
    keys.drop("signal")
    raise chatapps.Refused(PROBLEMS["late"])


def heard(event):
    """Hands a message on beside the line. Raises when the line is over."""
    if event is bridge.GONE:
        raise bridge.Problem("it stopped")
    given = event.get("params") or {}
    envelope = given.get("envelope")
    if event.get("method") != "receive" or not now["bridge"] or not isinstance(envelope, dict):
        return
    if (given.get("exception") or {}).get("type") == UNTRUSTED and talk.his("signal", envelope.get("sourceUuid")):
        keeping.say("signal", "problem", PROBLEMS["changed"])
    line = read(envelope)
    wanted = [str(each["id"]) for each in files_of(message_of(envelope)[0])] if line is not None and talk.his("signal", line.sender) else []
    now["bridge"].drop([each for each in attached(envelope) if each not in wanted])
    if line is not None and not talk.twice("signal", (line.sender, line.id)):
        talk.later(talk.heard(Signal(line.chat), line))


def message_of(envelope):
    """What was written: to this number, or by himself to himself. The second also says whose it was."""
    sent = (envelope.get("syncMessage") or {}).get("sentMessage")
    return (sent, True) if isinstance(sent, dict) else (envelope.get("dataMessage"), False)


def attached(given):
    """The name of every file that came with it: also the picture of a link, of a quote and of a contact, and those of an edit."""
    if isinstance(given, list):
        return [name for each in given for name in attached(each)]
    if not isinstance(given, dict):
        return []
    return [*([str(given["id"])] if given.get("id") and "contentType" in given else []), *attached(list(given.values()))]


def files_of(message):
    """What he attached. A long text comes whole and once more as a file, which is not one of his."""
    return [each for each in message.get("attachments") or [] if isinstance(each, dict) and each.get("id") and each.get("contentType") != LONG_TEXT]


def read(envelope):
    """The message as every chat app has it, or None for one that is nobody's line to him."""
    message, mine = message_of(envelope)
    sender = str(envelope.get("sourceUuid") or "")
    if not isinstance(message, dict) or not sender or message.get("groupInfo") or mine != now["own"]:
        return None
    if (sender != now["me"] or str(message.get("destinationUuid") or "") != now["me"]) if mine else sender == now["me"]:
        return None
    text, found = str(message.get("message") or "").strip(), files_of(message)
    if not text and not found:
        return None
    pieces = [talk.Piece(lambda id=str(each["id"]): now["bridge"].fetch(id), bridge.file_name(each.get("filename") or each["id"]),
                         str(each.get("contentType") or "").split(";")[0], int(each.get("size") or 0)) for each in found]
    spoken = pieces[0] if found and found[0].get("isVoiceNote") else None
    message_id, replied = str(message.get("timestamp") or envelope.get("timestamp") or ""), message.get("quote") or {}
    return talk.Line(id=message_id, sender=sender, chat=sender, text=text, name=str(envelope.get("sourceName") or ""), pieces=() if spoken else tuple(pieces), voice=spoken,
                     said=chatapps.Said(id=message_id, replies_to=str(replied["id"]) if replied.get("id") else None, replied=str(replied.get("text") or "")))
