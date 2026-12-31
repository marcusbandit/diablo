"""Japanese practice: a session that runs by itself beside the main conversation, quick enough to
feel like talking.

Asked for on 2026-12-12: a coach that answers at once, carries on until he stops it, and stays out of the main
chat. A session asks one question at a time. A plain right answer is known before the question is asked
(hub/parts/practice/practice_words.py) and needs no model (hub/answers.py): the words for it and the next question are ready with the
question itself ("ahead"), so the ears can have the audio made while he thinks. Everything else he says, a sentence, a
question, a joke, a complaint, a wrong answer or one that was heard badly, gets a turn of the tutor (hub/parts/practice/tutor.py),
which reads the talk so far and replies to it. Without a tutor the rules here settle it, with Jev for what the matcher
cannot (_at_once()) and Opus where Jev is not sure or words are needed. A line that is not practice at all, an order or another question, gives None and goes
to the main brain as ever; the practice question is asked again after the reply. While a question is
open a line is his answer unless it plainly is not: one of a word or two is a guess whatever the
model says of it, so it never reaches a command or the chat.

The tutor says what his line is; what is recorded is decided here by what was heard (_tutor_says()). The word in a
sentence of his own, inflected or negated, is the strongest proof (green.USED), also for the other words he has met that
he used in it. It is a miss only when he said another word or that he does not know it (answers.clearly_other()): a
likely mishearing never is, and a word that could not be made out twice has peace until the next session.

Questions put him in a small scene in which the word has one clear form (teaching.scene()), never "what is two".

Four kinds of question, most of them listening: what a line means, say it after me, say this in
Japanese, and a small question in Japanese to answer in Japanese. Which words come is decided by the
cards (hub/parts/practice/coach.py): five new or red words at a time, and the others that are due in between.

The owner asked on 2026-12-13 to guess before he is told anything. So a word he has not learned, any that is not
green, comes in a line he is to understand. A no gets him one guess, and only a wrong guess, or
not wanting to guess, gets the meaning. He is first asked to say a word in Japanese, and told how only
when that did not work. A green word he gets wrong has a hint and a second try before the answer. A right guess after a no
counts as met, never as known (green.GUESS, and green.ECHO for a word he had to say). Every question
carries the colour of its word for the card, which is left out where the name of the colour is the answer itself. It is not said.

He asked the same day that practice teach him. A word he misses gets a sentence and something to remember it by
(hub/parts/practice/teaching.py), comes back after a minute and a half and once more minutes later (RETURN_S), never before APART others were asked, in another scene
than before (_ways()), and MOST times in a session at most: what does not stick by then rests until the next one. Right within
SPACED_S of being told is no proof that he has it (green.TOLD), so only the later one counts. A word that
counted is done for the session and another takes its place among the five. The session ends with the words
that stuck and those that did not (summary()), and the next one opens with those that did not. From how Duolingo
brings mistakes back: the return is announced as one from earlier, and he hears it when a word has stuck. An answer that sounds like the right one, or a repeat that
came out as another word, was more likely misheard than wrong: he is asked to say it again, once, and nothing
is marked for it either way.

Everything he says gets something said back, and every time a question is asked it says whether it
wants the English or the Japanese (hub/parts/practice/practice_lines.py). A repeat of the Japanese where the English
is wanted is told so, and marks nothing. No word is gone over for long: after FAILS tries that did not
get there, or ROUNDS of anything without an answer, he is told it and the next one comes.

What he says is never lost (2026-12-14): his line stays on the screens with what it was understood as and whether it was right
("last" in public()), and one that nothing came of is kept among the lines too (overheard()). A line that could not be made
out gets the same question again, word for word. Only what he said himself counts as right: a word the tutor had to give
him, or correct the sound of, does not. The small words in a sentence are explained until he has them (hub/parts/practice/grammar.py).

How he says the Japanese is taught beside all this (hub/parts/accent/accent.py, hub/parts/practice/accent_lesson.py). The clip of an answer is looked at
in the background, and what came of it waits for the next gap between two questions (_onwards()): one thing that was off, how
to put it right, the line said right, and a try of his own. It never marks a card, and the question that was ready stays
the next one.

How long a session runs and which kinds of question it asks are his to set (hub/parts/practice/practice_settings.py, #825). Both are read
when a session starts: after its size in questions it ends the way a stopped one does, with what stuck, and a kind he did
not pick is never asked: a question of another kind for the same word is asked in its place (_fit()). A word he has not
got yet (new or red) is never asked to be said from the English: with only that kind picked, a word he has is asked instead,
else he says the new one after the voice, and a session of only such kinds is a speaking one. Each answered
question leaves right, help or missed in results, each question the colour its word had when it was asked, and the end
of a session the words whose colour it moved (_moved()), so a screen can show the session as it went.

A session and everything said in it live in coach_sessions and coach_lines, never in the messages;
the main conversation gets one line when it ends. The setting japanese.coach is the switch: turning
it on from anywhere starts a session, turning it off ends it.
"""

import asyncio
import difflib
import json
import logging
import random
import re
import threading
import time
import uuid

from ... import answers, cues, db, events, furigana, hearing, heardas, jev, loops, models, owner, parts, personas, romaji, route, sections, sentences, settings, threads
from . import accent_lesson, aloud, asking, coach, green, lesson, paint, practice_lines as lines, practice_settings, practice_words, teaching, tutor
from . import confirmwords, pitch
from . import language as languages
from ...lang import ja
from . import grammar, store

logger = logging.getLogger("diablo.hub.practice")

KIND = "coach"
MODEL = models.OPUS
EFFORT = models.EFFORT
JUDGE_S = 7.0
JEV_S = 1.5
KIND_SURE = 0.7
RIGHT_SURE = 0.75
RETRY_S = 4.0
KINDS = ("answer", "unclear", "sentence", "explain", "lost", "tell", "repeat", "hint", "thinking", "other")
FAILS = 2
ROUNDS = 4
TALKS = 8
OPEN_S = 180
PAUSE_RESUME_S = 600
PAUSE_END_S = 1800
TICK_S = 5
RETURN_S = (90, 300)
SPACED_S = 150
ANSWER_S = 10
APART = 3
MOST = 4
SCENES_KEPT = 3
REVIEW_EVERY = 3
NAMED = 3
KEPT_NAMES = 8
UNCLEAR = "unclear"
OBJECTION = "objection"
VOID = "void"
WISH_TAGS = {"practice", "coach", "coach mode"}
WISHES = 8
CORRECTED = "corrected"
MARKS = {answers.RIGHT: "right", CORRECTED: "corrected", answers.CLOSE: "corrected", "wrong": "wrong", answers.ECHO: "wrong",
         UNCLEAR: "unheard", "misheard": "unheard", answers.GIVE_UP: "open", answers.TELL: "open", VOID: "open"}
SPOKEN_BOX = 2
RECENT_LINES = 6
BANK_LOW = 6
BANK_ASK = 12
TALK_LINES = 8
KNOWN_TOLD = 30
OWN_LINE = re.compile("[぀-ヿ㐀-鿿々ー]{2,24}")
TONE_CHANCE = 0.25
HEARD_MAX = 6
CREDITED = 4
UNCLEAR_MAX = 2
AHEAD_WAIT_S = 6.0
SLOW_S = 2.0
ORDER_WORDS = 3
ASKING_WORDS = frozenset("what which who whose where when why how".split())
SMALL_TALK = frozenset("a an the some any to it he she they we i you his her their our my your is are was will would going gonna go do does did be been of for "
                       "at in on and or so me us him them this that please now just let s ll re m want wants".split())
REMARKS = frozenset("thanks thank sorry hello hi hey bye okay ok yes yeah no nope nice good great cool fine sure right really wow oh hm hmm well funny wait interesting damn".split())
ASKING, PAUSED = "asking", "paused"
HEARD_FROM = ("voice", "phone")
FRESH = {"tries": 0, "fails": 0, "rounds": 0, "hinted": False, "guessing": False, "unclear": False, "shown": 0,
         "part": False, "asked_back": False, "tried": None, "readings": None, "same": None, "credited": None, "void": False}
LEARNING = {"told": {}, "pool": [], "words": {}, "unclears": {}, "rest": [], "scenes": {}, "times": {}, "last": None}

START = re.compile(
    r"^(?:(?:please|hey|okay|ok|so|now|and|let us|can we|could we|shall we|can you|i want to|i would like to|start|begin|turn on|"
    r"switch on|enable|resume|continue|do|open|go to|put on|the|my|our|some) )*"
    r"(?:(?:japanese |language )?coach(?:ing)?(?: mode)?(?: on)?|(?:practice|practise|practicing|practising) (?:some |my )?japanese|"
    r"japanese (?:practice|lesson|session)|practice session)(?: (?:on|now|please|again|with me|mode|session))*$"
)
_STARTING = re.compile(r"\b(?:on|start|begin|enable|resume|continue|practi[cs]\w*|lesson|session|let us)\b")

_SAY_IT = re.compile(
    r"(?:^|[.;:,]\s*|\band )(?:(?:just|please|now|so|then|you|let's|try|try to|go ahead and|you (?:should|must|need to|have to)) )*"
    r"(?:say|saying|repeat|repeating|pronounce)\b(?! (?:what|the (?:english|meaning)|(?:it )?in english))", re.I)
_YOU_SAY = re.compile(r"^you say\b", re.I)

JUDGE = owner.fill(
    "You help run a quick spoken Japanese practice for {owner}, a beginner. You get the open question and what he said, through "
    "speech to text that mishears him, above all his Japanese. The spelling and the script of his words are the tool's, so never "
    "remark on them: he sees the word as the question has it. Decide at once what his line is and reply with one JSON object and "
    "nothing else: {\"kind\": ..., \"right\": ..., \"say\": ...}.\n"
    "kind is \"answer\" when he tries to answer, a vague guess or a description included, \"lost\" only when he says "
    "that he does not know, \"unclear\" when his words as written are no right answer but, said aloud, sound much like one, so that the "
    "tool may have misheard him: \"whether vein\" for weather vane, \"fine a table\" for find a table. Such a line is never right and never wrong, \"sentence\" when he asks for an example or to hear it in a sentence, \"tell\" when he asks to be told the answer or does not want to guess, \"repeat\" when he only says the Japanese of the question back, also when the tool wrote it as English "
    "words that sound like it, unless he is to give the English: then a word written down in English is his answer, \"hint\" when he asks for help, \"explain\" when he asks something about this word, the line, Japanese or what he is to do, or complains that practice "
    "does not answer him or is stuck, \"thinking\" when he is only thinking aloud or talking to himself, and \"other\" when it is "
    "not practice: an order, small talk, or a real question about his day or the world, also when it happens to hold the word, such "
    "as asking what the weather will be when the line means weather. While the question is open his line is his answer "
    "unless it plainly is not: a single word or a short phrase is always a guess, so its kind is \"answer\" or \"unclear\", never "
    "\"thinking\" or \"other\", even when it sounds like an order or a remark.\n"
    "right, only for an answer: true when a fair teacher would accept it, a synonym or a looser wording with the same meaning "
    "included, judged by the words as they are written; false when it is wrong.\n"
    "say is spoken aloud. It is empty unless he asked something about the word, the line, Japanese or what he is to do, alone or "
    "along with his answer; then it is the short answer to that, one plain, warm sentence of at most twelve words. Never put a "
    "verdict, praise or a hint in it, and never the answer to the open question unless he has just given it himself. The coach asks "
    "the question again after it, so do not. Always speak English; a Japanese word in it is written in kana or kanji, never romaji. "
    "No exclamation marks, no dashes, no quotes, no markdown, no question at the end."
)
KINDS_MEAN = {
    "answer": "he tries to answer, a vague guess or a description included",
    "lost": "he says that he does not know",
    "unclear": "his words as written are no right answer but, said aloud, sound much like one, so the tool may have misheard him",
    "sentence": "he asks for an example or to hear it in a sentence",
    "tell": "he asks to be told the answer or does not want to guess",
    "repeat": "he only says the Japanese of the question back, also when the tool wrote it as English words that sound like it, unless he is to give the English: then a word written down in English is his answer",
    "hint": "he asks for help",
    "explain": ("he asks something about this word, the line, Japanese or what he is to do, alone or along with his answer, or complains that "
                "practice does not answer him or is stuck"),
    "thinking": "he is only thinking aloud or talking to himself",
    "other": "it is not practice: an order, small talk, or a real question about his day or the world",
}
JUDGED = {
    "kind": {"type": "choice", "criteria": KINDS_MEAN, "instructions": (
        "What his line is. While the question is open it is his answer unless it plainly is not: a single word or a short phrase is always a "
        "guess, so answer or unclear")},
    "right": {"type": "choice", "criteria": {
        "yes": "a fair teacher would accept it, a synonym or a looser wording with the same meaning included",
        "no": "it means something else, or it is no answer"}, "instructions": "Whether what he said is a right answer, judged by the words as written"},
}
WRITER = (
    "You write practice lines for a beginner in Japanese who trains his ear: single everyday words and very short polite sentences. "
    "Reply with a JSON list and nothing else. Each entry: {\"line\": Japanese in kana and common kanji, \"reading\": the whole line "
    "in hiragana, \"meaning\": short natural English, \"accept\": [every other English answer a beginner could rightly give, short], "
    "\"words\": [{\"word\", \"reading\", \"meaning\"}] the content words of the line in dictionary form, without particles}. "
    "No exclamation marks, full width ones included."
)

_lock = threading.RLock()
_quick = {}
_filling = {"task": None}
_early = {}
_ahead = {"plan": "", "task": None}
_clips = {}


def _model(name, system):
    if name not in _quick:
        _quick[name] = threads.Quick(system, spare=name == "judge", model=MODEL, effort=EFFORT)
    return _quick[name]


def ready():
    """Warms the judge and tops up the lines, off the turn's path. Called on the hub's loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    threading.Thread(target=furigana.available, name="words", daemon=True).start()
    if tutor.ready():
        ahead_soon()
    else:
        _model("judge", JUDGE).prepare()
    fill_soon()
    pitch.learn(_lines_to_say, store.japanese_mark(ja.PROFILE.code))


def _lines_to_say():
    """Every (line, reading) practice may show, for its pitch accent."""
    lines_ = [(item["line"], item["reading"]) for item in (*coach.bank(), *practice_words.PROMPTS)]
    return lines_ + [(word["word"], word["reading"] or word["word"]) for word in store.japanese_words(ja.PROFILE.code)]


def starts(text):
    """Whether the whole line asks for practice to begin."""
    words = answers.plain(personas.ANY_NAME.sub(" ", str(text or "")), fold=False)
    return bool(START.match(words) and _STARTING.search(words))


def _now(now):
    return time.time() if now is None else now


def _line(choices, item, state, rng, **more):
    """One of the lines, or of those for this kind of question, about the open word."""
    if item["kind"] in choices:
        choices = choices[item["kind"]]
    return lines.vary(choices, state["phrases"], rng, **{"persona": state["persona"], "line": item["line"], "meaning": item["meaning"], **more})


def _question(item, state, rng):
    """The question as it is asked first: that its word is back when he missed it earlier, then a small scene that
    needs the word, or one where he hears it, another than the last times."""
    back = _line(lines.BACK, item, state, rng) if item.get("back") else ""
    return f"{back} {_plainly(_ways(item, state, rng)[0][0], item, state, rng)}".strip()


def _ways(item, state, rng):
    """Every scene there is to put a question in, [(question, what it is known again by)], the ones he has not had for its word
    first. That is its own words, or the sentence it is about, however it is put."""
    if item["kind"] not in lines.IN_A_LINE or item["target"] != item["line"]:
        ways = {teaching.scene(item) or _in_a_line(item, state, rng): None}
    else:
        told = teaching.sentences(item["target"], item["meaning"], item["line"])[:SCENES_KEPT]
        ways = {teaching.scene(item): None, **{_line(lines.IN_A_LINE, item, state, rng, sentence=sentence, translation=translation):
                                               translation if item["kind"] == answers.SAY else sentence for sentence, translation in told}}
    had = state.get("scenes", {}).get(item["target"], [])
    ways = [(way, known or way) for way, known in ways.items() if way]
    return sorted(ways, key=lambda way: sum(way[1] in one for one in had))


def _plainly(question, item, state, rng):
    """The question with the language he is to answer in, when it does not say that itself."""
    if item["kind"] == answers.MEAN and not answers.wants_meaning(question):
        return f"{question} {lines.vary(lines.IN_ENGLISH, state['phrases'], rng)}"
    if item["kind"] == answers.SAY and "japanese" not in question.lower():
        return f"{question} {lines.vary(lines.IN_JAPANESE, state['phrases'], rng)}"
    return question


def _in_a_line(item, state, rng):
    """A question with its word in a sentence, or the plain one for a kind that has its own line in Japanese."""
    if item["kind"] not in lines.IN_A_LINE or item["target"] != item["line"]:
        return _line(lines.ASK, item, state, rng)
    sentence, translation = teaching.sentences(item["target"], item["meaning"], item["line"])[0]
    return _line(lines.IN_A_LINE, item, state, rng, sentence=sentence, translation=translation)


def _again(state, rng, other=False):
    """The open question once more, as it was put: the same scene keeps the talk easy to follow (#811). Only with
    other, when he asked for another example, is it put another way where there is one."""
    item = state["item"]
    if item["kind"] not in lines.IN_A_LINE:
        return _line(lines.AGAIN, item, state, rng)
    if not other:
        return state["question"]
    ways = [way for way, known in _ways(item, state, rng) if known not in state["question"]]
    return _plainly(ways[0], item, state, rng) if ways else state["question"]


def shown_colour(item):
    """The colour of the open word as he may see and hear it: "" when the name of the colour would answer
    the question, such as red for 赤."""
    colour = item.get("colour") or ""
    if item["kind"] == answers.MEAN and any(colour in answers.plain(answer, fold=False).split() for answer in item["accept"]):
        return ""
    return colour


def _coloured(item, colour):
    """The item with its word's colour. A yes or a no to a word that is not green is about knowing it, unless it could be
    its meaning."""
    item["colour"] = colour
    item["if_known"] = (item["kind"] == answers.MEAN and colour not in ("", green.GREEN)
                        and not any(map(answers.steers, item["accept"])))
    return item


def _unlearned(item):
    return item["kind"] == answers.MEAN and item.get("colour", "") not in ("", green.GREEN)


def _item(source, kind, target="", new=False, colour=""):
    """One question: a practice line as it is asked. accept is what he is to say: English for a
    meaning, the line itself where he is to speak Japanese. colour is that of the target word."""
    item = {key: source[key] for key in ("line", "reading", "meaning", "level", "words")}
    item.update(id=uuid.uuid4().hex[:12], kind=kind, target=target, new=new, **FRESH)
    item["answer"] = source.get("answer", "")
    item["english"] = list(source["accept"])
    item["accept"] = list(source["accept"]) if kind in (answers.MEAN, answers.REPLY) else [source["line"], source["reading"]]
    item["whole"] = bool(source.get("whole"))
    return _coloured(item, colour)


def _opened_to(item, question):
    """The question with every word in accept that answers it as it was put, besides its own."""
    if item["kind"] not in (answers.SAY, answers.SAY_AFTER):
        return item
    more = [one for word in item["words"] if word["word"] == item["target"] for one in (word["word"], word["reading"])] if item.get("whole") and item["kind"] == answers.SAY else []
    item["also"] = asking.others(item, question, _known_words())
    item["accept"] = [item["line"], item["reading"], *dict.fromkeys([*more, *(one for word in item["also"] for one in word)])]
    return item


def _fitted(state):
    """The open question. One that was asked before the hub knew which words answer it as well gets them now."""
    item = state["item"]
    return item if "also" in item or item.get("tone") else _opened_to(item, state["question"])


def _known_words():
    single = ({"word": item["line"], "meaning": item["words"][0]["meaning"]} for item in coach.bank() if len(item["words"]) == 1)
    return [*single, *store.japanese_words(coach.language())]


def _as_kind(item, kind):
    """The question about the same line asked as another kind, never as or from a reply to a question in Japanese."""
    english = item.get("english") or (item["accept"] if item["kind"] == answers.MEAN else [item["meaning"]])
    accept = list(english) if kind == answers.MEAN else [item["line"], item["reading"]]
    return _coloured(dict(item, kind=kind, accept=accept), item.get("colour", ""))


def _fit(item, state, held, rng):
    """The question as one of the kinds he picked (practice.kinds): the same line asked another way where there is one,
    a reply to a question in Japanese when that is all he wants, else the easiest line asked a way he picked."""
    kinds = state.get("kinds")
    if item is None or not kinds or item["kind"] in kinds:
        return item
    if item["kind"] != answers.REPLY:
        solid = item.get("colour") in (green.GREEN, green.YELLOW)
        unseen = item.get("new") or item.get("colour", "") in ("", green.NEW, green.RED)
        order = {answers.MEAN: (answers.SAY, answers.SAY_AFTER) if solid else (answers.SAY_AFTER, answers.SAY),
                 answers.SAY: (answers.MEAN, answers.SAY_AFTER), answers.SAY_AFTER: (answers.MEAN, answers.SAY)}.get(item["kind"], ())
        for kind in order:
            if kind in kinds and not (unseen and kind == answers.SAY):
                return _as_kind(item, kind)
        if unseen and answers.SAY in kinds:
            # A word he has not got yet is never asked from the English: one he has is asked instead, else he says it after the voice.
            known = _known(state, held, rng)
            if known:
                return _as_kind(known, answers.SAY)
            if answers.REPLY not in kinds:
                return _as_kind(item, answers.SAY_AFTER)
    used = state["used"][-RECENT_LINES:]
    if answers.REPLY in kinds:
        left = [one for one in practice_words.PROMPTS if one["line"] not in used] or list(practice_words.PROMPTS)
        return _item(rng.choice(left), answers.REPLY)
    source = _easiest(used, rng)
    word = source["words"][0]["word"]
    return _fit(_item(source, answers.MEAN, word, colour=coach.colour_of(word, held)), state, held, rng)


def _known(state, held, rng):
    """A line for a word he already has (yellow or green), or None when he has none."""
    used = state["used"][-RECENT_LINES:]
    cards = [card for card in held[coach.HEARD].values() if card["colour"] in (green.GREEN, green.YELLOW) and card["word"] not in used]
    rng.shuffle(cards)
    for card in cards:
        source = _line_for(dict(card, box=0), held, used, rng)
        if source:
            return _item(source, answers.MEAN, card["word"], colour=card["colour"])
    return None


def _brief(meaning):
    """The first sense of a meaning, short enough to say in a list."""
    return re.split(r"[,;(]", str(meaning or ""))[0].strip()


def _meaning_of(item):
    """What the target word of a question means, also where the line holds more than it."""
    return _brief(next((word["meaning"] for word in item["words"] if word["word"] == item["target"]), "")) or item["meaning"]


def _of_card(card):
    """A practice line for a word practised before there was a bank, from what is kept about it."""
    meaning = card.get("meaning") or ""
    if not meaning:
        return None
    accept = [part.strip() for part in re.split(r"[,;/]|\bor\b", re.sub(r"\([^)]*\)", "", meaning)) if part.strip()]
    reading = card.get("reading") or card["word"]
    return {"line": card["word"], "reading": reading, "meaning": accept[0] if accept else meaning, "level": 0,
            "accept": accept or [meaning], "words": [{"word": card["word"], "reading": reading, "meaning": meaning}]}


def _line_for(card, held, used, rng, may=lambda word: True):
    """A line that holds the card's word: the word alone, or once he has it, sometimes a short line he
    knows the rest of. may says whether another word may be asked now."""
    word, longer, alone = card["word"], [], None
    if not asking.alone(word):
        return asking.sentence(card, coach.bank(), teaching.of(word), used)
    for item in coach.bank():
        names = [part["word"] for part in item["words"]]
        if word not in names:
            continue
        if len(names) == 1 and item["line"] == word:
            alone = item
        elif all(name in held[coach.HEARD] and may(name) for name in names) and item["line"] not in used:
            longer.append(item)
    if longer and card["box"] >= 2 and rng.random() < 0.6:
        return rng.choice(longer)
    return alone or _of_card(card)


def choose(state, now, rng=random, held=None):
    """The next question, of a kind he picked (_fit()), never for a word that is not to be asked for."""
    held = {how: {word: card for word, card in side.items() if asking.asked_for(word)} for how, side in (held or coach.cards()).items()}
    state["again"] = [back for back in state["again"] if asking.sound_item(back["item"])]
    return _fit(_choose(state, now, rng, held), state, held, rng)


def _choose(state, now, rng=random, held=None):
    """The next question as the cards have it. A missed word that is to come back goes first. Then it is the few words he is
    working on, with every REVIEW_EVERY question one of the others that is due, a new word when its turn has
    come, and now and then something to say in Japanese. A red word that is not among the few waits.

    In a speaking session: almost no new words, questions drawn from words he already knows (yellow/green),
    asked English to Japanese, with echo only as a fallback after a miss.
    In a learning session: nudge the mix a bit toward speaking for words that qualify."""
    held = held or coach.cards()
    used = state["used"][-RECENT_LINES:]
    tired = state.get("rest", [])
    done = [word for word, one in state["words"].items() if one["stuck"]] + tired
    pool = state["pool"] = coach.working(held, state["pool"], done, now)
    again = sorted(state["again"], key=lambda back: back["at"])
    session_type = state.get("session_type", coach.LEARNING)

    def returning(ready):
        for back in again:
            if back["item"]["line"] not in used[-1:] and ready(back):
                state["again"].remove(back)
                item = dict(back["item"], id=uuid.uuid4().hex[:12], new=False, back=True, **FRESH)
                return _coloured(item, coach.colour_of(item["target"], held) if item["target"] else "")
        return None

    found = returning(lambda back: back["at"] <= now + ANSWER_S and state["count"] - back.get("count", -APART - 1) > APART)
    if found:
        return found
    accent = parts.other("accent", "accent")
    skip = {*used, *tired, *(name for back in again for name in (back["item"]["line"], back["item"]["target"]))}

    def may(word):
        return word in pool or coach.colour_of(word, held) not in (green.NEW, green.RED)

    heard = {word: card for word, card in held[coach.HEARD].items() if word not in skip and may(word)}

    def new():
        fresh = [item for item in coach.new_items(held, limit=len(practice_words.BANK), skip=skip) if coach.new_target(item, held) in pool]
        if not fresh:
            return None
        source = rng.choice([item for item in fresh if item["level"] == fresh[0]["level"]])
        target = coach.new_target(source, held)
        state["since_new"] = 0
        return _item(source, answers.MEAN, target, new=True, colour=coach.colour_of(target, held))

    def listening(cards):
        for card in cards:
            source = _line_for(card, held, skip, rng, may)
            if source and source["line"] not in skip:
                return _item(source, answers.MEAN, card["word"], colour=card["colour"])
        return None

    def speaking():
        """Words to say, always tried from the English first. Only one he could not say the last time is
        said to him to repeat."""
        due = [card for card in coach.due_cards(now, coach.SAID, held) if card["word"] not in skip and may(card["word"])]
        first = [card for word, card in heard.items() if card["box"] >= SPOKEN_BOX and word not in held[coach.SAID]]
        for card in due + first:
            source = _line_for(dict(card, box=0), held, skip, rng)
            if source:
                failed = card["how"] == coach.SAID and (card["last_wrong"] or 0) > (card["last_right"] or 0)
                return _item(source, answers.SAY_AFTER if failed else answers.SAY, card["word"], colour=card["colour"])
        return None

    def speaking_solid():
        """Speaking from solid (yellow/green) words only, for a speaking session. Due said cards first,
        then any solid word that qualifies."""
        solid = [card for word, card in heard.items() if card["colour"] in (green.GREEN, green.YELLOW) and word not in skip]
        due = [card for card in coach.due_cards(now, coach.SAID, held) if card["word"] not in skip
               and card["colour"] in (green.GREEN, green.YELLOW)]
        # Shuffle to avoid always asking the same words
        rng.shuffle(solid)
        for card in due + solid:
            source = _line_for(dict(card, box=0), held, skip, rng)
            if source:
                failed = card["how"] == coach.SAID and (card["last_wrong"] or 0) > (card["last_right"] or 0)
                return _item(source, answers.SAY_AFTER if failed else answers.SAY, card["word"], colour=card["colour"])
        return None

    def said_wrong():
        """A word whose pronunciation was off, to say again: by himself once he has it, else after the voice. Once in a
        session each, since a clip that cannot be judged leaves it as it was."""
        brought = state.get("resaid", [])
        for word in accent.returning(now) if accent and len(brought) < accent_lesson.BROUGHT_BACK else ():
            if word in brought:
                continue
            card = heard.get(word) or held[coach.SAID].get(word)
            source = _line_for(dict(card, box=0), held, skip, rng) if card and word not in skip and may(word) else None
            if source and source["line"] == word:
                return {**_item(source, answers.SAY if card["colour"] in (green.GREEN, green.YELLOW) else answers.SAY_AFTER, word, colour=card["colour"]), "resaid": True}
        return None

    def replying():
        if coach.reach(held) < 1:
            return None
        left = [item for item in practice_words.PROMPTS if item["line"] not in skip]
        return _item(rng.choice(left), answers.REPLY) if left else None

    def learning():
        return listening(heard[word] for word in pool if word in heard)

    def reviewing():
        return listening(card for card in coach.due_cards(now, coach.HEARD, held) if card["word"] in heard and card["word"] not in pool)

    def resting():
        return listening(sorted(heard.values(), key=lambda card: card.get("last_right") or 0))

    if state["count"] and accent and accent.on() and rng.random() < TONE_CHANCE:
        found = said_wrong()
        if found:
            return found

    # Speaking session: almost all questions are speaking from solid words
    if session_type == coach.SPEAKING:
        # First check returning words
        found = returning(lambda back: state["count"] - back.get("count", 0) >= APART)
        if found:
            return found
        # Mostly speaking, with occasional review by ear (10%) and rare new word (5%)
        roll = rng.random()
        if roll < 0.05 and state["since_new"] + 1 >= coach.pace(held):
            found = new()
            if found:
                return found
        if roll < 0.15:
            # Review by ear to mix it up
            found = reviewing() or resting()
            if found:
                return found
        # Main path: speaking solid words
        for make in (speaking_solid, replying, speaking, reviewing, resting):
            found = make()
            if found:
                return found
        # Fallback to new word if nothing else
        return new() or resting()

    # Learning session: original behavior (speaking chance remains at 40%)
    if state["since_new"] + 1 >= coach.pace(held):
        found = new()
        if found:
            return found
    roll = rng.random() if state["count"] or not state.get("left") else 1.0
    order = (replying, speaking) if roll < 0.06 else (speaking,) if roll < 0.4 else ()
    order += (reviewing, learning) if state["count"] % REVIEW_EVERY == REVIEW_EVERY - 1 else (learning, reviewing)
    for make in (*order, new, resting, lambda: returning(lambda back: state["count"] - back.get("count", 0) >= APART), speaking):
        found = make()
        if found:
            return found
    source = _easiest(used, rng)
    return _item(source, answers.MEAN, source["words"][0]["word"], colour=coach.colour_of(source["words"][0]["word"], held))


def _easiest(used, rng):
    """A first-level line of the shipped bank, one not asked lately while there is one."""
    easiest = [item for item in practice_words.BANK if item["level"] == 0]
    return rng.choice([item for item in easiest if item["line"] not in used] or easiest)


def _praise(state, phrases, rng, kept=False):
    """What a right answer gets. kept says he was told the word minutes ago and still has it."""
    item = state["item"]
    meant, said = (lines.KEPT_IT, lines.KEPT_IT_SAID) if kept else (lines.RIGHT, lines.SAID)
    return lines.vary(meant if item["kind"] == answers.MEAN else said, phrases, rng, persona=state["persona"], meaning=item["meaning"], line=item["line"])


def _plan(state, now, rng):
    """Makes the next question and the words for a right answer, while he is still on this one."""
    ahead = json.loads(json.dumps(state))
    if not state["item"].get("tone"):
        ahead["count"] += 1
        ahead["since_new"] = 0 if state["item"].get("new") else state["since_new"] + 1
        ahead["used"].append(state["item"]["line"])
    following = choose(ahead, now, rng)
    kept = state["item"]["target"] in state["told"] and state["item"]["kind"] != answers.SAY_AFTER and not _told_lately(state, state["item"]["target"], now)
    right = accent_lesson.line("heard", ahead["phrases"], rng) if state["item"].get("tone") else _praise(state, ahead["phrases"], rng, kept)
    taught = lesson.made(state["item"], ahead["phrases"], [following], rng) if _meets(state) else None
    state["plan"] = {"right": right, "kept": kept, "lesson": taught, "item": following, "question": _question(following, ahead, rng), "id": uuid.uuid4().hex[:12], "again": ahead["again"],
                     "phrases": ahead["phrases"], "since_new": ahead["since_new"], "pool": ahead["pool"]}


def _meets(state):
    """Whether the open question is his first meeting with its word, which is taught once a session."""
    return lesson.first(state["item"]) and state["item"]["target"] not in state.get("taught", ())


def _asked(state, word, question):
    """Remembers how a word was asked for, so the next time is another scene."""
    if word:
        state["scenes"][word] = [*state["scenes"].get(word, []), question][-SCENES_KEPT:]


def _ask(state, item, question, now, rng):
    item["before"] = item.get("colour", "")
    state["scored"] = [state["right"], state["missed"]]
    _first_colours(state, item)
    _asked(state, item["target"], question)
    if item["target"]:
        state["times"][item["target"]] = state["times"].get(item["target"], 0) + 1
    if item.get("resaid"):
        state["resaid"] = [*state.get("resaid", []), item["target"]]
    item["prior"] = dict(state["words"].get(item["target"]) or {})
    _opened_to(item, question)
    state.update(item=item, question=question, asked_at=now, silences=0, status=ASKING, aside=False)
    _plan(state, now, rng)


def _first_colours(state, item):
    """Keeps the colour each word of a question had the first time it came in this session, for _moved()."""
    kept = state.setdefault("colours", {})
    named = [word for word in item.get("words") or () if word.get("word") and word["word"] not in kept]
    if not named:
        return
    held = coach.cards()
    for word in named:
        kept[word["word"]] = {"from": coach.colour_of(word["word"], held), "reading": word.get("reading", ""), "meaning": _brief(word.get("meaning"))}


def _moved(state):
    """The words whose colour this session moved: [{word, reading, meaning, from, to}]."""
    kept = state.get("colours") or {}
    if not kept:
        return []
    held = coach.cards()
    out = []
    for word, was in kept.items():
        colour = coach.colour_of(word, held)
        if colour != was["from"]:
            out.append({"word": word, "reading": was["reading"], "meaning": was["meaning"], "from": was["from"], "to": colour})
    return out


def _outcome(state, item):
    """How the question he is done with went: right, help (right after a hint, a guess or a try, or neither right nor
    missed) or missed."""
    right, missed = (now - then for now, then in zip((state["right"], state["missed"]), state.get("scored") or (state["right"], state["missed"])))
    if missed:
        return "missed"
    return "right" if right and not (item["tries"] or item.get("hinted") or item.get("guessing")) else "help"


def _finished(state, rng):
    """Ends a session that has asked as many questions as he wanted (practice.length), the way a stopped one ends."""
    state["status"] = "ended"
    return lines.vary(lines.END, state["phrases"], rng, persona=state["persona"], summary=summary(state, rng)).strip()


def _onwards(state, now, rng):
    """Moves to the question made ready while he thought, and returns it: the closing line instead once the session has
    asked all it was to."""
    plan, item = state["plan"], state["item"]
    following = plan["item"]
    if item.get("void"):
        state["used"] = (state["used"] + [item["line"]])[-RECENT_LINES * 2:]
    elif not item.get("tone"):
        state["gone"] = {key: item.get(key) for key in ("target", "tried", "prior")} | {"missed": state["missed"] - (state.get("scored") or [0, state["missed"]])[1]}
        state["results"] = [*state.get("results", []), _outcome(state, item)]
        state["used"] = (state["used"] + [item["line"]])[-RECENT_LINES * 2:]
        state["count"] += 1
        if state.get("size") and state["count"] >= state["size"]:
            return _finished(state, rng)
    if _just_said(item, following) or not asking.sound_item(following):
        following = _instead(state, plan, following["target"], now, rng)
    colour = coach.colour_of(following["target"]) if following["target"] else ""
    if colour != following.get("colour", ""):
        _coloured(following, colour)
    state.update(phrases=plan["phrases"], since_new=plan["since_new"], again=plan["again"] + state["late"], late=[],
                 pool=plan.get("pool", state["pool"]))
    state["gap"], state["tone_shown"] = "", None
    result = state.get("tone_result")
    if result and now - result["at"] > accent_lesson.FRESH_S:
        state["tone_result"] = state["tone_say"] = None
    elif result and not _about(following, result["word"]):
        state["gap"], state["tone_shown"], state["tone_result"] = state.pop("tone_say", ""), result, None
    tone = state.get("tone_next")
    if tone and now - tone["at"] > accent_lesson.FRESH_S:
        state["tone_next"] = None
    elif tone and not state["gap"] and not item.get("tone") and not _about(following, tone["word"]):
        state["tone_next"] = None
        return _ask_tone(state, tone, plan, now, rng)
    _ask(state, plan["item"], plan["question"], now, rng)
    return state["question"]


def _just_said(item, following):
    """Whether the next question asks him to say what he has only just said."""
    words = [(word["word"], word["reading"]) for word in following["words"] if word["word"] == following["target"]] or [(following["line"], following["reading"])]
    return following["kind"] in (answers.SAY, answers.SAY_AFTER) and bool(item.get("readings")) and asking.is_said(item["readings"], words)


def _instead(state, plan, word, now, rng):
    """Another question in the place of the one that was ready, which was for word. It goes in the plan. A word that was to come
    back still does."""
    ahead = json.loads(json.dumps({**state, "pool": plan.get("pool", state["pool"]), "since_new": plan["since_new"], "phrases": plan["phrases"],
                                   "again": [back for back in plan["again"] if back["item"]["target"] != word]}))
    ahead["rest"] = [*ahead.get("rest", []), word]
    following = choose(ahead, now, rng)
    kept = [back for back in plan["again"] if back["item"]["target"] == word]
    if plan["item"].get("back"):
        kept.append({"item": plan["item"], "at": now, "count": state["count"]})
    plan.update(item=following, question=_question(following, ahead, rng), again=ahead["again"] + kept, phrases=ahead["phrases"], since_new=ahead["since_new"],
                pool=ahead["pool"])
    return following


def _about(item, word):
    """Whether a question is about a word, so that saying or showing that word would answer it."""
    return word in (item["target"], item["line"]) or word in item["line"]


def _ask_tone(state, tone, plan, now, rng):
    """Puts what he said wrong between two questions. The one that was ready stays ready."""
    state["toned"] = {"at": now, "count": state["count"], "times": (state.get("toned") or {}).get("times", 0) + 1}
    state.update(item=accent_lesson.item(tone, rng, uuid.uuid4().hex[:12]), question=" ".join(tone["say"]), asked_at=now, silences=0, status=ASKING, aside=False)
    state["plan"] = {**plan, "id": uuid.uuid4().hex[:12], "right": accent_lesson.line("heard", state["phrases"], rng), "kept": False, "explained": None,
                     "again": state["again"], "phrases": state["phrases"]}
    return state["question"]


def _wishes():
    """What he told the assistant to do in practice, newest first: the facts he stated himself under the language's name and one
    of WISH_TAGS. The coach talks to him without the memory of the main conversation, so it would not know."""
    facts = db.get_facts_tagged(languages.active().name.lower(), 200)
    return [fact["text"] for fact in facts if fact["stated"] and WISH_TAGS & set(fact["tags"])][:WISHES]


def _told_lately(state, word, now):
    at = state["told"].get(word)
    return at is not None and now - at < SPACED_S


def _mark(state, right, now, used=False):
    """Records his answer, used when he put the word in a line of his own. Says whether it proves that he has the
    word: right the first time, with nothing said before it, and not moments after he was told."""
    item = state["item"]
    if item["tries"] and right:
        return False
    item["worked"] = item.get("colour") in (green.NEW, green.RED)
    how = {answers.MEAN: coach.HEARD, answers.SAY_AFTER: green.ECHO}.get(item["kind"], coach.SAID)
    if used:
        how = green.USED
    guessed = right and item.get("guessing")
    if guessed:
        how = green.GUESS if item["kind"] == answers.MEAN else green.ECHO
    proven = right and how not in green.UNPROVEN
    soon = {coach.HEARD: green.TOLD, coach.SAID: green.TOLD_SAY, green.USED: green.TOLD_SAY}
    words = item["words"] if right and not guessed and not used else [word for word in item["words"] if word["word"] == item["target"]] or item["words"][:1]
    for word in words:
        late = proven and _told_lately(state, word["word"], now)
        row = coach.mark(word["word"], right, word["reading"], word["meaning"], soon[how] if late else how, now)
        item["tried"] = [*(item.get("tried") or []), row["tried"]]
    if item.get("new") and item["target"] and item["target"] not in state["new"]:
        state["new"].append(item["target"])
    if item["target"]:
        item["colour"] = coach.colour_of(item["target"])
    return proven and not item.get("hinted") and not _told_lately(state, item["target"], now)


def _learned(state, stuck, now, told=True):
    """Keeps how the open word stands for the end of the session. told says one that did not stick has just
    been told to him."""
    item = state["item"]
    if not item["target"]:
        return
    one = state["words"].setdefault(item["target"], {"meaning": _meaning_of(item), "worked": False, "stuck": False})
    one["worked"] = one["worked"] or not stuck or item.get("worked", False)
    one["stuck"] = stuck
    if told and not stuck:
        state["told"][item["target"]] = now


def _comes_back(state, now, later=False):
    """The open word comes back in about a minute, or minutes later when it has just been right once. One he
    only said after the voice comes back for him to say by himself. After MOST times it has peace until the next session."""
    item = dict(state["item"], new=False)
    if state["times"].get(item["target"], 0) >= MOST:
        state["rest"].append(item["target"])
        return
    if item["kind"] == answers.SAY_AFTER:
        item["kind"] = answers.SAY
    state["late"].append({"item": item, "at": now + RETURN_S[later], "count": state["count"]})


def _pitch(item):
    """The pitch accent of the open line, or None: there is none, or he is the one to say the Japanese."""
    return None if item["kind"] == answers.SAY else pitch.of(item["line"], item["reading"])


def _word(item):
    """The word the colour is of, when the line he sees holds more than it."""
    return "" if item["kind"] == answers.SAY or item["target"] == item["line"] else item["target"]


def public(state, now=None):
    """The open question as the ears need it: enough to judge a clear answer themselves, and the words
    for it and the next question, so their audio can be ready."""
    item = state["item"]
    return {
        "id": item["id"], "kind": item["kind"], "line": item["line"], "reading": item["reading"], "accept": item["accept"],
        "meaning": item["meaning"], "colour": shown_colour(item), "word": _word(item), "pitch": _pitch(item), "if_known": bool(item.get("if_known")), "right": state["right"], "missed": state["missed"], "question": state["question"], "persona": state["persona"], "status": state["status"],
        "last": state.get("last"), "ahead": _words_ahead(state) if state.get("plan") else [],
        "filler": lines.FILLER[state["persona"]][state["count"] % len(lines.FILLER[state["persona"]])],
        "session_type": state.get("session_type", coach.LEARNING), "tone": _tone(state), "hear": hears(item),
    }


def _words_ahead(state):
    """What is said after a plain right answer: the words for it, the lesson of a word he meets here, and the next question."""
    plan = state["plan"]
    return [plan["right"], *(lesson.said(plan["lesson"], True) if plan.get("lesson") else ()), plan["question"]]


def hears(item):
    """The language an answer to this question is expected in, for a phone that shows his words itself as he says them."""
    return "ja-JP" if item["kind"] in answers.SPEAKING else "en-US"


def _tone(state):
    """The drawing of how he said a word, for a screen: the one he is asked to say again, or what came of the last one, unless
    the open question is about that very word, since a drawing would answer it."""
    item, last = state["item"], state.get("tone_shown")
    if last and _about(item, last["word"]):
        last = None
    return accent_lesson.shown(item.get("tone") or last)


def _result(state, said, verdict=""):
    """What the client gets. What waited for this gap goes into said itself, so the line that is kept has it too, and waits
    on when nothing is said here."""
    said[:] = [part for part in said if part]
    if said and state.get("gap"):
        said.insert(len(said) - 1, state.pop("gap"))
    tone = state["item"].get("tone")
    if tone and said and said[-1] == state["question"]:
        said[-1:] = tone["say"]
        tone["told"] = True
    return {"reply": " ".join(said), "say": said, "verdict": verdict, "coach": public(state) if state["status"] != "ended" else None,
            "persona": state["persona"]}


def _stale(state):
    """What a line for a question that is no longer open gets: the one that is, or the end of practice."""
    if state is None:
        return {"reply": "", "say": [], "verdict": "ended", "coach": None, "persona": personas.DIABLO}
    return _result(state, [state["question"]] if state["status"] == ASKING else [], "stale")


def answered(client_id):
    """What practice already answered to this line, for one that is sent again."""
    return store.coach_answered(str(client_id)) if client_id is not None else None


def _open():
    row = store.coach_session()
    return (row["id"], {**json.loads(json.dumps(LEARNING)), **row["state"]}) if row else (None, None)


def voiced(text, now=None):
    """text for a voice, calm where it is what practice said: a phone or a watch sends a reply back as
    its plain words, alone or after the reply of the main conversation."""
    now = _now(now)
    past = store.coach_sessions(1)
    if not past or now - (past[0]["ended"] or now) > OPEN_S:
        return text
    heard = sentences.key(text)
    for row in reversed(store.coach_lines(past[0]["id"], RECENT_LINES)):
        said = row["text"] if row["role"] == "assistant" else ""
        if not said or not heard:
            continue
        if f" {heard} " in f" {sentences.key(said)} ":
            return cues.calmly(text)
        if text.endswith(said):
            return cues.join([text[:-len(said)].strip(), cues.calmly(said)])
    return text


def modelled(text):
    """(what is said before it, the recording of the line said right, what is said after it) when text is the words of the
    question that holds one, else None. The recording is the one the hub has, never another voice's guess."""
    _, state = _open()
    tone = state["item"].get("tone") if state and state.get("item") else None
    accent = parts.other("accent", "accent")
    sound = accent.sound(tone["model"]) if accent and tone and tone["model"] else None
    spoken = f"{tone['line']}。" if sound else ""
    if not sound or spoken not in text or tone["say"][0] not in text:
        return None
    before, after = text.split(spoken, 1)
    return cues.calmly(before.strip()), sound, cues.calmly(after.strip())


def _keep(session, state, said, verdict, now, text=None, source="", client_id=None, result=None, heard=""):
    if text:
        store.coach_add_line(session, "user", text, {"source": source, "verdict": verdict, "item": state["item"]["id"], **({"heard": heard} if heard else {})}, now, client_id)
    reply = " ".join(part for part in said if part)
    if reply or client_id is not None:
        store.coach_add_line(session, "assistant", reply, {"result": result or {}, "persona": state["persona"]}, now, client_id)
    if state["status"] == "ended":
        _closed(session, state, now, source or "fleet")
        return
    store.coach_save(session, state["persona"], state)
    events.publish({"kind": KIND, "state": state["status"]})


def overheard(text, client_id=None, now=None, verdict="unheard"):
    """Keeps a line of his that nothing came of among the lines of the session: one the ears could not make out, one
    for a question that was over by then, or one that went to the main brain. False when no session is open."""
    session, state = _open()
    if state is None or not str(text or "").strip():
        return False
    store.coach_add_line(session, "user", str(text).strip(), {"source": "voice", "verdict": verdict, "item": state["item"]["id"]}, _now(now), client_id)
    events.publish({"kind": KIND, "state": state["status"]})
    return True


def start(persona=None, now=None, rng=random, greet=True, session_type=None):
    """Opens a session and gives its first question, or the open question when one is running.
    session_type may be forced; otherwise the coach decides from how many words are solid enough to say."""
    now = _now(now)
    with _lock:
        session, state = _open()
        if state is not None:
            return resume(persona, now, rng)
        persona = personas.valid(persona) or personas.DIABLO
        past = store.coach_sessions(1)
        before = past[0]["state"] if past else {}
        left = {word for word, one in before.get("words", {}).items() if not one["stuck"]}
        # Decide session type (uses its own rng call only when there are enough solid words)
        held = coach.cards()
        kinds = practice_settings.kinds()
        if kinds and not set(kinds) & {answers.SAY, answers.REPLY}:
            session_type = coach.LEARNING
        elif kinds and session_type is None and set(kinds) <= {answers.SAY, answers.REPLY}:
            session_type = coach.SPEAKING
        if session_type not in coach.SESSION_TYPES:
            recent = store.coach_sessions(coach.RECENT_SESSIONS)
            session_type = coach.session_type(held, recent, rng, now)
        state = {"left": bool(left & set(before.get("pool", []))), "told": {word: at for word, at in before.get("told", {}).items() if now - at < SPACED_S}, "pool": sorted(before.get("pool", []), key=lambda word: word not in left),
                 "words": {}, "persona": persona, "status": ASKING, "item": None, "asked_at": now, "silences": 0, "count": 0, "since_new": 0,
                 "right": 0, "missed": 0, "new": [], "used": [], "again": [], "late": [], "phrases": [], "started": now, "scenes": dict(before.get("scenes", {})), "times": {}, "last": None,
                 "session_type": session_type, "size": practice_settings.length() or None, "kinds": kinds, "results": [], "colours": {}}
        first = choose(state, now, rng, held)
        _ask(state, first, _question(first, state, rng), now, rng)
        session = store.coach_open(persona, state, now)
        if not coach.coaching():
            settings.set_setting("japanese.coach", "on")
        # Announce the session type after the greeting
        greeting = lines.vary(lines.START, state["phrases"], rng, persona=persona) if greet else ""
        type_line = lines.vary(lines.START_SPEAKING, state["phrases"], rng, persona=persona) if session_type == coach.SPEAKING else ""
        said = [f"{greeting} {type_line}".strip() if type_line else greeting, state["question"]]
        result = _result(state, said, "start")
        _keep(session, state, said, "start", now, result=result)
    return result


def resume(persona=None, now=None, rng=random, later=False):
    """The open question once more, after a reply of the main conversation or a pause. later says the
    main conversation asked him something too, so a line with no mark on it still answers that."""
    now = _now(now)
    with _lock:
        session, state = _open()
        if state is None:
            return None
        if personas.valid(persona):
            state["persona"] = persona
        if state["status"] == ASKING and not state["count"] and state["asked_at"] == state["started"]:
            said = [state["question"]]
        else:
            tone = state["item"].get("tone")
            said = [lines.vary(lines.RESUME, state["phrases"], rng), state["question"] if tone and not tone.get("told") else _again(state, rng)]
        state.update(status=ASKING, asked_at=now, silences=0, aside=later)
        if not state["item"].get("tone"):
            _plan(state, now, rng)
        result = _result(state, said, "resume")
        _keep(session, state, said, "resume", now, result=result)
        return result


def score(state):
    right, missed = state["right"], state["missed"]
    if not right + missed:
        return ""
    return f"{right} right and {missed} missed" if missed else f"All {right} right" if right > 1 else "1 right"


def _listed(words):
    """Words with what they mean, a few of them named, as a list to say."""
    named = [f"{word} for {one['meaning']}" for word, one in words[:NAMED]]
    if len(words) > NAMED:
        named.append(f"{len(words) - NAMED} more")
    return " and ".join([", ".join(named[:-1]), named[-1]] if len(named) > 1 else named)


def _standing(state):
    """(the words that stuck, those that did not) as [(word, what is kept of it)], the ones he worked on first."""
    words = sorted(state["words"].items(), key=lambda one: not one[1]["worked"])
    return [one for one in words if one[1]["stuck"]], [one for one in words if not one[1]["stuck"]]


def summary(state, rng=random):
    """What he takes with him from the session, in words."""
    said = [lines.vary(choices, [], rng, words=_listed(words)) for choices, words in zip((lines.STUCK, lines.NOT_YET), _standing(state)) if words]
    return " ".join(said) or (f"{score(state)}." if score(state) else "")


def stop(now=None, rng=random, say=True, source="fleet", client_id=None, left_open=False):
    """Ends the session, turns the switch off, and leaves one line in the main conversation. left_open says he walked away from
    it (daily.finished)."""
    now = _now(now)
    with _lock:
        session, state = _open()
        if coach.coaching():
            settings.set_setting("japanese.coach", "off")
        if state is None:
            return None
        told = summary(state, rng)
        said = [lines.vary(lines.END, [], rng, persona=state["persona"], summary=told) if told
                else lines.vary(lines.STOPPED, [], rng, persona=state["persona"])] if say else []
        state.update(status="ended", left_open=left_open)
        result = _result(state, said, answers.STOP)
        if said:
            store.coach_add_line(session, "assistant", said[0], {"persona": state["persona"], "result": result}, now, client_id)
        _closed(session, state, now, source)
    return result


def _closed(session, state, now, source="fleet"):
    """Ends a session for good: when it ended, how long it ran and which words it moved are kept with it, his takes are
    forgotten, the switch goes off, and the main conversation gets one line."""
    seconds = max(0, round(min(now, state["asked_at"] + 60) - state["started"]))
    state.update(status="ended", ended=now, seconds=seconds, moved=_moved(state))
    store.coach_save(session, state["persona"], state, ended=now)
    accent = parts.other("accent", "accent")
    if accent:
        accent.drop_takes(session)
    if coach.coaching():
        settings.set_setting("japanese.coach", "off")
    count = score(state)
    if count:
        minutes = max(1, round(seconds / 60))
        new = f" New: {', '.join(state['new'][:8])}." if state["new"] else ""
        kept = [f"{name}: {', '.join([word for word, _ in words[:KEPT_NAMES]] + [f'{len(words) - KEPT_NAMES} more'] * (len(words) > KEPT_NAMES))}." for name, words in zip(("You remembered", "To practise more"), _standing(state)) if words]
        db.add_message(source, "assistant", f"{languages.active().name} practice, {minutes} min. {' '.join(kept) or f'{count}.'}{new}",
                       {"section": "diablo", "backend": KIND, "kind": KIND, "persona": state["persona"], "coach": session})
    events.publish({"kind": KIND, "state": "ended"})


def silence(item_id, now=None, rng=random, spoke=False):
    """He said nothing to the question: it is asked once more, then the session waits for him. spoke says
    he did, but no words came out of it: he is told so, and the question is asked again."""
    now = _now(now)
    with _lock:
        session, state = _open()
        if state is None or state["item"]["id"] != item_id or state["status"] != ASKING:
            return _stale(state)
        if state["item"].get("tone"):
            said = [_onwards(state, now, rng)]
            result = _result(state, said, "silence")
            _keep(session, state, said, "silence", now, result=result)
            return result
        if spoke:
            said = settle(state, "misheard", now, rng)
            result = _result(state, said, "misheard")
            _keep(session, state, said, "misheard", now, result=result)
            return result
        state["silences"] += 1
        if state["silences"] > 1:
            state.update(status=PAUSED, asked_at=now)
            said = []
        else:
            said = [_line(lines.TAKE_TIME, state["item"], state, rng), state["question"]] if state["item"]["kind"] in lines.IN_A_LINE else [
                _line(lines.STILL, state["item"], state, rng)]
            state["asked_at"] = now
        result = _result(state, said, "silence")
        _keep(session, state, said, "silence", now, result=result)
        return result


def _unnamed(text):
    """(his words without a name that opens or closes them, whether one did)."""
    text = str(text or "").strip()
    name = personas.ANY_NAME.pattern
    bare = re.sub(rf"^\W*{personas.CALLS}(?:{name})\b[\s,.!?]*", "", text, flags=re.I)
    if bare != text:
        return bare, True
    return re.sub(rf"[\s,]*(?:{name})\W*$", "", text, flags=re.I), False


def an_order(text, item):
    """Whether an unsettled line is plainly for the main brain, so it goes there with no model asked
    first: an order, or a question about his day, his mail or his work, with none of the answer's own
    words in it."""
    if answers.SCRIPT.search(text) or answers.guesswork(text) or _shares(text, item) or item["accept"] and answers.wants_other(text):
        return False
    found = route.features(text)
    ordered = found["request"] and (found["actions"] or found["home"])
    asked = found["question"] and any(found[key] for key in ("info", "mail", "dev", "home", "reminder", "research"))
    if found["words"] < ORDER_WORDS or not (ordered or asked):
        return False
    mine = set(answers.plain(text).split())
    return not any(len(word) > 3 and word in mine for answer in item["accept"] for word in answers.plain(answer).split())


def _content(text):
    """The words of an English text that say something, plain and without their endings: buying, buys and buy are one."""
    words = answers.plain(str(text or ""), fold=False).split()
    return {re.sub(r"(?<=[a-z]{3})(?:ing|es|ed|s)$|(?<=[a-z]{2})e$", "", word) for word in words if word not in SMALL_TALK}


def _shares(text, item):
    """Whether his line has a word of the answer in it, however short: buy some water, asked what 買う is (#1138)."""
    if item.get("kind") != answers.MEAN:
        return False
    his = _content(text) | set(answers.plain(text, fold=False).split())
    return any(his & (_content(answer) or set(answers.plain(answer, fold=False).split()) - {"to", "a", "the", "i", "it"}) for answer in (*item["accept"], item.get("meaning") or ""))


def fits(text, item, question):
    """Whether his English answers a question about what something means, judged generously: it has a word of the answer, and
    every other word that says something stands in the question or is what a Japanese word there means. Such a line is his
    answer however much it reads like an order, so only a name takes it out of practice. The words the question asks with do
    not count: what is the weather is a question of his own."""
    if not _shares(text, item) or answers.SCRIPT.search(text):
        return False
    held = {row["word"]: row for row in [*_known_words(), *store.japanese_words(coach.language())]}
    words = {name for one in languages.active().tokenize(question) for name in (one["surface"], one["lemma"])} & set(held)
    meant = [question, item.get("meaning"), *item["accept"], *(held[word]["meaning"] for word in words)]
    said = _content(text)
    if not said:
        return any(len(answers.plain(text, fold=False).split()) <= len(answers.plain(one, fold=False).split()) + 1 for one in item["accept"])
    asks = _content(" ".join(ASKING_WORDS)) - {word for one in item["accept"] for word in _content(one)}
    return said <= {word for one in meant for word in _content(answers.SCRIPT_RUN.sub(" ", str(one or "")))} - asks


def gone():
    """What an answer gets on a box that does not run his practice: nothing is said and it goes nowhere
    else."""
    return _stale(None)


def waits(flagged, source, now=None):
    """Whether a line of his belongs to practice first: the ears or an app say which question it answers,
    or the question was asked a moment ago aloud."""
    now = _now(now)
    if flagged:
        return True
    _, state = _open()
    if state is None or not state.get("item"):
        return False
    return source in HEARD_FROM and state["status"] == ASKING and not state.get("aside") and now - state["asked_at"] <= OPEN_S


def heard_for(item_id="", now=None, strict=False):
    """The question a clip answers: the one it names, or else the one asked aloud a moment ago, which a line that names a question
    gone by is judged against too. None when it is no answer, and with strict when the one it names is gone."""
    named = question(item_id) if item_id else None
    return named if named or item_id and strict else question() if waits(False, "phone", now) else None


def asks_for(item):
    """What speech to text listens for while this question is open, as hub/stt.py takes it."""
    return {"expect": tuple(item["accept"]), "meaning": item["meaning"]} if item["kind"] in answers.SPEAKING else {}


def soon(item, text, readings):
    """Has the tutor start on a line no rule settles, while it still has to be seen whether he goes on. True when it has."""
    verdict = answers.judge(text, item)[0] if str(text or "").strip() else answers.HUM
    thought = verdict in (answers.UNSURE, answers.CLOSE) or answers.aside(verdict, text, item) or answers.slipped(text, item)
    return bool(thought and not item.get("tone")) and peek(item["id"], text, heard=readings)


def timed(spoken, begun, found):
    """One line in the log for an answer he said to a phone: what heard it, and the time from the end of his speech to the words
    and to the reply. spoken is the phone's own account, {by, words_ms, sent_ms}; begun is when the line came in."""
    def ms(key):
        value = (spoken or {}).get(key)
        return round(value) if isinstance(value, (int, float)) and 0 <= value < 600_000 else None

    words, sent = ms("words_ms"), ms("sent_ms")
    if words is None or sent is None:
        return
    by = re.sub(r"[^\w.-]", "", str(spoken.get("by") or ""))[:40] or "unknown"
    logger.info("practice answer heard by %s: words after %d ms, reply after %d ms, %s", by, words, sent + (time.monotonic() - begun) * 1000, found.get("verdict"))


def listening():
    """Whether a question is open, so that a clip may be an answer to it."""
    return question() is not None


def question(item_id=""):
    """The open question, or None when there is none, or it is another than item_id."""
    _, state = _open()
    if state is None or not state.get("item") or state["status"] != ASKING or item_id and state["item"]["id"] != item_id:
        return None
    return state["item"]


def aside():
    """The main brain takes a turn: until the question is asked again, a line no one marked as an answer
    to it is not one."""
    with _lock:
        session, state = _open()
        if state is not None and not state.get("aside"):
            state["aside"] = True
            store.coach_save(session, state["persona"], state)


def _first_letters(item):
    word = next((word for word in re.findall("[a-z']+", item["meaning"].lower()) if word not in ("a", "an", "the", "to", "it's", "i")), "")
    return word[:1].upper()


def _guess(state, rng):
    """He does not know it: he is asked for a guess at the meaning, or for a try at the Japanese with what
    help there is."""
    item = state["item"]
    item["guessing"] = True
    if item["kind"] == answers.MEAN:
        return [_line(lines.GUESS, item, state, rng)]
    item["hinted"] = True
    return [_line(lines.GUESS, item, state, rng), _hint(item, state, rng), _again(state, rng)]


def _hint(item, state, rng):
    """A hint worked out here, so it always points at what is asked for: the English word for a meaning,
    the Japanese one where he is to say it. "" when saying the line again is all the help there is."""
    first = {answers.MEAN: _first_letters(item), answers.SAY: item["reading"][:1]}.get(item["kind"], "")
    return _line(lines.HINT, item, state, rng, first=first) if item["kind"] in lines.HINT and (first or item["kind"] == answers.REPLY) else ""


def judge_prompt(item, text, tries, settled=False):
    """What the judge gets. settled says his answer was right already, and text is only what he asks besides."""
    if settled:
        return (f"The word on his screen is 「{item['line']}」 ({item['reading']}), which means \"{item['meaning']}\". He has just answered "
                f"rightly, and that is done. Now he asks this about the word on his screen, so kind is explain, or other when it is "
                f"not about Japanese: {threads.clip(text, 400)}")
    asked = {
        answers.MEAN: f"He heard 「{item['line']}」 ({item['reading']}) and is to say what it means in English. He need "
                      "not say the Japanese, so never tell him to say or repeat it.",
        answers.SAY: f"He is to say \"{item['meaning']}\" in Japanese.",
        answers.SAY_AFTER: f"He is to repeat 「{item['line']}」 ({item['reading']}), which means \"{item['meaning']}\".",
        answers.REPLY: f"He was asked 「{item['line']}」 ({item['reading']}, \"{item['meaning']}\") and is to answer it in Japanese; any "
                       "sensible answer is right.",
    }[item["kind"]]
    right = "; ".join(item["accept"][:12])
    if item.get("guessing"):
        asked += " He said he does not know it and was asked to guess."
    elif item.get("if_known"):
        asked += " He was asked whether he knows it."
    return f"{asked}\nRight answers: {right}\nThis is his {'first' if not tries else 'second'} try.\nHe said: {threads.clip(text, 400)}"


def _spoken(text):
    text = re.sub(r"[*_#>`|\"]+", "", str(text or ""))
    text = re.sub("\\s*[" + chr(8212) + chr(8211) + "]\\s*", ", ", text)
    return " ".join(text.split())[:200].rstrip("?").strip()


def _bare(say):
    """The answer to his question by itself, without a reading in brackets."""
    say = re.sub("\\s*[(（][^)）]*[)）]", "", say)
    return say[:1].upper() + say[1:]


async def decide(item, text, tries, ask=None, settled=False):
    """The reading of his line as {kind, right, say}, or None when it did not come: Jev's when he is sure of it
    (_at_once()), else Opus's. A call that fails at once is made once more, inside the same JUDGE_S."""
    prompt, until = judge_prompt(item, text, tries, settled), time.monotonic() + JUDGE_S
    if ask is None and not settled and "?" not in text:
        found = await asyncio.to_thread(_at_once, prompt)
        if found:
            return found
    for _ in range(2):
        try:
            raw = await asyncio.wait_for((ask or _model("judge", JUDGE).ask)(prompt), max(0.1, until - time.monotonic()))
            found = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
            kind = str(found.get("kind") or "").strip().lower()
            if kind in KINDS:
                return {"kind": kind, "right": coach.truthy(found.get("right")), "say": _bare(_spoken(found.get("say")))}
        except Exception as error:
            logger.warning("the practice judge failed: %s", (str(error) or type(error).__name__)[:200])
        if until - time.monotonic() < RETRY_S:
            return None
    return None


def _at_once(prompt):
    """Jev's reading of his line, or None when he is not sure or when it needs words, which only Opus writes."""
    found = jev.choose(prompt, JUDGED, JEV_S, origin="jev practice")
    kind = jev.sure(found, "kind", KIND_SURE)
    right = jev.sure(found, "right", RIGHT_SURE)
    if kind not in KINDS or kind == "explain" or kind == "answer" and not right:
        return None
    return {"kind": kind, "right": kind == "answer" and right == "yes", "say": ""}


def _reading(item, text):
    return item["id"], item["tries"], answers.plain(text, fold=False) or text


def remember(text, readings):
    """Keeps how else a clip the hub wrote down was heard, for the client that sends its words back as a line."""
    _clips.clear()
    if text and len(readings) > 1:
        _clips[text.strip()] = [str(one) for one in readings][:HEARD_MAX]


def _readings(text, bare, heard=()):
    """Every way his line was heard, the one he was shown first. Two recognisers that wrote the same are both in it,
    since that is how a wrong word is told from a misheard one."""
    line = str(text or "").strip()
    found = [one.strip() for one in (heard or _clips.get(line, ())) if str(one or "").strip()]
    if line in found:
        found.remove(line)
    return [bare, *found][:HEARD_MAX]


def peek(item_id, text, ask=None, heard=()):
    """The ears' first read of a line no matcher can settle, sent while they still wait to hear whether
    he goes on: the model starts on it now, and take() picks the answer up. True when it has started."""
    session, state = _open()
    if state is None or state["item"]["id"] != item_id:
        return False
    item, (bare, called) = state["item"], _unnamed(hearing.fix(text))
    if called or an_order(bare, item) and not fits(bare, item, state["question"]):
        return False
    verdict, left = answers.judge(bare, item)
    if tutor.ready():
        if _plain(verdict, bare, item) or _elsewhere(answers.aside(verdict, bare, item)):
            return False
        _begin(session, state, _readings(text, bare, heard))
        return True
    settled = verdict != answers.UNSURE
    words = answers.aside(verdict, bare, item) if settled else left or bare
    if settled and (not words or answers.control(words) == answers.SENTENCE or _elsewhere(words)):
        return False
    key = _reading(item, words)
    if key not in _early:
        _forget()
        _early[key] = asyncio.get_running_loop().create_task(decide(item, words, item["tries"], ask, settled))
    return True


def _forget():
    for task in _early.values():
        task.cancel()
    _early.clear()


def _plain(verdict, text, item):
    """Whether a line needs no thought: the answer by itself, an end to practice, or a word to hear it again or
    to have a moment. A line of his own with the word in it deserves a reply to what it says."""
    if verdict == answers.RIGHT:
        return not (answers.aside(verdict, text, item) or item["kind"] == answers.REPLY or _in_his_line(item, [text])
                    or answers.doubted(text, item["accept"]) or answers.slipped(text, item))
    return verdict in (answers.STOP, answers.REPEAT, answers.WAIT, answers.HUM)


def _begin(session, state, readings):
    """The tutor's turn on a line, under way. One begun on the same words is the same turn."""
    item = state["item"]
    key = item["id"], item.get("rounds", 0), item.get("talks", 0), readings[0]
    if key not in _early:
        _forget()
        _early[key] = asyncio.get_running_loop().create_task(_tutored(session, json.loads(json.dumps(state)), readings))
    return _early[key]


async def _tutored(session, state, readings):
    text = await asyncio.to_thread(_told_tutor, session, state, readings)
    return await tutor.turn(state["persona"], text, said=max(readings, key=len))


def _talk_before(session):
    """The last lines of the session as [(who, text)], his as the tutor understood them."""
    return [("You", row["text"]) if row["role"] == "assistant" else ("He", (row["meta"] or {}).get("heard") or row["text"])
            for row in store.coach_lines(session, TALK_LINES) if row["text"]]


def _his_words(state, held):
    """(the other words he is learning, some he has) as [{word, meaning}]."""
    item, cards = state["item"], held[coach.HEARD]
    learning = [cards[word] for word in state["pool"] if word in cards and word != item["target"]]
    known = [card for word, card in cards.items() if card["colour"] in (green.GREEN, green.YELLOW)]
    known = sorted(known, key=lambda card: -(card.get("last_right") or 0))[:KNOWN_TOLD]
    return learning, known or practice_words.BANK[:8]


def _stands(state, now):
    """How the open word stands, in words for the tutor."""
    item, said = state["item"], [_history(state["item"], now)]
    if item.get("unclear"):
        said.append("It was unclear once before.")
    if item["tries"]:
        said.append("He has given a wrong answer to it already.")
    if _told_lately(state, item["target"], now):
        said.append("He was told this word a moment ago.")
    if _last_go(item):
        said.append("This is the last go at it: if he has it not right now, tell him the word and move on, next true.")
    elif not (item.get("guessing") or item["tries"] or item["target"] in state["told"] or item.get("colour") in ("", green.GREEN)):
        said.append("He does not have it yet. He likes to guess before he is told: when he only says he does not know it, do not tell him yet, give him "
                    "something to guess from, next false.")
    elif item.get("guessing"):
        said.append("He has had his guess, so when he still does not know it, tell him.")
    return " ".join(one for one in said if one)


def _history(item, now):
    """What he has done with the open word before, as the colour on his screen has it, so that the tutor says the same."""
    if not item["target"]:
        return ""
    row = next((row for row in coach.words() if row["word"] == item["target"]), None)
    if row is None or row["last"] is None:
        return "He has never been asked this word before."
    days = max(0, round((now - row["last"]) / 86400))
    when = "today" if green.day(row["last"]) == green.day(now) else "yesterday" if days <= 1 else f"{days} days ago"
    shown = f"It is {row['colour']} on his screen. " if shown_colour(item) else ""
    return f"{shown}He has been asked it before, {row['right']} times right and {row['missed']} times wrong, the last time {when}, so it is not a new word."


def _last_go(item):
    return item.get("fails", item["tries"]) >= FAILS - 1 or item.get("rounds", 0) >= ROUNDS - 1


def _told_tutor(session, state, readings):
    """The tutor's prompt for a line of his."""
    item, now = state["item"], time.time()
    learning, known = _his_words(state, coach.cards())
    learning, known = ([card for card in cards if asking.asked_for(card.get("word") or card["line"])] for cards in (learning, known))
    speaking = item["kind"] in answers.SPEAKING
    close = speaking and not answers.clearly_other(readings, item["accept"]) and any(answers.near(one, item["accept"]) for one in readings)
    return tutor.prompt(item, state["question"], readings, state["plan"]["item"], _talk_before(session), _stands(state, now),
                        [{"word": card["word"], "meaning": _brief(card["meaning"])} for card in learning],
                        [{"word": card.get("word") or card["line"], "meaning": _brief(card["meaning"])} for card in known],
                        teaching.of(item["target"]), item["line"] if close else "", teaching.scene(item),
                        used=state["scenes"].get(item["target"], [])[:-1], used_next=state["scenes"].get(state["plan"]["item"]["target"], []),
                        small=grammar.brief(state["question"], *readings), wishes=_wishes())


def ahead_soon():
    """Has the tutor write what follows a plain right answer to the open question, once for each."""
    session, state = _open()
    if state is None or state["status"] != ASKING or state["item"].get("tone") or not state.get("plan") or _ahead["plan"] == state["plan"].get("id"):
        return
    if _ahead["task"] is not None:
        _ahead["task"].cancel()
    _ahead.update(plan=state["plan"].get("id"), task=asyncio.get_running_loop().create_task(_think_ahead(session, state)))


async def _think_ahead(session, state):
    def told():
        item = state["item"]
        _, known = _his_words(state, coach.cards())
        return tutor.ahead_prompt(item, state["question"], state["plan"]["item"], _talk_before(session),
                                  [{"word": card.get("word") or card["line"], "meaning": _brief(card["meaning"])} for card in known],
                                  used_next=state["scenes"].get(state["plan"]["item"]["target"], []), small=grammar.brief(state["question"]), wishes=_wishes())

    found = await tutor.ahead(state["persona"], await asyncio.to_thread(told))
    return bool(found) and await asyncio.to_thread(_ready_ahead, session, state["plan"].get("id"), found)


def _ready_ahead(session, plan, found):
    """Puts the tutor's words in place of the ones made here, while the same question is open. Its question is
    taken only when it can be asked as it is."""
    with _lock:
        current, state = _open()
        if current != session or state["plan"].get("id") != plan:
            return False
        right = asking.agreed(found["say"], state["item"].get("also") or (), own=True)
        if right and not state["plan"].get("kept"):
            state["plan"].update(right=right, explained=found["explained"])
        if tutor.opens(found["ask"], state["plan"]["item"]):
            state["plan"]["question"] = found["ask"]
        store.coach_save(session, state["persona"], state)
        return True


async def ahead(item_id):
    """The words for a right answer and the next question once the tutor has written them, as the ears get them
    with the question, or []."""
    task = _ahead["task"]
    if task is not None:
        await asyncio.wait([task], timeout=AHEAD_WAIT_S)
    _, state = await asyncio.to_thread(_open)
    if state is None or state["item"]["id"] != item_id or not state.get("plan"):
        return []
    return _words_ahead(state)


def _steers(item, say):
    """Whether a reply to a meaning question sends him back to saying the Japanese."""
    return item["kind"] == answers.MEAN and not _YOU_SAY.match(say) and bool(_SAY_IT.search(say))


def _elsewhere(question):
    """Whether what he asks after an answer is for someone else: an end to practice, or the main brain."""
    return bool(question) and (answers.control(question) == answers.STOP or an_order(question, {"accept": []}))


async def _decided(item, text, ask, settled=False):
    begun = _early.pop(_reading(item, text), None)
    return await (begun if begun is not None else decide(item, text, item["tries"], ask, settled))


def _spent(state, failed):
    """Counts one more go at the open question without an answer to it, failed when it was a try. True
    when it has been enough and he is to be told."""
    item = state["item"]
    item["rounds"] = item.get("rounds", 0) + 1
    item["fails"] = item.get("fails", item["tries"]) + bool(failed)
    return item["fails"] >= FAILS or item["rounds"] >= ROUNDS


def _missed_once(state, aside, now, rng):
    item = state["item"]
    _mark(state, False, now)
    _learned(state, False, now, told=False)
    item["tries"] += 1
    hint = "" if item.get("hinted") else _hint(item, state, rng)
    item["hinted"] = True
    return [_line(lines.TRY_AGAIN, item, state, rng), aside, hint, _again(state, rng)]


def _taught(state, rng):
    """The word he missed once its meaning is out: something to remember it by, and a sentence with it that
    does not hold the word asked next. A word he meets here gets its lesson instead (_teach())."""
    item = state["item"]
    if not item["target"] or _meets(state):
        return []
    aid = teaching.of(item["target"])
    following = state["plan"]["item"]
    sentence, translation = teaching.sentences(item["target"], _meaning_of(item), item["line"], following["target"] or following["line"])[0]
    return [aid["tip"] if aid else "", lines.vary(lines.EXAMPLE, state["phrases"], rng, sentence=sentence, translation=translation)]


def _example(state, rng, answered=False):
    """The sentence he asked for. While the question is open nothing in it answers the question, and each time
    he asks he gets the next one there is. After a right answer he gets it with its English, and the word asked next is
    not in it."""
    item = state["item"]
    if answered:
        following = state["plan"]["item"]
        sentence, translation = (item["line"], item["meaning"]) if not item["target"] else teaching.sentences(
            item["target"], _meaning_of(item), item["line"], following["target"] or following["line"])[0]
        return lines.vary(lines.EXAMPLE, state["phrases"], rng, sentence=sentence, translation=translation)
    if item["kind"] == answers.REPLY:
        return _line(lines.HINT, item, state, rng)
    found = teaching.sentences(item["target"], _meaning_of(item), item["line"])
    sentence, translation = found[item.get("shown", 0) % len(found)]
    item["shown"] = item.get("shown", 0) + 1
    choices = {answers.MEAN: lines.EXAMPLE_OPEN, answers.SAY: lines.EXAMPLE_ENGLISH}.get(item["kind"], lines.EXAMPLE)
    return lines.vary(choices, state["phrases"], rng, sentence=sentence, translation=translation)


def _reveal(state, now, rng, aside="", missed=True, guessed=False):
    """The answer with what it is remembered by, and on to the next question. missed is False when nothing he
    said was a wrong answer, so the word is not marked as one he does not know. guessed says this comes on a
    wrong guess."""
    item = state["item"]
    if missed and not item["tries"]:
        _mark(state, False, now)
    _learned(state, False, now)
    state["missed"] += bool(missed or item["tries"])
    _comes_back(state, now)
    choices = lines.NOT_QUITE if guessed else lines.REVEAL if item["kind"] == answers.MEAN else lines.REVEAL_SAID
    told = _line(choices, item, state, rng, line=item["answer"] or item["line"])
    return [told, *_taught(state, rng), aside, _onwards(state, now, rng)]


def _corrected(state, now):
    """He got there only with the tutor's word for it: no right answer and no miss either. It comes back for him to say by himself."""
    _learned(state, False, now)
    _comes_back(state, now)


def _got_it(state, now, used=False, marked=True):
    """He has the open word right. marked is False when nothing of what was heard holds the word itself: the answer
    counts, the word is not recorded and comes back. Returns whether it is proven."""
    item = state["item"]
    if item.get("same"):
        state["right"] += 1
        _credit_same(item, now)
        _learned(state, True, now)
        return False
    proven = _mark(state, True, now, used) if marked else False
    state["right"] += 1
    if proven:
        _learned(state, True, now)
    elif item["target"] and not item["tries"] and not item.get("guessing") and item["kind"] != answers.SAY_AFTER:
        _comes_back(state, now, later=True)
    else:
        _learned(state, False, now)
        _comes_back(state, now)
    return proven


def _credit_same(item, now):
    """Records the word he answered with in place of the one the question was built on, when it is one he has met."""
    met = {row["word"]: row for row in store.japanese_words(coach.language())}
    for word in item["same"]:
        if word in met and word not in (item.get("credited") or ()):
            item["tried"] = [*(item.get("tried") or []), coach.mark(word, True, met[word]["reading"], met[word]["meaning"], coach.SAID, now)["tried"]]


def _taken_back(state, gone):
    """Takes a question out of the session: its answers count for nothing and its word stands as it did before."""
    word = gone["target"]
    if gone.get("tried"):
        coach.void(gone["tried"])
    state["missed"] = max(0, state["missed"] - (gone.get("missed") or 0))
    if word:
        state["words"].pop(word, None)
        if gone.get("prior"):
            state["words"][word] = gone["prior"]
        state["times"][word] = max(0, state["times"].get(word, 0) - 1)
        for back in ("again", "late"):
            state[back] = [one for one in state[back] if one["item"]["target"] != word]
        state["plan"]["again"] = [one for one in state["plan"].get("again", []) if one["item"]["target"] != word]


def _void(state, now, rng, say=""):
    """He says a question made no sense. It is the open one, unless he has not tried that yet and the one before it went wrong:
    then it is that one, and the open question stands."""
    item, before = state["item"], state.get("gone") or {}
    state.update(status=ASKING, silences=0, asked_at=now)
    said = say or _line(lines.VOIDED, item, state, rng)
    touched = item["tries"] or item.get("rounds") or item.get("tried")
    if not touched and before.get("missed"):
        _taken_back(state, before)
        state.update(gone=None, scored=[state["right"], state["missed"]])
        if state.get("results"):
            state["results"][-1] = "help"
        return [said, _again(state, rng)]
    _taken_back(state, {**{key: item.get(key) for key in ("target", "tried", "prior")}, "missed": state["missed"] - (state.get("scored") or [0, state["missed"]])[1]})
    item["void"], state["gone"] = True, None
    return [said, _onwards(state, now, rng)]


def settle(state, verdict, now, rng, aside="", used=False):
    """What to say for a verdict reached here or by the judge; moves the session along. aside is the answer
    to a question he put himself, and used says he put the word in a line of his own. There is always something to say."""
    item = state["item"]
    state.update(status=ASKING, silences=0, asked_at=now)
    if verdict == VOID:
        return _void(state, now, rng)
    if verdict == answers.RIGHT:
        proven = _got_it(state, now, used=used)
        right = state["plan"]["right"] if proven or not state["plan"].get("kept") else _praise(state, state["phrases"], rng)
        if item.get("same"):
            right = asking.agreed(right, _unsaid(item), own=True) or _praise(state, state["phrases"], rng)
        if used:
            right = _line(lines.OWN_LINE, item, state, rng)
        elif right == state["plan"]["right"]:
            grammar.note(state["plan"].get("explained"), now=now)
        return [right, aside, _onwards(state, now, rng)]
    if verdict == UNCLEAR:
        item["unclear"] = True
        return [_line(lines.MISHEARD, item, state, rng), aside, state["question"]]
    if verdict == OBJECTION:
        return [lines.vary(lines.WHAT_IS_WRONG, state["phrases"], rng, persona=state["persona"])]
    if verdict == answers.CLOSE:
        _learned(state, False, now)
        _comes_back(state, now)
        if item["kind"] == answers.SAY:
            said = [_line(lines.MOVE_ON, item, state, rng), _line(lines.REVEAL_SAID, item, state, rng)]
        else:
            said = [_line(lines.CLOSE_ANSWER if item["kind"] == answers.REPLY else lines.CLOSE, item, state, rng, line=item["answer"] or item["line"])]
        return [*said, aside, _onwards(state, now, rng)]
    if verdict == answers.SENTENCE:
        return [_example(state, rng), _again(state, rng)]
    if verdict == "explain":
        return [aside, _again(state, rng)]
    if verdict == answers.REPEAT:
        if item["kind"] in lines.IN_A_LINE:
            return [_line(lines.ONCE_MORE, item, state, rng), state["question"]]
        return [_line(lines.REPEATED, item, state, rng)]
    if verdict == answers.GIVE_UP and item["kind"] in lines.GUESS and not (item.get("guessing") or item["tries"] or item["target"] in state["told"]):
        return _guess(state, rng)
    if verdict in (answers.GIVE_UP, answers.TELL) or verdict == answers.HINT and item.get("hinted"):
        return _reveal(state, now, rng, aside)
    if verdict == "wrong" and (_unlearned(item) or item["kind"] == answers.MEAN and item.get("guessing")):
        return _reveal(state, now, rng, aside, guessed=True)
    if _spent(state, failed=verdict in ("wrong", answers.ECHO)):
        return _reveal(state, now, rng, aside, missed=verdict == "wrong")
    if verdict == "wrong":
        return _missed_once(state, aside, now, rng)
    if verdict == answers.ECHO:
        return [_line(lines.ECHOED, item, state, rng)]
    if verdict == answers.KNOWS:
        return [_line(lines.GO_ON, item, state, rng)]
    if verdict == answers.HINT:
        item["hinted"] = True
        return [_hint(item, state, rng), _again(state, rng)]
    if verdict == "misheard":
        return [_line(lines.MISHEARD, item, state, rng), state["question"]]
    if verdict == "thinking":
        return [_line(lines.WAIT, item, state, rng), _again(state, rng)]
    return [_line(lines.WAIT, item, state, rng)]


def _misheard(item, verdict, readings=()):
    """The verdict on an answer that may have been misheard: it is asked for once more, and after that he is
    told without a mark. A repeat after the voice is never wrong, only heard as something else, and neither is
    Japanese that is not clearly another word."""
    doubt = verdict == "wrong" and item["kind"] == answers.SAY and not answers.clearly_other(readings, item["accept"])
    if item["kind"] == answers.SAY_AFTER and verdict == "wrong" or doubt or verdict in (answers.CLOSE, UNCLEAR):
        return answers.CLOSE if item.get("unclear") else UNCLEAR
    return verdict


def _in_his_line(item, readings):
    """Whether one of the readings is a line of his own with the word he was asked to say in it. The line he was asked for
    is not his own, nor is a word that stood in the question."""
    word = next((one for one in item["words"] if one["word"] == item["target"]), None)
    return bool(word) and item["kind"] == answers.SAY and any(
        answers.in_sentence(one, word["word"], word["reading"]) and answers.said_right(one, item["accept"]) != answers.RIGHT for one in readings)


def _unsaid(item):
    """The words that fit the question as well and that he did not choose, as (word, reading)."""
    own = next(((one["word"], one["reading"]) for one in item["words"] if one["word"] == item["target"]), (item["line"], item["reading"]))
    every = [own, *map(tuple, item.get("also") or ())]
    return [one for one in every if not asking.is_said(item.get("readings") or (), [one]) and one[0] not in (item.get("same") or ())]


def _as_good(item, readings, heard=""):
    """The words he answered with that fit the question as well as its own, when he did not say that one. heard is what the
    tutor made of his line: it counts where a reading comes close."""
    if item["kind"] not in (answers.SAY, answers.SAY_AFTER) or _has_it(item, readings):
        return []
    also = [tuple(one) for one in item.get("also") or ()]
    found = [word for word in also if asking.is_said(readings, [word])]
    if not found and heard:
        found = [word for word in also if asking.is_said([heard], [word]) and any(answers.near(one, word) for one in readings)]
    return [word for word, _ in found]


def _plainly_said(item, readings):
    """Whether he said the word where the tutor may not say otherwise: one with another word beside it, a small word in any line
    of his, or one that only lost its last sound on the way."""
    if item["kind"] != answers.SAY or not _has_it(item, readings):
        return False
    return bool(item.get("also") or item.get("whole") or any(answers.clipped(one, item["accept"]) for one in readings))


def _has_it(item, readings):
    """Whether one of the readings holds the Japanese that was asked for, by itself or for a small word anywhere in his line."""
    word = next((one for one in item["words"] if one["word"] == item["target"]), None)
    if item.get("whole") and item["kind"] == answers.SAY:
        return any(asking.spoken_in(one, item["target"]) for one in readings)
    if item.get("also"):
        item = dict(item, accept=[item["line"], item["reading"]])
        if asking.is_said(readings, [(item["line"], item["reading"])]):
            return True
    return any(answers.said_right(one, item["accept"]) == answers.RIGHT or word and answers.holds_word(one, word["word"], word["reading"])
               for one in readings)


def _credit(state, used, readings, now):
    """Records the other words he has met that he used rightly in his line: those the tutor names and a reading
    holds. A word that stood in the question is only said back, so it is no proof."""
    item, written = state["item"], [one for one in readings if answers.SCRIPT.search(one)]
    if not written or not used:
        return []
    sounds, held, out = set(map(answers.sound, used)), coach.cards(), []
    met = {word: card for side in held.values() for word, card in side.items()}
    for word, card in met.items():
        if word == item["target"] or word in state["question"] or not (word in used or answers.sound(card["reading"] or word) in sounds):
            continue
        if len(out) < CREDITED and any(answers.in_sentence(one, word, card["reading"] or "") for one in written):
            coach.mark(word, True, card["reading"], card["meaning"], green.TOLD_SAY if _told_lately(state, word, now) else green.USED, now)
            out.append(word)
    return out


def _tells(text, item):
    """Whether a line of the tutor gives the answer to the open question away."""
    if item["kind"] != answers.MEAN:
        return tutor.holds(text, item)
    words = f" {answers.plain(text, fold=False)} "
    return any(f" {answers.plain(one, fold=False)} " in words for one in item["accept"][:6] if answers.plain(one, fold=False))


def _clipped(item, readings):
    """The words of the question whose last sound is missing in what the recognisers wrote, as (word, reading) flat."""
    kana = [furigana.hiragana(str(one)) for one in readings]
    every = [(item["line"], item["reading"]), *map(tuple, item.get("also") or ())]
    return [form for word, reading in every if len(reading) > 2 and any(re.search(re.escape(reading[:-1]) + f"(?!{answers.SCRIPT.pattern})", one) for one in kana)
            for form in dict.fromkeys((word, reading))]


def _known_to_the_tutor(item, found, readings):
    """The word for the same that only the tutor knows of, when he said one and it was called right with nothing put right."""
    if item["kind"] != answers.SAY or found.get("corrected") or _in_his_line(item, readings) or _has_it(item, readings):
        return []
    word = _for_the_same(item, found, readings)
    return [word] if word and not answers.another(word, item["accept"]) else []


def _for_the_same(item, found, readings):
    """The other word than the one asked for that the tutor heard him say and the readings hold, or "": うまい for おいしい.
    A word for the same sounds nothing like the answer; one that sounds like it, いらい for いくら, is a mishearing or a
    slip, never a word for the same."""
    words = [found.get("heard") or "", *(found.get("used") or ())]
    return next((word for word in words for one in readings if word and answers.said_right(word, item["accept"]) != answers.RIGHT
                 and not _sounds_alike(word, item["accept"]) and answers.holds_word(one, word)), "")


def _sounds_alike(word, accepted):
    heard = answers.sound(word)
    return any(difflib.SequenceMatcher(None, heard, answers.sound(one), autojunk=False).ratio() >= answers.CLOSE_SOUND for one in accepted or ())


def _unearned(item, found, readings):
    """How a right from the tutor stands when he was to say Japanese: "" when it holds, CLOSE when no reading has the
    answer but one is a sound off it, "wrong" when none is near. A right needs what he said: a reading with the answer, a
    line of his own with it, or a word for the same. The tutor reading the answer into another word is not that (#811)."""
    if item["kind"] not in (answers.SAY, answers.SAY_AFTER) or found.get("corrected"):
        return ""
    if _in_his_line(item, readings) or _has_it(item, readings) or _for_the_same(item, found, readings):
        return ""
    return answers.CLOSE if any(answers.near(one, item["accept"]) for one in readings) else "wrong"


def _put_right(state, found, readings, rng):
    """What he hears when the tutor called his line right and it was not quite (_unearned()), so that nothing wrong is
    ever let pass as right. A sound off is more likely the ears than him, so it stays right, and he hears the word said
    right. Another word: he hears that it is another word and gets a clue, never the answer, and tries again on the same
    question (#811). The verdict the tutor's right becomes."""
    item = state["item"]
    how = _unearned(item, found, readings)
    found["tutor_say"] = found["say"]
    if how == answers.CLOSE and not _tells(found["say"], item):
        found["say"] = f"{found['say']} {_line(lines.REVEAL_SAID, item, state, rng, line=item['answer'] or item['line'])}".strip()
    if how != "wrong":
        return answers.RIGHT
    said = next((one.strip(" 。、.,!?") for one in readings if answers.SCRIPT.search(one)), "")
    if not said or item["kind"] == answers.SAY_AFTER:
        found.update(answer=UNCLEAR, say=_line(lines.MISHEARD, item, state, rng), ask="", next=False, heard="", used=[], corrected=False)
        return UNCLEAR
    clue = "" if item.get("hinted") else _hint(item, state, rng)
    item["hinted"] = item.get("hinted") or bool(clue)
    say = f"{_line(lines.NOT_THAT_SAID, item, state, rng, said=said)} {clue}".strip()
    found.update(answer=tutor.WRONG, say=say, ask="", next=False, heard=said, used=[], corrected=False, other=True)
    return found["answer"]


def _in_english(item, text):
    """Whether his line is his English answer to what something means: no Japanese in it, not in Latin letters either."""
    if item["kind"] != answers.MEAN or answers.SCRIPT.search(text) or _the_word_alone(item, text):
        return False
    return any(word in romaji.english() or not romaji.is_japanese(word) for word in answers.plain(text, fold=False).split() if word not in SMALL_TALK)


def _the_word_alone(item, text):
    """Whether his line is the word he was asked about and nothing else, once or a few times over."""
    said = [answers.sound(part) for part in re.split(r"[\s、。,.!?]+", str(text)) if part]
    return bool(said) and all(part in (answers.sound(item["line"]), answers.sound(item["reading"])) for part in said)


def _japanese_for(text, item):
    """The word he has met that means what he said in English, or ""."""
    said, own = _content(text), {item["line"], item["target"], *(word["word"] for word in item["words"])}
    return next((row["word"] for row in _known_words() if said and row["word"] not in own
                 and any(_content(part) == said for part in re.split(r"[,;/]", str(row.get("meaning") or "")))), "")


def _another_word(state, text, rng):
    """What he hears when the English he gave is that of another word: which word that is, when he has met it."""
    item, word = state["item"], _japanese_for(text, state["item"])
    said = str(text).strip(" .,!?")
    return _line(lines.NOT_THAT_MEANT if word else lines.NOT_THAT_ENGLISH, item, state, rng, said=said[:1].upper() + said[1:], line=word or item["line"])


def _as_he_said_it(state, found, text, rng):
    """Holds the tutor to the English he answered with. A short answer that was heard as Japanese, or left open while it is
    the English of a word he has met, is judged as it was written down: another word, and wrong. A remark to the coach is no answer, and what the tutor took as
    right is only turned when it is the English of a word he has met."""
    item = state["item"]
    if not _in_english(item, text) or not answers.guesswork(text) or "?" in text or answers.about(text) or answers.judge(text, item)[0] != answers.UNSURE:
        return
    japanese, another = bool(answers.SCRIPT.search(found["heard"])), _japanese_for(text, item)
    remark = set(answers.plain(text, fold=False).split()) <= REMARKS | SMALL_TALK
    turned = {answers.RIGHT: japanese and another, tutor.WRONG: japanese, UNCLEAR: another or japanese and not remark, tutor.NONE: japanese and not remark}
    if not turned.get(found["answer"]):
        return
    clue = "" if item.get("hinted") or _last_go(item) else _hint(item, state, rng)
    item["hinted"] = item.get("hinted") or bool(clue)
    found.update(answer=tutor.WRONG, say=f"{_another_word(state, text, rng)} {clue}".strip(), ask="", next=False, heard=text, used=[], missed=[],
                 garbled=[], corrected=False, void=False, other=True)


def _asked_back(state, now, rng):
    """The word he was asked about came back alone after a try that was not made out. That is more likely his English
    misheard than the word said to himself, so he is asked what he said. Once for each question."""
    state["item"]["asked_back"] = True
    state.update(status=ASKING, silences=0, asked_at=now)
    return "misheard", [_line(lines.WHAT_WAS_THAT, state["item"], state, rng)], ""


def _understood(meant, text, readings=(), item=None):
    """What his line is kept and shown as: what the tutor heard where that only mends a small sound, else his words as they were
    written down (hub/heardas.py). An answer in English is never shown as Japanese."""
    if item and answers.SCRIPT.search(meant or "") and _in_english(item, text):
        return text
    words = [reading for item in coach.bank() for word in item["words"] for reading in (word["word"], word["reading"])]
    words += [reading for row in store.japanese_words(coach.language()) for reading in (row["word"], row["reading"])]
    return heardas.faithful(meant, text, set(filter(None, words)), readings) if meant else ""


def _not_caught(item, found, text):
    """The parts of his Japanese line that could not be made out: those the tutor names, and for an answer it called right what it
    left out of the line without a word."""
    if found["answer"] not in (answers.RIGHT, tutor.WRONG, UNCLEAR) or not answers.SCRIPT.search(text):
        return []
    parts = heardas.written(found.get("garbled") or (), text)
    if not parts and found["answer"] == answers.RIGHT and item["kind"] in answers.SPEAKING:
        parts = heardas.missing(found["heard"], text)
    return parts


def _asks_again(state, found, parts, rng):
    """Turns what the tutor made of the line into one thing: which part was not caught. The rest is not judged as if it had been
    all he said (#1138). The second time the question is left there."""
    item = state["item"]
    again, item["part"] = item.get("part"), True
    names = any(part[at:at + 3] in found["say"] for part in parts for at in range(max(1, len(part) - 2))) and re.search(r"\?|\b(?:again|once more)\b", found["say"])
    if found["answer"] != UNCLEAR or again or not names or _tells(found["say"], item):
        found["say"] = _line(lines.PART_LEFT if again else lines.PART_MISSED, item, state, rng, part=" and ".join(parts[:2]))
    found.update(answer=UNCLEAR, used=[], missed=[], corrected=False, next=bool(again), ask=found["ask"] if again else "", part=True)


def _tutor_says(state, found, text, readings, now, rng):
    """Moves the session along by what the tutor made of his line: (verdict, what to say). The tutor says what his
    line is and what to reply; what is recorded for it is decided here, by what was heard."""
    item, verdict = state["item"], found["answer"]
    found["fresh"] = answers.wants_other(text) or verdict == tutor.NONE and "?" in str(text) and not answers.tells(text)
    item["readings"], item["same"] = list(readings), []
    parts = _not_caught(item, found, text)
    if parts:
        _asks_again(state, found, parts, rng)
        verdict = UNCLEAR
    elif verdict in (answers.RIGHT, tutor.WRONG, UNCLEAR):
        item["same"] = _as_good(item, readings, found["heard"])
        if verdict != answers.RIGHT and (item["same"] or _plainly_said(item, readings)):
            verdict = found["answer"] = answers.RIGHT
            found["say"] = found["say"] if _in_his_line(item, readings) else ""
        if item["same"]:
            found["corrected"] = False
    if verdict == answers.RIGHT and not item["same"]:
        verdict = _put_right(state, found, readings, rng)
        item["same"] = _known_to_the_tutor(item, found, readings) if verdict == answers.RIGHT else []
    speaking, gave_up = item["kind"] in answers.SPEAKING, answers.gives_up(text, item["target"] or item["line"], found["missed"])
    last, moving = _last_go(item), found["next"]
    state.update(status=ASKING, silences=0, asked_at=now)
    talk = verdict == tutor.NONE and not gave_up and not moving
    count = "talks" if talk else "rounds"
    item[count] = item.get(count, 0) + 1
    last = last or item.get("talks", 0) >= TALKS
    item["credited"] = _credit(state, found["used"], readings, now)
    grammar.note(found.get("explained"), found.get("understood"), now)
    own = _in_his_line(item, readings)
    if verdict == answers.RIGHT or verdict == tutor.WRONG and own:
        verdict = answers.RIGHT
        if item["kind"] == answers.MEAN and answers.doubted(text, item["accept"]):
            item["guessing"] = True
        heard = not speaking or own or _has_it(item, readings)
        tutor_say = found.get("tutor_say", found["say"])
        if not heard and not item["same"] and (found.get("corrected") or _tells(tutor_say, item) and (
                answers.clearly_other(readings, item["accept"]) or not any(answers.near(one, item["accept"]) for one in readings))):
            _corrected(state, now)
            return CORRECTED, [found["say"], _next_question(state, found, True, now, rng)]
        _got_it(state, now, used=own, marked=heard)
        if not heard and not item["same"] and item["target"] and _tells(tutor_say, item):
            state["told"][item["target"]] = now
        bare = item["kind"] in (answers.SAY, answers.SAY_AFTER) and not own
        unsaid = _unsaid(item) if bare and (heard or item["same"]) else item.get("also") or ()
        say = asking.agreed(found["say"], unsaid, _clipped(item, readings), own=not bare) or _praise(state, state["phrases"], rng)
        return verdict, [say, _next_question(state, found, True, now, rng)]
    missed = False
    if verdict == tutor.WRONG:
        missed = found.get("other") or (item["kind"] != answers.SAY_AFTER and answers.clearly_other(readings, item["accept"]) if speaking
                                        else not answers.sounds_like(text, item["accept"]))
        item["fails"] = item.get("fails", item["tries"]) + 1
        verdict = "wrong" if missed else UNCLEAR
    elif verdict == UNCLEAR:
        moving = moving or bool(item.get("unclear")) and not found.get("part")
    else:
        verdict = answers.GIVE_UP if gave_up else "explain"
        missed = gave_up and (moving or last)
    if verdict == UNCLEAR:
        item["unclear"] = True
    if verdict != "explain" or answers.control(text) == answers.HINT or "hint" in answers.plain(text).split():
        found["say"], went = asking.true_examples(found["say"], lambda part: tutor.holds(part, item), sounds="" if item.get("whole") else item["reading"][:1])
        if went and not (moving or last):
            found["say"] = f"{found['say']} {_hint(item, state, rng)}".strip()
    if missed and verdict == "wrong" and item["kind"] == answers.MEAN and _meets(state):
        moving, found["next"], found["ask"] = True, False, ""
        found["say"] = _line(lines.NOT_QUITE, item, state, rng, line=item["answer"] or item["line"])
    moving = moving or not found.get("part") and (item.get("talks", 0) >= TALKS if verdict == "explain" and not gave_up else last)
    told = _tells(found["say"] if moving else f"{found['say']} {found['ask']}", item)
    if missed and not item["tries"]:
        _mark(state, False, now)
    if not moving:
        if missed:
            _learned(state, False, now, told=told)
            item["tries"] += 1
        elif told and item["target"]:
            state["told"][item["target"]] = now
        if verdict == answers.GIVE_UP:
            item["guessing"] = True
        return verdict, [found["say"], _next_question(state, found, False, now, rng, told)]
    said = [found["say"]]
    if not told and (missed or gave_up or not found["next"]):
        said.append(_line(lines.REVEAL if item["kind"] == answers.MEAN else lines.REVEAL_SAID, item, state, rng, line=item["answer"] or item["line"]))
        told = True
    _learned(state, False, now, told=told)
    state["missed"] += bool(missed or item["tries"])
    _rests(state, now, verdict == UNCLEAR, missed)
    return verdict, [*said, _next_question(state, found, True, now, rng)]


def _rests(state, now, unclear, missed):
    """The open word comes back later in the session, unless it could not be made out time after time: then it has
    peace until the next one."""
    word = state["item"]["target"]
    if unclear and word:
        state["unclears"][word] = state["unclears"].get(word, 0) + 1
        if state["unclears"][word] >= UNCLEAR_MAX:
            state["rest"].append(word)
            return
    _comes_back(state, now, later=not missed)


def _next_question(state, found, moving, now, rng, told=False):
    """The question that follows, the tutor's own when it can be asked as it is. moving says it is about the next
    word; told, that the open word has been said, so the question may hold it."""
    ask = found["ask"]
    if moving:
        expected = state["plan"]["item"]["id"]
        question = _onwards(state, now, rng)
        if expected not in (state["item"]["id"], state["plan"]["item"]["id"]):
            return question
        if state["status"] == "ended":
            return question
        if state["item"].get("tone"):
            if found["next"] and tutor.opens(ask, state["plan"]["item"]):
                state["plan"]["question"] = ask
        elif found["next"] and tutor.opens(ask, state["item"]):
            question = state["question"] = ask
            _opened_to(state["item"], ask)
            _asked(state, state["item"]["target"], ask)
        return question
    if found["answer"] == UNCLEAR:
        return "" if found.get("part") else state["question"]
    if not ask and not told and found["answer"] == tutor.NONE and found["say"].endswith("?"):
        state["question"] = found["say"]
        _opened_to(state["item"], found["say"])
        return ""
    if not found.get("fresh"):
        return state["question"]
    if not (ask and (told or tutor.opens(ask, state["item"]))):
        ask = _again(state, rng, other=True)
    state["question"] = ask
    _opened_to(state["item"], ask)
    _asked(state, state["item"]["target"], ask)
    return ask


async def take(text, source="voice", client_id=None, now=None, rng=random, ask=None, named=False, item_id="", heard=()):
    """_take(), with the clip of his line sent to be looked at once it is known what the line was."""
    text = confirmwords.strip(text) if source == "voice" else text
    fresh = answered(client_id) is None
    session, state = _open()
    item = state["item"] if state else None
    readings = _readings(text, _unnamed(text)[0], heard)
    found = await _take(text, source, client_id, now, rng, ask, named, item_id, heard)
    if fresh and item and not item.get("tone") and found and found["verdict"] not in ("stale", "ended", answers.STOP):
        _listened(text, session, item, readings, found["verdict"])
    return found


async def _take(text, source="voice", client_id=None, now=None, rng=random, ask=None, named=False, item_id="", heard=()):
    """His line while a question is open: what practice answers, or None when the line is not practice
    and belongs to the main brain. item_id is the question he was answering, when the client knows it: a
    late answer to another is dropped. heard is every way his words were written down."""
    earlier = answered(client_id)
    if earlier:
        return None if earlier.get("passed") else earlier
    stamp = _now(now)
    session, state = _open()
    bare, called = _unnamed(text)
    if item_id and (state is None or state["item"]["id"] != item_id):
        if state is not None and answers.control(bare) == answers.STOP:
            return await asyncio.to_thread(_stopped, bare, source, client_id, stamp, rng)
        if called or an_order(bare, {"accept": []}):
            return None
        await asyncio.to_thread(overheard, bare, client_id, stamp, "late")
        return _stale(state)
    if state is None or not state.get("item"):
        return None
    item = _fitted(state)
    fixed = hearing.fix(bare) if source == "voice" else bare
    verdict, left = answers.judge(fixed, item)
    readings = _readings(text, fixed, heard)
    if item.get("whole") and item["kind"] == answers.SAY and verdict in (answers.RIGHT, answers.CLOSE) and not _has_it(item, readings):
        verdict = answers.UNSURE
    if not item.get("tone") and verdict not in (answers.RIGHT, answers.STOP) and answers.faults(fixed) and not an_order(bare, item):
        return await asyncio.to_thread(_taken, session, item["id"], bare, source, client_id, VOID, "", stamp, rng)
    if verdict != answers.RIGHT and (state.get("lesson") or {}).get("for") == item["id"] and answers.slower(fixed):
        return await asyncio.to_thread(_taken, session, item["id"], bare, source, client_id, "", "", stamp, rng, False, lambda now_open: _slower(now_open, stamp, rng))
    if item.get("tone") and verdict != answers.STOP:
        if called or an_order(bare, item) or verdict == answers.UNSURE and not answers.SCRIPT.search(bare) and answers.about(bare):
            return None
        _listened(text, session, item, readings, verdict)
        return await asyncio.to_thread(_taken, session, item["id"], bare, source, client_id, "", "", stamp, rng, False, lambda now_open: _tried(now_open, verdict, stamp, rng))
    wish = answers.grammar_wish(fixed)
    if wish is not None:
        await asyncio.to_thread(settings.set_setting, "japanese.grammar", "on" if wish else "off")
    if verdict == answers.STOP:
        return await asyncio.to_thread(_stopped, bare, source, client_id, stamp, rng)
    if verdict == answers.UNSURE and (called or named or an_order(bare, item) and not fits(fixed, item, state["question"])):
        return None
    if verdict == answers.UNSURE and answers.objects(fixed):
        return await asyncio.to_thread(_taken, session, item["id"], bare, source, client_id, OBJECTION, "", stamp, rng)
    if item["kind"] == answers.MEAN and verdict != answers.RIGHT and item.get("unclear") and not item.get("asked_back") and _the_word_alone(item, fixed):
        return await asyncio.to_thread(_taken, session, item["id"], bare, source, client_id, "", "", stamp, rng, False, lambda now_open: _asked_back(now_open, stamp, rng))
    if ask is None and tutor.ready() and not _plain(verdict, fixed, item) and not _elsewhere(answers.aside(verdict, bare, item)):
        begun = time.monotonic()
        turn = _begin(session, state, readings)
        _early.clear()
        _clips.clear()
        found = await turn
        if found:
            out = await _tutored_take(found, session, item, bare, source, client_id, readings, stamp, rng)
            return None if out is False else out
        if time.monotonic() - begun > SLOW_S:
            return await _by_rule(session, item, state, verdict, bare, left, source, client_id, stamp, rng, None, readings, judge=False)
    return await _by_rule(session, item, state, verdict, bare, left, source, client_id, stamp, rng, ask, readings)


async def _tutored_take(found, session, item, text, source, client_id, readings, now, rng):
    """What practice answers once the tutor has read his line, or False when it belongs to the main brain. A word or two
    is always his answer, whatever the tutor makes of it, and so is Japanese."""
    short = answers.guesswork(text) or bool(answers.SCRIPT.search(text))
    fitting = found["answer"] in (tutor.OTHER, tutor.STOP) and not answers.names_practice(text) and fits(text, item, (_open()[1] or {}).get("question", ""))
    if found["answer"] == tutor.STOP and not fitting and (not short or answers.names_practice(text)):
        return await asyncio.to_thread(_stopped, text, source, client_id, now, rng)
    if fitting:
        return await asyncio.to_thread(_taken, session, item["id"], text, source, client_id, answers.RIGHT, "", now, rng, False, None, readings)
    if found["answer"] == tutor.OTHER and not short:
        return False
    if found["answer"] in (tutor.STOP, tutor.OTHER):
        return await asyncio.to_thread(_taken, session, item["id"], text, source, client_id, "misheard", "", now, rng)

    def talk(state):
        _as_he_said_it(state, found, text, rng)
        if found.get("void") and found["answer"] == tutor.NONE:
            return VOID, _void(state, now, rng, found["say"]), _understood(found["heard"], text, readings, item)
        return *_tutor_says(state, found, text, readings, now, rng), _understood(found["heard"], text, readings, item)

    return await asyncio.to_thread(_taken, session, item["id"], text, source, client_id, "", "", now, rng, False, talk)


async def _by_rule(session, item, state, verdict, bare, left, source, client_id, stamp, rng, ask, readings, judge=True):
    """His line settled without the tutor: by the matcher, and by decide() where that cannot tell, unless judge is False: then a
    long line that holds the answer in so many words is one."""
    if not judge and verdict in (answers.UNSURE, answers.CLOSE) and (
            _has_it(item, readings) or _as_good(item, readings) if item["kind"] in (answers.SAY, answers.SAY_AFTER) else item["kind"] == answers.MEAN and answers.mentions(bare, item["accept"])):
        verdict = answers.RIGHT
    if verdict in (answers.UNSURE, answers.CLOSE) and item["kind"] in (answers.SAY, answers.SAY_AFTER) and (_has_it(item, readings) or _as_good(item, readings)) and not (answers.asked(bare)[1] or answers.about(bare)):
        verdict = answers.RIGHT
    asks, aside = answers.aside(verdict, bare, item), ""
    short = answers.guesswork(bare) or answers.names_practice(bare)
    heard_again = verdict == answers.CLOSE and item["kind"] == answers.MEAN and item.get("unclear")
    if verdict == answers.UNSURE and item["kind"] == answers.SAY_AFTER and short and not answers.about(bare):
        verdict = "wrong"
    elif verdict == answers.UNSURE or heard_again:
        found = await _decided(item, left or bare, ask) if judge else None
        if heard_again:
            verdict = answers.RIGHT if found and found["kind"] == "answer" and found["right"] else answers.CLOSE
        elif found is None or answers.names_practice(bare):
            verdict = "misheard"
        elif short and (found["kind"] in ("other", "thinking") or found["kind"] == "explain" and not answers.about(bare)):
            verdict = "wrong"
        elif found["kind"] == "other" and fits(bare, item, state["question"]):
            verdict = answers.RIGHT
        elif found["kind"] == "other":
            return None
        elif found["kind"] == "answer":
            verdict, aside = (answers.RIGHT if found["right"] else "wrong"), found["say"] if "?" in bare or answers.asked(bare)[1] else ""
        elif found["kind"] == "repeat" and short and _in_english(item, bare):
            verdict, aside = "wrong", _another_word(state, bare, rng)
        elif found["kind"] == "repeat":
            verdict = answers.ECHO if item["kind"] == answers.MEAN else "misheard"
        elif found["kind"] == "explain":
            verdict, aside = "explain", found["say"]
            if not aside:
                return None
            if _steers(item, aside):
                aside = ""
        else:
            verdict = {"lost": answers.GIVE_UP, "tell": answers.TELL, "hint": answers.HINT, "sentence": answers.SENTENCE,
                       UNCLEAR: UNCLEAR}.get(found["kind"], "thinking")
    elif asks and answers.control(asks) == answers.SENTENCE:
        aside = _example(state, rng, answered=verdict == answers.RIGHT)
    elif asks:
        elsewhere = _elsewhere(asks)
        found = await _decided(item, asks, ask, settled=True) if judge and not elsewhere else None
        if elsewhere or found and found["kind"] == "other":
            # His answer counts, and what he asked is for the main brain, or ends practice.
            ends = answers.control(asks) == answers.STOP
            await asyncio.to_thread(_taken, session, item["id"], bare, source, None if ends else client_id, verdict, "", stamp, rng, True)
            if not ends:
                return None
            return await asyncio.to_thread(_stopped, asks, source, client_id, stamp, rng)
        aside = found and found["say"] or lines.vary(lines.NO_ANSWER, state["phrases"], rng)
    if verdict == answers.GIVE_UP and answers.tells(bare):
        verdict = answers.TELL
    verdict = _misheard(item, verdict, readings)
    return await asyncio.to_thread(_taken, session, item["id"], bare, source, client_id, verdict, aside, stamp, rng, False, None, readings)


def _stopped(text, source, client_id, now, rng):
    with _lock:
        earlier = answered(client_id)
        if earlier:
            return earlier
        session, _ = _open()
        if session is not None:
            store.coach_add_line(session, "user", text, {"source": source, "verdict": answers.STOP}, now, client_id)
        return stop(now, rng, source=source, client_id=client_id) or _stale(None)


def _taken(session, item_id, text, source, client_id, verdict, aside, now, rng, passed=False, talk=None, readings=()):
    """Settles his line. passed says the rest of it goes elsewhere, so nothing is said here; a line sent
    again goes there again. talk is what settles it instead of settle(), as talk(state) giving (verdict, lines, what the tutor heard)."""
    with _lock:
        earlier = answered(client_id)
        if earlier:
            return earlier
        current, state = _open()
        if current != session or state["item"]["id"] != item_id:
            return _stale(state)
        item, meant = _fitted(state), ""
        meets, plan = _meets(state), state.get("plan") or {}
        if not talk:
            item["readings"] = list(readings) or [text]
            item["same"] = _as_good(item, item["readings"]) if verdict == answers.RIGHT else []
        if verdict == answers.RIGHT and item.get("if_known") and answers.doubted(text, item["accept"]):
            item["guessing"] = True
        if talk:
            verdict, said, meant = talk(state)
        else:
            said = settle(state, verdict, now, rng, aside, used=verdict == answers.RIGHT and _in_his_line(item, [text]))
        moved = state["item"]["id"] != item_id or state["status"] == "ended"
        if meets and moved and not passed and not item.get("void") and not item.get("same") and said:
            _teach(state, item, plan, verdict, said, rng)
        if passed:
            said = []
        state["last"] = dict(_last(text, meant, verdict), id=item["id"], client_id=client_id or "")
        result = dict(_result(state, said, verdict), **({"passed": True} if passed else {}))
        if moved:
            state["was"] = result["was"] = _was(item, state["last"], state, meets)
        _keep(session, state, said, verdict, now, text, source, client_id, result, meant)
        return result


def _teach(state, item, plan, verdict, said, rng):
    """Puts the lesson of a word he has just met before what comes next, and keeps its sentence for when he wants it slower."""
    ended = state["status"] == "ended"
    asked = [] if ended else [state["item"], state["plan"]["item"]] if state["item"].get("tone") else [state["item"]]
    taught = plan.get("lesson")
    if not taught or not lesson.hides(taught["sentence"], asked):
        taught = lesson.made(item, state["phrases"], asked, rng)
    said[-1:-1] = lesson.said(taught, verdict == answers.RIGHT)
    state["taught"] = [*state.get("taught", []), item["target"]]
    state["told"][item["target"]] = state["asked_at"]
    state["lesson"] = {"for": state["item"]["id"], "sentence": taught["sentence"]}


def _slower(state, now, rng):
    """The sentence of the lesson he has just had once more, a word at a time, and the open question after it."""
    state.update(status=ASKING, silences=0, asked_at=now)
    return answers.REPEAT, [lines.vary(lines.SLOWER, state["phrases"], rng, sentence=lesson.slowly(state["lesson"]["sentence"])), state["question"]], ""


def _last(text, meant, verdict):
    """His last line for a screen: the words, what they were understood as when that is other Japanese, and what it came
    to. A line kept since #1138 is English as it was written down, so only one from before shows other English here, when it
    sounds like what he said, wader for water (#811)."""
    other = meant and (answers.SCRIPT.search(meant) or _sounds_alike(meant, [text])) and answers.sound(meant) != answers.sound(text) and answers.plain(meant, fold=False) + answers.kana_only(meant) != answers.plain(text, fold=False) + answers.kana_only(text)
    return {"text": text, "understood": meant if other else "", "verdict": verdict, "mark": MARKS.get(verdict, "")}


def _asked_now(state):
    """The questions no example may answer: the open one, and the one that waits behind a word he is to say again."""
    if not state or state["status"] == "ended" or not state.get("item"):
        return []
    return [state["item"], (state.get("plan") or {}).get("item")] if state["item"].get("tone") else [state["item"]]


def _palette(state):
    """The colours of the words on the screen now, but for the open one where its name would answer the question."""
    item = state["item"] if state and state["status"] != "ended" else None
    return paint.Palette(item["target"] or item["line"] if item and item.get("colour") and not shown_colour(item) else "")


def _card(item, last, state, meets, palette):
    """What a screen teaches of the word he is done with: how it is read and said, what to remember it by when he did not
    know it, and sentences with it. None for a line about no word."""
    if not item.get("target"):
        return None
    word, right = lesson.word_of(item), last["verdict"] == answers.RIGHT
    aid = teaching.of(word["word"])
    tip = aid["tip"] if aid and not right else ""
    return {"word": word["word"], "reading": word["reading"], "meaning": word["meaning"], "colour": item.get("colour", ""), "new": meets,
            "pitch": pitch.of(word["word"], word["reading"] or word["word"]), "paint": palette.paint(word["word"], word["reading"]),
            "audio": aloud.link(word["word"]), "slow": aloud.link(word["word"], True), "tip": tip, "tip_paint": palette.paint(tip),
            "examples": lesson.examples(word["word"], _asked_now(state), palette)}


def _was(item, last, state=None, meets=False):
    """The line he is done with, for a screen: all of it now that nothing is given away, with the word it was for and
    the small words he is still learning. card is what is taught of its word (_card())."""
    palette = _palette(state)
    line, target = item["answer"] or item["line"], item["target"] if item["target"] != item["line"] else ""
    word = next((word for word in item.get("words") or () if word["word"] == target), None)
    reading = "" if item["answer"] else item["reading"]
    return {"id": item["id"], "line": line, "reading": reading, "meaning": item["meaning"], "paint": palette.paint(line, reading),
            "card": _card(item, last, state, meets, palette), "right": last["verdict"] == answers.RIGHT, "verdict": last["verdict"], "mark": last["mark"], "said": last["text"], "understood": last["understood"], "understood_paint": palette.paint(last["understood"]),
            "colour": item.get("colour", ""), "before": item.get("before", ""), "word": {key: word[key] for key in ("word", "reading", "meaning")} if word else None, "small": grammar.learning(line),
            "pitch": pitch.of(item["line"], item["reading"]) if item["kind"] == answers.SAY else None}


def _told(rows, item):
    """The lines of the session for a screen, [(row, text)]. What we said about the open line in an earlier
    round would answer it now, so that is left out: its question and what came back on his answers. His own words are
    always there."""
    asked, out = {}, []
    for row in rows:
        meta, text = row["meta"] or {}, row["text"]
        if row["role"] != "user":
            result = meta.get("result") or {}
            opened, say = result.get("coach") or {}, list(result.get("say") or [])
            asked[opened.get("id")] = opened.get("line")
            before = result.get("was") or {}
            was = item["line"] in (before.get("line"), asked.get(before.get("id")))
            again = opened.get("line") == item["line"] and opened.get("id") != item["id"]
            if was or again:
                moved = say[-1:] if before else []
                said = [] if was else say[:-1] if moved else []
                text = " ".join(said + ([] if again else moved))
        if text:
            out.append((row, text))
    return out


def view():
    """The session for a screen: the question that is open, without its answer, the colour of its word and
    what was said. word is the one the colour is of when the line holds more than it. was is the line he
    answered last, with the colour his answer gave it, and its pitch accent when he had to say it."""
    session, state = _open()
    language = _language()
    if state is None:
        past = store.coach_sessions(1)
        return {"on": coach.coaching(), "session": None, "last": _past(past[0]) if past else None, "language": language}
    item = state["item"]
    hidden = item["kind"] == answers.SAY
    tone, palette = _tone(state), _palette(state)
    shown = {"id": item["id"], "kind": item["kind"], "question": state["question"], "asked_at": state["asked_at"],
             "line": "" if hidden else item["line"], "reading": "" if hidden else item["reading"],
             "paint": None if hidden else palette.paint(item["line"], item["reading"]), "asked": palette.paint(state["question"]),
             "meaning": item["meaning"] if hidden else "", "colour": shown_colour(item), "word": _word(item), "pitch": _pitch(item), "tone": tone, "hear": hears(item)}
    return {"on": True, "last": None, "language": language, "session": {
        "id": session, "persona": state["persona"], "status": state["status"], "started": state["started"],
        "right": state["right"], "missed": state["missed"], "item": shown, "was": state.get("was"), "last": state.get("last"),
        "session_type": state.get("session_type", coach.LEARNING), "size": state.get("size"), "results": list(state.get("results", [])), "tone": tone,
        "lines": [{"id": row["id"], "ts": row["ts"], "role": row["role"], "text": text, "paint": palette.paint(text),
                   "verdict": (row["meta"] or {}).get("verdict", ""), "understood": _last(row["text"], (row["meta"] or {}).get("heard", ""), "")["understood"], "client_id": row["client_id"],
                   "persona": "" if row["role"] == "user" else (row["meta"] or {}).get("persona", "")} for row, text in _told(store.coach_lines(session, 60), item)],
    }}


def _language():
    """The language practised now, as a screen names it."""
    profile = languages.active()
    return {"code": profile.code, "name": profile.name, "pitch_standard": profile.pitch_standard, "reading_aid": profile.reading_aid}


def _past(row):
    """The last session for a screen: its score, when it ended (at), how long it ran in seconds, and the words whose colour
    it moved."""
    state = row["state"]
    ended = row["ended"] or row["started"]
    return {"id": row["id"], "started": row["started"], "ended": row["ended"], "persona": row["persona"],
            "right": state.get("right", 0), "missed": state.get("missed", 0), "new": state.get("new", []),
            "session_type": state.get("session_type", coach.LEARNING), "at": ended,
            "seconds": state.get("seconds", max(0, round(ended - row["started"]))), "moved": list(state.get("moved", []))}


def _listened(text, session, item, readings, verdict):
    """Tells the accent part what a line of his was, on a hub that listens to how he says it."""
    accent = parts.other("accent", "accent")
    if accent:
        accent.said(text, _job(session, item, readings, verdict))


def _job(session, item, readings, verdict):
    """What accent.said() is to know of a line of his, or None when there is no Japanese in it to look at. It is the line of the
    question when that is what was heard, also where he only said it back, and else a line of his own with its word in it, whose
    meaning is not known."""
    tone = item.get("tone")
    word = item["target"] or item["line"]
    job = {"line": item["line"], "reading": item["reading"], "word": word, "meaning": item["meaning"], "colour": item.get("colour", ""), "session": session,
           "own": "", "again": None}
    if tone:
        return {**job, "word": tone["word"], "meaning": tone["meaning"], "again": tone["said"], "problem": tone["problem"]}
    wanted = {answers.sound(item["line"]), answers.sound(item["reading"])}
    if item["kind"] != answers.REPLY and any(answers.sound(one) in wanted for one in readings):
        return job
    own = next((one.strip("。、？！?!., ") for one in readings if answers.SCRIPT.search(one)), "")
    reading = furigana.hiragana(furigana.in_kana(own))
    named = next((one["reading"] for one in item["words"] if one["word"] == item["target"]), "")
    if verdict == answers.RIGHT and own and item["kind"] in answers.SPEAKING and OWN_LINE.fullmatch(own) and romaji.from_kana(reading) and named and named in reading:
        return {**job, "line": own, "reading": reading, "meaning": "", "own": named}
    return None


def _tried(state, verdict, now, rng):
    """(verdict, what to say, "") for his second try at how a line sounds. What it was like is not known yet, so the lesson
    goes on and it is said at the next gap."""
    state.update(silences=0, asked_at=now)
    if verdict == answers.REPEAT:
        return verdict, [state["question"]], ""
    if verdict in (answers.WAIT, answers.HUM):
        return verdict, [lines.vary(lines.WAIT, state["phrases"], rng)], ""
    return "tone", [state["plan"]["right"] if verdict not in (answers.GIVE_UP, answers.TELL) else "", _onwards(state, now, rng)], ""


def heard_him(job, contour, found, now=None, rng=random):
    """What came of a clip (the moment "clip judged"). It is kept, and when it is worth a word that waits for the next gap."""
    now = _now(now)
    accent = parts.other("accent", "accent")
    wrong = accent_lesson.problem(found, job["own"], contour)
    right = found["verdict"] == "right"
    if not right and not wrong:
        return
    before = accent.standing().get(job["word"])
    drawn = accent_lesson.drawing(contour, found, wrong)
    said = accent.note(job, right, wrong, drawn, now)
    tone = {**drawn, "line": job["line"], "reading": job["reading"], "word": job["word"], "meaning": job["meaning"], "colour": job["colour"], "at": now,
            "said": said, "problem": wrong, "model": "", "result": "", "before": None, "take": ""}
    _weighed(job, contour, found, wrong, before, tone, now, rng)
    _, state = _open()
    events.publish({"kind": KIND, "state": state["status"] if state else "ended"})


def _weighed(job, contour, found, wrong, before, tone, now, rng):
    """Keeps what is to be said of a clip for the next gap, when there is anything."""
    accent = parts.other("accent", "accent")
    right = not wrong
    session, state = _open()
    if state is None or job["session"] != session:
        return
    wanted = wrong and not job["again"] and accent_lesson.due(state, wrong, before, now, len(contour) > 1)
    if wanted:
        tone["model"] = accent.correct(job["line"], contour)
    with _lock:
        session, state = _open()
        if state is None or session != job["session"]:
            return
        if right and (state.get("tone_next") or {}).get("word") == job["word"]:
            state["tone_next"] = None
        if job["again"]:
            came = accent_lesson.compared(job["problem"], found)
            if not came:
                return
            first = next((one["detail"] for one in store.japanese_said(job["word"], detail=True, lang=ja.PROFILE.code) if one["id"] == job["again"]), {})
            state["tone_say"] = accent_lesson.line(came, state["phrases"], rng, line=job["reading"])
            state["tone_result"] = _with_take({**tone, "result": came, "before": first.get("phrases")}, job, session)
        elif wanted and not state.get("tone_next"):
            times = (state.get("toned") or {}).get("times", 0)
            say = accent_lesson.says(wrong, contour, state["phrases"], rng, source=times % accent_lesson.SOURCE_EVERY == 0)
            if tone["model"]:
                say += [accent_lesson.line("invite", state["phrases"], rng), f"{job['line']}。"]
            state["tone_next"] = _with_take({**tone, "say": [*say, accent_lesson.line("your turn", state["phrases"], rng)]}, job, session)
        elif right and before and before["last"] == accent.OFF:
            state["tone_say"] = accent_lesson.line("right now", state["phrases"], rng, line=job["reading"])
            state["tone_result"] = _with_take({**tone, "result": "better"}, job, session)
        elif right:
            state["well"] = state.get("well", 0) + 1
            if state["well"] % accent_lesson.PRAISE_EVERY:
                store.coach_save(session, state["persona"], state)
                return
            state["tone_say"] = accent_lesson.line("right", state["phrases"], rng, line=job["reading"])
            state["tone_result"] = _with_take({**tone, "result": "right"}, job, session)
        else:
            return
        accent.keep_only(_takes_shown(state))
        store.coach_save(session, state["persona"], state)


def _with_take(tone, job, session):
    """A tone with his clip kept beside it as his take. Only a clip a tone shows is kept, so none that a screen may still ask
    for is pushed out by clips that came to nothing."""
    tone["take"] = parts.other("accent", "accent").keep_take(job.get("clip"), session)
    return tone


def _takes_shown(state):
    """The takes of every tone the session can still show."""
    tones = (state.get("tone_next"), state.get("tone_result"), state.get("tone_shown"), (state.get("item") or {}).get("tone"))
    return {tone.get("take") for tone in tones if tone and tone.get("take")}


def needed(now=None):
    """Whether the question is to be asked again after a reply of the main conversation: practice is on,
    and he has not been away from it for long."""
    now = _now(now)
    if not coach.coaching():
        return False
    _, state = _open()
    return state is None or now - state["asked_at"] <= PAUSE_RESUME_S


def follow(persona=None, now=None, rng=random, later=False):
    """What practice says after a reply of the main conversation, or None: the first question when he has
    just turned it on, the open one again, or nothing. Closes a session he has turned off."""
    if not coach.coaching():
        stop(now, rng, say=False)
        return None
    if not needed(now):
        return None
    session, _ = _open()
    return start(persona, now, rng, greet=False) if session is None else resume(persona, now, rng, later)


def tidy(now=None):
    """Ends a session that was turned off, or that has waited for him too long."""
    now = _now(now)
    _, state = _open()
    if state is None:
        return False
    away = now - state["asked_at"]
    if not coach.coaching() or away > PAUSE_END_S:
        stop(now, say=False, left_open=coach.coaching())
        return True
    return False


async def run():
    while True:
        try:
            await asyncio.to_thread(tidy)
            accent = parts.other("accent", "accent")
            if accent:
                accent.sweep()
        except Exception:
            logger.exception("the practice sweep failed")
        if not await loops.rest(TICK_S):
            return


def written(raw, have):
    """The usable practice lines in what Opus wrote: Japanese script, a kana reading, an English meaning."""
    try:
        rows = json.loads(raw[raw.index("["):raw.rindex("]") + 1])
    except (ValueError, TypeError):
        return []
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        line, reading, meaning = (str(row.get(key) or "").strip() for key in ("line", "reading", "meaning"))
        words = [word for word in row.get("words") or [] if isinstance(word, dict) and all(
            str(word.get(key) or "").strip() for key in ("word", "reading", "meaning"))]
        if not words or not meaning or line in have or not romaji.from_kana(reading) or not re.fullmatch("[぀-ヿ㐀-鿿々。、？！ー]+", line):
            continue
        accept = [meaning] + [str(answer).strip() for answer in row.get("accept") or [] if str(answer).strip()]
        out.append({"line": line.strip("。？！"), "reading": reading.strip("。？！"), "meaning": meaning, "level": 1 if len(words) == 1 else 2,
                    "accept": accept[:20], "words": [{key: str(word[key]).strip() for key in ("word", "reading", "meaning")} for word in words[:4]]})
        have.add(line)
    return out


async def fill_aids(ask=None, now=None):
    """Has Opus write the sentences and memory aids that are missing, the words he is working on first."""
    held = await asyncio.to_thread(coach.cards)
    _, state = await asyncio.to_thread(_open)
    return await teaching.fill(ask or _model("teacher", teaching.WRITER).ask, held, (state or {}).get("pool", []), _now(now))


async def fill_examples(ask=None, check=None, now=None):
    """Has more sentences written for the cards of his other words, and read by a second reader before one is shown."""
    held = await asyncio.to_thread(coach.cards)
    _, state = await asyncio.to_thread(_open)
    return await teaching.fill_examples(ask or _model("examples", teaching.MORE_WRITER).ask, check or _model("checker", teaching.CHECKER).ask,
                                        held, (state or {}).get("pool", []), _now(now))


async def fill(ask=None, now=None):
    """Has Opus write more lines when few new ones are left within his reach."""
    held = await asyncio.to_thread(coach.cards)
    if len(coach.new_items(held, limit=BANK_LOW)) >= BANK_LOW:
        return 0
    have = {item["line"] for item in coach.bank()} | set(held[coach.HEARD])
    learned = [word for word, card in held[coach.HEARD].items() if card["colour"] == green.GREEN]
    prompt = (f"Write {BANK_ASK} new ones: two thirds single words he does not have yet, the most useful in daily life first, and one third "
              f"short lines that use words he knows.\nHe knows: {', '.join(learned[:80]) or 'only greetings'}.\nNever repeat any of these: "
              f"{', '.join(sorted(have)[:300])}.")
    raw = await asyncio.wait_for((ask or _model("writer", WRITER).ask)(prompt), 90)
    items = written(raw, have)
    await asyncio.to_thread(store.coach_bank_add, items, _now(now))
    return len(items)


def fill_soon():
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _filling["task"] is None or _filling["task"].done():
        async def job():
            for write, what in ((fill, "practice lines"), (fill_aids, "sentences and memory aids"), (fill_examples, "checked examples")):
                try:
                    await write()
                except Exception as error:
                    logger.warning("no new %s: %s", what, str(error)[:200])

        _filling["task"] = loop.create_task(job())


def reply_of(found):
    """A practice answer as a chat reply. Nothing of it is in the messages, so it has no id."""
    return {"reply": found["reply"], "backend": KIND, "id": None, "section": sections.MAIN_ID, "user_id": None,
            "objects": [], "threads": [], "persona": found["persona"], "coach": found["coach"], "say_parts": found["say"],
            "verdict": found["verdict"], "was": found.get("was"), "quiet": not found["reply"]}
