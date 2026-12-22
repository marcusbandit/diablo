from ...part import Part, component

PART = Part(
    id="meetings",
    title="Online meetings",
    needs=(component("dialogue"), component("browser")),
    doc="docs/meetings.md",
)
