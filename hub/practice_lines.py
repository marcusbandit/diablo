"""What a practice session says around the words themselves, for each persona.

Every list holds several ways to say one thing, and vary() leaves out the ones used lately, so a
session never falls into one phrase. {meaning} is the English, {line} the Japanese.
"""

import random

from . import personas

RIGHT = {
    personas.DIABLO: ("Exactly, {meaning}.", "Correct.", "{meaning}, yes.", "Very good.", "Precisely.", "Just so.", "That's it.",
                      "Right, {meaning}.", "Splendid.", "Quite right.", "Yes, {meaning}."),
    personas.MILIM: ("Yes, {meaning}!", "You got it!", "Yep!", "{meaning}, right!", "Nice one!", "That's it!", "Right!",
                     "Exactly, {meaning}!", "Perfect!", "Easy for you!", "Yay, correct!"),
}
SAID = {
    personas.DIABLO: ("Beautifully said.", "That was clear.", "Well said.", "Very good.", "Nicely done.", "I heard that perfectly."),
    personas.MILIM: ("That sounded great!", "Nice, I heard that!", "Lovely!", "Well said!", "So good!", "Clear as day!"),
}
CLOSE = {
    personas.DIABLO: ("Nearly, it's {line}.", "Close. {line}.", "Almost. Listen, {line}."),
    personas.MILIM: ("So close! {line}.", "Almost! It's {line}.", "Nearly! {line}."),
}
REVEAL = {
    personas.DIABLO: ("It means {meaning}.", "That one is {meaning}.", "{line} is {meaning}.", "The answer is {meaning}."),
    personas.MILIM: ("It means {meaning}!", "That one's {meaning}.", "{line} is {meaning}!", "It's {meaning}, we'll get it next time."),
}
REVEAL_SAID = {
    personas.DIABLO: ("It's {line}.", "That would be {line}.", "You'd say {line}."),
    personas.MILIM: ("It's {line}!", "You say {line}!", "That's {line}."),
}
MEAN = ("{line}. What does that mean?", "{line}?", "And {line}?", "How about {line}?", "Next, {line}. What's that?", "{line}. And this one?")
SAY = ("How do you say {meaning}?", "And {meaning}, in Japanese?", "What's {meaning} in Japanese?", "Now you say it. What's {meaning}?")
NEW = ("Here's a new one. {line} means {meaning}. Can you say {line}?", "New word. {line}, that's {meaning}. Can you say it?",
       "{line} is {meaning}. Try it, {line}?")
SAY_AFTER = ("Say it after me, {line}?", "Can you say {line}?", "Repeat this one, {line}?")
REPLY = ("{line}?",)
AGAIN = ("{line}.", "Once more, {line}.", "Here it is again, {line}.")
STILL = ("Take your time. {line}?", "Still there? {line}?")
STILL_SAY = ("Take your time. What's {meaning} in Japanese?", "Still there? How do you say {meaning}?")
RESUME = ("Back to it.", "Where were we.", "Right, onwards.")
MISHEARD = ("I didn't catch that.", "Say that once more for me?", "Sorry, I missed that.")
HINT = ("It starts with {first}.", "Think of a word starting with {first}.")
TRY_AGAIN = ("Not quite. {hint}", "Not that one. {hint}", "Hmm, no. {hint}")
START = {
    personas.DIABLO: ("Let's begin.", "Very well, Japanese it is.", "With pleasure."),
    personas.MILIM: ("Let's go!", "Japanese time!", "Yay, let's practise!"),
}
END = {
    personas.DIABLO: ("Good work. {score}.", "We'll leave it there. {score}.", "That will do for now. {score}."),
    personas.MILIM: ("Good job! {score}.", "That was fun! {score}.", "Okay, done! {score}."),
}
STOPPED = {personas.DIABLO: ("As you wish.", "Very well."), personas.MILIM: ("Okay!", "Sure, later then!")}
KEPT = 8


def vary(choices, recent, rng=random, **words):
    """One of the choices, not one said lately, filled in. recent is the session's list of templates
    used, newest last, and is kept up to date here."""
    if isinstance(choices, dict):
        choices = choices[words.pop("persona", None) or personas.DIABLO]
    words.pop("persona", None)
    late = recent[-min(KEPT, len(choices) - 1):] if len(choices) > 1 else []
    picked = rng.choice([choice for choice in choices if choice not in late] or list(choices))
    recent.append(picked)
    del recent[:-KEPT * 2]
    said = picked.format(**words)
    return said[:1].upper() + said[1:]
