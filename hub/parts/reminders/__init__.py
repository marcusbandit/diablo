from ...part import Loop, Part, program
from .settings import SETTINGS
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
    loops=(Loop("due reminders", "...duereminders:run"),),
    hooks={"notice": "...duereminders:notice"},
    settings=SETTINGS,
    doc="reminders/README.md",
)
