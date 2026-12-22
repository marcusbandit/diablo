from ...part import Loop, Part
from .settings import SETTINGS

PART = Part(
    id="spendwatch",
    title="Spend watch",
    order=260,
    loops=(Loop("spend watch"),),
    switch="DIABLO_SPENDWATCH",
    settings=SETTINGS,
    doc="docs/api.md",
)
