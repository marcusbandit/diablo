from ...part import Loop, Part, component
from .settings import SETTINGS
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
    loops=(Loop("Health Connect meals", "...modules.mealsync:run"),),
    settings=SETTINGS,
    doc="docs/health.md",
    keys=("health",),
)
