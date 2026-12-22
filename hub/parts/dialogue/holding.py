"""How a part gets a conversation: it says what it is about, gets a Talk that is ready to open its mouth, and gives it a line (docs/dialogue.md)."""

from ... import owner as him
from . import ears, mind, voice
from .checking import Check
from .talk import Brief, Talk
from .words import AGREED, LANGUAGES, MIND, NOTHING_AGREED


def lacks():
    """What is missing before he can talk with anybody, as (id, words) pairs."""
    wanted = (("ears", ears.ready, "speech to text"), ("voice", voice.ready, "a voice"), ("mind", mind.ready, "a brain that is signed in"),
              ("name", him.name, "the name he calls for, which diablo setup asks for"))
    return [(each, label) for each, ready, label in wanted if not ready()]


def told(language, owner, brief, agree="", more=""):
    """What the mind knows: these words and nothing else."""
    may = AGREED.format(agree=agree, name=owner) if agree else NOTHING_AGREED.format(name=owner)
    return MIND.format(name=owner, language=LANGUAGES[language], agree=may, more=more, brief=brief)


async def hold(dialogue, language, owner, brief, opening, agree="", more="", **how):
    """A talk with everything started that takes seconds to start. `how` goes on to Brief. Close it with Talk.close() when no line came."""
    talk = Talk(dialogue, ears.Ears(language), voice.made(language), mind.made(told(language, owner, brief, agree, more)),
                Brief(language, owner, opening, Check(f"{brief}\n{opening}", agree, owner), **how))
    try:
        await talk.prepare()
    except BaseException:
        await talk.close()
        raise
    return talk
