from ...part import Part
from .tools import TOOLS

PART = Part(
    id="artifacts",
    title="Artifacts",
    order=315,
    tools=TOOLS,
    packs=("artifacts",),
    routes=".routes:router",
    doc="docs/artifacts.md",
)
