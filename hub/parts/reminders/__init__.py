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
    loops=(Loop("due reminders"), Loop("schedules", ".schedules:run")),
    settings=SETTINGS,
    tables=".tables:TABLES",
    routes=".routes:router",
    doc="reminders/README.md",
)
