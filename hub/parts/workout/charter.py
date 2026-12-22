"""What the charter says while this part is on, by its place in hub/charter.py, and its pack."""

from ...part import Passage

CHARTER = (
    Passage("at-once", """  "I did 10 of these" is workout_log kind set with did 10 and no exercise.""", order=10),
)

HEALTH_NUMBERS = """; health_status for today's burn, steps and last night's sleep, health_query for any other health question over any range"""
SHOPPING = "; grocery_add, grocery_list and grocery_mark for his shopping list"
TRAINING = """- His day: workout_log, workout_stats, workout_exercises, workout_plan and workout_card for training ("I did 10 of these" is workout_log kind set with did 10 and no exercise)"""


def pack(on):
    return TRAINING + (SHOPPING if on("groceries") else "") + (HEALTH_NUMBERS if on("health") else "") + "."
