from ...part import Loop, Part, program
from .tools import TOOLS

PART = Part(
    id="reminders",
    title="Reminders",
    order=210,
    needs=(
        program("remind", "DIABLO_REMIND_BIN", "~/.local/bin/remind"),
    ),
    modules=("reminders",),
    tools=TOOLS,
    loops=(Loop("due reminders"),),
    doc="reminders/README.md",
)
