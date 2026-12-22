from ...part import Card, Field, Module, Part, Trigger, component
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
    triggers=(
        Trigger(
            "parcel", "A parcel updates", "A parcel of his was sent or got a step further, by a mail or its carrier.",
            fields=(
                Field("state", "Status", (
                    ("shipped", "Sent"), ("in_transit", "On the way"), ("out_for_delivery", "Out for delivery"), ("pickup", "Ready to pick up"),
                    ("delivered", "Delivered"), ("problem", "Problem"))),
                Field("shop", "Shop"), Field("carrier", "Carrier"),
            ),
            who="shop", order=20,
        ),
    ),
)
