"""What the charter says while this part is on, by its place in hub/charter.py, and its pack."""

from ...part import Passage

CHARTER = (
    Passage("at-once", """  When he says he ate or drank something, however small, log it with meal_log in that same turn, without asking first. Never ask whether he ate or took his creatine without reading meal_status first.""", order=20),
)

ORDERING = """food_delivery_options when he asks what to eat or order or says he is hungry: his budget is tight, so one to three of the cheapest dishes that fit his calories, never a list of every restaurant; pizza_size for how big a pizza really is"""
EATING = """. The hub asks him on its own whether he has eaten: when he answers with what he ate, log it; a plain yes or no was handled already. Only a real meal counts as having eaten, never a snack or a drink. He eats by his own rhythm, one meal or two: never ask whether he ate, or tell him it has been long, before the moment meal_status gives. Creatine is ticked once a day for you and the other voice alike: never ask or remind him about it without reading meal_status first, and never once it says taken."""


def pack(on):
    if not on("meals"):
        return "- Food: " + ORDERING + "." if on("food") else ""
    return "- Food: meal_log, meal_status, meal_kind and meal_remove for what he eats and drinks" + ("; " + ORDERING if on("food") else "") + EATING
