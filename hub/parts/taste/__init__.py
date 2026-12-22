from ...part import Part
from .tools import TOOLS

PART = Part(
    id="taste",
    title="His taste",
    order=310,
    modules=("taste",),
    tools=TOOLS,
    packs=("food",),
    used=("tastes",),
)
