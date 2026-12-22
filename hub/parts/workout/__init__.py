from ...part import Part
from .settings import SETTINGS
from .tools import TOOLS


def trained():
    from ...modules import workout

    return workout.used()


PART = Part(
    id="workout",
    title="Workouts",
    order=280,
    modules=("workout",),
    tools=TOOLS,
    packs=("health",),
    used=trained,
    settings=SETTINGS,
    keys=("workout",),
)
