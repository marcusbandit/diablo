from ...part import Part, component
from .tools import TOOLS

PART = Part(
    id="parcels",
    title="Parcels",
    order=110,
    needs=(
        component("mail"),
    ),
    modules=("parcels",),
    tools=TOOLS,
    doc="docs/parcels.md",
)
