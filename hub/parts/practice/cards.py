"""The examples on a word's card. While a question is open no card answers it."""

from ... import answers
from . import aloud, coach, lesson, practice, store


def of(word):
    """{word, paint, examples, audio, slow} for a word of his list or a practice line, looked at while no question or any is open,
    the one that waits behind a word he says again among them: the word he is asked to say is neither read nor said here and no sentence with it is shown, and a sentence with the word he is
    asked the meaning of has no English."""
    word = str(word or "").strip()
    _, state = practice._open()
    asked, palette = [item for item in practice._asked_now(state) if item], practice._palette(state)
    saying, meaning = ([item for item in asked if (item["kind"] == answers.MEAN) is mean] for mean in (False, True))
    found = lesson.examples(word, saying, palette)
    found = [one if lesson.hides(one["sentence"], meaning) else dict(one, meaning="") for one in found]
    free = lesson.hides(word, saying)
    known = free and (any(word == one["word"] for item_ in coach.bank() for one in item_["words"]) or bool(store.japanese_word(word, coach.language())))
    return {"word": word, "paint": palette.paint(word) if free else None, "examples": found,
            "audio": aloud.link(word) if known else "", "slow": aloud.link(word, True) if known else ""}


def beside(card):
    """What the card of a tapped word has besides its reading and meaning: {examples, audio, slow}, by the word as written and then by
    its dictionary form."""
    for word in dict.fromkeys(filter(None, (card["surface"], card["lemma"]))):
        found = of(word)
        if found["examples"] or found["audio"]:
            return {key: found[key] for key in ("examples", "audio", "slow")}
    return {"examples": [], "audio": "", "slow": ""}
