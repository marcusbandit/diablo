"""What the parcels add to a turn."""

from . import parcels


def news():
    """The parcels that moved since he last heard."""
    text, ids = parcels.note_for_turn()
    return (text, lambda said: parcels.heard(ids) if said else parcels.unheard(ids), "a mail you received") if text else None
