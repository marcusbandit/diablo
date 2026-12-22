"""What the prompts say while this part is on."""

from ... import fleet
from ...part import Passage

DESKTOP = fleet.by_role("desktop")


def api():
    """What the prompt of the API brain says of it (hub/agent.py)."""
    return (Passage("wake", f", and you can wake the desktop{f', {DESKTOP},' if DESKTOP else ''} with fleet_power"),)
