from ...models import EFFORT, OPUS
from ...part import Field, Loop, Part, Trigger, Uses, component
from .tools import TOOLS

PART = Part(
    id="orders",
    title="Standing orders",
    order=215,
    needs=(
        component("reminders"),
    ),
    tools=TOOLS,
    loops=(Loop("standing orders", ".later:run"), Loop("connection looks", ".polling:run")),
    triggers=(
        Trigger("connection.poll", "A connection has something new", "A tool of one of his connections, called every so often as look says, lists something it did not before.",
                fields=(Field("text", "Contains"),), order=60),
        Trigger("web.hook", "A web address is called", "A program called one of the web addresses he made on the Schedules page, by its name. The text is what it sent.",
                fields=(Field("hook", "Address"), Field("text", "Contains")), who="hook", order=70),
    ),
    hooks={
        "happened": ".taking:happened",
        "waited for": ".taking:waited_for",
        "run order": ".running:way",
        "action order": ".cards:take",
        "action order step": ".later:take",
        "own card": ".cards:own",
    },
    uses=(Uses("orders.judge", "Fits a standing order", "orders.judge.model", "orders.judge.effort"),),
    settings={"orders.judge.model": OPUS, "orders.judge.effort": EFFORT},
    keys=("orders",),
    tables=".store:TABLES",
    routes=".routes:router",
    open_routes=".hookroutes:opened",
    doc="docs/orders.md",
)
