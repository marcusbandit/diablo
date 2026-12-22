from ...part import Part, setting
from .tools import TOOLS

PART = Part(
    id="fleetview",
    title="Fleet viewer",
    order=30,
    needs=(
        setting("fleet.url", "DIABLO_FLEET_URL or the fleet.url setting, the fleet viewer's address"),
    ),
    modules=("machines",),
    tools=TOOLS,
    packs=("fleet",),
    keys=("fleet",),
)
