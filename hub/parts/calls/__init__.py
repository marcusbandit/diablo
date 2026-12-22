from ...part import Part, component

PART = Part(
    id="calls",
    title="Phone calls",
    needs=(component("dialogue"),),
)
