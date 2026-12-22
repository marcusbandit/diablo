from ...part import Module, Panel, Part, program
from .settings import SETTINGS

PART = Part(
    id="network",
    title="Network panel",
    order=240,
    needs=(
        program("tailscale"),
    ),
    modules=(Module("network", ".network", order=160),),
    panels=(Panel("home", "network", order=10),),
    settings=SETTINGS,
    offers={"network": ".network"},
)
