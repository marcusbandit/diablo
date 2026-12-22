from ...part import ACT, Tool

TOOLS = (
    Tool(name="wake_desktop", does=ACT, run=".waking:wake", label="the desktop", private=False, locked=False, loaded=0, brain="session",
         order=1030),
)
