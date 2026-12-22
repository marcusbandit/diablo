from ...part import Loop, Part, Row, any_of, setting, t3
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="t3",
    title="T3 Code",
    order=60,
    needs=(
        any_of(t3(), setting("t3.environments"), label="a machine with t3 in DIABLO_FLEET"),
    ),
    tools=TOOLS,
    packs=("t3", "t3-*"),
    loops=(Loop("T3 links", "...watch:keep_links"), Loop("T3 watches", "...watch:run"), Loop("T3 threads", "...t3threads:run")),
    rooms=("projects",),
    settings=SETTINGS,
    doc="docs/components.md",
    page=(
        Row("checkins.t3", "speaks", "Tells you when T3 Code needs you"),
    ),
    keys=("t3",),
)
