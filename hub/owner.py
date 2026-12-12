"""Who Diablo serves, from this box's local.env (docs/config.md).

Prompts and tool texts are written with tokens that fill() replaces: {owner} and {Owner} for his
name, {owner_full} for his full name, {title} for how the butler addresses him, {money} for his
currency in words. With no name set, prompts say "your owner" and cards say "you".
"""

import os
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import localenv

UNNAMED = "your owner"
DEFAULT_TITLE = "sir"
DEFAULT_ZONE = "Europe/Copenhagen"
DEFAULT_CURRENCY = "DKK"
DEFAULT_LOCALE = "da-DK"
DEFAULT_LANGUAGES = "English,Japanese,Danish"
WORDS = {
    "DKK": "kroner", "NOK": "kroner", "SEK": "kronor", "ISK": "kronur", "EUR": "euros", "USD": "dollars",
    "GBP": "pounds", "CHF": "francs", "JPY": "yen", "CAD": "dollars", "AUD": "dollars", "PLN": "zloty",
}
UNITS = {"DKK": "kr", "NOK": "kr", "SEK": "kr", "ISK": "kr"}


def name():
    return localenv.get("DIABLO_OWNER_NAME").strip()


def called():
    return name() or UNNAMED


def cap():
    who = called()
    return who[:1].upper() + who[1:]


def card():
    """His name on a card he reads himself, or You."""
    return name() or "You"


def alt():
    """His name as one more alternative in a regex group, lower case, or nothing when unset."""
    import re

    return "|" + re.escape(name().lower()) if name() else ""


def full_name():
    return localenv.get("DIABLO_OWNER_FULL_NAME").strip() or called()


def mail_name():
    """The name on mail sent from his own accounts: his full name, else his name, else none."""
    return localenv.get("DIABLO_OWNER_FULL_NAME").strip() or name()


def title():
    return localenv.get("DIABLO_OWNER_TITLE").strip() or DEFAULT_TITLE


def zone_name():
    wanted = localenv.get("DIABLO_TIMEZONE").strip() or DEFAULT_ZONE
    try:
        ZoneInfo(wanted)
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_ZONE
    return wanted


def apply_zone():
    """Puts this process, and what it starts, on his clock when DIABLO_TIMEZONE is set, so code that
    reads local time (quiet hours, the meal day) follows it on a box in another zone."""
    if localenv.get("DIABLO_TIMEZONE").strip():
        os.environ["TZ"] = zone_name()
        time.tzset()


def zone():
    return ZoneInfo(zone_name())


def city():
    """The city part of the time zone, as people say it: Copenhagen for Europe/Copenhagen."""
    return zone_name().rsplit("/", 1)[-1].replace("_", " ")


def currency():
    return (localenv.get("DIABLO_CURRENCY").strip() or DEFAULT_CURRENCY).upper()


def money_word():
    return WORDS.get(currency(), currency())


def unit():
    return UNITS.get(currency(), currency())


def locale():
    return localenv.get("DIABLO_LOCALE").strip() or DEFAULT_LOCALE


def language_list():
    found = [word.strip() for word in localenv.get("DIABLO_OWNER_LANGUAGES").split(",") if word.strip()]
    return found or DEFAULT_LANGUAGES.split(",")


def languages():
    """The languages he speaks, as a sentence part: English, Japanese and Danish."""
    found = language_list()
    return found[0] if len(found) == 1 else ", ".join(found[:-1]) + " and " + found[-1]


def first_language():
    return language_list()[0]


def tokens():
    from . import fleet

    work = fleet.work_host()
    return {
        "{owner}": called(),
        "{Owner}": cap(),
        "{owner_full}": full_name(),
        "{title}": title(),
        "{Title}": title()[:1].upper() + title()[1:],
        "{money}": money_word(),
        "{city}": city(),
        "{languages}": languages(),
        "{first_language}": first_language(),
        "{desktop}": fleet.by_role("desktop") or "the desktop box",
        "{standby}": fleet.by_role("standby") or "the standby box",
        "{main_hub}": fleet.main_hub(),
        "{work_box}": work or "a T3 box that is up",
        "{work_example}": work or "the server",
        "{hub_port}": str(localenv.port("DIABLO_HUB_PORT", 8755)),
        "{desktop_repo}": (localenv.get("DIABLO_DESKTOP_REPO") or "Projects/diablo").removeprefix("~/"),
    }


def fill(text):
    for token, value in tokens().items():
        text = text.replace(token, value)
    return text


def fill_all(value):
    """fill() over every string in a tool list, a schema or any nest of dicts and lists."""
    if isinstance(value, str):
        return fill(value)
    if isinstance(value, dict):
        return {key: fill_all(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(fill_all(item) for item in value)
    return value
