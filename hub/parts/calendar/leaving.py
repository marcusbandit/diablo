"""What his sessions go without once the hub has his calendars itself."""

from ... import duty, settings
from . import signing, store
from .words import SETTINGS

CONNECTOR = "claude.ai Google Calendar"


def connectors():
    """The claude.ai connector of Google Calendar, once an account of his there is signed in and can be written to (the hook
    "connectors left out"): its name and what to use instead. An address that can only be read, or a sign in that ended, leaves it in, and so does the hub
    standing by, which can write to none of them. The hub cannot see whose account the connector has: when it is another one of
    his, he keeps both with the setting calendar.connector."""
    if duty.is_standby() or settings.is_on(settings.get("calendar.connector") or SETTINGS["calendar.connector"]):
        return {}
    for account in store.accounts():
        if account["kind"] == signing.GOOGLE and account["problem"] != "signed_out" and any(each["writes"] for each in store.calendars(account["id"])):
            return {CONNECTOR: "his calendars are kept by the hub: use calendar_agenda, calendar_find, calendar_create, calendar_move, calendar_cancel and calendar_answer."}
    return {}
