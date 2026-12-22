from ...part import Module, Part, Room
from .tools import TOOLS

PART = Part(
    id="groceries",
    title="Shopping list",
    order=300,
    modules=(Module("groceries", "...modules.groceries", order=20, today=20),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    packs=("food",),
    rooms=(
        Room(
            id="groceries", name="Groceries", icon="cart", accent="#6fc49a", panels=("groceries",), position=7,
            brief=(
                "His shopping list: add with grocery_add, read with grocery_list, tick, clear and close items with"
                " grocery_mark. He wants to rebuy what he uses and waste less, so point him to what he buys often."
            ),
        ),
    ),
    used=("groceries",),
    tables=".store:TABLES",
)
