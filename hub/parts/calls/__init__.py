from ...part import NUMBER, Loop, Pack, Part, Row, Screen, check, component
from .settings import SETTINGS
from .tools import TOOLS


def ready():
    from . import calling

    return calling.ready()


PART = Part(
    id="calls",
    title="Phone calls",
    order=318,
    needs=(component("dialogue"), component("connections"), check("calls", ready, "to be set up on the Calls page of the web app")),
    settings=SETTINGS,
    tables=".store:TABLES",
    tools=TOOLS,
    screens=(Screen("calls", "Calls", icon="call", words="phone call ring dial number telephone", place=45, setup=True),),
    page=(
        Row("calls.month_cap", "himself", "Monthly limit for phone calls", NUMBER, low=0, high=100, step=1, unit="€"),
        Row("calls.most_minutes", "himself", "Longest phone call", NUMBER, low=1, high=30, step=1, unit="min"),
    ),
    routes=".routes:router",
    setup=("/v1/calls", "/v1/calls/account"),
    kept=("/v1/calls/hang-up",),
    his=("calls.*",),
    offers={"ordered": ".ordered"},
    hooks={"restart reasons": ".calling:restart_reasons", "setting changed": ".calling:setting"},
    loops=(Loop("phone calls", ".calling:keep", unfinished=".calling:unfinished"),),
    packs=(
        Pack(
            name="calls",
            what="calling somebody on the phone",
            when="he asks for somebody to be called, or for something that takes a phone call, or asks about a call you made",
            tools=("call_make", "call_follow"),
            text=".charter:pack",
            order=117,
        ),
    ),
    doc="docs/calls.md",
)
