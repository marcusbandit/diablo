"""Which messages of the hub's go to Telegram too: the ones for a turn he wrote there, or all of them with the
delivery.telegram setting on "all"."""

from ... import deliver, settings

MODES = ("replies", "all")


def mode():
    value = str(settings.get("delivery.telegram") or "replies").strip().lower()
    return value if value in MODES else "replies"


def wanted(origin=""):
    return mode() == "all" or deliver.from_telegram(origin)
