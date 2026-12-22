from ...part import Loop, Module, Panel, Part, Reply, Row, program
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="reminders",
    title="Reminders",
    order=210,
    needs=(
        program("remind", "DIABLO_REMIND_BIN", "~/.local/bin/remind"),
    ),
    modules=(Module("reminders", "...modules.reminders", order=120, today=40),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    loops=(Loop("due reminders", "...duereminders:run"), Loop("schedules", ".schedules:run")),
    hooks={
        "turn note": ".turns:note",
        "reminders open": "...duereminders:open_note",
        "notice": "...duereminders:notice",
        "card question": "...duereminders:card_question",
        "question": "...duereminders:on_question",
        "action reminder": "...duereminders:answer",
        "action schedule": ".cards:take",
        "own card": ".cards:own",
        "reminders ahead": "...modules.reminders:_upcoming",
        "reply awaited": "...duereminders:waits_for_reply",
    },
    offers={"reminders": "...modules.reminders", "duereminders": "...duereminders"},
    panels=(Panel("home", "reminders", order=40),),
    settings=SETTINGS,
    tables=".tables:TABLES",
    routes=".routes:router",
    doc="reminders/README.md",
    page=(
        Row("reminders.speak", "speaks", "Reads reminders aloud"),
        Row("upcoming.enabled", "speaks", "Mentions what is coming up"),
    ),
    keys=("reminders",),
    replies=(Reply(".said:reminded", 30), Reply(".said:carded", 55)),
)
