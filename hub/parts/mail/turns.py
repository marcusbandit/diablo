"""What his mail adds to a turn."""

from . import mailbox


def news():
    """The important mail he has not opened. Each is named once, ever (hub/parts/mail/mailack.py)."""
    text, ids = mailbox.note_for_turn()
    return (text, lambda said: mailbox.heard(ids) if said else mailbox.unheard(ids), "a mail you received") if text else None
