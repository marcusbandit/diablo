from ...part import Loop, Part, Uses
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
    uses=(Uses("meals.photos", "Meal photos", "meals.photo_model", "meals.photo_effort", beside="phone"),),
    used=("meals",),
    settings=SETTINGS,
    keys=("meals",),
)
