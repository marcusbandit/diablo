from ...part import Module, Part, component
from .tools import TOOLS

PART = Part(
    id="parcels",
    title="Parcels",
    order=110,
    needs=(
        component("mail"),
    ),
    modules=(Module("parcels", "...modules.parcels", order=140),),
    tools=TOOLS,
    doc="docs/parcels.md",
)
