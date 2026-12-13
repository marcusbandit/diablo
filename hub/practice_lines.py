"""What a practice session says around the words themselves, for each persona.

Every list holds several ways to say one thing, and vary() leaves out the ones used lately, so a
session never falls into one phrase. {meaning} is the English, {line} the Japanese.

ASK, AGAIN, REPEATED and STILL hold a list for each kind of question. Every line in them says in words
what he is to give back, the English meaning or the Japanese, since a bare word with a question mark
sounds the same for both. KNOW asks for the meaning of a word he has not learned yet, and COLOUR names
how well he has a word, right before the question, as BACK does for a word that comes back in the same session. KEPT_IT is
for one he still has minutes after he was told it. Only lines said after his guess hold {meaning}, but
for the questions that ask for its Japanese: a word he is to repeat always comes with what it means.

EXAMPLE gives a sentence with its English, for a word he has been told. EXAMPLE_OPEN holds the Japanese alone and
EXAMPLE_ENGLISH the English alone, for a question that is still open, so neither answers it.

No line of practice is shouted: each goes to the voice through calmly().
"""

import random

from . import answers, cues, green, personas

CALM = "[calm]"

RIGHT = {
    personas.DIABLO: ("Exactly, {meaning}.", "Correct.", "{meaning}, yes.", "Very good.", "Precisely.", "Just so.", "That's it.",
                      "Right, {meaning}.", "Splendid.", "Quite right.", "Yes, {meaning}."),
    personas.MILIM: ("Yes, {meaning}.", "You got it.", "Yep.", "{meaning}, right.", "Nice one.", "That's it.", "Right.",
                     "Exactly, {meaning}.", "Perfect.", "Easy for you.", "Yay, correct."),
}
SAID = {
    personas.DIABLO: ("Beautifully said.", "That was clear.", "Well said.", "Very good.", "Nicely done.", "I heard that perfectly."),
    personas.MILIM: ("That sounded great.", "Nice, I heard that.", "Lovely.", "Well said.", "So good.", "Clear as day."),
}
KEPT_IT = ("Right, {meaning}. That one has stuck.", "{meaning}, yes. You kept that one.", "Yes, {meaning}. That one stayed with you.")
KEPT_IT_SAID = ("Well said. That one has stuck.", "Very good. You kept that one.", "Nicely done. That one stayed with you.")
CLOSE = ("Almost there. It's {line}, for {meaning}.", "Very close. The word is {line}, {meaning}.", "Nearly right. That's {line}, for {meaning}.")
CLOSE_ANSWER = ("Almost there. You could say {line}.", "Very close. One answer is {line}.", "Nearly right. You'd say {line}.")
REVEAL = {
    personas.DIABLO: ("It means {meaning}.", "That one is {meaning}.", "{line} is {meaning}.", "The answer is {meaning}."),
    personas.MILIM: ("It means {meaning}.", "That one's {meaning}.", "{line} is {meaning}.", "It's {meaning}, we'll get it next time."),
}
REVEAL_SAID = {
    personas.DIABLO: ("It's {line}.", "That would be {line}.", "You'd say {line}."),
    personas.MILIM: ("It's {line}.", "You say {line}.", "That's {line}."),
}
NOT_QUITE = ("Not quite, {line} actually means {meaning}.", "Good try, but {line} means {meaning}.",
             "Not that one, {line} means {meaning}.", "Fair guess, but {line} means {meaning}.")
COLOUR = {
    green.NEW: ("A new one.", "New word.", "Brand new one."),
    green.RED: ("A red one.", "Red word.", "This one's red."),
    green.YELLOW: ("A yellow one.", "Yellow word.", "This one's yellow."),
    green.GREEN: ("A green one.", "Green word.", "This one's green."),
}
BACK = ("This {colour} one is from earlier.", "Back to a {colour} one from earlier.", "You heard this {colour} one earlier.")
BACK_PLAIN = ("This one is from earlier.", "Back to one from earlier.", "You heard this one earlier.")
KNOW = ("{line}. Do you know what that means?", "Do you know what {line} means in English?", "{line}. Any idea what that means?")
GUESS = {
    answers.MEAN: ("Have a guess. What could {line} mean?", "Try one guess. What might {line} mean in English?",
                   "Take a wild guess. What does {line} mean?", "Give it one guess. What could {line} mean in English?"),
    answers.SAY: ("Have a try anyway.", "Give it a go in Japanese.", "Just try to say it in Japanese."),
    answers.REPLY: ("Have a try anyway.", "Give it a go in Japanese.", "Just try to say it in Japanese."),
}
GO_ON = ("Go on then, what does {line} mean?", "Tell me then, what is {line} in English?", "Good, what does {line} mean in English?")
ASK = {
    answers.MEAN: ("{line}. What does that mean in English?", "What does {line} mean?", "{line}. What's that in English?",
                   "What's the English for {line}?", "How about {line}? What does it mean?"),
    answers.SAY_AFTER: ("{line}, {meaning}. Say it after me, {line}.", "{line}, for {meaning}. Repeat after me, {line}.",
                        "{line}, {meaning}. Try saying it with me, {line}."),
    answers.SAY: ("How do you say {meaning} in Japanese?", "Say {meaning} in Japanese.", "What's {meaning} in Japanese?",
                  "How would you say {meaning} in Japanese?"),
    answers.REPLY: ("Answer me in Japanese. {line}?", "{line}? Answer in Japanese."),
}
AGAIN = {
    answers.MEAN: ("What does {line} mean in English?", "{line}. What's that in English?"),
    answers.SAY_AFTER: ("{line}, {meaning}. Say it after me, {line}.", "Once more, {line}, {meaning}. Say it now, {line}."),
    answers.SAY: ("How do you say {meaning} in Japanese?", "What's {meaning} in Japanese?"),
    answers.REPLY: ("Answer me in Japanese. {line}?", "{line}? Answer in Japanese."),
}
REPEATED = {
    answers.MEAN: ("Once more, {line}. What does it mean in English?", "Here it is again, {line}. What's that in English?"),
    answers.SAY_AFTER: ("Once more, {line}, {meaning}. Now you say it.", "Here it is again, {line}, {meaning}. Say it after me."),
    answers.SAY: ("Once more. How do you say {meaning} in Japanese?", "Again, what's {meaning} in Japanese?"),
    answers.REPLY: ("Once more. {line}? Answer in Japanese.", "Here it is again. {line}? Answer in Japanese."),
}
STILL = {
    answers.MEAN: ("Take your time. What does {line} mean in English?", "Still there? What's {line} in English?"),
    answers.SAY_AFTER: ("Take your time. {line}, {meaning}. Say it after me.", "Still there? Say {line} after me, {meaning}."),
    answers.SAY: ("Take your time. What's {meaning} in Japanese?", "Still there? How do you say {meaning} in Japanese?"),
    answers.REPLY: ("Take your time. {line}? Answer in Japanese.", "Still there? Answer in Japanese. {line}?"),
}
ECHOED = ("That's the Japanese. I'm looking for the English. What does {line} mean?",
          "You said it well. Now in English, what does {line} mean?",
          "Yes, that's the word. What does {line} mean in English?")
WAIT = ("Take your time.", "No rush.", "Whenever you're ready.")
RESUME = ("Back to it.", "Where were we.", "Right, onwards.")
MISHEARD = ("I didn't catch that.", "Sorry, I missed that.", "That didn't come through.")
NO_ANSWER = ("I don't have an answer to that right now.",)
HINT = {
    answers.MEAN: ("In English it starts with {first}.", "The English word starts with {first}."),
    answers.SAY: ("In Japanese it starts with {first}.",),
    answers.REPLY: ("It asks, {meaning}.",),
}
EXAMPLE = ("For example, {sentence}, {translation}.", "You can say, {sentence}, {translation}.", "In a sentence, {sentence}, {translation}.")
EXAMPLE_OPEN = ("Here it is in a sentence, {sentence}.", "Listen to this sentence, {sentence}.", "Try hearing it here, {sentence}.")
EXAMPLE_ENGLISH = ("Picture saying, {translation}.", "In a sentence, {translation}.")
TRY_AGAIN = ("Not quite.", "Not that one.", "That's not it.")
FILLER = {personas.DIABLO: ("One moment.", "Let me see."), personas.MILIM: ("Hmm, let me see.", "One second.")}
START = {
    personas.DIABLO: ("Let's begin.", "Very well, Japanese it is.", "With pleasure."),
    personas.MILIM: ("Let's go.", "Japanese time.", "Yay, let's practise."),
}
END = {
    personas.DIABLO: ("Good work. {summary}", "We'll leave it there. {summary}", "That will do for now. {summary}"),
    personas.MILIM: ("Good job. {summary}", "That was fun. {summary}", "Okay, done. {summary}"),
}
STUCK = ("These stuck, {words}.", "You held onto these today, {words}.", "These stayed with you, {words}.")
NOT_YET = ("We'll bring these back next time, {words}.", "These just need another pass, {words}.", "Still settling in, {words}.")
STOPPED = {personas.DIABLO: ("As you wish.", "Very well."), personas.MILIM: ("Okay.", "Sure, later then.")}
KEPT = 8


def vary(choices, recent, rng=random, **words):
    """One of the choices, not one said lately, filled in. recent is the session's list of templates
    used, newest last, and is kept up to date here."""
    if isinstance(choices, dict):
        choices = choices[words.pop("persona", None) or personas.DIABLO]
    words.pop("persona", None)
    late = [one for one in recent if one in choices][-min(KEPT, len(choices) - 1):] if len(choices) > 1 else []
    picked = rng.choice([choice for choice in choices if choice not in late] or list(choices))
    recent.append(picked)
    del recent[:-KEPT * 3]
    said = picked.format(**words)
    return said[:1].upper() + said[1:]


def calmly(line):
    """A line of practice as a voice is sent it, told to stay calm (docs/voice.md). Its words stay the
    line's, so the cue is never shown and only a voice that performs cues gets it."""
    text = str(line or "")
    return cues.Line(text, f"{CALM} {text}") if text.strip() else text
