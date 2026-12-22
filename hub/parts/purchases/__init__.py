from ...part import Loop, Part, component

PART = Part(
    id="purchases",
    title="Buying for him",
    order=170,
    needs=(
        component("food"),
    ),
    modules=("purchase",),
    loops=(Loop("order tracking"),),
    doc="docs/purchases.md",
)
