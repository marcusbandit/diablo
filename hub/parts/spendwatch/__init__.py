from ...part import Loop, Part, Row
from .settings import SETTINGS

PART = Part(
    id="spendwatch",
    title="Spend watch",
    order=260,
    loops=(Loop("spend watch", ".spendwatch:run"),),
    switch="DIABLO_SPENDWATCH",
    hooks={
        "out of credits": ".spendwatch:request_run",
    },
    settings=SETTINGS,
    doc="docs/api.md",
    page=(
        Row("usage.watch", "speaks", "Warns before a service runs out"),
    ),
    keys=("usage.watch", "usage.watch_min"),
)
