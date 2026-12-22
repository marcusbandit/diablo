from ...part import Part, any_of, component, env
from .settings import SETTINGS

PART = Part(
    id="accent",
    title="Pronunciation check",
    order=190,
    needs=(
        component("practice"),
        any_of(env("DIABLO_ACCENT_URL"), env("DIABLO_STANDBY_URL"), label="DIABLO_ACCENT_URL"),
    ),
    settings=SETTINGS,
    hooks={"words said": "...accent:standing"},
    offers={"accent": "...accent"},
    routes=".routes:router",
    doc="docs/pronunciation.md",
)
