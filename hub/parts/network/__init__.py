from ...part import Part, program

PART = Part(
    id="network",
    title="Network panel",
    order=240,
    needs=(
        program("tailscale"),
    ),
    modules=("network",),
)
