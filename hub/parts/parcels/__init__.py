from ...part import Part, component

PART = Part(
    id="parcels",
    title="Parcels",
    order=110,
    needs=(
        component("mail"),
    ),
    modules=("parcels",),
    doc="docs/parcels.md",
)
