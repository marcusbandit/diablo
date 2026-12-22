from ...part import Loop, Part, role
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="desktop",
    title="His desk",
    order=40,
    needs=(
        role("desktop"),
    ),
    tools=TOOLS,
    packs=("screen", "voice"),
    loops=(Loop("proactive offers"), Loop("interviews"), Loop("spoken check-ins")),
    settings=SETTINGS,
    doc="docs/presence.md",
)
