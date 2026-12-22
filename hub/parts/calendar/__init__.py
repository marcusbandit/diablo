from ...part import Loop, Part, any_of, check, component, env


def connected():
    from . import accounts

    return accounts.any_there()


PART = Part(
    id="calendar",
    title="Calendars",
    order=315,
    needs=(component("connections"), any_of(check("calendar accounts", connected, "a calendar account"), env("DIABLO_CALENDAR_ICS"), label="a calendar he connected")),
    tables=".store:TABLES",
    routes=".routes:router",
    open_routes=".routes:landing",
    setup=("/v1/calendars", "/v1/calendars/doors", "/v1/calendars/sign-in", "/v1/calendars/signed-in", "/v1/calendars/{account_id}", "/v1/calendars/{account_id}/check", "/v1/calendars/{account_id}/{calendar_id}"),
    loops=(Loop("calendars", ".syncing:run"),),
    hooks={"calendar": ".agenda:entries", "calendars read": ".agenda:state"},
    doc="docs/calendar.md",
)
