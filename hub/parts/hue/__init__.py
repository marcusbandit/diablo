from ...part import Module, Panel, Part, setting
from .tools import TOOLS

PART = Part(
    id="hue",
    title="Hue lights",
    order=70,
    needs=(
        setting("hue_bridge_ip"),
        setting("hue_app_key"),
    ),
    modules=(Module("lights", "...modules.lights", order=110, today=30),),
    tools=TOOLS,
    panels=(Panel("home", "lights", order=20),),
    offers={"hue": "...hue"},
    doc="docs/setup.md",
    routes=".routes:router",
    keys=("hue_bridge_ip", "hue_app_key"),
)
