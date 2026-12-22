from ...models import EFFORT, OPUS
from ...part import Loop, Part, Uses, component
from .tools import TOOLS

PART = Part(
    id="orders",
    title="Standing orders",
    order=215,
    needs=(
        component("reminders"),
    ),
    tools=TOOLS,
    loops=(Loop("standing orders", ".later:run"),),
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
    open_routes=".gateway:opened",
    doc="docs/orders.md",
)
