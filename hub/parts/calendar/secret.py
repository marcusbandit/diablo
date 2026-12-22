"""The key of an account: the password, the secret address or the tokens. They stand with those of his connections."""

from ... import localenv
from ..connections import keyring
from ..connections.wire import Problem

FEED, FEED_KEY = "feed", "DIABLO_CALENDAR_ICS"


def named(account_id):
    """What an account is called in the file with the keys. No connection has a hyphen in its id."""
    return f"calendar-{account_id}"


def fed():
    """The secret address in the hub's local.env, or nothing."""
    return localenv.get(FEED_KEY).strip()


def of(account):
    return fed() if account["id"] == FEED else keyring.get(named(account["id"]), account["address"])


def usable():
    """Raises Problem while no key can be kept or dropped, so that no account is left without its key or a key without its account."""
    if not keyring.usable():
        raise Problem("keys")


def put(account, secret, about=None):
    keyring.put(named(account["id"]), account["address"], secret, about)


def drop(account):
    keyring.drop(named(account["id"]))
