from ...part import Loop, Part, program

PART = Part(
    id="reminders",
    title="Reminders",
    order=210,
    needs=(
        program("remind", "DIABLO_REMIND_BIN", "~/.local/bin/remind"),
    ),
    modules=("reminders",),
    loops=(Loop("due reminders"),),
    doc="reminders/README.md",
)
