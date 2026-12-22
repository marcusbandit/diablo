from ...part import Loop, Part, component
from .tools import TOOLS

PART = Part(
    id="health",
    title="Health from the phone and watch",
    order=150,
    needs=(
        component("phone"),
    ),
    modules=("health",),
    tools=TOOLS,
    loops=(Loop("Health Connect meals"),),
    doc="docs/health.md",
    keys=("health",),
)
