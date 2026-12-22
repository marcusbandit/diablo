from ...part import Part
from .tools import TOOLS

PART = Part(
    id="groceries",
    title="Shopping list",
    order=300,
    modules=("groceries",),
    tools=TOOLS,
    packs=("food",),
    used=("groceries",),
)
