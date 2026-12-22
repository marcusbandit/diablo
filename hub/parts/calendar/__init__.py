from ...part import Loop, Module, Pack, Part, Row, Screen, any_of, check, component, env
from .tools import TOOLS
from .triggers import DECLARED
from .words import SETTINGS


def connected():
    from . import accounts

    return accounts.any_there()


PART = Part(
    id="calendar",
    title="Calendars",
    order=315,
    needs=(component("connections"), any_of(check("calendar accounts", connected, "a calendar account"), env("DIABLO_CALENDAR_ICS"), label="a calendar he connected")),
    tools=TOOLS,
    packs=(Pack(name="calendar", what="his calendars",
                when="the line asks what is planned or when something is, or wants an event made, moved, cancelled or answered", text=".charter:CALENDAR", tools=("calendar_agenda", "calendar_find", "calendar_create", "calendar_move", "calendar_cancel", "calendar_answer"), order=15),),
    tables=".store:TABLES",
    routes=".routes:router",
    open_routes=".routes:landing",
    setup=("/v1/calendars", "/v1/calendars/agenda", "/v1/calendars/doors", "/v1/calendars/sign-in", "/v1/calendars/signed-in", "/v1/calendars/{account_id}", "/v1/calendars/{account_id}/check", "/v1/calendars/{account_id}/{calendar_id}"),
    screens=(Screen("calendars", "Calendars", icon="calendar", words="google outlook icloud caldav agenda", place=42, setup=True),),
    modules=(Module("calendars", ".panel", order=125, today=35),),
    loops=(Loop("calendars", ".syncing:run"),),
    hooks={"calendar": ".agenda:entries", "calendars read": ".agenda:state", "own card": ".doing:own", "action calendar": ".doing:settled",
           "connectors left out": ".leaving:connectors"},
    triggers=DECLARED,
    settings=SETTINGS,
    page=(Row("calendar.connector", "himself", "Uses Google Calendar through Claude too"),),
    doc="docs/calendar.md",
)
