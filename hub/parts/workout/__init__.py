from ...part import Part


def trained():
    from ...modules import workout

    return workout.used()


PART = Part(
    id="workout",
    title="Workouts",
    order=280,
    modules=("workout",),
    packs=("health",),
    used=trained,
    keys=("workout",),
)
