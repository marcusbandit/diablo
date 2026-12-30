from ...part import Card, Loop, Module, Panel, Part, Reply, Row, Screen, program
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="reminders",
    title="Reminders",
    order=210,
    needs=(
        program("remind", "DIABLO_REMIND_BIN", "~/.local/bin/remind"),
    ),
    modules=(Module("reminders", ".reminders", order=120, today=40),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    loops=(Loop("due reminders", ".duereminders:run"), Loop("schedules", ".schedules:run"), Loop("promises", ".promises:run"),
           Loop("reminder planning", ".replan:run")),
    hooks={
        "turn note": ".turns:note",
        "awaits his line": ".said:awaits",
        "reminders open": ".duereminders:open_note",
        "notice": ".duereminders:notice",
        "card question": ".duereminders:card_question",
        "card goes": ".duereminders:goes",
        "question": ".duereminders:on_question",
        "told together": ".duereminders:told_together",
        "not now": ".duereminders:elsewhere",
        "words by now": ".duereminders:by_now",
        "no longer needed": (".duereminders:settled_since", ".replan:no_longer"),
        "action reminder": ".duereminders:answer",
        "action schedule": ".cards:take",
        "own card": ".cards:own",
        "reminders ahead": ".reminders:_upcoming",
        "reply awaited": ".duereminders:waits_for_reply",
    },
    offers={"reminders": ".reminders", "duereminders": ".duereminders"},
    panels=(Panel("home", "reminders", order=40),),
    screens=(Screen("schedules", "Schedules", icon="calendar", words="reminders send later repeat cron", place=30),),
    settings=SETTINGS,
    tables=".tables:TABLES",
    routes=".routes:router",
    doc="reminders/README.md",
    page=(
        Row("reminders.speak", "speaks", "Reads reminders aloud"),
        Row("upcoming.enabled", "speaks", "Mentions what is coming up"),
    ),
    keys=("reminders",),
    cards=(Card("reminder"),),
    replies=(Reply(".said:reminded", 30), Reply(".said:carded", 55)),
)
