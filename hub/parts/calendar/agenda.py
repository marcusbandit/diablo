"""All his calendars as one: the same thing in two of them is there once."""

import datetime as dt
import time
from urllib.parse import urlsplit

from ... import owner, parts, upcoming
from . import secret, store

LATE_S = 3600


def merged(found):
    """Each thing once. One he may change, then one with more in it, stands for the others."""
    kept, seen = {}, {}
    for each in found:
        when = each["start"] if each["start"] is not None else each["day"]
        names = [(when, "title", upcoming.bare(each["title"]))] + ([(when, "uid", each["uid"])] if each["uid"] else [])
        first = next((seen[name] for name in names if name in seen), None)
        at = len(kept) if first is None else first
        if first is None or _worth(each) > _worth(kept[at]):
            kept[at] = each
        for name in names:
            seen.setdefault(name, at)
    return list(kept.values())


def _worth(each):
    return (each["writes"], each["his"], bool(each["place"]), bool(each["note"]))


def between(first, last):
    """What happens on the days from first to last (ISO), without what he said no to."""
    return merged(each for each in store.events(first, last) if each["answer"] != "no")


def entries(first=None, last=None):
    """His calendars for whoever asks the parts for calendar entries, such as what comes up (the hook "calendar")."""
    zone = owner.zone()
    out = []
    for each in between(first or "0001-01-01", last or "9999-12-31"):
        start, end = (dt.datetime.fromtimestamp(each[name], zone) if each["start"] is not None else None for name in ("start", "end"))
        out.append({"kind": "event", "title": each["title"], "day": each["day"], "until": each["last"] if each["last"] != each["day"] else "",
                    "at": f"{start:%H:%M}" if start else "", "end": f"{end:%H:%M}" if end and end > start else "", "starts": each["start"], "uid": each["uid"] or each["series"] or each["key"], "one": each["key"], "source": each["in"], "repeats": bool(each["series"]), "color": each["color"],
                    "ref": "", "note": each["place"], "unconfirmed": each["maybe"] or each["answer"] in ("open", "maybe"),
                    "asked": not each["his"] and each["answer"] not in ("yes", "maybe"), "theirs": not each["his"] and each["answer"] in ("yes", "maybe")})
    return out


def state():
    """How far his calendars can be believed (the hook "calendars read"): whether a Google one is among them, whether all
    of each could be read, and the names of the accounts not reached for an hour. It answers with the part off too: a calendar
    he connected and that nobody reads any more is not a free day."""
    now, accounts = time.time(), store.accounts()
    if not parts.running("calendar"):
        return {"google": False, "whole": not accounts and not secret.fed(), "late": []}
    on = [each for each in store.calendars() if each["shown"]]
    old = {each["account"] for each in on if each["synced"] and now - each["synced"] > LATE_S}
    waiting = any(account["checked"] is None for account in accounts) or secret.fed() and not any(account["id"] == secret.FEED for account in accounts)
    return {"google": any(is_google(account) for account in accounts), "whole": not waiting and all(each["whole"] and each["synced"] for each in on),
            "late": [account["name"] for account in accounts if account["id"] in old]}


def is_google(account):
    return account["kind"] == "google" or account["id"] == "feed" or f".{urlsplit(account['address']).hostname or ''}".endswith(".google.com")
