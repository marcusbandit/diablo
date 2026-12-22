"""What the prompts say while this part is on."""

from ...part import Passage


def api():
    """What the prompt of the API brain says of it (hub/agent.py)."""
    return (Passage("hands", "hue_light", order=10),)
