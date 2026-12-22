from ... import fleet
from ...part import Loop, Part, Uses, check

PART = Part(
    id="selftest",
    title="Self-test",
    order=250,
    needs=(
        check("fleet", fleet.others, "another machine in DIABLO_FLEET"),
    ),
    modules=("selftest",),
    loops=(Loop("self-test"),),
    uses=(Uses("selftest.fixes", "Fixing himself", "selftest.fix_model", "selftest.fix_effort", effort="high"),),
    switch="DIABLO_SELFTEST",
    doc="docs/selftest.md",
)
