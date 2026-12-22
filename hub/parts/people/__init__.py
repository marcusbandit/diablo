from ...part import Module, Pack, Part, any_of, program, role, setting
from .tools import TOOLS

PART = Part(
    id="people",
    title="People in his photos",
    order=200,
    needs=(
        any_of(setting("people.host"), role("desktop"), label="a desktop in DIABLO_FLEET"),
        program("ssh"),
    ),
    modules=(Module("people", "...modules.people", order=100),),
    tools=TOOLS,
    hooks={"shown in turn": "...modules.people:claim"},
    packs=(
        Pack(
            name="people",
            what="photos of people he knows",
            when="the line asks to see a photo or picture of someone, asks who is in a picture, or names, renames or forgets a person in his photos",
            tools=("people_*",),
            text=".charter:PEOPLE",
            order=110,
        ),
    ),
    doc="docs/people.md",
    routes=".routes:router",
    keys=("people",),
)
