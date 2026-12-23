from ...part import Loop, Module, Part, Uses, any_of, component
from .tools import TOOLS

PART = Part(
    id="purchases",
    title="Buying for him",
    order=170,
    needs=(
        any_of(component("food"), component("browser"), label="food, or his own browser"),
    ),
    modules=(Module("purchase", ".purchase", order=50),),
    tools=TOOLS,
    routes=".routes:router",
    charter=".charter:CHARTER",
    loops=(Loop("order tracking", ".purchase:run"),),
    uses=(Uses("food.orders", "Food orders", "food.pizza_model", "food.pizza_effort"),),
    doc="docs/purchases.md",
)
