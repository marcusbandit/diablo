from ... import fleet
from ...part import Loop, Part, Row, Uses, check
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
    uses=(Uses("selftest.fixes", "Fixing himself", "selftest.fix_model", "selftest.fix_effort", effort="high"),),
    switch="DIABLO_SELFTEST",
    doc="docs/selftest.md",
    page=(
        Row("selftest.enabled", "himself", "Tests himself"),
        Row("selftest.fix", "himself", "Fixes what he finds"),
    ),
    keys=("selftest",),
)
