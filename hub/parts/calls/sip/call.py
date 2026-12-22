"""One call as the two sides agree on it: from the first INVITE to the BYE (RFC 3261), and the clock that ends it when one side is gone (RFC 4028).
Its sound is media.py's."""

import asyncio
import contextlib
import logging
import random
import re
import secrets
from dataclasses import dataclass, field, replace

from .account import Problem
from .sdp import Ours, Unfit, read
from .wire import ALLOW, NAME, Gone, Message, Signer, Silent, Wire, decline, later, params, reply, uri

logger = logging.getLogger(__name__)

LEAP = 1000
"""How far let_go() jumps ahead of the last number that was kept, so it is higher than any that came after it."""
SDP = ("Content-Type", "application/sdp")
CAN = (("Allow", ALLOW), ("Supported", "timer"))
KNOWN = {"D19": "money", "D5": "refused", "D56": "refused", "D18": "refused", "D35": "refused"}
"""What Telnyx writes behind some of its answers, where the number of the answer alone says something else."""
MONEY = re.compile(r"balance|insufficient|\bfunds?\b|\bcredit\b|prepaid|payment|billing|top.?up")
STATUSES = {401: "password", 402: "money", 403: "refused", 404: "unknown_number", 407: "password", 408: "no_answer", 410: "unknown_number", 480: "no_answer",
            484: "unknown_number", 486: "busy", 487: "no_answer", 600: "busy", 603: "refused", 604: "unknown_number", 607: "refused", 608: "refused"}
CAUSES = {1: "unknown_number", 17: "busy", 18: "no_answer", 19: "no_answer", 21: "refused", 22: "unknown_number", 28: "unknown_number"}
VAGUE = {480, 487, 603}
"""Answers behind which the phone network's own cause (Q.850) says it better, as it does for any of 500 and up."""


def why(answer):
    """What a no means, one of account.CODES."""
    said = " ".join([answer.reason, *answer.every("reason"), *answer.every("warning")])
    code = next((KNOWN[word] for word in re.findall(r"\bD\d+\b", said) if word in KNOWN), None)
    if code or answer.status == 402:
        return code or "money"
    if MONEY.search(said.lower()):
        return "money"
    cause = re.search(r"q\.850\s*;.*?cause\s*=\s*(\d+)", said.lower())
    if cause and (answer.status in VAGUE or 500 <= answer.status < 600) and int(cause[1]) in CAUSES:
        return CAUSES[int(cause[1])]
    return STATUSES.get(answer.status, "failed")


def tell(hear, told):
    """What somebody outside does with the news never breaks the call."""
    if hear is None:
        return
    try:
        hear(told)
    except Exception as error:
        logger.error("call: who was told of it failed with %s", type(error).__name__)


@dataclass
class Dialog:
    """What makes the two sides mean the same call (RFC 3261, 12)."""

    me: str = field(repr=False)
    them: str = field(repr=False)
    target: str = field(repr=False)
    id: str = field(default_factory=lambda: secrets.token_hex(16), repr=False)
    number: int = field(default_factory=lambda: secrets.randbelow(10000) + 1)
    route: tuple = field(default=(), repr=False)
    theirs: int = -1

    def make(self, wire, method, headers=(), body=b"", number=None):
        """A request of ours in it, under the next number."""
        if number is None:
            self.number += 1
        address, route = self.target, self.route
        if route and "lr" not in params(f"<>;{uri(route[0]).partition(';')[2]}"):
            address, route = uri(route[0]) or self.target, (*route[1:], f"<{self.target}>")
        return Message(f"{method} {address} SIP/2.0", [
            ("Via", wire.via()), ("Max-Forwards", "70"), *(("Route", each) for each in route), ("From", self.me), ("To", self.them), ("Call-ID", self.id),
            ("CSeq", f"{number or self.number} {method}"), *headers, ("User-Agent", NAME)], body)

    def answered(self, message):
        """The same call once they said yes."""
        return replace(self, them=message.get("to"), route=tuple(reversed(message.pieces("record-route"))),
                       target=uri(message.get("contact")) or self.target)

    def fits(self, message):
        return (message.get("call-id") == self.id and message.tag("to") == params(self.me).get("tag") and message.tag("from") == params(self.them).get("tag", ""))

    def kept(self):
        return {"call_id": self.id, "from": self.me, "to": self.them, "cseq": self.number, "route": list(self.route), "target": self.target}

    @classmethod
    def of(cls, kept):
        return cls(str(kept["from"]), str(kept["to"]), str(kept["target"]), str(kept["call_id"]), int(kept["cseq"]) + LEAP, tuple(map(str, kept.get("route") or ())))


async def signed(wire, signer, dialog, method, headers=(), body=b"", wait=None):
    """Sends a request, with the password when it is asked for, and gives its last answer. Raises Problem when the password is wrong."""
    tried = set()
    for _ in range(5):
        message = dialog.make(wire, method, headers, body)
        message.headers += signer.headers(method, message.uri)
        if method == "INVITE":
            invite = wire.invite(message)
            answer = await asyncio.shield(invite.last)
            if answer.status < 300:
                invite.ack = acknowledge(wire, dialog, invite)
                wire.send(invite.ack)
        else:
            answer = await wire.ask(message, wait)
        if answer.status not in (401, 407):
            signer.passed = signer.passed or bool(tried)
            return answer
        signer.take(answer, tried)
    raise Problem("failed")


def acknowledge(wire, dialog, invite):
    """The ACK of a yes: a request of its own, under the number of the INVITE and with its password (RFC 3261, 13.2.2.4)."""
    said = [(name, value) for name, value in invite.message.headers if name in ("Authorization", "Proxy-Authorization")]
    return dialog.make(wire, "ACK", said, number=invite.message.number)


class Call:
    """A call the hub places. `on_sound` gets what they agreed to about the sound, on the answer and whenever it changes, and `on_over` why it ended,
    once, by a word of Line.ENDS."""

    def __init__(self, account, times, port, on_state=None, on_kept=None):
        self.account = account
        self.times = times
        self.on_state = on_state
        self.on_kept = on_kept
        self.on_sound = None
        self.on_over = None
        self.wire = Wire(account, times, self._asked, self._dropped)
        self.signer = Signer(account)
        self.ours = Ours(port, account.srtp)
        self.dialog = None
        self.invite = None
        self.before = None
        self.early = b""
        self.sound = None
        self.state = ""
        self.over = ""
        self.session = times.session
        self.least = times.session
        self.we_refresh = True
        self.updates = False
        self.inviting = False
        self.unheard = None
        self.news = asyncio.Event()
        self.busy = asyncio.Lock()
        self.beside = set()
        self.closing = None

    def _say(self, state):
        if state != self.state:
            self.state = state
            logger.info("call: %s", state)
            tell(self.on_state, state)

    def _timer(self):
        return [("Session-Expires", f"{self.session};refresher=uac"), ("Min-SE", str(self.least))]

    async def place(self, number):
        """Rings the number and gives what they agreed to about the sound once somebody answered. Raises Problem when nobody did. When it is
        cancelled it stops the ringing first, for at most as long as a goodbye may take, and goes on with that beside it."""
        try:
            return await self._place(number)
        except BaseException as error:
            if self.dialog is None:
                parting = later(self._give_up())
            else:
                error.answered = True
                self.finish("he")
                parting = self.closing
            if isinstance(error, asyncio.CancelledError):
                await asyncio.wait({parting}, timeout=self.times.bye)
            raise

    async def _place(self, number):
        realm, caller = self.account.realm, self.account.caller or self.account.user
        self.before = Dialog(f"<sip:{caller}@{realm}>;tag={secrets.token_hex(8)}", f"<sip:{number}@{realm}>", f"sip:{number}@{realm}")
        await self.wire.open()
        self._say("trying")
        ends, tried = asyncio.get_running_loop().time() + self.times.ring, set()
        for _ in range(8):
            host = self.wire.here[0]
            message = self.before.make(self.wire, "INVITE", [("Contact", self.wire.contact()), *CAN, *self._timer(), SDP], self.ours.offer(host))
            message.headers += self.signer.headers("INVITE", message.uri)
            try:
                self.invite = self.wire.invite(message, self._early, self._another)
                async with asyncio.timeout_at(ends):
                    answer = await asyncio.shield(self.invite.last)
            except TimeoutError:
                raise Problem("no_answer") from None
            except (Gone, Silent):
                raise Problem("away") from None
            if answer.status in (401, 407):
                self.signer.take(answer, tried)
            elif answer.status == 422:
                self._longer(answer)
            elif answer.status == 488 and host != self.wire.here[0]:
                logger.info("call: once more, from the address they see")
            elif answer.status >= 300:
                logger.info("call: they said no with %s", answer.status)
                raise Problem(why(answer), answer.status)
            else:
                return self._answered(answer)
        raise Problem("failed")

    def _early(self, answer):
        self.early = answer.sdp() or self.early
        if answer.status in (180, 183):
            self._say("ringing")

    def _longer(self, answer):
        said = re.match(r"\s*(\d{1,6})", answer.get("min-se"))
        self.least = max(self.least, int(said[1]) if said else 2 * self.least)
        self.session = max(self.session, self.least)

    def _settle(self):
        """The call exists from the moment their yes is here, even when what waits for it has not run yet."""
        last = self.invite.last if self.invite is not None else None
        if self.dialog is None and last is not None and last.done() and not last.exception() and last.result().status < 300:
            answer = last.result()
            self.dialog = self.before.answered(answer)
            self.updates = "UPDATE" in answer.get("allow").upper()
            self._keep()
            self.invite.ack = acknowledge(self.wire, self.dialog, self.invite)
            with contextlib.suppress(Gone):
                self.wire.send(self.invite.ack)

    def _answered(self, answer):
        self._settle()
        self._timed(answer)
        if not answer.get("session-expires"):
            logger.info("call: they do not end it by themselves when the hub goes down")
        try:
            sound = read(answer.sdp() or self.early, self.account.srtp, self.ours.tags)
        except Unfit:
            logger.warning("call: they answered with sound that does not fit%s", ", or without a lock on it" if self.account.srtp else "")
            self.finish("he")
            raise Problem("refused" if self.account.srtp else "failed") from None
        self.sound = self.sound or sound
        self._say("answered")
        self._beside(self._tend())
        return self.sound

    def _sounds(self, sound):
        self.sound = sound
        tell(self.on_sound, sound)

    def _timed(self, answer):
        """Who refreshes the call, and how often. When they say nothing about it we still do: it shows us that they are there."""
        said = answer.get("session-expires")
        found = re.match(r"\s*(\d{1,6})", said)
        self.we_refresh = params(said).get("refresher") != "uas"
        if found and int(found[1]):
            self.session = int(found[1])
        self.news.set()

    def _keep(self):
        tell(self.on_kept, self.dialog.kept())

    def _another(self, answer):
        """A second phone said yes as well. It is thanked and put down."""
        dialog = self.before.answered(answer)

        async def part():
            with contextlib.suppress(Gone, Silent, Problem):
                self.wire.send(acknowledge(self.wire, dialog, self.invite))
                await signed(self.wire, Signer(self.account), dialog, "BYE", wait=self.times.connect)

        later(part())

    async def _give_up(self):
        """Nobody waits for the answer any more, so it stops ringing. When their yes crosses that, the call is ended again."""
        invite = self.invite
        try:
            if invite is not None and not (invite.last.done() and not invite.last.exception()):
                async with asyncio.timeout(self.times.most):
                    if not invite.last.done():
                        waits = asyncio.ensure_future(invite.rang.wait())
                        await asyncio.wait({waits, invite.last}, return_when=asyncio.FIRST_COMPLETED)
                        waits.cancel()
                    if invite.rang.is_set() and (not invite.last.done() or invite.last.exception()):
                        await self.wire.open()
                        with contextlib.suppress(Gone, Silent):
                            await self.wire.ask(invite.follow("CANCEL"))
                    await asyncio.wait({invite.last})
            self._settle()
            if self.dialog is not None:
                await self.bye()
        except (TimeoutError, Problem, Gone):
            pass
        finally:
            if not self.over:
                self.over = "he"
                self.wire.close()

    def _beside(self, work):
        task = later(work)
        self.beside.add(task)
        task.add_done_callback(self.beside.discard)
        return task

    def finish(self, reason):
        """Ends the call, once. The BYE goes out beside it, unless it was theirs."""
        if self.over:
            return
        self.over = reason
        logger.info("call: over, %s", reason)
        for task in list(self.beside):
            task.cancel()
        tell(self.on_over, reason)
        if reason == "they":
            tell(self.on_kept, None)
            self.closing = later(self._linger())
        else:
            self.closing = later(self._part())

    async def _linger(self):
        """On UDP our answer to their BYE may get lost, and then they ask again."""
        await asyncio.sleep(0 if self.wire.safe else min(1, 4 * self.times.t1))
        self.wire.close()

    async def _part(self):
        try:
            await self.bye()
        finally:
            self.wire.close()

    async def bye(self):
        """Says goodbye, and whether the call is known to be over. Only then is it told so."""
        for _ in range(2):
            try:
                async with asyncio.timeout(self.times.again):
                    await self.wire.open()
                answer = await signed(self.wire, self.signer, self.dialog, "BYE")
            except Gone:
                continue
            except (Silent, Problem, TimeoutError):
                break
            if answer.status < 300 or answer.status == 481:
                tell(self.on_kept, None)
                return True
            break
        logger.warning("call: they never said that it is over")
        return False

    def _dropped(self):
        if self.dialog is not None and not self.over:
            self._beside(self._return())

    async def _return(self):
        """The connection broke in the middle of a call. The sound goes another way and is still there, so a new one is opened, and they are told of it."""
        before = self.wire.here[0]
        try:
            async with asyncio.timeout(self.times.again):
                while True:
                    try:
                        await self.wire.open()
                        break
                    except Problem:
                        await asyncio.sleep(self.times.again / 10)
        except TimeoutError:
            return self.finish("lost")
        logger.info("call: the connection is back")
        with contextlib.suppress(Gone):
            if self.invite.key in self.wire.waiting:
                self.wire.send(self.invite.ack)
            told = self.wire.here
            going = await self._refresh()
            if going and self.wire.here != told:
                going = await self._refresh(moved=self.wire.here[0] != before)
            if not going:
                self.finish("lost")

    async def _tend(self):
        """Keeps the call alive on both sides. When the hub dies nobody does this, and the other side ends the call by itself."""
        while not self.over:
            self.news.clear()
            pause = self.session / 2 if self.we_refresh else self.session - min(32, self.session / 3)
            try:
                async with asyncio.timeout(pause):
                    await self.news.wait()
                continue
            except TimeoutError:
                pass
            with contextlib.suppress(Gone):
                if not self.we_refresh or not await self._refresh():
                    return self.finish("lost")

    async def _refresh(self, moved=False):
        """Says that we are still here, and `moved` where our sound comes from now. False when they do not know the call any more."""
        async with self.busy:
            for _ in range(5):
                method = "UPDATE" if self.updates else "INVITE"
                body = self.ours.again(self.wire.here[0]) if moved or method == "INVITE" else b""
                headers = [("Contact", self.wire.contact()), *CAN, *self._timer(), *([SDP] if body else [])]
                if method == "INVITE" and self.unheard is not None:
                    await asyncio.sleep(self.times.t1)
                    continue
                self.inviting = bool(body)
                try:
                    answer = await signed(self.wire, self.signer, self.dialog, method, headers, body)
                except (Silent, Problem):
                    return False
                finally:
                    self.inviting = False
                self._keep()
                if answer.status < 300:
                    self.dialog.target = uri(answer.get("contact")) or self.dialog.target
                    self._timed(answer)
                    return not body or self._changed(answer.sdp())
                logger.info("call: they said no to going on with %s", answer.status)
                if answer.status in (408, 481):
                    return False
                if answer.status == 422:
                    self._longer(answer)
                elif answer.status == 491:
                    await asyncio.sleep(random.uniform(*self.times.glare))
                elif method == "UPDATE":
                    self.updates = False
                else:
                    break
            return True

    def _changed(self, body):
        """Takes up their answer to an offer of ours in the middle of a call. False when there is no sound in it any more."""
        try:
            self._sounds(read(body, self.account.srtp, self.ours.tags))
        except Unfit:
            return False
        return True

    def _asked(self, request):
        """The answer to a request of theirs."""
        self._settle()
        if self.dialog is None or not self.dialog.fits(request):
            return decline(request)
        if request.method == "ACK":
            return self._heard(request)
        if request.number < self.dialog.theirs:
            return reply(request, 500)
        self.dialog.theirs = request.number
        if request.method == "BYE":
            self.finish("they")
            return reply(request, 200)
        if self.over or request.method == "CANCEL":
            return reply(request, 481)
        wanted = [each for each in request.pieces("require") if each.lower() != "timer"]
        if wanted:
            return reply(request, 420, [("Unsupported", ", ".join(wanted))])
        if request.method == "OPTIONS":
            return reply(request, 200, CAN)
        if request.method in ("INVITE", "UPDATE"):
            return self._offered(request)
        return reply(request, 405, [("Allow", ALLOW)])

    def _offered(self, request):
        """They change the call: another address for the sound, a hold, or nothing but a sign that they are there."""
        body, host = request.sdp(), self.wire.here[0]
        if self.inviting and (body or request.method == "INVITE"):
            return reply(request, 491)
        if self.unheard is not None and (body or request.method == "INVITE"):
            return reply(request, 500, [("Retry-After", "1")])
        said = b""
        if body:
            try:
                theirs = read(body, self.account.srtp)
            except Unfit:
                return reply(request, 488)
            said = self.ours.answer(host, theirs)
            self._sounds(theirs)
        elif request.method == "INVITE":
            said = self.ours.offer(host)
        self.dialog.target = uri(request.get("contact")) or self.dialog.target
        self._keep()
        headers = [("Contact", self.wire.contact()), *CAN, *self._agreed(request), *([SDP] if said else [])]
        answer = reply(request, 200, headers, said)
        if request.method == "INVITE":
            self.unheard = request.number, not body
            self._beside(self._insist(answer))
        return answer

    def _agreed(self, request):
        """Who refreshes from now on. We do when they leave it to us."""
        said = request.get("session-expires")
        found = re.match(r"\s*(\d{1,6})", said)
        self.news.set()
        if not found or not int(found[1]):
            return []
        self.session = int(found[1])
        self.we_refresh = params(said).get("refresher") != "uac"
        return [("Session-Expires", f"{self.session};refresher={'uas' if self.we_refresh else 'uac'}"), *([] if self.we_refresh else [("Require", "timer")])]

    async def _insist(self, answer):
        """Our yes to their INVITE goes out again until they say they have it (RFC 3261, 13.3.1.4)."""
        pause, waited = self.times.t1, 0
        while waited < self.times.most:
            await asyncio.sleep(pause)
            if self.unheard is None:
                return
            with contextlib.suppress(Gone):
                self.wire.send(answer)
            waited, pause = waited + pause, min(2 * pause, self.times.t2)
        self.finish("lost")

    def _heard(self, request):
        if self.unheard is None or request.number != self.unheard[0]:
            return None
        asked, self.unheard = self.unheard[1], None
        if asked and not self._changed(request.sdp()):
            self.finish("lost")
        return None
