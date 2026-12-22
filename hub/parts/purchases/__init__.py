from ...part import Loop, Part, Uses, component
from .tools import TOOLS

PART = Part(
    id="purchases",
    title="Buying for him",
    order=170,
    needs=(
        component("food"),
    ),
    modules=("purchase",),
    tools=TOOLS,
    charter=".charter:CHARTER",
    loops=(Loop("order tracking", "...modules.purchase:run"),),
    uses=(Uses("food.orders", "Food orders", "food.pizza_model", "food.pizza_effort"),),
    doc="docs/purchases.md",
)
