from ...part import Loop, Module, Panel, Part, component
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="health",
    title="Health from the phone and watch",
    order=150,
    needs=(
        component("phone"),
    ),
    modules=(Module("health", "...modules.health", order=80),),
    tools=TOOLS,
    loops=(Loop("Health Connect meals", "...modules.healthdata:meals_loop"),),
    panels=(Panel("meals", "health", order=10),),
    settings=SETTINGS,
    doc="docs/health.md",
    hooks={"health records": ".store:health_records", "rows replaced": ".store:forget"},
    offers={"health": "...modules.health", "healthdata": "...modules.healthdata", "store": ".store"},
    tables=".store:TABLES",
    routes=".routes:router",
    keys=("health",),
)
