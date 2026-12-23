"""Which numbers a call may go to. Everything that is not plainly an ordinary Danish number is refused here, in code: emergency and other short
numbers, premium numbers, and numbers abroad he has not put on his list. The Danish plan: BEK 1883 of 2020 and the number guide of Digitaliseringsstyrelsen."""

import re
from dataclasses import dataclass

HOME = "+45"
ORDINARY = re.compile(r"(?!37|90)[2-9]\d{7}", re.ASCII)
SHARED = re.compile(r"70\d{6}", re.ASCII)
WRITTEN = re.compile(r"[\d\s().\-/+]+", re.ASCII)
FULL = re.compile(r"\+[1-9]\d{6,14}", re.ASCII)
EMERGENCY = {"112", "911", "999", "114", "1813"}

DANISH, SERVICE, ABROAD = "danish", "service", "abroad"


class Refused(ValueError):
    """A number that is not called, with the reason in words."""


@dataclass(frozen=True)
class Number:
    full: str
    kind: str

    @property
    def shown(self):
        if self.kind == ABROAD:
            return self.full
        home = self.full[len(HOME):]
        return f"{HOME} {' '.join(home[at:at + 2] for at in range(0, 8, 2))}"


def plain(text):
    """A number as + and digits, or as the digits he wrote when it names no country."""
    text = " ".join(str(text or "").split())
    if not WRITTEN.fullmatch(text) or "+" in text[1:]:
        raise Refused("that is no phone number")
    digits = re.sub(r"[^0-9]", "", text)
    if text.startswith("+"):
        return f"+{digits}"
    return f"+{digits[2:]}" if digits.startswith("00") else digits


def checked(text, abroad=()):
    """The number a call goes to. `abroad` are the foreign ones he allowed, whole. Raises Refused."""
    written = plain(text)
    home = written.removeprefix(HOME) if written.startswith("+") else written
    if home in EMERGENCY:
        raise Refused("emergency and public service numbers are never called by the hub, he has to call them himself")
    if home.startswith("+"):
        if not FULL.fullmatch(home):
            raise Refused("that is no whole phone number")
        if home not in abroad:
            raise Refused("it is a number abroad that is not on his list on the Calls page")
        return Number(home, ABROAD)
    if home.startswith("90"):
        raise Refused("it is a premium number")
    if len(home) < 8:
        raise Refused("short numbers are not called")
    if not ORDINARY.fullmatch(home):
        raise Refused("it is no ordinary Danish number of eight digits")
    return Number(HOME + home, SERVICE if SHARED.fullmatch(home) else DANISH)
