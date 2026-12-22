import logging
import re

from ...modules import workout

logger = logging.getLogger(__name__)

EXERCISE = r"(?:reps?|sets?|push[ -]?ups?|pull[ -]?ups?|sit[ -]?ups?|squats?|crunches|burpees|lunges)"
SEVERAL = (r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|"
           r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)")
TRAINED = re.compile(rf"\b(?:did|done|finished)\s+(?:(?:another|about|like|only|all)\s+)?{SEVERAL}\b|"
                     rf"\b(?:one|{SEVERAL})\b[^.?!]*\b{EXERCISE}\b|\b{SEVERAL}\s+(?:more\s+|of\s+(?:these|those|them)\s+)?done\b", re.I)


def needed(text, machine, state):
    """The health rules come while a workout is open, and with a line that reports a set."""
    try:
        training = workout.training()
    except Exception:
        logger.exception("could not read the open workout")
        training = False
    return ["health"] if training or (not machine and TRAINED.search(text)) else []
