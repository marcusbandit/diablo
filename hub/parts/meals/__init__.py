from ...part import Loop, Part, Uses

PART = Part(
    id="meals",
    title="Meals",
    order=290,
    modules=("meals",),
    packs=("food",),
    loops=(Loop("meal sorter"),),
    uses=(Uses("meals.photos", "Meal photos", "meals.photo_model", "meals.photo_effort", beside="phone"),),
    used=("meals",),
    keys=("meals",),
)
