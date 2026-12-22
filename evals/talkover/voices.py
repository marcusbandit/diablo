"""Everybody in the bench as a computer voice: Kokoro on this box says the lines (deploy/ears-install.sh), and they are
kept in the cache. Every line is invented."""

import hashlib
import json
import os
from pathlib import Path

import numpy as np

from voice import kokoro

from .room import RATE

CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "diablo" / "talkover-bench"
OWNER, HIM, HER = "am_michael", "bm_george", "bf_emma"
STRANGERS = ("am_adam", "am_fenrir", "am_puck", "bm_lewis", "bm_fable", "bm_daniel", "af_heart", "af_bella", "af_sarah", "bf_isabella")
SAYS = (
    "Can you put the oat milk on the list as well?", "What about the one in the kitchen, is it still on?",
    "I meant the other lamp, the one by the window.", "Skip to the part about the train tomorrow.",
    "That is not the file I was asking about.", "Read me the second one again, but slower.",
    "How long does that take if I start it now?", "Just tell me which one is cheaper.",
    "Turn the heating down before you do that.", "Who sent the last message in there?",
    "Then move the meeting to the afternoon instead.", "Open it on the other screen, please.",
)
LEARNED = (
    "The kettle takes about four minutes when it is full to the top.", "I left the blue folder on the table by the door this morning.",
    "We should paint the shed before the rain comes back next week.", "The second train is slower, but it has far better seats.",
    "Put the potatoes in first and the carrots ten minutes later.", "My bicycle needs a new chain and probably both brake pads.",
    "They closed the bridge, so everybody drives past the harbour now.", "The film was too long, but the last half hour was worth it.",
    "If the printer blinks twice, open the back and take the paper out.", "I keep the spare key under the third flower pot on the left.",
    "The museum is free on the first Sunday of every month.", "Nobody told me that the shop had moved across the street.",
)
STOPS = ("Stop.", "Wait.", "No.", "Hold on.", "No, stop.")
BACKS = ("Mm.", "Yeah.", "Okay.", "Uh huh.", "Yeah, yeah.")
REPLIES = (
    "The hall lamp is off and the heating is at nineteen degrees.", "There are three things on the list for tomorrow, and the first one is the dentist at ten.",
    "The parcel left the depot this morning, so it should be here before four.", "I found two trains that fit, one at a quarter past eight and one just before nine.",
    "The backup ran last night and nothing in it looks out of place.", "It will rain from about two, so take the washing in before lunch.",
    "The recipe wants half a litre of stock, and you have just enough for that.", "The last build failed on one test, and the fix for it is already on its way.",
)


def say(text, voice):
    """The line in that voice: {"audio", "words"}, the words as [word, start, end]."""
    kept = CACHE / f"{voice}-{hashlib.sha1(text.encode()).hexdigest()[:16]}.npz"
    if kept.exists():
        with np.load(kept) as found:
            return {"audio": found["audio"], "words": json.loads(str(found["words"]))}
    from scipy.signal import resample_poly

    pcm, words = kokoro.Client().say(text, voice)[:2]
    audio = resample_poly(np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0, 2, 3).astype(np.float32)
    CACHE.mkdir(parents=True, exist_ok=True)
    fresh = kept.with_suffix(f".{os.getpid()}.npz")
    np.savez_compressed(fresh, audio=audio, words=json.dumps(words or []))
    os.replace(fresh, kept)
    return {"audio": audio, "words": words or []}


def replies(rng, voice=HIM, seconds=20.0):
    """Lines of his one after the other, at least this long together."""
    out, long = [], 0.0
    while long < seconds:
        out.append(say(REPLIES[int(rng.integers(len(REPLIES)))], voice))
        long += len(out[-1]["audio"]) / RATE
    return out
