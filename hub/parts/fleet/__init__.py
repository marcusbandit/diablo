from ... import fleet
from ...part import Part, check, program

PART = Part(
    id="fleet",
    title="Machines over ssh",
    order=20,
    needs=(
        check("fleet", fleet.others, "another machine in DIABLO_FLEET"),
        program("ssh"),
    ),
    tools=("fleet_run", "fleet_fetch", "fleet_put"),
    packs=("fleet",),
    doc="docs/components.md",
)
