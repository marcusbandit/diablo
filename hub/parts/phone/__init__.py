from ...part import Loop, Part, Row, setting
from .settings import SETTINGS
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
    settings=SETTINGS,
    doc="docs/phone.md",
    page=(
        Row("bedtime.reading", "speaks", "Bedtime reminder"),
        Row("wake.routine", "speaks", "Wakes you up"),
    ),
    keys=("bedtime", "wake", "phone"),
)
