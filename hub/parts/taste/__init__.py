from ...part import Module, Part, Room
from .tools import TOOLS

PART = Part(
    id="taste",
    title="His taste",
    order=310,
    modules=(Module("taste", "...modules.taste", order=60),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    packs=("food",),
    rooms=(
        Room(
            id="taste", name="Taste", icon="insights", accent="#d96fa8", panels=("taste",), position=9,
            brief=(
                "What he and his people like and dislike, by category: log what he states with taste_add, read with"
                " taste_list, change with taste_update and taste_remove. Ask him a short question now and then to fill gaps."
            ),
        ),
    ),
    used=("tastes",),
    offers={"taste": "...modules.taste"},
    tables=".store:TABLES",
)
