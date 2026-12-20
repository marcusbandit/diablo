"""Who Diablo serves, from this box's local.env (deploy/local.env.example): his name, how the butler
addresses him, his time zone and the peer agent he trusts. `diablo setup` writes them.

Texts that reach a brain or a screen are written with tokens that fill() replaces: {owner} for his
name, {owner_full} for his full name, {title} for how he is addressed, {peer} for the peer agent's
name and {peer_owner} for the person it works for. With no name set they say "your owner", "the
peer agent" and "its owner". The time zone is DIABLO_TIMEZONE, else this box's own.
"""

import os
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import localenv

UNNAMED = "your owner"
DEFAULT_TITLE = "sir"


def name():
    return localenv.get("DIABLO_OWNER_NAME").strip()


def called():
    return name() or UNNAMED


def full_name():
    return localenv.get("DIABLO_OWNER_FULL_NAME").strip() or name()


def title():
    return localenv.get("DIABLO_OWNER_TITLE").strip() or DEFAULT_TITLE


def _valid(wanted):
    try:
        ZoneInfo(wanted)
    except (ZoneInfoNotFoundError, ValueError):
        return ""
    return wanted


def _system_zone():
    found = os.environ.get("TZ", "").lstrip(":")
    if found and _valid(found):
        return found
    try:
        found = Path("/etc/timezone").read_text().strip()
    except OSError:
        found = ""
    if found and _valid(found):
        return found
    try:
        target = str(Path("/etc/localtime").resolve())
    except OSError:
        target = ""
    found = target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else ""
    return found if found and _valid(found) else "UTC"


@lru_cache(maxsize=4)
def _zone_name(wanted):
    return _valid(wanted) or _system_zone()


def zone_name():
    return _zone_name(localenv.get("DIABLO_TIMEZONE").strip())


def zone():
    return ZoneInfo(zone_name())


def peer():
    """The peer agent's name, the one other agent he mails with (DIABLO_MAIL_AGENT is its address)."""
    return localenv.get("DIABLO_PEER_NAME").strip() or "the peer agent"


def peer_owner():
    return localenv.get("DIABLO_PEER_OWNER").strip() or "its owner"


def tokens():
    return {"{owner}": called(), "{owner_full}": full_name() or called(), "{title}": title(), "{peer}": peer(),
            "{peer_owner}": peer_owner()}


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
