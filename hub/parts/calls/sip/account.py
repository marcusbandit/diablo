"""The account a call goes out on, and what can go wrong with a call, in one word."""

import re
from dataclasses import dataclass, field

TRANSPORTS = ("tls", "tcp", "udp")
CODES = ("busy", "no_answer", "refused", "unknown_number", "password", "away", "money", "failed")
HOST = re.compile(r"[A-Za-z0-9.-]+")
PLAIN = re.compile(r"[^\s\x00-\x1f\x7f<>\"]*")


class Problem(Exception):
    """Why a call or a check came to nothing, one of CODES. `status` is what the other side answered, when it did, and `answered` whether somebody
    had picked up, which the company charges for."""

    answered = False

    def __init__(self, code, status=0):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class Account:
    """Where calls go out and as whom. `caller` is the number the other side sees, and `domain` is the host unless the provider says else.
    Its text shows no password, no user and no number, so it can stand in a log."""

    host: str
    user: str = field(repr=False)
    password: str = field(repr=False)
    caller: str = field(repr=False)
    port: int = 5061
    transport: str = "tls"
    domain: str = ""
    srtp: bool = True

    def __post_init__(self):
        if self.transport not in TRANSPORTS:
            raise ValueError("no such transport")
        if not HOST.fullmatch(self.host) or not HOST.fullmatch(self.realm) or not 0 < int(self.port) < 65536:
            raise ValueError("not a host")
        if not self.user or not PLAIN.fullmatch(self.user) or not PLAIN.fullmatch(self.caller):
            raise ValueError("not a user or a number")

    @property
    def realm(self):
        return self.domain or self.host
