"""Who carries a call, and what a minute costs. Every one of them is an account over SIP (sip/), so another is a row here. Prices are the providers' own, read
on CHECKED, in euros with Danish VAT, for the dearest ordinary number, so what a card says is the most a call can cost."""

import json
import math
from dataclasses import dataclass

from ... import settings
from ..connections import keyring
from . import numbers

CHECKED = "2026-12-22"
KEY = "calls"
SPEECH_MINUTE = 0.05
SPEECH_CHAR = 0.00005
CAP_MOST, MINUTES_MOST = 100.0, 30


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    host: str = ""
    port: int = 5061
    transport: str = "tls"
    srtp: bool = True
    minute: float = 0.0
    service: float = 0.0
    begin: float = 0.0
    month: float = 0.0
    page: str = ""
    whole: bool = False


PROVIDERS = (
    Provider("zadarma", "Zadarma", "sip.zadarma.com", minute=0.03, service=0.49, month=4.0, page="https://zadarma.com/en/tariffs/numbers/denmark/"),
    Provider("mifon", "Mifon", "proxy.mifon.dk", port=5060, transport="udp", srtp=False, minute=0.092, service=0.092, begin=0.034, month=2.7, page="https://mifon.dk/priser/"),
    Provider("other", "Another SIP account", whole=True),
)
BY_ID = {provider.id: provider for provider in PROVIDERS}


def number_of(key, otherwise, most):
    try:
        found = float(settings.get(key))
    except (TypeError, ValueError):
        return otherwise
    return min(max(found, 0.0), most)


def chosen():
    return BY_ID.get(settings.get("calls.provider") or "")


def host():
    provider = chosen()
    return (provider.host or str(settings.get("calls.host") or "").strip()) if provider else ""


def cap():
    return number_of("calls.month_cap", 5.0, CAP_MOST)


def most_minutes():
    return max(int(number_of("calls.most_minutes", 10, MINUTES_MOST)), 1)


def abroad():
    """The foreign numbers he allowed, each with what a minute to it costs."""
    try:
        listed = json.loads(settings.get("calls.abroad") or "[]")
        return {str(each["number"]): float(each["price"]) for each in listed}
    except (ValueError, TypeError, KeyError):
        return {}


def minute(number):
    """What a minute to this number costs, or None while nobody said."""
    provider = chosen()
    if provider is None:
        return None
    if number.kind == numbers.ABROAD:
        return abroad().get(number.full)
    if provider.host:
        return provider.service if number.kind == numbers.SERVICE else provider.minute
    return number_of("calls.price", 0.0, CAP_MOST) or None


def price(number):
    """What a call to this number costs now, as it is kept with the call, or None while nobody said. `whole` counts begun minutes, as a company of his own
    choice may."""
    each, provider = minute(number), chosen()
    return None if each is None else {"begin": provider.begin, "minute": each, "whole": provider.whole}


def most(price, minutes):
    """The highest price of a call, the voice counted in. The goodbye comes after the last minute, so begun minutes are one more."""
    return round(price["begin"] + (minutes + price["whole"]) * price["minute"] + minutes * SPEECH_MINUTE, 2)


def cost(price, seconds, characters):
    """What a call came to: the time somebody was on it, and what was said."""
    lasted = seconds / 60
    return round(price["begin"] + (math.ceil(lasted) if price["whole"] else lasted) * price["minute"] + characters * SPEECH_CHAR, 4)


def keyed():
    return bool(host() and keyring.get(KEY, host()))


def account():
    """The account calls go out on, or None while there is none."""
    from .sip.account import Account

    provider, where = chosen(), host()
    user, caller = str(settings.get("calls.user") or "").strip(), str(settings.get("calls.caller") or "").strip()
    password = keyring.get(KEY, where) if where else ""
    if not (provider and where and user and password):
        return None
    try:
        return Account(where, user, password, caller or user, port=provider.port, transport=provider.transport, srtp=provider.srtp)
    except ValueError:
        return None
