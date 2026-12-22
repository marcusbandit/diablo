from ... import fleet
from ...part import Loop, Part, check

PART = Part(
    id="selftest",
    title="Self-test",
    order=250,
    needs=(
        check("fleet", fleet.others, "another machine in DIABLO_FLEET"),
    ),
    modules=("selftest",),
    loops=(Loop("self-test"),),
    switch="DIABLO_SELFTEST",
    doc="docs/selftest.md",
)
