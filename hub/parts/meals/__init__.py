from ...part import Loop, Part

PART = Part(
    id="meals",
    title="Meals",
    order=290,
    modules=("meals",),
    packs=("food",),
    loops=(Loop("meal sorter"),),
    used=("meals",),
)
