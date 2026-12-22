from ...part import Loop, Part, Row
from .settings import SETTINGS

PART = Part(
    id="spendwatch",
    title="Spend watch",
    order=260,
    loops=(Loop("spend watch", "...spendwatch:run"),),
    switch="DIABLO_SPENDWATCH",
    settings=SETTINGS,
    doc="docs/api.md",
    page=(
        Row("usage.watch", "speaks", "Warns before a service runs out"),
    ),
    keys=("usage",),
)
