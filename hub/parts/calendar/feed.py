"""A calendar behind a secret iCal address. It can only be read."""

from . import ics, net, secret
from ..connections.wire import Problem

READS_ONLY = True


def calendars(account):
    return [{"remote": "feed", "name": account["name"], "writes": False, "main": False}]


def events(account, calendar, first, last):
    text = net.call("GET", secret.of(account), follow=True)[2].decode("utf-8", "replace")
    if "BEGIN:VCALENDAR" not in text[:2000]:
        raise Problem("no_calendar")
    return ics.expand(ics.parse(text), first, last, account["mine"])
