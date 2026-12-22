from ... import fleet
from ...part import Part, check, program
from .tools import TOOLS

PART = Part(
    id="fleet",
    title="Machines over ssh",
    order=20,
    needs=(
        check("fleet", fleet.others, "another machine in DIABLO_FLEET"),
        program("ssh"),
    ),
    tools=TOOLS,
    packs=("fleet",),
    doc="docs/components.md",
)
