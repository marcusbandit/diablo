from ...part import Module, Panel, Part, Step, Topic, setting
from .tools import TOOLS

PART = Part(
    id="hue",
    title="Hue lights",
    order=70,
    needs=(
        setting("hue_bridge_ip"),
        setting("hue_app_key"),
    ),
    modules=(Module("lights", ".lights", order=110, today=30),),
    tools=TOOLS,
    panels=(Panel("home", "lights", order=20),),
    quick=".quick:QUICK",
    hooks={
        "api prompt": ".charter:api",
        "room now": ".quick:room",
        "step hue_light": ".quick:step",
        "touched hue_light": ".quick:slot",
        "card hue_light": ".quick:shown",
    },
    offers={"hue": ".hue"},
    doc="docs/setup.md",
    routes=".routes:router",
    keys=("hue_bridge_ip", "hue_app_key", "hue_lamps"),
    topics=(Topic("lights", "the lights or lamps", 40),),
    steps=(Step("lights", "lights", "the lights"),),
)
