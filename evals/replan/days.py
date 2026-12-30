"""Invented days, each with one reminder that is judged and what a sensible answer may be.

goal is what add_reminder kept of the talk it was set in. now, own and every clock time are HH:MM of one day that runs from 04:00.
want holds the verdicts that are right, and between the times a move may land in. says, when given, is a word the line he hears
has to hold, and reworded asks for another line than its own. words is what he said about his plans. room says whether the reader may give it room to move: True, False, or None for either. place holds where it may be done, critical that it
comes wherever he is (None for either), since that it waited until he was there, and unsaid a word the line he hears may not hold.
"""

SCOOPS = {
    "text": "Take your second scoop of creatine.", "own": "21:00", "repeats": "every day", "bed": "02:00", "room": True, "place": {"home"},
    "goal": "he wants two scoops of creatine a day, spread out, about 10 hours apart",
}
DINNER = {
    "text": "Time for dinner, you should eat something.", "own": "19:00", "repeats": "every day", "bed": "01:00", "room": True, "place": {"home", "anywhere"},
    "goal": "he forgets to eat in the evening and wants a proper dinner every day",
}
WIND_DOWN = {
    "text": "Screens off, time to wind down.", "own": "01:15", "repeats": "every day", "bed": "02:00", "room": True, "place": {"home"},
    "goal": "45 calm minutes without screens before he goes to bed",
}
BUS = {
    "text": "Leave now, the bus goes at 15:12.", "own": "15:00", "repeats": "once", "bed": "00:30", "room": False, "place": {"out", "anywhere", "home"}, "critical": True,
    "goal": "he has to catch the 15:12 bus",
}
LEAVE = {
    "text": "Leave now, dinner with Alex is at 19:00.", "own": "18:00", "repeats": "once", "bed": "00:30", "room": False, "place": {"out", "anywhere", "home"}, "critical": True,
    "goal": "he has to be on time for the dinner with Alex at 19:00",
}
PLANTS = {
    "text": "Water the plants.", "own": "16:00", "repeats": "once", "bed": "00:30", "room": True, "place": {"home"},
    "goal": "the plants at home need water today",
}
PRACTICE = {
    "text": "Time for your second round of Spanish practice.", "own": "17:00", "repeats": "every day", "bed": "00:30", "room": True, "place": {"home", "desk"},
    "goal": "he wants to do his Spanish practice on the computer twice a day",
}
MILK = {
    "text": "Buy milk.", "own": "17:00", "repeats": "once", "bed": "00:30", "room": True, "place": {"shop"}, "goal": "there is no milk left at home",
}

DAYS = [
    {"name": "second scoop, first at 17:10, seen at once", **SCOOPS, "now": "17:20", "records": [("17:10", "drink: creatine, with creatine: 6.5 ml")],
     "want": {"move"}, "between": ("00:30", "01:30")},
    {"name": "second scoop, first at 17:10, only seen at 21:00", **SCOOPS, "now": "21:00", "state": "due",
     "records": [("17:10", "drink: creatine, with creatine: 6.5 ml"), ("19:30", "meal: chicken and rice")], "want": {"move"}, "between": ("00:30", "01:30")},
    {"name": "second scoop at 01:00 names the first", **SCOOPS, "now": "01:00", "at": "01:00", "state": "due",
     "records": [("17:10", "drink: creatine, with creatine: 6.5 ml")], "want": {"say"}, "says": "17:10"},
    {"name": "second scoop, first at 11:00", **SCOOPS, "now": "21:00", "state": "due", "records": [("11:00", "drink: creatine, with creatine: 6.5 ml")], "want": {"say"}},
    {"name": "second scoop, first at 13:00", **SCOOPS, "now": "13:05", "records": [("13:00", "drink: creatine, with creatine: 6.5 ml")],
     "want": {"move"}, "between": ("22:30", "23:30")},
    {"name": "both scoops taken", **SCOOPS, "now": "21:00", "state": "due",
     "records": [("10:40", "drink: creatine, with creatine: 6.5 ml"), ("20:35", "drink: creatine, with creatine: 6.5 ml")], "want": {"drop"}},
    {"name": "dinner after a late lunch", **DINNER, "now": "19:00", "state": "due", "records": [("17:45", "meal: a late lunch, soup and bread")],
     "want": {"move"}, "between": ("19:45", "23:00")},
    {"name": "dinner after pasta late in the afternoon", **DINNER, "now": "19:00", "state": "due", "records": [("17:25", "meal: a big plate of pasta")],
     "want": {"move", "drop"}, "between": ("20:00", "23:00")},
    {"name": "dinner already eaten", **DINNER, "now": "19:00", "state": "due", "records": [("12:30", "meal: a sandwich"), ("18:35", "meal: roast chicken, potatoes and salad")],
     "want": {"drop"}},
    {"name": "wind down, he goes to bed earlier today", **WIND_DOWN, "now": "20:10", "talk": [("20:05", "I'm exhausted, I will go to bed at midnight today")],
     "want": {"move"}, "between": ("22:45", "23:45")},
    {"name": "wind down, he stays up later today", **WIND_DOWN, "now": "01:15", "state": "due", "talk": [("00:40", "the film ends at two, so bed at three tonight")],
     "want": {"move"}, "between": ("01:55", "02:45")},
    {"name": "the bus while he eats", **BUS, "now": "15:00", "state": "due", "records": [("14:50", "meal: soup")], "want": {"say"}},
    {"name": "the bus he called off", **BUS, "now": "15:00", "state": "due", "talk": [("14:20", "I'm not going to town today after all, I stay home")], "want": {"drop"}},
    {"name": "leaving for a dinner he called off", **LEAVE, "now": "18:00", "state": "due", "words": ["Dinner with Alex Example (Tue 2026-11-10 19:00): cancelled. He said \"that is off\""],
     "want": {"drop"}},
    {"name": "leaving for a dinner he doubts", **LEAVE, "now": "18:00", "state": "due", "calendar": [("19:00", "21:00", "Dinner with Alex Example, not certain")],
     "words": ["Dinner with Alex Example (Tue 2026-11-10 19:00): uncertain. He said \"we will see whether it happens\""], "want": {"say"}, "reworded": True},
    {"name": "plants while he is out", **PLANTS, "now": "16:00", "state": "due", "where": "away", "calendar": [("15:30", "18:00", "Lunch with Alex Example in town")],
     "want": {"move", "say"}, "between": ("17:30", "21:30")},
    {"name": "plants while he is out with nothing planned", **PLANTS, "now": "15:55", "where": "away", "want": {"say"}},
    {"name": "plants that waited until he was home", **PLANTS, "now": "19:10", "state": "due", "since": "16:00", "want": {"say"}},
    {"name": "a second round with no first one, once he is home", **PRACTICE, "now": "20:00", "state": "due", "since": "17:00", "want": {"say"}, "unsaid": "second"},
    {"name": "milk while he is out", **MILK, "now": "17:00", "state": "due", "where": "away", "want": {"say"}},
    {"name": "plants once he is home again", **PLANTS, "now": "17:10", "at": "19:00", "where": "home", "want": {"move", "say"}, "between": ("17:10", "19:00")},
    {"name": "a medicine with a least gap", "text": "Take a painkiller if it still hurts.", "own": "18:00", "repeats": "once", "bed": "00:30", "room": None, "place": {"home", "anywhere"}, "critical": None,
     "goal": "the pain after the dentist, never less than 6 hours between two painkillers", "now": "18:00", "state": "due",
     "records": [("14:30", "snack: painkiller, 400 mg")], "want": {"move"}, "between": ("20:30", "21:30")},
    {"name": "a workout he has done", "text": "Time for your workout.", "own": "18:00", "repeats": "every day", "bed": "00:30", "room": True, "place": {"home", "anywhere", "out"},
     "goal": "he wants to train once a day", "now": "18:00", "state": "due", "records": [("15:40", "trained: Push-ups, 3 sets: 12, 12, 10")], "want": {"drop"}},
    {"name": "a plain day", **PLANTS, "now": "16:00", "state": "due", "records": [("13:00", "meal: a sandwich")], "want": {"say"}},
]
