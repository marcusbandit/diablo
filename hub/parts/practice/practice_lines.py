"""What a practice session says around the words themselves, for each persona.

Every list holds several ways to say one thing, and vary() leaves out the ones used lately, so a
session never falls into one phrase. {meaning} is the English, {line} the Japanese.

A question is asked in a small scene (hub/parts/practice/practice_scenes.py). ASK and IN_A_LINE are for a line that has none:
IN_A_LINE puts the word in a sentence, ASK is for a whole line and for the kinds that bring their own Japanese. No
question is a bare word, since what a word is may hang on what it is said about. AGAIN, REPEATED and STILL are
for the kinds without a scene, and say what he is to give back. BACK is said for a word that comes back in the
same session, KEPT_IT for one he still has minutes after he was told it. Only lines said after his guess hold {meaning}, but
for the questions that ask for its Japanese: a word he is to repeat always comes with what it means.

OWN_LINE is for an answer that is a whole line of his own, MOVE_ON for one the ears could not make out twice.

EXAMPLE gives a sentence with its English, for a word he has been told. EXAMPLE_OPEN holds the Japanese alone and
EXAMPLE_ENGLISH the English alone, for a question that is still open, so neither answers it.

No line of practice is shouted: each goes to the voice through cues.calmly().
"""

import random

from ... import answers, personas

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
NOT_THAT_SAID = ("Not quite. That was {said}, a different word.", "Not that one. You said {said}, another word.", "That came out as {said}, which is another word.")
NOT_THAT_MEANT = ("Not quite. {said} is {line}, a different word.", "Not that one. {said} would be {line}, another word.")
NOT_THAT_ENGLISH = ("Not quite. {said} is another word.", "Not that one. {said} is a different word.")
WHAT_WAS_THAT = ("All that reached me was {line} itself. What did you say, in English?", "I only heard {line} there, the word I asked about. What was your answer, in English?")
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
BACK = ("This one is from earlier.", "Back to one from earlier.", "You heard this one earlier.")
GUESS = {
    answers.MEAN: ("Have a guess. What could {line} mean?", "Try one guess. What might {line} mean in English?",
                   "Take a wild guess. What does {line} mean?", "Give it one guess. What could {line} mean in English?"),
    answers.SAY: ("Have a try anyway.", "Give it a go in Japanese.", "Just try to say it in Japanese."),
    answers.REPLY: ("Have a try anyway.", "Give it a go in Japanese.", "Just try to say it in Japanese."),
}
GO_ON = ("Go on then, what does {line} mean?", "Tell me then, what is {line} in English?", "Good, what does {line} mean in English?")
ASK = {
    answers.MEAN: ("Someone turns to you and says, {line}. What are they telling you in English?",
                   "You overhear, {line}. What does that mean in English?",
                   "A friend says, {line}. What would that be in English?"),
    answers.SAY_AFTER: ("{line}, {meaning}. Say it after me, {line}.", "{line}, for {meaning}. Repeat after me, {line}.",
                        "{line}, {meaning}. Try saying it with me, {line}."),
    answers.SAY: ("You want to tell a friend, {meaning}. How would you put that in Japanese?",
                  "Someone waits for you to say, {meaning}. What do you tell them in Japanese?"),
    answers.REPLY: ("Answer me in Japanese. {line}?", "{line}? Answer in Japanese."),
}
IN_A_LINE = {
    answers.MEAN: ("Someone tells you, {sentence}. What does {line} mean in there, in English?",
                   "You overhear, {sentence}. What is {line} in English?"),
    answers.SAY: ("You want to say, {translation}. Which Japanese word do you need for {meaning}?",
                  "Picture saying, {translation}. What is the Japanese for {meaning} there?"),
}
AGAIN = {
    answers.SAY_AFTER: ("{line}, {meaning}. Say it after me, {line}.", "Once more, {line}, {meaning}. Say it now, {line}."),
    answers.REPLY: ("Answer me in Japanese. {line}?", "{line}? Answer in Japanese."),
}
REPEATED = {
    answers.SAY_AFTER: ("Once more, {line}, {meaning}. Now you say it.", "Here it is again, {line}, {meaning}. Say it after me."),
    answers.REPLY: ("Once more. {line}? Answer in Japanese.", "Here it is again. {line}? Answer in Japanese."),
}
STILL = {
    answers.SAY_AFTER: ("Take your time. {line}, {meaning}. Say it after me.", "Still there? Say {line} after me, {meaning}."),
    answers.REPLY: ("Take your time. {line}? Answer in Japanese.", "Still there? Answer in Japanese. {line}?"),
}
ECHOED = ("That's the Japanese. I'm looking for the English. What does {line} mean?",
          "You said it well. Now in English, what does {line} mean?",
          "Yes, that's the word. What does {line} mean in English?")
ONCE_MORE = ("Once more.", "Here it is again.", "Of course, again.")
TAKE_TIME = ("Take your time.", "Still there?", "No rush.")
OWN_LINE = {
    personas.DIABLO: ("A full sentence, no less. Nicely handled.", "Most impressive, sir. Quite beyond a single word.",
                      "You built the whole phrase yourself. Well done.", "A complete sentence. That is rather sharp."),
    personas.MILIM: ("Look at you, tossing out a whole sentence.", "A whole sentence already. Showing off a little.",
                     "That was a whole line, and it worked.", "Nice one, you went straight for a sentence."),
}
MOVE_ON = ("My ears missed that one. Let us continue.", "Still fuzzy on my end. Moving right along.",
           "My ears are acting up. On to another.", "I could not catch that. Next one instead.")
IN_ENGLISH = ("In English.", "Tell me in English.", "In English, please.")
IN_JAPANESE = ("In Japanese.", "Say it in Japanese.", "In Japanese, please.")
WHAT_IS_WRONG = {
    personas.DIABLO: ("My mistake. What did I get wrong?", "I stand corrected. Where did I go wrong?", "My apologies. What did I miss?"),
    personas.MILIM: ("Oops. What did I get wrong?", "Good catch. What did I mix up?", "My bad. What did I miss?"),
}
VOIDED = {
    personas.DIABLO: ("My mistake. That one does not count.", "A poor question, and mine. It is struck out.", "You are right, sir. That question is void."),
    personas.MILIM: ("My mistake. That one doesn't count.", "Yeah, bad question. It's gone.", "You're right, that was on me. It doesn't count."),
}
WAIT = ("Take your time.", "No rush.", "Whenever you're ready.")
RESUME = ("Back to it.", "Where were we.", "Right, onwards.")
PART_MISSED = ("I did not catch the part that came through as {part}. Could you say that bit again?",
               "One part got lost on the way, it came through as {part}. Say that bit once more for me.")
PART_LEFT = ("I still cannot make out {part}, so let us leave that one there.",)
MISHEARD = ("I didn't catch that.", "Sorry, I missed that.", "That didn't come through.")
NO_ANSWER = ("I don't have an answer to that right now.",)
HINT = {
    answers.MEAN: ("In English it starts with {first}.", "The English word starts with {first}."),
    answers.SAY: ("In Japanese it starts with {first}.",),
    answers.REPLY: ("It asks, {meaning}.",),
}
EXAMPLE = ("For example, {sentence}, {translation}.", "You can say, {sentence}, {translation}.", "In a sentence, {sentence}, {translation}.")
NEW_WORD = ("{line} means {meaning}.", "{line}. That means {meaning}.", "In English, {line} means {meaning}.")
MELODY = {
    "flat": ("{line} starts low, goes up, and stays up.", "Start {line} low, rise after the first beat, and stay up."),
    "first": ("{line} starts high and drops right after {mora}.", "Start {line} high on {mora}, then let your voice drop."),
    "middle": ("{line} goes up and drops after {mora}.", "In {line}, lift your voice, then drop it after {mora}."),
    "last": ("{line} goes up to the end, and the next word drops.", "Start {line} low, go up to the end, then drop on the next word."),
}
SLOWER = ("Slowly, {sentence}.", "Once more, slowly. {sentence}.", "A little slower. {sentence}.")
EXAMPLE_OPEN = ("Here it is in a sentence, {sentence}.", "Listen to this sentence, {sentence}.", "Try hearing it here, {sentence}.")
EXAMPLE_ENGLISH = ("Picture saying, {translation}.", "In a sentence, {translation}.")
TRY_AGAIN = ("Not quite.", "Not that one.", "That's not it.")
FILLER = {personas.DIABLO: ("One moment.", "Let me see."), personas.MILIM: ("Hmm, let me see.", "One second.")}
START = {
    personas.DIABLO: ("Let's begin.", "Very well, Japanese it is.", "With pleasure."),
    personas.MILIM: ("Let's go.", "Japanese time.", "Yay, let's practise."),
}
# Session type announcements: said after the greeting when the type is not learning.
START_SPEAKING = {
    personas.DIABLO: ("Today we focus on speaking the words you know.",
                      "We shall practise saying words you have learned.",
                      "This time, speaking what you know.",
                      "Let us speak the Japanese you have."),
    personas.MILIM: ("Today let's practise saying words you know.",
                     "Speaking practice this time, with words you have.",
                     "Let's say some Japanese you know.",
                     "Time to speak what you've learned."),
}
END = {
    personas.DIABLO: ("Good work. {summary}", "We'll leave it there. {summary}", "That will do for now. {summary}"),
    personas.MILIM: ("Good job. {summary}", "That was fun. {summary}", "Okay, done. {summary}"),
}
STUCK = ("You remembered {words}.", "You knew {words}.", "You did well with {words}.")
NOT_YET = ("To practise more, {words}.", "We can come back to {words}.", "For next time, {words}.")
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
