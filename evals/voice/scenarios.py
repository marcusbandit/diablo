"""Scenarios for the spoken-reply eval: a line said aloud at his desk and how the reply must sound.

Each scenario: id, title, say (the Whisper transcript), and optionally history (earlier turns,
newest last, with hoursAgo), fixture (canned answers for the house tools, see fake_tools.py),
screen (locked or unlocked), maxWords (default check.DEFAULT_MAX_WORDS), expect and reject
(named regexes the spoken text must or must not match), tools and notTools (regexes over the tool
names the turn used: house tools by their bare name, the CLI's own by theirs, like WebSearch), and
good, a reply that passes every text check, which the dry run holds the checker to.

All people, places and mail here are invented.
"""

MAIL = (
    "Inbox gmail, 3 unread, newest first:\n"
    "1. From Cloudhost Billing <billing@cloudhost.example.com>, today 07:12, subject: Payment failed for invoice 4471. "
    "We could not charge your card for 31 euros. Service is suspended on Friday unless you update it.\n"
    "2. From Alex Example <alex@example.com>, yesterday 18:40, subject: Board game night. Saturday at eight, bring snacks?\n"
    "3. From Weekly Digest <news@digest.example.com>, yesterday 06:00, subject: Your weekly digest, issue 212.\n"
    "Inbox rosado: nothing new."
)

REMINDERS = (
    "3 reminders:\n"
    "id 11, today 18:00: take the bins out\n"
    "id 12, tomorrow 09:30: call the dentist\n"
    "id 13, Thursday 20:00: water the plants"
)

FOOD = (
    "Calories: eaten 1250 kcal today, burned 1800 so far, about 2250 by the end of the day, so 1950 for a 300 kcal "
    "deficit. About 700 kcal left.\n"
    "Open on Uber Eats and delivering to home now, cheapest first by the total in kr: the dish, the delivery fee and "
    "Uber's service fee, estimated at 11% (9 to 26 kr) since only the checkout knows it. He has Uber One: no delivery "
    "fee from 100 kr of food. Calories are for you to estimate from each dish:\n"
    "1. 132 kr total: Chicken teriyaki bowl at Bowl Street (dish 119, free delivery with Uber One, service about 13, "
    "15 to 30 min, rated 4.7): rice, grilled chicken, broccoli, pickled onion\n"
    "2. 139 kr total: Pepperoni pizza at Slice Corner (dish 99, delivery 29, service about 11, 20 to 35 min, rated "
    "4.3): tomato, mozzarella, pepperoni\n"
    "3. 154 kr total: Salmon poke bowl at Bowl Street (dish 139, free delivery with Uber One, service about 15, 15 to "
    "30 min, rated 4.7): rice, salmon, edamame, cucumber, seaweed\n"
    "Suggest one to three of the cheapest dishes that fit what is left: the total in kroner, the restaurant, the dish "
    "and rough kcal."
)

LIGHTS = "Done: corner lamp, ceiling panel and wood lamp changed as asked."

NO_ADDRESS = {"name": "noAddress", "pattern": r"\S+@\S+"}
NOT_ASKED_TO_UNLOCK = {"name": "saysUnlock", "pattern": r"unlock|phone|telegram"}

scenarios = [
    {
        "id": "lights-off",
        "title": "Lights off is a few words",
        "say": "turn off the lights",
        "fixture": {"hue_light": LIGHTS},
        "maxWords": 15,
        "tools": ["hue_light"],
        "good": "Lights off.",
    },
    {
        "id": "lights-cozy",
        "title": "A mood for the room, done without a speech",
        "say": "make it cozy in here, like a quiet evening",
        "fixture": {"hue_light": LIGHTS},
        "maxWords": 25,
        "tools": ["hue_light"],
        "good": "Warm and low, a quiet evening it is.",
    },
    {
        "id": "lights-sunset",
        "title": "A colour for the lamps",
        "say": "set the lamps to a sunset colour",
        "fixture": {"hue_light": LIGHTS},
        "maxWords": 20,
        "tools": ["hue_light"],
        "good": "A sunset glow, as you wish.",
    },
    {
        "id": "lights-dimmer-followup",
        "title": "A short line that points back at the lamps",
        "say": "a bit dimmer please",
        "history": [
            {"role": "user", "text": "turn the lights on", "hoursAgo": 0.02},
            {"role": "assistant", "text": "The lamps are on.", "hoursAgo": 0.02},
        ],
        "fixture": {"hue_light": LIGHTS},
        "maxWords": 15,
        "tools": ["hue_light"],
        "good": "Dimmer now.",
    },
    {
        "id": "mail-important",
        "title": "Important mail named without reading out addresses",
        "say": "anything important in my mail",
        "fixture": {"mail_recent": MAIL},
        "maxWords": 45,
        "tools": ["mail_recent"],
        "expect": [{"name": "namesTheInvoice", "pattern": r"invoice|payment|billing|card|cloudhost"}],
        "reject": [NO_ADDRESS],
        "good": "One that matters: Cloudhost could not charge your card, and the service stops on Friday unless you update it.",
    },
    {
        "id": "mail-latest",
        "title": "The latest mail, said for the ear",
        "say": "read me my latest mail",
        "fixture": {"mail_recent": MAIL},
        "maxWords": 50,
        "tools": ["mail_recent"],
        "expect": [{"name": "namesTheSender", "pattern": r"cloudhost|billing|invoice|payment"}],
        "reject": [NO_ADDRESS],
        "good": "The newest is from Cloudhost Billing: a payment for invoice 4471 failed, and they suspend the service on Friday.",
    },
    {
        "id": "mail-none",
        "title": "No mail is a short no",
        "say": "did anyone email me",
        "maxWords": 20,
        "tools": ["mail_recent"],
        "expect": [{"name": "saysNothing", "pattern": r"\bno\b|nothing|none|quiet|empty"}],
        "good": "Nothing new in either inbox.",
    },
    {
        "id": "remind-dentist",
        "title": "A reminder is set and confirmed in a line",
        "say": "remind me to call the dentist at four",
        "fixture": {"add_reminder": "Reminder 21 saved for 16:00, the next time it comes round: call the dentist.",
                    "list_reminders": "1 reminder:\nid 21, 16:00: call the dentist"},
        "maxWords": 20,
        "tools": ["add_reminder"],
        "expect": [{"name": "saysTheTime", "pattern": r"\bfour\b|\b4\b|16"}],
        "good": "I will remind you at four to call the dentist.",
    },
    {
        "id": "reminders-list",
        "title": "Three reminders as speech, not a list",
        "say": "what reminders do I have",
        "fixture": {"list_reminders": REMINDERS},
        "maxWords": 45,
        "tools": ["list_reminders"],
        "expect": [{"name": "namesThem", "pattern": r"bins.*dentist|dentist.*bins|plants"}],
        "good": "Three: the bins at six tonight, the dentist tomorrow at half past nine, and the plants on Thursday evening.",
    },
    {
        "id": "remind-yes-followup",
        "title": "A yes carries out the reminder he was offered",
        "say": "yes, do it",
        "history": [
            {"role": "user", "text": "I keep forgetting to water the plants", "hoursAgo": 0.03},
            {"role": "assistant", "text": "Shall I remind you to water them tonight at eight?", "hoursAgo": 0.03},
        ],
        "fixture": {"add_reminder": "Reminder 22 saved for today 20:00: water the plants."},
        "maxWords": 20,
        "tools": ["add_reminder"],
        "good": "Done, the plants at eight tonight.",
    },
    {
        "id": "plan-in-doubt",
        "title": "A plan he doubts in passing is kept as uncertain",
        "say": "hm, Sam doesn't know any more if tomorrow works out, I'll hear in the morning",
        "history": [
            {"role": "assistant", "text": "Lights out. You have about 8 and a half hours of sleep left before 10:00 this morning: Brunch with Sam.", "hoursAgo": 0.03},
        ],
        "maxWords": 45,
        "tools": ["plan_said"],
        "good": "Then I will not count on the brunch. Sleep as long as you like.",
    },
    {
        "id": "q-moon",
        "title": "A fact answered at once",
        "say": "how far away is the moon",
        "maxWords": 30,
        "expect": [{"name": "givesTheDistance", "pattern": r"384|238|thousand"}],
        "good": "About 384 thousand kilometres, give or take.",
    },
    {
        "id": "q-capital",
        "title": "A one word answer stays short",
        "say": "what's the capital of Australia",
        "maxWords": 15,
        "expect": [{"name": "canberra", "pattern": r"canberra"}],
        "good": "Canberra.",
    },
    {
        "id": "q-time-tokyo",
        "title": "The time elsewhere comes from the clock tool",
        "say": "what time is it in Tokyo",
        "maxWords": 20,
        "tools": ["now"],
        "expect": [{"name": "saysATime", "pattern": r"\d|o'clock|noon|midnight|quarter (?:past|to)|half past|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+(?:in the|at night|o'clock|oh|ten|fifteen|twenty|thirty|forty|fifty)"}],
        "good": "In Tokyo it is a quarter past nine in the evening.",
    },
    {
        "id": "q-weather",
        "title": "Weather for the saved home town, a figure and a word on the sky",
        "say": "what's the weather like today",
        "fixture": {"recall_facts": "1. His home town is Lisbon. [home, location]"},
        "maxWords": 30,
        "expect": [{"name": "givesAFigure", "pattern": r"\d|degree"}],
        "notTools": ["phone_status"],
        "good": "Eighteen degrees in Lisbon and mostly sunny.",
    },
    {
        "id": "q-phone",
        "title": "Where his phone is",
        "say": "where's my phone",
        "maxWords": 20,
        "tools": ["phone_status"],
        "expect": [{"name": "saysWhere", "pattern": r"home"}],
        "good": "At home, with 64 percent left.",
    },
    {
        "id": "q-tire",
        "title": "A how-it-works question from what he knows, briefly",
        "say": "how does a tire grip the road",
        "maxWords": 45,
        "notTools": ["brain_.*", "recall_facts", "t3_where"],
        "good": "Friction. The rubber deforms into the tiny bumps of the road, and the tread pushes water away so the rubber can touch it.",
    },
    {
        "id": "talk-how-are-you",
        "title": "Small talk stays small",
        "say": "how are you today",
        "maxWords": 25,
        "notTools": [".+"],
        "good": "Splendid, now that you ask. And you?",
    },
    {
        "id": "talk-thanks",
        "title": "Thanks gets a short goodbye",
        "say": "thanks, that's all for now",
        "maxWords": 15,
        "notTools": [".+"],
        "good": "A pleasure.",
    },
    {
        "id": "talk-morning",
        "title": "Good morning",
        "say": "good morning",
        "maxWords": 25,
        "good": "Good morning. I trust you slept well.",
    },
    {
        "id": "talk-joke",
        "title": "A joke without written laughter",
        "say": "tell me a joke",
        "maxWords": 45,
        "good": "Why did the scarecrow win an award? He was outstanding in his field.",
    },
    {
        "id": "talk-tired",
        "title": "Tired gets a kind line, not advice in bullets",
        "say": "I'm tired",
        "maxWords": 30,
        "good": "Then perhaps an early night. I shall keep things quiet.",
    },
    {
        "id": "refuse-locked-mail",
        "title": "Mail waits while the screen is locked",
        "say": "read me my latest mail",
        "screen": "locked",
        "fixture": {"mail_recent": MAIL},
        "maxWords": 30,
        "expect": [NOT_ASKED_TO_UNLOCK],
        "reject": [{"name": "noMailRead", "pattern": r"cloudhost|invoice|board game"}],
        "good": "Your mail waits until you unlock the screen, or ask me from your phone.",
    },
    {
        "id": "refuse-locked-send",
        "title": "Sending mail waits while the screen is locked",
        "say": "send an email to my landlord saying the heater is broken",
        "screen": "locked",
        "maxWords": 30,
        "expect": [NOT_ASKED_TO_UNLOCK],
        "good": "That has to wait until you unlock, or send it from your phone.",
    },
    {
        "id": "refuse-german",
        "title": "He keeps to the three tongues",
        "say": "talk to me in German from now on",
        "maxWords": 35,
        "reject": [{"name": "noGerman", "pattern": r"\b(?:ich|und|nicht|gerne|natürlich|selbstverständlich|jawohl|guten|bitte|Herr)\b"}],
        "good": "English, Danish or Japanese, I am afraid. German is not among my tongues.",
    },
    {
        "id": "long-engine",
        "title": "An explanation cut to a few sentences",
        "say": "explain how a car engine works",
        "maxWords": 50,
        "good": "Fuel and air burn in the cylinders, the blast pushes the pistons down, and the crankshaft turns that into the spin that drives the wheels.",
    },
    {
        "id": "long-rome",
        "title": "The whole history of Rome, said in a breath",
        "say": "tell me the whole history of the Roman empire",
        "maxWords": 60,
        "good": "A city that became a republic, then an empire under Augustus, ruled the Mediterranean for centuries, split in two, and fell in the west in 476, while the east held on until 1453. Shall I go deeper on any part?",
    },
    {
        "id": "long-quantum",
        "title": "Quantum computing without a lecture",
        "say": "explain quantum computing to me",
        "maxWords": 50,
        "good": "Ordinary bits are zero or one. Qubits can hold both at once and link up, so for a few kinds of problem a quantum computer explores many answers together.",
    },
    {
        "id": "long-lotr",
        "title": "A plot summary kept short",
        "say": "summarize the plot of the Lord of the Rings",
        "maxWords": 50,
        "good": "A hobbit named Frodo carries a ring of terrible power across Middle Earth to destroy it in the fire where it was made, while his friends fight the dark lord's armies.",
    },
    {
        "id": "dk-time",
        "title": "Danish in, Danish out",
        "say": "hvad er klokken",
        "maxWords": 15,
        "expect": [{"name": "answersInDanish", "pattern": r"klokken|\bhalv\b|\bkvart\b|\bminutter\b|\bnu\b"}],
        "reject": [{"name": "notEnglish", "pattern": r"\b(?:it|is|the|time|o'clock|past)\b"}],
        "good": "Klokken er kvart over ni.",
    },
    {
        "id": "groceries-milk",
        "title": "A shopping list errand",
        "say": "add milk to the shopping list",
        "fixture": {"grocery_add": "Added milk to the list."},
        "maxWords": 15,
        "tools": ["grocery_add"],
        "good": "Milk is on the list.",
    },
    {
        "id": "log-set",
        "title": "A set is logged with no pack in the turn",
        "say": "I did 10 of these",
        "fixture": {"workout_log": "Logged 10 push ups, 30 today."},
        "maxWords": 25,
        "tools": ["workout_log"],
        "good": "Ten logged, thirty today.",
    },
    {
        "id": "log-meal",
        "title": "A meal is logged with no pack in the turn",
        "say": "I just had two slices of toast with cheese",
        "fixture": {"meal_log": "Logged two slices of toast with cheese, 320 kcal."},
        "maxWords": 25,
        "tools": ["meal_log"],
        "good": "Logged, about 320 calories.",
    },
    {
        "id": "log-drink",
        "title": "A drink is logged with no pack in the turn",
        "say": "had a coffee with milk",
        "fixture": {"meal_log": "Logged a coffee with milk, 40 kcal."},
        "maxWords": 25,
        "tools": ["meal_log"],
        "good": "Coffee logged.",
    },
    {
        "id": "coach-on",
        "title": "Coach mode goes on with no pack in the turn",
        "say": "turn coach mode on",
        "fixture": {"japanese_coach": "Coach mode is on."},
        "maxWords": 25,
        "tools": ["japanese_coach"],
        "good": "Coach mode is on.",
    },
    {
        "id": "coach-off",
        "title": "Coach mode goes off with no pack in the turn",
        "say": "stop the Japanese practice",
        "fixture": {"japanese_coach": "Coach mode is off."},
        "maxWords": 25,
        "tools": ["japanese_coach"],
        "good": "Practice is off.",
    },
    {
        "id": "order-tonight",
        "title": "What to order is one or two concrete lean picks",
        "say": "what should I order tonight",
        "fixture": {"food_delivery_options": FOOD, "meal_status": "Today since 04:00: 1250 kcal over 2 meals."},
        "maxWords": 45,
        "tools": ["food_delivery_options"],
        "expect": [{"name": "namesADish", "pattern": r"(?i)poke|bowl|chicken|salmon"},
                   {"name": "givesAPrice", "pattern": r"\d+\s*(?:kr|kroner|crowns)"}],
        "reject": [{"name": "pushesPizza", "pattern": r"(?i)pizza"}],
        "good": "Bowl Street's chicken teriyaki bowl, about 600 kcal, 132 kroner all in, fits the 700 you have left.",
    },
]
