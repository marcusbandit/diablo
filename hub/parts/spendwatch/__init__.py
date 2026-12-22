from ...part import Loop, Part

PART = Part(
    id="spendwatch",
    title="Spend watch",
    order=260,
    loops=(Loop("spend watch"),),
    switch="DIABLO_SPENDWATCH",
    doc="docs/api.md",
)
