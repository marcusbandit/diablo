from ...part import Part, any_of, program, role, setting
from .tools import TOOLS

PART = Part(
    id="people",
    title="People in his photos",
    order=200,
    needs=(
        any_of(setting("people.host"), role("desktop"), label="a desktop in DIABLO_FLEET"),
        program("ssh"),
    ),
    modules=("people",),
    tools=TOOLS,
    packs=("people",),
    doc="docs/people.md",
    keys=("people",),
)
