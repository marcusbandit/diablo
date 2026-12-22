from ...part import Loop, Part, Row, program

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
    page=(
        Row("reminders.speak", "speaks", "Reads reminders aloud"),
        Row("upcoming.enabled", "speaks", "Mentions what is coming up"),
    ),
    keys=("reminders",),
)
