from ...part import Part, setting

PART = Part(
    id="hue",
    title="Hue lights",
    order=70,
    needs=(
        setting("hue_bridge_ip"),
        setting("hue_app_key"),
    ),
    modules=("lights",),
    tools=("hue_light",),
    doc="docs/setup.md",
    keys=("hue_bridge_ip", "hue_app_key"),
)
