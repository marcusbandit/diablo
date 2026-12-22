from ... import fleet
from ...part import Loop, Part, check
from .tools import TOOLS

PART = Part(
    id="selftest",
    title="Self-test",
    order=250,
    needs=(
        check("fleet", fleet.others, "another machine in DIABLO_FLEET"),
    ),
    modules=("selftest",),
    tools=TOOLS,
    loops=(Loop("self-test"),),
    switch="DIABLO_SELFTEST",
    doc="docs/selftest.md",
)
