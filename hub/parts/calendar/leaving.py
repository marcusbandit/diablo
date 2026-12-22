"""What his sessions go without once the hub has his calendars itself."""

from . import signing, store

CONNECTOR = "claude.ai Google Calendar"


def connectors():
    """The claude.ai connector of Google Calendar, once an account of his there is signed in and can be written to (the hook
    "connectors left out"): its name and what to use instead. An address that can only be read, or a sign in that ended, leaves it in."""
    for account in store.accounts():
        if account["kind"] == signing.GOOGLE and account["problem"] != "signed_out" and any(each["writes"] for each in store.calendars(account["id"])):
            return {CONNECTOR: "his calendars are kept by the hub: use calendar_agenda, calendar_find, calendar_create, calendar_move, calendar_cancel and calendar_answer."}
    return {}
