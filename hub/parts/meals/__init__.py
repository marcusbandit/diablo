from ...part import Loop, Module, Pack, Part, Room, Uses
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="meals",
    title="Meals",
    order=290,
    modules=(Module("meals", "...modules.meals", order=30),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    hooks={"packs needed": ".packs:needed"},
    packs=(
        Pack(
            name="food",
            what="what he eats and should eat, ordering food",
            when="the line is about food, drink, a meal, hunger, groceries, ordering, or what he likes and dislikes",
            tools=("meal_*", "food_delivery_options", "pizza_size", "grocery_*", "purchase_*"),
            text=".charter:FOOD",
            order=40,
        ),
    ),
    loops=(Loop("meal sorter", "...modules.meals:sorter"),),
    rooms=(
        Room(
            id="meals", name="Meals", icon="clock", accent="#f2a516", panels=("meals",), position=8,
            brief=(
                "What he ate and when, with calorie and nutrient estimates: log with meal_log whenever he says he ate,"
                " read with meal_status, take a wrong one out with meal_remove, and say with meal_kind whether one was a meal, a snack or a drink. When he asks what to eat or order,"
                " food_delivery_options gives what delivers from Uber Eats now and his calories left. pizza_size says how big a pizza is in cm, with its area and calories. What he burned today comes from"
                " health_status; sleep, weight, heart rate and the rest of his health history from health_query."
            ),
        ),
    ),
    uses=(Uses("meals.photos", "Meal photos", "meals.photo_model", "meals.photo_effort", beside="phone"),),
    used=("meals",),
    settings=SETTINGS,
    offers={
        "meals": "...modules.meals", "goals": "...modules.goals", "deficit": "...modules.deficit", "mealsync": "...modules.mealsync",
    },
    tables=".store:TABLES",
    routes=".routes:router",
    keys=("meals",),
)
