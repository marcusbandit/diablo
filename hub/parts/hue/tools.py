from ...part import Tool

TOOLS = (
    Tool(name="hue_light", run="...hue:tool", label="lights", private=False, locked=True, loaded=5, busy="the lights", refreshes="lights", order=90),
)
