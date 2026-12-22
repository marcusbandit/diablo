from ...part import NUMBER, Loop, Pack, Part, Row, Screen, check, component
from .settings import SETTINGS
from .tools import TOOLS


def ready():
    from . import seats

    return seats.ready()


PART = Part(
    id="meetings",
    title="Online meetings",
    order=319,
    needs=(component("dialogue"), component("connections"), component("browser"), check("meetings", ready, "to be set up on the Meetings page of the web app")),
    settings=SETTINGS,
    tables=".store:TABLES",
    tools=TOOLS,
    screens=(Screen("meetings", "Meetings", icon="meeting", words="online meeting video google meet zoom teams notes minutes", place=45, setup=True),),
    page=(Row("meetings.most_hours", "himself", "Longest online meeting", NUMBER, low=1, high=8, step=1, unit="h"),),
    routes=".routes:router",
    setup=("/v1/meetings", "/v1/meetings/setup"),
    kept=("/v1/meetings/leave", "/v1/meetings/coming/{meeting}"),
    his=("meetings.*",),
    offers={"ordered": ".ordered"},
    hooks={"restart reasons": ".sitting:restart_reasons", "setting changed": ".sitting:setting"},
    loops=(Loop("online meetings", ".sitting:keep", unfinished=".sitting:unfinished"), Loop("the seat in meetings", ".setup:keep")),
    packs=(
        Pack(
            name="meetings",
            what="sitting in an online meeting for him",
            when="he wants you to join an online meeting, a video call or a link to one, or to take notes there, or asks what was said in one you were in",
            tools=("meeting_join", "meeting_follow", "calendar_find"),
            text=".charter:pack",
            order=118,
        ),
    ),
    doc="docs/meetings.md",
)
