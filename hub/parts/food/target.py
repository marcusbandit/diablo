"""The kcal he set as his target for a day, as the other parts read and keep it."""

from ... import settings

KEY = "food.target_kcal"


def kcal():
    """What he wrote, or an empty text."""
    return settings.get(KEY)


def keep(value):
    settings.set_setting(KEY, value)
