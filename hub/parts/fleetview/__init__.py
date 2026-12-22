from ...part import Module, Panel, Part, setting
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="fleetview",
    title="Fleet viewer",
    order=30,
    needs=(
        setting("fleet.url", "DIABLO_FLEET_URL or the fleet.url setting, the fleet viewer's address"),
    ),
    modules=(Module("machines", "...modules.machines", order=170),),
    tools=TOOLS,
    packs=("fleet",),
    panels=(Panel("home", "machines", order=30),),
    hooks={
        "phone report": "...fleetview:ask_phone",
    },
    settings=SETTINGS,
    keys=("fleet",),
)
