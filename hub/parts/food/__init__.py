from ...part import Module, Part, any_of, component, env
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="food",
    title="Food delivery",
    order=160,
    needs=(
        any_of(env("DIABLO_DELIVERY_AT"), component("phone"), label="DIABLO_DELIVERY_AT, or a phone that reports where it is"),
    ),
    modules=(Module("food", ".food", order=40),),
    tools=TOOLS,
    settings=SETTINGS,
    offers={"target": ".target:kcal"},
    doc="docs/meals.md",
    keys=("food",),
)
