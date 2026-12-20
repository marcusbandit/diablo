"""What Milim and Diablo feel: the one catalogue of feelings their faces can show, and how each is found.

The glow of the orb already says whether she listens, thinks or talks, so her face is free to show a feeling
the whole time, and so is his. This module names the feeling, for the desk and the phone alike; which drawn
face shows it is in assets/faces/<persona>/moments.json, beside the drawings, and presence/headface.js and
the app's HeadRig.kt pick one from there. tests/presence/headface.test.mjs keeps the lists equal.

    of_cues     a sentence written with an expression cue (hub/cues.py) has its feeling already: FROM_CUES
    tag         the sentences without one are read by Jev in a single call, one question each
    react       what a line the owner said stirs, while it is listened to and the answer worked on

A sentence nobody can read, Jev slow or away, is plain. Nothing here ever holds up a spoken word."""

import logging
import re
import threading

from . import cues, owner, personas

log = logging.getLogger("diablo.feelings")

PLAIN = "plain"
FEELINGS = {
    "plain": "a bare fact with no feeling in it at all",
    "friendly": "warm and easy: a greeting, thanks, small talk, helpful everyday news",
    "happy": "cheerful: something nice happened or is about to",
    "joke": "a joke, a pun, laughing at something funny",
    "teasing": "cheeky or dry teasing, sarcasm, a playful dare",
    "bashful": "flattered, shy or a little embarrassed, sweet about a compliment",
    "content": "satisfied, calm, relieved, all is well",
    "proud": "praise for {owner}, showing off, a win",
    "finished": "a job is done, it worked, something is ready",
    "excited": "good news, a celebration, cannot wait",
    "amazed": "wow, something big or unexpected",
    "curious": "a question to {owner}, real interest in something",
    "confused": "something does not add up, she did not understand",
    "doubting": "not sure, weighing options, a maybe",
    "hopeful": "encouraging him, asking nicely, hoping it works out, touched by something",
    "sulky": "a mild complaint, a nag, something she has said before",
    "annoyed": "irritated: something is broken or blocked, a firm no",
    "sorry": "an apology, something failed, she got it wrong",
    "sad": "bad news, sympathy for a hard day",
    "worried": "a warning, a risk, something might go wrong",
    "nervous": "awkward or tense, a close call, a deadline coming",
    "sleepy": "late, tired, bedtime, good night",
    "bored": "a dull detail, routine, a long list",
}
FEELINGS = owner.fill_all(FEELINGS)

FROM_CUES = {
    "happy": "happy", "delighted": "happy", "grateful": "friendly", "empathetic": "hopeful",
    "satisfied": "content", "calm": "content", "relaxed": "content",
    "proud": "proud", "confident": "proud", "determined": "proud",
    "excited": "excited", "hysterical": "joke", "surprised": "amazed",
    "curious": "curious", "confused": "confused", "uncertain": "doubting", "doubtful": "doubting",
    "hopeful": "hopeful", "optimistic": "hopeful", "moved": "hopeful",
    "embarrassed": "bashful", "ashamed": "bashful",
    "sarcastic": "teasing", "disdainful": "teasing", "contemptuous": "teasing",
    "angry": "annoyed", "frustrated": "annoyed", "disgusted": "annoyed", "upset": "sulky",
    "jealous": "sulky", "envious": "sulky", "unhappy": "sulky", "disappointed": "sulky",
    "sad": "sad", "depressed": "sad", "lonely": "sad", "nostalgic": "sad", "sympathetic": "sad",
    "compassionate": "sad", "resigned": "sad", "pessimistic": "sad",
    "regretful": "sorry", "guilty": "sorry",
    "worried": "worried", "scared": "worried", "anxious": "nervous", "nervous": "nervous",
    "bored": "bored", "indifferent": "bored",
    "laughing": "joke", "chuckling": "joke", "sighing": "sulky", "groaning": "annoyed",
    "gasping": "amazed", "yawning": "sleepy", "snoring": "sleepy",
}
TIMEOUT = 1.5
MOST = 12
SAYS = owner.fill_all({
    personas.MILIM: "Milim, a small, bright, playful hand-drawn demon girl, is saying this out loud to {owner}: {text} "
                    "Pick what her face shows for each sentence, the way an animator acts a line. Use plain only for a "
                    "sentence with no feeling at all.",
    personas.DIABLO: "Diablo, a hand-drawn demon butler, composed, dry and quietly amused, is saying this out loud to {owner}: "
                     "{text} Pick what his face shows for each sentence, the way an animator acts a line. Use plain only for a "
                     "sentence with no feeling at all.",
})
HEARS = owner.fill_all({
    personas.MILIM: "{owner} just said this to Milim, his small, bright, playful assistant: {text} "
                    "Pick what her face shows as she hears it, the way a friend's face answers before she speaks.",
    personas.DIABLO: "{owner} just said this to Diablo, his composed, dry, quietly amused butler: {text} "
                     "Pick what his face shows as he hears it, the way a friend's face answers before he speaks.",
})
NAMES = {personas.MILIM: ("Milim", "she"), personas.DIABLO: ("Diablo", "he")}


def criteria(persona):
    """The catalogue in the words of the one who feels it."""
    if persona == personas.MILIM:
        return FEELINGS
    return {feeling: re.sub(r"\bshe\b", "he", meaning) for feeling, meaning in FEELINGS.items()}


def of_cues(sentence):
    """The feeling a sentence was written with, from its first cue that names one, or ""."""
    return next((FROM_CUES[cue] for cue in cues.used(sentence) if cue in FROM_CUES), "")


def _ask(state, questions, timeout, origin):
    from . import jev

    key = jev._key()
    return jev.ask(state, questions, key, timeout, origin=origin) if key else None


def tag(sentences, ask=None, timeout=TIMEOUT, persona=personas.MILIM):
    """The feeling of each sentence, in order. `ask` is jev.ask without its key, or the ears' own."""
    found = [of_cues(sentence) for sentence in sentences]
    open_ = [i for i, feeling in enumerate(found) if not feeling and any(c.isalpha() for c in str(sentences[i]))][:MOST]
    if open_:
        persona = personas.of(persona)
        name, they = NAMES[persona]
        questions = {f"s{i + 1}": {"type": "choice", "criteria": criteria(persona),
                                   "instructions": f"What does {name}'s face show while {they} says: \"{str(sentences[i])[:300]}\""}
                     for i in open_}
        try:
            answer = (ask or _ask)(SAYS[persona].format(text=" ".join(map(str, sentences))[:900]), questions,
                                   timeout=timeout, origin="jev feelings") or {}
        except Exception:
            log.exception("reading the sentences failed, the face stays plain")
            answer = {}
        for i in open_:
            found[i] = answer.get(f"s{i + 1}") if answer.get(f"s{i + 1}") in FEELINGS else ""
    return [feeling or PLAIN for feeling in found]


def react(text, ask=None, timeout=TIMEOUT, persona=personas.MILIM):
    """What she, or he, feels about a line the owner said, or "" when it stirs nothing or cannot be read."""
    if not any(c.isalpha() for c in str(text or "")):
        return ""
    persona = personas.of(persona)
    name, they = NAMES[persona]
    questions = {"face": {"type": "choice", "criteria": criteria(persona),
                          "instructions": f"What does {name}'s face show the moment {they} has heard him?"}}
    try:
        answer = (ask or _ask)(HEARS[persona].format(text=str(text)[:600]), questions, timeout=timeout, origin="jev feelings") or {}
    except Exception:
        log.exception("reading his line failed, the face does not react")
        return ""
    feeling = answer.get("face")
    return feeling if feeling in FEELINGS and feeling != PLAIN else ""


def soon(work):
    """Starts work() on a thread; the returned call gives its answer, waiting at most `wait` seconds more,
    or None while it is still at it."""
    box, done = {}, threading.Event()

    def run():
        try:
            box["found"] = work()
        except Exception:
            log.exception("finding the feeling failed")
        finally:
            done.set()

    threading.Thread(target=run, daemon=True, name="feelings").start()

    def result(wait=TIMEOUT + 0.5):
        done.wait(wait)
        return box.get("found")

    return result


def spoken(text):
    """The sentences of a line as they are said, its cues still in them."""
    from . import sentences

    return sentences.split(cues.expressive(text)) or [cues.expressive(text)]


def tag_soon(sentences, ask=None, then=None, persona=personas.MILIM):
    """`tag` beside the speech fetch, so nothing waits for it: result(wait) as `soon` gives it, at once when
    every sentence was written with its feeling. `then` is called with the feeling the line starts on."""
    def work():
        found = tag(sentences, ask, persona=persona)
        if then is not None and found:
            then(found[0])
        return found

    if all(of_cues(sentence) for sentence in sentences):
        found = work()
        return lambda wait=0.0: found
    return soon(work)


def timed(sentences, found, words):
    """[[seconds, feeling]] for a measured line: each sentence's feeling from its first word on. `words` is
    [start, end] per word of the line. Neighbours that feel the same are one entry."""
    out, word = [], 0
    for sentence, feeling in zip(sentences, found or []):
        if not out or out[-1][1] != feeling:
            out.append([words[min(word, len(words) - 1)][0] if out and words else 0.0, feeling])
        word += len(str(cues.read(sentence)).split())
    return out


def track(text, ask=None, persona=personas.MILIM):
    """[[share, feeling]]: where in the spoken text each feeling starts, from 0 to 1 by its letters, for a
    player that knows only how long the clip is. Neighbours that feel the same are one entry."""
    said = spoken(text)
    heard = [len(cues.read(sentence)) for sentence in said]  # a cue is acted, never spoken
    found, total, at, out = tag(said, ask, persona=persona), sum(heard) or 1, 0, []
    for length, feeling in zip(heard, found):
        if not out or out[-1][1] != feeling:
            out.append([round(at / total, 3), feeling])
        at += length
    return out
