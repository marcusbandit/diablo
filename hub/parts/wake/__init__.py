from ... import fleet
from ...part import Part, check, component
from .tools import TOOLS


def wakes():
    host = fleet.by_role("desktop")
    box = fleet.find(host) if host else None
    return bool(box and box.mac and box.t3)


PART = Part(
    id="wake",
    title="Wake the desktop for T3 work",
    order=50,
    needs=(
        check("desktop wake", wakes, "a desktop in DIABLO_FLEET with t3 and wake=MAC"),
        component("t3"),
    ),
    tools=TOOLS,
    hooks={
        "api prompt": ".charter:api",
    },
    quick=".quick:QUICK",
    keys=("boot", "fleet.*.mac"),
)
