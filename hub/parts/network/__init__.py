from ...part import Panel, Part, program
from .settings import SETTINGS

PART = Part(
    id="network",
    title="Network panel",
    order=240,
    needs=(
        program("tailscale"),
    ),
    modules=("network",),
    panels=(Panel("home", "network", order=10),),
    settings=SETTINGS,
)
