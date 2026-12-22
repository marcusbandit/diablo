from ...part import Loop, Module, Panel, Part, Topic, component
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="health",
    title="Health from the phone and watch",
    order=150,
    needs=(
        component("phone"),
    ),
    modules=(Module("health", ".health", order=80),),
    tools=TOOLS,
    loops=(Loop("Health Connect meals", ".healthdata:meals_loop"),),
    panels=(Panel("meals", "health", order=10),),
    settings=SETTINGS,
    doc="docs/health.md",
    hooks={"health records": ".store:health_records", "rows replaced": ".store:forget"},
    offers={"health": ".health", "healthdata": ".healthdata", "store": ".store"},
    tables=".store:TABLES",
    routes=".routes:router",
    keys=("health",),
    topics=(Topic("health", "training, sleep, steps or his body", 160),),
)
