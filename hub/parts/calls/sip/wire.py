"""SIP on the way to a provider (RFC 3261): its messages, who we are to it, and a connection the hub opens itself.

The hub sits at home behind a router with no port open, so nothing here waits to be found. Every request goes out on the one connection, and
everything the other side says comes back on it: answers because they have to (RFC 3261, 18.2.2, and rport of RFC 3581 on UDP), and its own
requests because our Contact asks for it (`ob`, `alias`) and because a provider with callers behind routers does so anyway. Our public address is
read from the Via of the first answer, which is the 401 or 407 to a call, so the call itself goes out with the right one. No STUN is used.
IPv4 only, as most providers have no sound over IPv6."""

import asyncio
import contextlib
import functools
import hashlib
import ipaddress
import logging
import random
import re
import secrets
import socket
import ssl
import uuid
from dataclasses import dataclass
from urllib.parse import quote

from .account import Problem

logger = logging.getLogger(__name__)

SHORT = {"v": "via", "f": "from", "t": "to", "i": "call-id", "m": "contact", "l": "content-length", "c": "content-type", "e": "content-encoding",
         "s": "subject", "k": "supported", "x": "session-expires"}
HEAD, BODY = 64 * 1024, 256 * 1024
MAGIC = "z9hG4bK"
NAME = "Diablo"
ALLOW = "INVITE, ACK, CANCEL, BYE, OPTIONS, UPDATE"
WORDS = {200: "OK", 405: "Method Not Allowed", 420: "Bad Extension", 481: "Call/Transaction Does Not Exist", 486: "Busy Here",
         488: "Not Acceptable Here", 491: "Request Pending", 500: "Server Internal Error"}
HASHES = {"MD5": functools.partial(hashlib.md5, usedforsecurity=False), "SHA-256": hashlib.sha256}
_going = set()


@dataclass(frozen=True)
class Times:
    """How long things take, in seconds. t1, t2 and t4 are those of RFC 3261, 17."""

    t1: float = 0.5
    t2: float = 4
    t4: float = 5
    connect: float = 10
    ring: float = 45
    silent: float = 20
    again: float = 5
    bye: float = 2
    session: int = 90
    ping: float = 25
    pong: float = 10
    glare: tuple = (2.1, 4)

    @property
    def most(self):
        return 64 * self.t1


TIMES = Times()


class Gone(Exception):
    """The connection is not there."""


class Silent(Exception):
    """The other side does not answer."""


def later(work):
    """Runs beside everything else, and is kept until it is done."""
    task = asyncio.get_running_loop().create_task(work)
    _going.add(task)
    task.add_done_callback(_ended)
    return task


def _ended(task):
    _going.discard(task)
    if not task.cancelled() and task.exception() is not None:
        logger.error("call: work beside it failed with %s", type(task.exception()).__name__)


def cut(value, sign=","):
    """The pieces of a header, not cut inside quotes or angle brackets."""
    pieces, piece, quoted, inside, skip = [], [], False, False, False
    for letter in value:
        if skip:
            skip = False
        elif quoted and letter == "\\":
            skip = True
        elif letter == '"':
            quoted = not quoted
        elif not quoted and letter in "<>":
            inside = letter == "<"
        elif letter == sign and not quoted and not inside:
            pieces.append("".join(piece).strip())
            piece = []
            continue
        piece.append(letter)
    return [piece for piece in (*pieces, "".join(piece).strip()) if piece]


def params(value):
    """What stands behind a header's own value, by small letters, unquoted."""
    pairs = (piece.partition("=") for piece in cut(value, ";")[1:])
    return {name.strip().lower(): given.strip().strip('"') for name, _, given in pairs}


def uri(value):
    """The address in a From, a Contact or a Route, with nothing in it that would break the line it goes on."""
    found = re.search(r"<([^>]*)>", value)
    return re.sub(r"[\s\x00-\x1f]", "", found[1] if found else value.split(";")[0])


class Message:
    """A request, or an answer to one. Headers keep their order, and are found by their long name in small letters."""

    def __init__(self, first, headers=(), body=b""):
        self.first = first
        self.headers = [(name, value) for name, value in headers if value is not None]
        self.body = body
        words = first.split(" ", 2)
        self.status = 0
        self.method = self.uri = self.reason = ""
        if words[0] == "SIP/2.0" and len(words) > 1 and re.fullmatch(r"[1-6]\d\d", words[1]):
            self.status, self.reason = int(words[1]), words[2] if len(words) > 2 else ""
        elif len(words) == 3 and words[2] == "SIP/2.0":
            self.method, self.uri = words[0], words[1]
        else:
            raise ValueError("no SIP")

    def every(self, name):
        return [value for known, value in self.headers if known.lower() == name]

    def get(self, name):
        return next((value for known, value in self.headers if known.lower() == name), "")

    def pieces(self, name):
        return [piece for value in self.every(name) for piece in cut(value)]

    @property
    def number(self):
        return int((re.match(r"\s*(\d{1,10})\b", self.get("cseq")) or [0, 0])[1])

    @property
    def about(self):
        """The method the message is about, which an answer says in its CSeq."""
        return self.method or self.get("cseq").split(" ")[-1]

    @property
    def branch(self):
        return params(next(iter(self.pieces("via")), "")).get("branch", "")

    def tag(self, name):
        return params(self.get(name)).get("tag", "")

    def sdp(self):
        return self.body if self.body and self.get("content-type").lower().startswith("application/sdp") else b""

    def write(self):
        lines = [self.first, *(f"{name}: {value}" for name, value in self.headers), f"Content-Length: {len(self.body)}"]
        return ("\r\n".join(lines) + "\r\n\r\n").encode() + self.body


def parse(head, body=b""):
    lines = []
    for line in head.decode("utf-8", "replace").replace("\r\n", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += " " + line.strip()
        elif line:
            lines.append(line)
    if not lines:
        raise ValueError("no SIP")
    pairs = [line.partition(":") for line in lines[1:]]
    named = [(name.strip(), value.strip()) for name, colon, value in pairs if colon]
    return Message(lines[0].strip(), [(SHORT.get(name.lower(), name), value) for name, value in named], body)


def length(message):
    """How long the message says its body is, or None when it does not say."""
    said = message.get("content-length")
    if not said:
        return None
    if not said.isdigit() or len(said) > 9 or int(said) > BODY:
        raise ValueError("no length")
    return int(said)


class Reader:
    """Cuts a stream into messages. `alone` counts the empty lines between them, which is how the other side says it is still there."""

    def __init__(self):
        self.kept = bytearray()
        self.alone = 0

    def feed(self, data):
        self.kept += data
        found = []
        while True:
            while self.kept[:2] == b"\r\n":
                del self.kept[:2]
                self.alone += 1
            end = self.kept.find(b"\r\n\r\n")
            if end < 0:
                if len(self.kept) > HEAD:
                    raise ValueError("too long")
                return found
            message = parse(bytes(self.kept[:end]))
            whole = end + 4 + (length(message) or 0)
            if len(self.kept) < whole:
                return found
            message.body = bytes(self.kept[end + 4:whole])
            del self.kept[:whole]
            found.append(message)


def packet(data):
    """The message in one packet of UDP, or None when it holds none."""
    head, _, body = data.lstrip(b"\r\n").partition(b"\r\n\r\n")
    if not head:
        return None
    message = parse(head)
    said = length(message)
    if said is not None and said > len(body):
        raise ValueError("cut off")
    message.body = body[:said]
    return message


@dataclass
class Challenge:
    """A question for the password, and how often it was answered already."""

    header: str
    realm: str
    nonce: str
    algorithm: str
    opaque: str
    qop: bool
    stale: bool
    times: int = 0


def challenges(message):
    """The questions in a 401 or 407 that can be answered, in the order the other side likes them."""
    found = []
    for asked, answered in (("www-authenticate", "Authorization"), ("proxy-authenticate", "Proxy-Authorization")):
        for value in message.every(asked):
            kind, _, rest = value.partition(" ")
            pairs = re.findall(r'(\w+)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^\s,]+))', rest)
            given = {name.lower(): quoted or plain for name, quoted, plain in pairs}
            algorithm = given.get("algorithm", "MD5")
            offers = [each.strip().lower() for each in given.get("qop", "").split(",") if each.strip()]
            if kind.lower() == "digest" and algorithm.upper().removesuffix("-SESS") in HASHES and given.get("nonce") and (not offers or "auth" in offers):
                found.append(Challenge(answered, given.get("realm", ""), given["nonce"], algorithm, given.get("opaque", ""), bool(offers),
                                       given.get("stale", "").lower() == "true"))
    return found


class Signer:
    """Answers for the account with the digest of its password (RFC 7616 and 8760), which goes over the wire itself in no form."""

    def __init__(self, account):
        self.account = account
        self.known = {}
        self.passed = False

    def headers(self, method, address, cnonce=None):
        return [(known.header, self._answer(known, method, address, cnonce or secrets.token_hex(8))) for known in self.known.values()]

    def _answer(self, known, method, address, cnonce):
        def digest(text):
            return HASHES[known.algorithm.upper().removesuffix("-SESS")](text.encode()).hexdigest()

        known.times += 1
        count = f"{known.times:08x}"
        who = digest(f"{self.account.user}:{known.realm}:{self.account.password}")
        if known.algorithm.upper().endswith("-SESS"):
            who = digest(f"{who}:{known.nonce}:{cnonce}")
        what = digest(f"{method}:{address}")
        between = f"{known.nonce}:{count}:{cnonce}:auth" if known.qop else known.nonce
        user = self.account.user.replace("\\", "\\\\")
        said = [f'username="{user}"', f'realm="{known.realm}"', f'nonce="{known.nonce}"', f'uri="{address}"', f'response="{digest(f"{who}:{between}:{what}")}"',
                f"algorithm={known.algorithm}"]
        if known.qop:
            said += [f'cnonce="{cnonce}"', "qop=auth", f"nc={count}"]
        if known.opaque:
            said.append(f'opaque="{known.opaque}"')
        return "Digest " + ", ".join(said)

    def take(self, message, tried):
        """Learns what a 401 or 407 asks. `tried` holds what was asked before about this same request: the same again means the password is wrong,
        unless the other side only wants a fresh answer."""
        found = {}
        for known in challenges(message):
            found.setdefault((known.header, known.realm), known)
        if not found:
            raise Problem("failed", message.status)
        for place, known in found.items():
            if place in tried and not known.stale:
                raise Problem("password", message.status)
            tried.add(place)
            self.known[place] = known


def reply(request, status, headers=(), body=b"", tag=""):
    """An answer to a request of theirs."""
    to = request.get("to")
    if tag and not request.tag("to"):
        to += f";tag={tag}"
    kept = [("Via", value) for value in request.every("via")] + [("From", request.get("from")), ("To", to), ("Call-ID", request.get("call-id")),
                                                               ("CSeq", request.get("cseq"))]
    return Message(f"SIP/2.0 {status} {WORDS[status]}", [*kept, *headers, ("User-Agent", NAME)], body)


def decline(request):
    """What anybody hears who wants something of the hub outside a call of its own: it never rings."""
    if request.method == "ACK":
        return None
    tag = secrets.token_hex(6)
    if request.method == "OPTIONS":
        return reply(request, 200, [("Allow", ALLOW)], tag=tag)
    if request.method == "INVITE" and not request.tag("to"):
        return reply(request, 486, tag=tag)
    if request.method in ("INVITE", "BYE", "CANCEL", "UPDATE") or request.tag("to"):
        return reply(request, 481, tag=tag)
    return reply(request, 405, [("Allow", ALLOW)], tag=tag)


def trust():
    """Whom the hub believes to be who they say, the way every other line of it does."""
    return ssl.create_default_context()


class _Talks(asyncio.Protocol, asyncio.DatagramProtocol):
    """The connection's end in the loop. It belongs to one opening of the wire, so an old one that ends late takes nothing down."""

    def __init__(self, wire):
        self.wire = wire
        self.reader = Reader()

    def data_received(self, data):
        try:
            for message in self.reader.feed(data):
                self.wire._came(message)
        except ValueError:
            logger.warning("call: the other side sent something that is no SIP")
            self.wire._lost(self)
        if self.reader.alone:
            self.reader.alone = 0
            self.wire._ponged()

    def datagram_received(self, data, where):
        with contextlib.suppress(ValueError):
            message = packet(data)
            if message is not None:
                self.wire._came(message)

    def error_received(self, error):
        pass

    def connection_lost(self, error):
        self.wire._lost(self)


class Wire:
    """The connection to the provider. `on_request` gets each request of theirs and gives the answer, and `on_gone` hears when the connection
    broke by itself."""

    REMEMBERED = 32

    def __init__(self, account, times=TIMES, on_request=decline, on_gone=None):
        self.account = account
        self.times = times
        self.on_request = on_request
        self.on_gone = on_gone
        self.safe = account.transport != "udp"
        self.local = ("0.0.0.0", 0)
        self.seen = None
        self.end = None
        self.transport = None
        self.waiting = {}
        self.answered = {}
        self.pinging = None
        self.pongs = False
        self.pong = None
        self.opening = asyncio.Lock()

    @property
    def gone(self):
        return self.transport is None

    async def open(self):
        """Opens the connection, or raises Problem. Does nothing while it is open."""
        async with self.opening:
            if not self.gone:
                return
            loop = asyncio.get_running_loop()
            end = _Talks(self)
            where = (self.account.host, self.account.port)
            try:
                async with asyncio.timeout(self.times.connect):
                    if not self.safe:
                        transport, _ = await loop.create_datagram_endpoint(lambda: end, remote_addr=where, family=socket.AF_INET)
                    else:
                        sure = {"ssl": await asyncio.to_thread(trust), "server_hostname": self.account.host} if self.account.transport == "tls" else {}
                        transport, _ = await loop.create_connection(lambda: end, *where, family=socket.AF_INET, **sure)
            except ssl.SSLCertVerificationError:
                logger.warning("call: the host is not who it says")
                raise Problem("failed") from None
            except (OSError, TimeoutError, UnicodeError) as error:
                logger.info("call: the host was not reached, %s", type(error).__name__)
                raise Problem("away") from None
            self.end, self.transport = end, transport
            self.local = transport.get_extra_info("sockname")[:2]
            self.seen = (self.seen[0], self.local[1]) if self.seen else None
            self.pongs, self.pong = False, None
            self.pinging = later(self._ping())

    def close(self):
        self._drop()
        for each in list(self.waiting.values()):
            each.forget()

    def _drop(self):
        """An INVITE that was answered stays, since its yes may come again on the next connection."""
        transport, self.transport, self.end = self.transport, None, None
        if self.pinging is not None:
            self.pinging.cancel()
        if self.pong is not None:
            self.pong.cancel()
        self.pinging = self.pong = None
        if transport is not None:
            transport.close()
        for key, each in list(self.waiting.items()):
            if not each.last.done():
                del self.waiting[key]
                each.lost()

    def _lost(self, end):
        if end is self.end and end is not None:
            logger.info("call: the connection is gone")
            self._drop()
            if self.on_gone is not None:
                self.on_gone()

    async def _ping(self):
        """Keeps the way through the router open. An empty line is enough on a connection (RFC 5626, 4.4.1). UDP has no such thing, so there it asks
        what the other side can do, and any answer will do."""
        while True:
            await asyncio.sleep(self.times.ping * random.uniform(0.8, 1))
            if self.safe:
                self.transport.write(b"\r\n\r\n")
                if self.pongs and self.pong is None:
                    self.pong = asyncio.get_running_loop().call_later(self.times.pong, self._lost, self.end)
            else:
                me = f"<sip:{quote(self.account.user)}@{self.account.realm}>"
                self.send(Message(f"OPTIONS sip:{self.account.realm} SIP/2.0", [
                    ("Via", self.via()), ("Max-Forwards", "70"), ("From", f"{me};tag={secrets.token_hex(6)}"), ("To", f"<sip:{self.account.realm}>"),
                    ("Call-ID", secrets.token_hex(12)), ("CSeq", "1 OPTIONS"), ("User-Agent", NAME)]))

    def _ponged(self):
        """Only a side that answered an empty line before is held to answer the next one."""
        self.pongs = True
        if self.pong is not None:
            self.pong.cancel()
            self.pong = None

    @property
    def here(self):
        """Where the other side sees us, as far as we know."""
        return self.seen or self.local

    def via(self):
        host, port = self.local
        return f"SIP/2.0/{self.account.transport.upper()} {host}:{port};rport;branch={MAGIC}{secrets.token_hex(10)}" + (";alias" if self.safe else "")

    def contact(self):
        host, port = self.here
        way = "" if self.account.transport == "udp" else f";transport={self.account.transport}"
        known = uuid.uuid5(uuid.NAMESPACE_URL, f"sip:{self.account.user}@{self.account.realm}")
        return f'<sip:{quote(self.account.user)}@{host}:{port}{way};ob>;+sip.instance="<urn:uuid:{known}>"'

    def send(self, message):
        if self.gone:
            raise Gone
        data = message.write()
        if self.safe:
            self.transport.write(data)
        else:
            self.transport.sendto(data)

    def _came(self, message):
        try:
            if message.status:
                self._answer(message)
            else:
                self._request(message)
        except Gone:
            pass
        except Exception as error:
            logger.warning("call: something they sent was not understood, %s", type(error).__name__)

    def _answer(self, message):
        given = params(next(iter(message.pieces("via")), ""))
        with contextlib.suppress(ValueError):
            if "received" in given or given.get("rport"):
                host = str(ipaddress.IPv4Address(given.get("received") or self.local[0]))
                port = int(given.get("rport") or self.local[1])
                self.seen = host, port if 0 < port < 65536 else self.local[1]
        waits = self.waiting.get((message.branch, message.about))
        if waits is not None:
            waits.got(message)

    def _request(self, message):
        """One of theirs that came twice gets the answer it got before."""
        known = message.branch, message.about, message.number, message.get("call-id")
        answer = self.answered.get(known)
        if answer is None:
            answer = self.on_request(message)
            if answer is None:
                return
            self.answered[known] = answer
            while len(self.answered) > self.REMEMBERED:
                self.answered.pop(next(iter(self.answered)))
        self.send(answer)

    async def ask(self, message, wait=None):
        """Sends a request that is no INVITE and gives its last answer."""
        asked = _Asked()
        key = message.branch, message.about
        self.send(message)
        self.waiting[key] = asked
        pause = self.times.t1
        try:
            async with asyncio.timeout(wait or self.times.most):
                while not asked.last.done():
                    await asyncio.wait({asked.last}, timeout=None if self.safe else pause)
                    if not asked.last.done():
                        self.send(message)
                        pause = min(2 * pause, self.times.t2)
                return asked.last.result()
        except TimeoutError:
            raise Silent from None
        finally:
            self.waiting.pop(key, None)

    def invite(self, message, early=None, other=None):
        """Sends an INVITE. `early` hears every answer before the last, `other` one more yes from another phone it rang."""
        return Invite(self, message, early, other)


def _future():
    future = asyncio.get_running_loop().create_future()
    future.add_done_callback(lambda done: done.cancelled() or done.exception())
    return future


class _Asked:
    def __init__(self):
        self.last = _future()

    def got(self, message):
        if message.status >= 200 and not self.last.done():
            self.last.set_result(message)

    def lost(self):
        if not self.last.done():
            self.last.set_exception(Gone())

    def forget(self):
        pass


class Invite:
    """An INVITE on its way (RFC 3261, 17.1.1). `last` is its last answer, `rang` is set by the first one of any kind. A no is acknowledged here, a yes
    by the call, which leaves its acknowledgement in `ack` so that a yes that comes again gets it again."""

    def __init__(self, wire, message, early, other):
        self.wire = wire
        self.message = message
        self.early = early
        self.other = other
        self.last = _future()
        self.rang = asyncio.Event()
        self.ack = None
        self.pause = wire.times.t1
        self.key = message.branch, "INVITE"
        loop = asyncio.get_running_loop()
        wire.send(message)
        wire.waiting[self.key] = self
        self.again = None if wire.safe else loop.call_later(self.pause, self._again)
        self.ends = loop.call_later(wire.times.most, self._silent)

    def _again(self):
        self.pause *= 2
        self.again = asyncio.get_running_loop().call_later(self.pause, self._again)
        with contextlib.suppress(Gone):
            self.wire.send(self.message)

    def _stop(self):
        for timer in (self.again, self.ends):
            if timer is not None:
                timer.cancel()

    def _silent(self):
        self.forget()
        if not self.last.done():
            self.last.set_exception(Silent())

    def forget(self):
        self._stop()
        if self.wire.waiting.get(self.key) is self:
            del self.wire.waiting[self.key]

    def lost(self):
        self._stop()
        if not self.last.done():
            self.last.set_exception(Gone())

    def got(self, message):
        first = not self.last.done()
        self.rang.set()
        if message.status < 200:
            self._stop()
            if first and self.early is not None:
                self.early(message)
            return
        if first:
            self._stop()
            self.ends = asyncio.get_running_loop().call_later(self.wire.times.most, self.forget)
        if message.status >= 300:
            self.wire.send(self.follow("ACK", message.get("to")))
        elif not first and not self.last.exception():
            if message.tag("to") == self.last.result().tag("to"):
                if self.ack is not None:
                    self.wire.send(self.ack)
            elif self.other is not None:
                self.other(message)
        if first:
            self.last.set_result(message)

    def follow(self, method, to=None):
        """The CANCEL of this INVITE, or the acknowledgement of a no: the same way it went, under the same number."""
        kept = [(name, value) for name, value in self.message.headers if name in ("Via", "Route", "Max-Forwards", "From", "Call-ID")]
        signed = [(name, value) for name, value in self.message.headers if name in ("Authorization", "Proxy-Authorization") and method == "ACK"]
        return Message(f"{method} {self.message.uri} SIP/2.0", [*kept, ("To", to or self.message.get("to")), ("CSeq", f"{self.message.number} {method}"), *signed])
