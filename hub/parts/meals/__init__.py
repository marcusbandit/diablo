from ...part import Loop, Part
from .tools import TOOLS

PART = Part(
    id="meals",
    title="Meals",
    order=290,
    modules=("meals",),
    tools=TOOLS,
    packs=("food",),
    loops=(Loop("meal sorter"),),
    used=("meals",),
)
