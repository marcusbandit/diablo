from ...part import Part, program
from .settings import SETTINGS

PART = Part(
    id="network",
    title="Network panel",
    order=240,
    needs=(
        program("tailscale"),
    ),
    modules=("network",),
    settings=SETTINGS,
)
