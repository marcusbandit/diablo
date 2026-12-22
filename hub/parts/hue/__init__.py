from ...part import Part, setting
from .tools import TOOLS

PART = Part(
    id="hue",
    title="Hue lights",
    order=70,
    needs=(
        setting("hue_bridge_ip"),
        setting("hue_app_key"),
    ),
    modules=("lights",),
    tools=TOOLS,
    doc="docs/setup.md",
    keys=("hue_bridge_ip", "hue_app_key"),
)
