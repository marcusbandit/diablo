from ... import fleet
from ...part import Loop, Module, Part, Uses, check
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="selftest",
    title="Self-test",
    order=250,
    needs=(
        check("fleet", fleet.others, "another machine in DIABLO_FLEET"),
    ),
    modules=(Module("selftest", "...modules.selftest", order=190),),
    tools=TOOLS,
    loops=(Loop("self-test", "...selftest:run"),),
    uses=(Uses("selftest.fixes", "Fixing himself", "selftest.fix_model", "selftest.fix_effort", effort="high"),),
    switch="DIABLO_SELFTEST",
    offers={"panel": "...modules.selftest"},
    settings=SETTINGS,
    doc="docs/selftest.md",
)
