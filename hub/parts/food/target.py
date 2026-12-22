"""The kcal he set as his target for a day, as the other parts ask for it."""

from ... import settings


def kcal():
    """What he wrote, or an empty text."""
    return settings.get("food.target_kcal")
