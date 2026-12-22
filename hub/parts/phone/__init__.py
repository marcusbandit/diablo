from ...part import Loop, Part, setting
from .tools import TOOLS

PART = Part(
    id="phone",
    title="His phone",
    order=140,
    needs=(
        setting("phone.received", "a phone whose Diablo app has checked in"),
    ),
    modules=("phone",),
    tools=TOOLS,
    packs=("phone",),
    loops=(Loop("bedtime"), Loop("wake-up")),
    doc="docs/phone.md",
)
