from ...part import Part, folder

PART = Part(
    id="vault",
    title="Notes vault",
    order=230,
    needs=(
        folder("DIABLO_BRAIN", "~/Obsidian/Agent"),
    ),
    tools=("brain_search", "brain_read", "brain_log"),
)
