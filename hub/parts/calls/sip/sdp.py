"""What the two sides of a call agree on about its sound: SDP (RFC 4566) as offer and answer (RFC 3264), with the keys of the lock in it
(RFC 4568)."""

import base64
import binascii
import ipaddress
import re
import secrets
from dataclasses import dataclass, field

from . import srtp
from .sound import A_LAW, U_LAW

NAMES = {A_LAW: "PCMA", U_LAW: "PCMU"}
LAWS = {name: law for law, name in NAMES.items()}
KEYS_KIND = 101
OPEN, LOCKED = "RTP/AVP", "RTP/SAVP"
WAYS = {"sendrecv": (True, True), "sendonly": (True, False), "recvonly": (False, True), "inactive": (False, False)}
"""Each way a side can say it takes part: whether it sends, and whether it hears."""
BACK = {"sendrecv": "sendrecv", "sendonly": "recvonly", "recvonly": "sendonly", "inactive": "inactive"}
INLINE = re.compile(r"inline:([A-Za-z0-9+/=]+)(?:\|(?:2\^)?\d+)?(?:\|\d+:(\d{1,3}))?")


class Unfit(ValueError):
    """Sound the hub cannot or will not take part in."""


@dataclass(frozen=True)
class Crypto:
    tag: int
    suite: str
    secret: bytes = field(repr=False)
    mki: int = 0


@dataclass(frozen=True)
class Sound:
    """The other side's half: where it hears, in which code, how it takes a pressed key, and which key it locks its own sound with."""

    host: str
    port: int
    law: int
    kind: int
    keys: int | None
    way: str
    crypto: Crypto | None
    at: int = 0
    media: tuple = ()

    @property
    def sends(self):
        return WAYS[self.way][0]

    @property
    def hears(self):
        return WAYS[self.way][1] and self.host != "0.0.0.0"


def read(body, locked, offered=None):
    """The other side's half. `offered` is {tag: suite} of our offer when this is the answer to it. Raises Unfit when there is no sound in it
    we can take, which includes sound in the clear on a call that has to be locked."""
    session, media = [], []
    for line in body.decode("utf-8", "replace").splitlines():
        kind, _, value = line.partition("=")
        if kind == "m":
            media.append((value.split(), []))
        elif kind:
            (media[-1][1] if media else session).append((kind, value.strip()))
    for at, (words, lines) in enumerate(media):
        if len(words) >= 4 and words[0] == "audio" and words[1].split("/")[0] not in ("0", "") and words[2] == (LOCKED if locked else OPEN):
            return _audio(at, words, lines, session, tuple(tuple(words) for words, _ in media), locked, offered)
    raise Unfit("no sound that fits")


def _audio(at, words, lines, session, media, locked, offered):
    where = next((value for kind, value in (*lines, *session) if kind == "c"), "").split()
    try:
        host, port = str(ipaddress.IPv4Address(where[2].split("/")[0])), int(words[1].split("/")[0])
    except (IndexError, ValueError):
        raise Unfit("no address") from None
    if not 0 < port < 65536:
        raise Unfit("no port")
    said = [value for kind, value in lines if kind == "a"]
    named = {}
    for value in said:
        found = re.match(r"rtpmap:(\d+)\s+([^/\s]+)/8000", value)
        if found:
            named[int(found[1])] = found[2].upper()
    kinds = [int(word) for word in words[3:] if word.isdigit() and int(word) < 128]
    laws = [(kind, LAWS.get(named.get(kind, NAMES.get(kind, "")))) for kind in kinds]
    kind, law = next(((kind, law) for kind, law in laws if law is not None), (None, None))
    if kind is None:
        raise Unfit("no code that fits")
    way = next((value for value in said if value in WAYS), next((value for kind, value in session if kind == "a" and value in WAYS), "sendrecv"))
    keys = next((kind for kind in kinds if named.get(kind) == "TELEPHONE-EVENT"), None)
    return Sound(host, port, law, kind, keys, way, _crypto(said, offered) if locked else None, at, media)


def _crypto(said, offered):
    for value in said:
        words = value.removeprefix("crypto:").split()
        if not value.startswith("crypto:") or len(words) < 3 or not words[0].isdigit():
            continue
        tag, suite, extra = int(words[0]), words[1], words[3:]
        inline = INLINE.fullmatch(words[2])
        if suite not in srtp.SUITES or offered is not None and offered.get(tag) != suite or not inline:
            continue
        if any(not word.startswith(("-", "WSH=")) for word in extra) or int(inline[2] or 0) > 128:
            continue
        try:
            secret = base64.b64decode(inline[1], validate=True)
        except (binascii.Error, ValueError):
            continue
        if len(secret) == srtp.SECRET:
            return Crypto(tag, suite, secret, int(inline[2] or 0))
    raise Unfit("no key that fits")


class Ours:
    """Our half. It says the same thing with the same version, and a new version when anything in it changed."""

    def __init__(self, port, locked):
        self.port = port
        self.locked = locked
        self.secrets = {suite: secrets.token_bytes(srtp.SECRET) for suite in srtp.SUITES} if locked else {}
        self.id = secrets.randbits(31)
        self.version = 0
        self.said = None
        self.tags = {}

    def offer(self, host):
        """Everything we can, or what was agreed on last when nothing else is asked for."""
        self.tags = {at: suite for at, suite in enumerate(self.secrets, 1)}
        return self._write(host, [self._sound([(A_LAW, A_LAW), (U_LAW, U_LAW)], KEYS_KIND, "sendrecv")])

    def answer(self, host, theirs):
        self.tags = {theirs.crypto.tag: theirs.crypto.suite} if theirs.crypto else {}
        taken = self._sound([(theirs.kind, theirs.law)], theirs.keys, BACK[theirs.way])
        return self._write(host, [taken if at == theirs.at else [f"m={words[0]} 0 {' '.join(words[2:])}"] for at, words in enumerate(theirs.media)])

    def again(self, host):
        """What was said last, from where we are now."""
        return self._write(host, self.said[1])

    def _sound(self, codes, keys, way):
        kinds = [str(kind) for kind, _ in codes] + ([str(keys)] if keys is not None else [])
        lines = [f"m=audio {self.port} {LOCKED if self.locked else OPEN} {' '.join(kinds)}"]
        lines += [f"a=rtpmap:{kind} {NAMES[law]}/8000" for kind, law in codes]
        if keys is not None:
            lines += [f"a=rtpmap:{keys} telephone-event/8000", f"a=fmtp:{keys} 0-15"]
        lines += [f"a=crypto:{tag} {suite} inline:{base64.b64encode(self.secrets[suite]).decode()}" for tag, suite in self.tags.items()]
        return [*lines, "a=ptime:20", f"a={way}"]

    def _write(self, host, media):
        if self.said != (host, media):
            self.said = host, media
            self.version += 1
        lines = ["v=0", f"o=- {self.id} {self.version} IN IP4 {host}", "s=-", f"c=IN IP4 {host}", "t=0 0", *(line for each in media for line in each)]
        return ("\r\n".join(lines) + "\r\n").encode()
