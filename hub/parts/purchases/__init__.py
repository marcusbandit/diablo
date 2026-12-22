from ...part import Loop, Module, Part, component
from .tools import TOOLS

PART = Part(
    id="purchases",
    title="Buying for him",
    order=170,
    needs=(
        component("food"),
    ),
    modules=(Module("purchase", "...modules.purchase", order=50),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    loops=(Loop("order tracking", "...modules.purchase:run"),),
    doc="docs/purchases.md",
)
