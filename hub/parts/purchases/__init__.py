from ...part import Loop, Part, Uses, component

PART = Part(
    id="purchases",
    title="Buying for him",
    order=170,
    needs=(
        component("food"),
    ),
    modules=("purchase",),
    loops=(Loop("order tracking"),),
    uses=(Uses("food.orders", "Food orders", "food.pizza_model", "food.pizza_effort"),),
    doc="docs/purchases.md",
)
