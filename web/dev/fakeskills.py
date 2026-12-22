"""The skills of the fake hub: the ones that ship, and a few invented ones he learned."""

LEARNED = [
    ("Water the plants", "Load this when he says he is going away for more than three days.",
     "1. Ask how long he is gone.\n2. Remind him to water the plants the evening before.\n3. Set a reminder for the day he is back.\n\n"
     "The fern by the window needs water **every four days**, the cactus none."),
    ("Bake bread on Sunday", "Load this when he asks about bread, dough or the oven on a Sunday.",
     "1. The dough is mixed at 9:00.\n2. Fold it at 9:30 and 10:00.\n3. Warm the oven to 240 degrees at 11:30.\n\n```bash\ntimer start --label fold --minutes 30\n```"),
    ("Pack for a train trip", "Load this when he takes the train for more than one night.",
     "1. Look up the weather where he goes.\n2. List clothes for each day, then chargers and tickets."),
]


def seed():
    from hub import brains, skillbook

    brains.install_skills()
    for name, description, steps in LEARNED:
        skillbook.save(name, description, steps)
    skillbook.save("Order the old coffee", "Load this when he is out of coffee.", "1. Order two bags from the old roaster.")
    skillbook.forget("order-the-old-coffee")
    skillbook.switch("pack-for-a-train-trip", False)
