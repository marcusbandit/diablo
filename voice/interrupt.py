import random
import re

RESUME_LINES = [
    "As for what you asked for before, sir.",
    "Returning to your earlier command, sir.",
    "Picking up where we left off, sir.",
    "To resume where I was cut short, sir.",
    "Back to the matter at hand, sir.",
    "If I may continue, sir.",
    "Resuming my previous report, sir.",
    "As I was saying, sir.",
    "Allow me to finish my earlier thought, sir.",
    "Onward with what you requested before, sir.",
]

BARGE_ACKS = [
    "I am sorry, sir.",
    "Yes, sir?",
    "Stopping, sir.",
    "Listening, sir.",
]

_LAUGHTER = re.compile(
    r"\b(?:ku+f[u*]+|ke+ke+|he+he+|ha+ha+|mwah+a+)\b[.,!?;:~]*\s*",
    re.IGNORECASE,
)
_STAGE_DIRECTIONS = re.compile(r"\*[^*]{0,60}\*")
_TILDES = re.compile(r"~+")


def pick():
    return random.choice(RESUME_LINES)


def barge_ack():
    return random.choice(BARGE_ACKS)


def remainder(text, elapsed, duration):
    if duration <= 0 or elapsed <= 0:
        return ""
    if elapsed >= duration * 0.9:
        return ""
    cut = len(text) * (elapsed / duration)
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        start = text.find(sentence)
        if start >= cut and sentence.strip():
            return text[start:].strip()
    return ""


_PUA = re.compile(r"[\ue000-\uf8ff]")


def scrub(text):
    return tidy(text).strip(" \"'").strip()


def tidy(text):
    """`scrub` for a stretch inside a line: its quotes stay, since 'll may follow a tag there."""
    text = _LAUGHTER.sub("", text)
    text = _STAGE_DIRECTIONS.sub("", text)
    text = _TILDES.sub("", text)
    text = _PUA.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()
