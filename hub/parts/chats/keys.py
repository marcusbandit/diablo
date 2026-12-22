"""The tokens of the chat apps. They are in the keyring of the connections, a file only the hub reads, so no route that lists or
writes settings has them, no backup and no prompt."""

from ..connections import keyring


def put(app, address, values):
    """Keeps what he typed for this app, for that address alone."""
    keyring.put(f"chat {app}", address, dict(values))


def of(app, address):
    """What he typed for this app, by the name of each field."""
    held = keyring.get(f"chat {app}", address)
    return dict(held) if isinstance(held, dict) else {}


def drop(app):
    keyring.drop(f"chat {app}")
