from ...part import ACT, Tool

TOOLS = (
    Tool(name="hue_light", does=ACT, run=".hue:tool", label="lights", private=False, locked=True, loaded=5, busy="the lights", refreshes="lights", order=90),
)
