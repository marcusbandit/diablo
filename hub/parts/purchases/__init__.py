from ...part import Loop, Part, component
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
    doc="docs/purchases.md",
)
