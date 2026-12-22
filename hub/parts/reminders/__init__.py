from ...part import Loop, Part, Row, program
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
    loops=(Loop("due reminders", "...duereminders:run"), Loop("schedules", ".schedules:run")),
    hooks={"notice": "...duereminders:notice"},
    settings=SETTINGS,
    tables=".tables:TABLES",
    routes=".routes:router",
    doc="reminders/README.md",
    page=(
        Row("reminders.speak", "speaks", "Reads reminders aloud"),
        Row("upcoming.enabled", "speaks", "Mentions what is coming up"),
    ),
    keys=("reminders",),
)
