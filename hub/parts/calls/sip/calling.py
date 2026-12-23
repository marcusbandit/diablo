"""Phone calls over SIP: check() says whether an account works, dial() places a call and gives the line to who answered, and let_go() ends a call
that a hub before this one left open.

One call at a time, and only ever outgoing: whoever calls the hub hears that it is busy."""

import asyncio
import contextlib
import logging
import re
import secrets

from ...dialogue.line import Line
from . import sound, srtp
from .account import Account, Problem
from .call import Call, Dialog, signed, why
from .media import Media
from .wire import ALLOW, TIMES, Gone, Signer, Silent, Times, Wire

__all__ = ["Account", "Problem", "SipLine", "Times", "check", "dial", "let_go"]

logger = logging.getLogger(__name__)

NUMBER = re.compile(r"\+[1-9]\d{6,14}", re.ASCII)
LEASE = 60


def _ready(locked):
    sound.ready()
    if locked:
        srtp.library()


async def check(account, times=TIMES):
    """Proves host, user and password without a call, so it costs nothing: it signs in for a minute and out again. Where nobody can sign in, a
    question that needs the password has to do. Raises Problem when it does not work."""
    wire, signer = Wire(account, times), Signer(account)
    realm = account.realm
    me = f"<sip:{account.user}@{realm}>"
    desk = Dialog(f"{me};tag={secrets.token_hex(8)}", me, f"sip:{realm}")
    try:
        await wire.open()
        answer, lease = None, LEASE
        for _ in range(3):
            answer = await signed(wire, signer, desk, "REGISTER", [("Contact", f"{wire.contact()};expires={lease}"), ("Expires", str(lease))], wait=times.connect)
            asked = re.match(r"\d{1,6}", answer.get("min-expires"))
            if answer.status != 423 or not asked:
                break
            lease = int(asked[0])
        if answer.status < 300:
            with contextlib.suppress(Gone, Silent, Problem):
                await signed(wire, signer, desk, "REGISTER", [("Contact", f"{wire.contact()};expires=0"), ("Expires", "0")], wait=times.connect)
            return
        if why(answer) == "money":
            raise Problem("money", answer.status)
        signer = Signer(account)
        other = await signed(wire, signer, desk, "OPTIONS", [("Accept", "application/sdp"), ("Allow", ALLOW)], wait=times.connect)
        if signer.passed and other.status != 403:
            return
        code = "password" if 403 in (answer.status, other.status) or answer.status == 404 else "failed" if answer.status >= 500 else "refused"
        raise Problem(code, answer.status)
    except (Gone, Silent):
        raise Problem("away") from None
    finally:
        wire.close()


async def dial(account, number, most_s, on_state=None, on_kept=None, times=TIMES):
    """Calls the number, such as +4512345678, and gives the line once somebody answered. Raises Problem when nobody did.

    `on_state` hears "trying", "ringing" and "answered". `on_kept` gets what let_go() needs to end this call from another process, as plain JSON,
    and None once the other side said that it is over. After a hang-up that nobody confirmed there is no None, and let_go() can try again.
    It holds the number, so it belongs in no log. What they send before the answer is not heard."""
    if not NUMBER.fullmatch(number):
        raise Problem("unknown_number")
    try:
        await asyncio.to_thread(_ready, account.srtp)
    except OSError:
        logger.error("call: this machine has no libcrypto to lock the sound with")
        raise Problem("failed") from None
    media = Media(times.silent)
    call = Call(account, times, media.port, on_state, on_kept)
    try:
        theirs = await call.place(number)
        return SipLine(call, media, theirs, most_s)
    except BaseException:
        media.stop()
        if call.dialog is not None:
            call.finish("he")
        raise


async def let_go(account, kept, times=TIMES):
    """Ends a call that was still open when the hub went down, and says whether it is known to be over."""
    wire = Wire(account, times)
    try:
        await wire.open()
        answer = await signed(wire, Signer(account), Dialog.of(kept), "BYE", wait=times.connect)
    except (Gone, Silent, Problem, KeyError, TypeError, ValueError) as error:
        logger.warning("call: one from before is not known to be over, %s", type(error).__name__)
        return False
    finally:
        wire.close()
    logger.info("call: one from before was let go with %s", answer.status)
    return answer.status < 300 or answer.status == 481


class SipLine(Line):
    """A phone call somebody answered."""

    def __init__(self, call, media, theirs, most_s):
        super().__init__()
        self.call = call
        self.media = media
        self.limit = asyncio.get_running_loop().call_later(most_s, call.finish, "limit")
        call.on_sound = media.change
        call.on_over = self._over
        media.on_silent = lambda: call.finish("lost")
        media.begin(theirs, call.ours.secrets)
        if call.over:
            self._over(call.over)

    def _over(self, reason):
        self.ended = self.ended or reason
        self.limit.cancel()
        self.media.stop()

    async def heard(self):
        async for frame in self.media.heard():
            yield frame

    def play(self, pcm):
        self.media.play(pcm)

    def left(self):
        return self.media.left()

    def hush(self):
        return self.media.hush()

    async def press(self, keys):
        return await self.media.press(keys)

    async def hang_up(self, why="he"):
        """Ends the call and waits a moment for them to say that it is over. When they take longer, that goes on beside it."""
        self.call.finish(why)
        if self.call.closing is not None:
            await asyncio.wait({self.call.closing}, timeout=self.call.times.bye)
