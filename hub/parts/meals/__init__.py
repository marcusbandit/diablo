from ...part import Loop, Part
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="meals",
    title="Meals",
    order=290,
    modules=("meals",),
    tools=TOOLS,
    packs=("food",),
    loops=(Loop("meal sorter", "...modules.meals:sorter"),),
    used=("meals",),
    settings=SETTINGS,
)
