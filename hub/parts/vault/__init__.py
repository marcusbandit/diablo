from ...part import Part, folder
from .tools import TOOLS

PART = Part(
    id="vault",
    title="Notes vault",
    order=230,
    needs=(
        folder("DIABLO_BRAIN", "~/Obsidian/Agent"),
    ),
    tools=TOOLS,
    charter=".charter:CHARTER",
    hooks={
        "api prompt": ".charter:api",
        "notes": "...brain:search",
    },
)
