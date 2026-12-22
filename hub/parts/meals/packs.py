import re

NOT_EATEN = (r"(?:to|been|better|forgotten|planned|thought|hoped|wanted|known|seen|made|done|gone|said|asked|already|never|not|no|enough|"
             r"trouble|fun)\b|(?:an?|the|my|some|two|three)\s+(?:\w+\s+)?(?:meetings?|calls?|class|lessons?|lectures?|exams?|ideas?|"
             r"questions?|problems?|issues?|look|dreams?|nap|day|week|night|time|shower|appointments?|chat|talk|feeling)\b")
ATE = re.compile(rf"\b(?:had(?!\s+(?:{NOT_EATEN}))|ate|eaten|eating|drank|drunk|drinking)\b", re.I)


def needed(text, machine, state):
    """The food rules come with a line that reports a meal or a drink."""
    return ["food"] if not machine and ATE.search(text) else []
