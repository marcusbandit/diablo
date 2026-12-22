from ...part import Card, Module, Part, component
from .tools import TOOLS

PART = Part(
    id="parcels",
    title="Parcels",
    order=110,
    needs=(
        component("mail"),
    ),
    modules=(Module("parcels", ".panel", order=140),),
    tools=TOOLS,
    hooks={"news": ".turns:news", "mail came": ".parcels:on_mail", "mail looked": ".parcels:tick"},
    offers={"panel": ".panel"},
    doc="docs/parcels.md",
    keys=("parcels",),
    cards=(Card("parcel", private=True),),
)
