"""Japanese practice: a session that runs by itself beside the main conversation, quick enough to
feel like talking.

Marcus asked on 2026-12-12 for a coach that answers at once, carries on until he stops it, and stays
out of the main chat. A session asks one question at a time. What counts as right is known before the
question is asked (hub/practice_words.py), so most answers are judged here with no model call
(hub/answers.py), and the words for a right answer and the next question are ready with the question
itself ("ahead"), so the ears can have the audio made while he thinks. Haiku decides only what the
matcher cannot: a near synonym, whether a guess is near enough, a question about the word. Opus
takes no part. A line that is not practice at all, an order or another question, gives None and goes
to the main brain as ever; the practice question is asked again after the reply. While a question is
open a line is his answer unless it plainly is not: one of a word or two is a guess whatever the
model says of it, so it never reaches a command or the chat.

Four kinds of question, most of them listening: what a line means, say it after me, say this in
Japanese, and a small question in Japanese to answer in Japanese. Which words come is decided by the
cards (hub/coach.py): due words first, then new ones at the pace he is managing.

Marcus asked on 2026-12-13 to guess before he is told anything. So a word he has not learned, any that is not
green, is said and he is asked whether he knows it. A no gets him one guess, and only a wrong guess, or
not wanting to guess, gets the meaning. He is first asked to say a word in Japanese, and told how only
when that did not work. A green word he gets wrong has a hint and a second try before the answer. A right guess after a no
counts as met, never as known (green.GUESS, and green.ECHO for a word he had to say). A missed word comes back a few questions later. Every question
carries the colour of its word, which is left out where the name of the colour is the answer itself.

Everything he says gets something said back, and every time a question is asked it says whether it
wants the English or the Japanese (hub/practice_lines.py). A repeat of the Japanese where the English
is wanted is told so, and marks nothing. No word is gone over for long: after FAILS tries that did not
get there, or ROUNDS of anything without an answer, he is told it and the next one comes.

A session and everything said in it live in coach_sessions and coach_lines, never in the messages;
the main conversation gets one line when it ends. The setting japanese.coach is the switch: turning
it on from anywhere starts a session, turning it off ends it.
"""

import asyncio
import json
import logging
import random
import re
import threading
import time
import uuid

from . import answers, coach, cues, db, events, green, hearing, personas, pitch, practice_lines as lines, practice_words, romaji, route, sentences, settings, threads

logger = logging.getLogger("diablo.hub.practice")

KIND = "coach"
MODEL = "claude-haiku-5-5"
EFFORT = "medium"
JUDGE_S = 7.0
RETRY_S = 4.0
KINDS = ("answer", "explain", "lost", "tell", "repeat", "hint", "thinking", "other")
FAILS = 2
ROUNDS = 4
OPEN_S = 180
PAUSE_RESUME_S = 600
PAUSE_END_S = 1800
TICK_S = 5
COME_BACK = 3
SPOKEN_BOX = 2
RECENT_LINES = 6
BANK_LOW = 6
BANK_ASK = 12
ORDER_WORDS = 3
ASKING, PAUSED = "asking", "paused"
HEARD_FROM = ("voice", "phone")
FRESH = {"tries": 0, "fails": 0, "rounds": 0, "hinted": False, "guessing": False}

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

JUDGE = (
    "You help run a quick spoken Japanese practice for Marcus, a beginner. You get the open question and what he said, through "
    "speech to text that mishears him, above all his Japanese. The spelling and the script of his words are the tool's, so never "
    "remark on them: he sees the word as the question has it. Decide at once what his line is and reply with one JSON object and "
    "nothing else: {\"kind\": ..., \"right\": ..., \"say\": ...}.\n"
    "kind is \"answer\" when he tries to answer, a vague guess or a description included, \"lost\" only when he says "
    "that he does not know, \"tell\" when he asks to be told the answer or does not want to guess, \"repeat\" when he only says the Japanese of the question back, also when the tool wrote it as English "
    "words that sound like it, \"hint\" when he asks for help, \"explain\" when he asks something about this word, the line, Japanese or what he is to do, or complains that practice "
    "does not answer him or is stuck, \"thinking\" when he is only thinking aloud or talking to himself, and \"other\" when it is "
    "not practice: an order, small talk, or a real question about his day or the world, also when it happens to hold the word, such "
    "as asking what the weather will be when the line means weather. While the question is open his line is his answer "
    "unless it plainly is not: a single word or a short phrase is always a guess, so its kind is \"answer\", never "
    "\"thinking\" or \"other\", even when it sounds like an order or a remark.\n"
    "right, only for an answer: true when a fair teacher would accept it, a synonym or a looser wording with the same meaning "
    "included, or when the transcript is most likely a mishearing of a right answer; false when it is clearly wrong.\n"
    "say is spoken aloud. It is empty unless he asked something about the word, the line, Japanese or what he is to do, alone or "
    "along with his answer; then it is the short answer to that, one plain, warm sentence of at most twelve words. Never put a "
    "verdict, praise or a hint in it, and never the answer to the open question unless he has just given it himself. The coach asks "
    "the question again after it, so do not. Always speak English; a Japanese word in it is written in kana or kanji, never romaji. "
    "No exclamation marks, no dashes, no quotes, no markdown, no question at the end."
)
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
    _model("judge", JUDGE).prepare()
    fill_soon()
    pitch.learn(_lines_to_say, db.japanese_mark())


def _lines_to_say():
    """Every (line, reading) practice may show, for its pitch accent."""
    lines_ = [(item["line"], item["reading"]) for item in (*coach.bank(), *practice_words.PROMPTS)]
    return lines_ + [(word["word"], word["reading"] or word["word"]) for word in db.japanese_words()]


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
    """The question as it is asked first: the colour of its word by name, then what he is to give."""
    colour = shown_colour(item)
    named = _line(lines.COLOUR[colour], item, state, rng) if colour else ""
    return f"{named} {_line(lines.KNOW if item.get('if_known') else lines.ASK, item, state, rng)}".strip()


def _again(state, rng):
    """The open question asked once more."""
    return _line(lines.AGAIN, state["item"], state, rng)


def shown_colour(item):
    """The colour of the open word as he may see and hear it: "" when the name of the colour would answer
    the question, such as red for 赤."""
    colour = item.get("colour") or ""
    if item["kind"] == answers.MEAN and any(colour in answers.plain(answer, fold=False).split() for answer in item["accept"]):
        return ""
    return colour


def _coloured(item, colour):
    """The item with its word's colour. A word that is not green is asked as "do you know it", unless a
    yes or a no could be its meaning."""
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
    item["accept"] = list(source["accept"]) if kind in (answers.MEAN, answers.REPLY) else [source["line"], source["reading"]]
    return _coloured(item, colour)


def _of_card(card):
    """A practice line for a word practised before there was a bank, from what is kept about it."""
    meaning = card.get("meaning") or ""
    if not meaning:
        return None
    accept = [part.strip() for part in re.split(r"[,;/]|\bor\b", re.sub(r"\([^)]*\)", "", meaning)) if part.strip()]
    reading = card.get("reading") or card["word"]
    return {"line": card["word"], "reading": reading, "meaning": accept[0] if accept else meaning, "level": 0,
            "accept": accept or [meaning], "words": [{"word": card["word"], "reading": reading, "meaning": meaning}]}


def _line_for(card, held, used, rng):
    """A line that holds the card's word: the word alone, or once he has it, sometimes a short line he
    knows the rest of."""
    word, longer, alone = card["word"], [], None
    for item in coach.bank():
        names = [part["word"] for part in item["words"]]
        if word not in names:
            continue
        if len(names) == 1 and item["line"] == word:
            alone = item
        elif all(name in held[coach.HEARD] for name in names) and item["line"] not in used:
            longer.append(item)
    if longer and card["box"] >= 2 and rng.random() < 0.6:
        return rng.choice(longer)
    return alone or _of_card(card)


def choose(state, now, rng=random):
    """The next question: a missed line that is to come back, a new word when its turn has come, else a
    due card, else a word he is still learning."""
    held = coach.cards()
    used = state["used"][-RECENT_LINES:]
    for back in state["again"]:
        if back["at"] <= state["count"]:
            state["again"].remove(back)
            item = dict(back["item"], id=uuid.uuid4().hex[:12], new=False, **FRESH)
            return _coloured(item, coach.colour_of(item["target"], held) if item["target"] else "")
    waiting = [back["item"]["line"] for back in state["again"]]
    skip = set(used) | set(waiting)
    heard = {word: card for word, card in held[coach.HEARD].items() if word not in skip}
    fresh = coach.new_items(held, limit=6, skip=skip)

    def new():
        if not fresh:
            return None
        source = rng.choice([item for item in fresh if item["level"] == fresh[0]["level"]])
        target = next(part["word"] for part in source["words"] if part["word"] not in held[coach.HEARD])
        state["since_new"] = 0
        return _item(source, answers.MEAN, target, new=True, colour=coach.colour_of(target, held))

    def listening(cards):
        for card in cards:
            source = _line_for(card, held, skip, rng)
            if source and source["line"] not in skip:
                return _item(source, answers.MEAN, card["word"], colour=card["colour"])
        return None

    def speaking():
        """Words to say, always tried from the English first. Only one he could not say the last time is
        said to him to repeat."""
        due = [card for card in coach.due_cards(now, coach.SAID, held) if card["word"] not in skip]
        first = [card for word, card in heard.items() if card["box"] >= SPOKEN_BOX and word not in held[coach.SAID]]
        for card in due + first:
            source = _line_for(dict(card, box=0), held, skip, rng)
            if source:
                failed = card["how"] == coach.SAID and (card["last_wrong"] or 0) > (card["last_right"] or 0)
                return _item(source, answers.SAY_AFTER if failed else answers.SAY, card["word"], colour=card["colour"])
        return None

    def replying():
        if coach.reach(held) < 1:
            return None
        left = [item for item in practice_words.PROMPTS if item["line"] not in skip]
        return _item(rng.choice(left), answers.REPLY) if left else None

    due = [card for card in coach.due_cards(now, coach.HEARD, held) if card["word"] not in skip]
    if state["since_new"] + 1 >= coach.pace(held):
        found = new()
        if found:
            return found
    roll = rng.random()
    order = (replying, speaking) if roll < 0.06 else (speaking,) if roll < 0.4 else ()
    learning = [card for card in heard.values() if card["colour"] != green.GREEN]
    rest = sorted(heard.values(), key=lambda card: card.get("last_right") or 0)
    for found in (*(make() for make in order), listening(due), new(), listening(learning), listening(rest), speaking()):
        if found:
            return found
    source = rng.choice([item for item in practice_words.BANK if item["level"] == 0 and item["line"] not in used])
    return _item(source, answers.MEAN, source["words"][0]["word"], colour=coach.colour_of(source["words"][0]["word"], held))


def _plan(state, now, rng):
    """Makes the next question and the words for a right answer, while he is still on this one."""
    ahead = json.loads(json.dumps(state))
    ahead["count"] += 1
    ahead["since_new"] = 0 if state["item"].get("new") else state["since_new"] + 1
    ahead["used"].append(state["item"]["line"])
    following = choose(ahead, now, rng)
    praise = lines.SAID if state["item"]["kind"] != answers.MEAN else lines.RIGHT
    right = lines.vary(praise, ahead["phrases"], rng, persona=state["persona"], meaning=state["item"]["meaning"], line=state["item"]["line"])
    state["plan"] = {"right": right, "item": following, "question": _question(following, ahead, rng), "again": ahead["again"],
                     "phrases": ahead["phrases"], "since_new": ahead["since_new"]}


def _ask(state, item, question, now, rng):
    state.update(item=item, question=question, asked_at=now, silences=0, status=ASKING, aside=False)
    _plan(state, now, rng)


def _onwards(state, now, rng):
    """Moves to the question made ready while he thought. Returns it, asked anew when his answer gave its
    word another colour."""
    plan, item = state["plan"], state["item"]
    following = plan["item"]
    colour = coach.colour_of(following["target"]) if following["target"] else ""
    if colour != following.get("colour", ""):
        _coloured(following, colour)
        plan["question"] = _question(following, dict(state, phrases=plan["phrases"]), rng)
    state["used"] = (state["used"] + [item["line"]])[-RECENT_LINES * 2:]
    state["count"] += 1
    state.update(phrases=plan["phrases"], since_new=plan["since_new"], again=plan["again"] + state["late"], late=[])
    _ask(state, plan["item"], plan["question"], now, rng)
    return state["question"]


def _mark(state, right, now):
    item = state["item"]
    how = {answers.MEAN: coach.HEARD, answers.SAY_AFTER: green.ECHO}.get(item["kind"], coach.SAID)
    guessed = right and item.get("guessing")
    if guessed:
        how = green.GUESS if item["kind"] == answers.MEAN else green.ECHO
    words = item["words"] if right and not guessed else [word for word in item["words"] if word["word"] == item["target"]] or item["words"][:1]
    if not (item["tries"] and right):
        for word in words:
            coach.mark(word["word"], right, word["reading"], word["meaning"], how, now)
        if item.get("new") and item["target"] and item["target"] not in state["new"]:
            state["new"].append(item["target"])
        if item["target"]:
            item["colour"] = coach.colour_of(item["target"])


def _comes_back(state):
    state["late"].append({"item": dict(state["item"], new=False), "at": state["count"] + COME_BACK})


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
        "ahead": [state["plan"]["right"], state["plan"]["question"]] if state.get("plan") else [],
        "filler": lines.FILLER[state["persona"]][state["count"] % len(lines.FILLER[state["persona"]])],
    }


def _result(state, said, verdict=""):
    said = [part for part in said if part]
    return {"reply": " ".join(said), "say": said, "verdict": verdict, "coach": public(state) if state["status"] != "ended" else None,
            "persona": state["persona"]}


def _stale(state):
    """What a line for a question that is no longer open gets: the one that is, or the end of practice."""
    if state is None:
        return {"reply": "", "say": [], "verdict": "ended", "coach": None, "persona": personas.DIABLO}
    return _result(state, [state["question"]] if state["status"] == ASKING else [], "stale")


def answered(client_id):
    """What practice already answered to this line, for one that is sent again."""
    return db.coach_answered(str(client_id)) if client_id is not None else None


def _open():
    row = db.coach_session()
    return (row["id"], row["state"]) if row else (None, None)


def voiced(text, now=None):
    """text for a voice, calm where it is what practice said: a phone or a watch sends a reply back as
    its plain words, alone or after the reply of the main conversation."""
    now = _now(now)
    past = db.coach_sessions(1)
    if not past or now - (past[0]["ended"] or now) > OPEN_S:
        return text
    heard = sentences.key(text)
    for row in reversed(db.coach_lines(past[0]["id"], RECENT_LINES)):
        said = row["text"] if row["role"] == "assistant" else ""
        if not said or not heard:
            continue
        if f" {heard} " in f" {sentences.key(said)} ":
            return lines.calmly(text)
        if text.endswith(said):
            return cues.join([text[:-len(said)].strip(), lines.calmly(said)])
    return text


def _keep(session, state, said, verdict, now, text=None, source="", client_id=None, result=None):
    if text:
        db.coach_add_line(session, "user", text, {"source": source, "verdict": verdict, "item": state["item"]["id"]}, now, client_id)
    reply = " ".join(part for part in said if part)
    if reply or client_id is not None:
        db.coach_add_line(session, "assistant", reply, {"result": result or {}, "persona": state["persona"]}, now, client_id)
    db.coach_save(session, state["persona"], state)
    events.publish({"kind": KIND, "state": state["status"]})


def start(persona=None, now=None, rng=random, greet=True):
    """Opens a session and gives its first question, or the open question when one is running."""
    now = _now(now)
    with _lock:
        session, state = _open()
        if state is not None:
            return resume(persona, now, rng)
        persona = personas.valid(persona) or personas.DIABLO
        state = {"persona": persona, "status": ASKING, "item": None, "asked_at": now, "silences": 0, "count": 0, "since_new": 0,
                 "right": 0, "missed": 0, "new": [], "used": [], "again": [], "late": [], "phrases": [], "started": now}
        first = choose(state, now, rng)
        _ask(state, first, _question(first, state, rng), now, rng)
        session = db.coach_open(persona, state, now)
        if not coach.coaching():
            settings.set_setting("japanese.coach", "on")
        said = [lines.vary(lines.START, state["phrases"], rng, persona=persona) if greet else "", state["question"]]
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
            said = [lines.vary(lines.RESUME, state["phrases"], rng), _again(state, rng)]
        state.update(status=ASKING, asked_at=now, silences=0, aside=later)
        _plan(state, now, rng)
        result = _result(state, said, "resume")
        _keep(session, state, said, "resume", now, result=result)
        return result


def score(state):
    right, missed = state["right"], state["missed"]
    if not right + missed:
        return ""
    return f"{right} right and {missed} missed" if missed else f"All {right} right" if right > 1 else "1 right"


def stop(now=None, rng=random, say=True, source="fleet", client_id=None):
    """Ends the session, turns the switch off, and leaves one line in the main conversation."""
    now = _now(now)
    with _lock:
        session, state = _open()
        if coach.coaching():
            settings.set_setting("japanese.coach", "off")
        if state is None:
            return None
        count = score(state)
        said = [lines.vary(lines.END, [], rng, persona=state["persona"], score=count) if count
                else lines.vary(lines.STOPPED, [], rng, persona=state["persona"])] if say else []
        state["status"] = "ended"
        result = _result(state, said, answers.STOP)
        if said:
            db.coach_add_line(session, "assistant", said[0], {"persona": state["persona"], "result": result}, now, client_id)
        db.coach_save(session, state["persona"], state, ended=now)
    if count:
        minutes = max(1, round((min(now, state["asked_at"] + 60) - state["started"]) / 60))
        new = f" New: {', '.join(state['new'][:8])}." if state["new"] else ""
        db.add_message(source, "assistant", f"Japanese practice, {minutes} min. {count}.{new}",
                       {"section": "diablo", "backend": KIND, "kind": KIND, "persona": state["persona"], "coach": session})
    events.publish({"kind": KIND, "state": "ended"})
    return result


def silence(item_id, now=None, rng=random, spoke=False):
    """He said nothing to the question: it is asked once more, then the session waits for him. spoke says
    he did, but no words came out of it: he is told so, and the question is asked again."""
    now = _now(now)
    with _lock:
        session, state = _open()
        if state is None or state["item"]["id"] != item_id or state["status"] != ASKING:
            return _stale(state)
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
            said = [_line(lines.STILL, state["item"], state, rng)]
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
    if answers.SCRIPT.search(text) or answers.guesswork(text):
        return False
    found = route.features(text)
    ordered = found["request"] and (found["actions"] or found["home"])
    asked = found["question"] and any(found[key] for key in ("info", "mail", "dev", "home", "reminder", "research"))
    if found["words"] < ORDER_WORDS or not (ordered or asked):
        return False
    mine = set(answers.plain(text).split())
    return not any(len(word) > 3 and word in mine for answer in item["accept"] for word in answers.plain(answer).split())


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


def expected(now=None):
    """(the Japanese the open question asks him to say, its English) for speech to text to listen for,
    or ((), "")."""
    now = _now(now)
    _, state = _open()
    if state is None or not state.get("item") or state["status"] != ASKING or state.get("aside") or now - state["asked_at"] > OPEN_S:
        return (), ""
    item = state["item"]
    return (tuple(item["accept"]), item["meaning"]) if item["kind"] in answers.SPEAKING else ((), "")


def aside():
    """The main brain takes a turn: until the question is asked again, a line no one marked as an answer
    to it is not one."""
    with _lock:
        session, state = _open()
        if state is not None and not state.get("aside"):
            state["aside"] = True
            db.coach_save(session, state["persona"], state)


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
    """What Haiku gets. settled says his answer was right already, and text is only what he asks besides."""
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
    """Haiku's reading of his line as {kind, right, say}, or None when it did not come. A call that fails
    at once is made once more, inside the same JUDGE_S."""
    prompt, until = judge_prompt(item, text, tries, settled), time.monotonic() + JUDGE_S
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


def _reading(item, text):
    return item["id"], item["tries"], answers.plain(text, fold=False) or text


def peek(item_id, text, ask=None):
    """The ears' first read of a line no matcher can settle, sent while they still wait to hear whether
    he goes on: Haiku starts on it now, and take() picks the answer up. True when it has started."""
    _, state = _open()
    if state is None or state["item"]["id"] != item_id:
        return False
    item, bare = state["item"], _unnamed(hearing.fix(text))[0]
    verdict, left = answers.judge(bare, item)
    settled = verdict != answers.UNSURE
    words = answers.aside(verdict, bare, item) if settled else left or bare
    if not words or _unnamed(text)[1] or _elsewhere(words) if settled else _unnamed(text)[1] or an_order(bare, item):
        return False
    key = _reading(item, words)
    if key not in _early:
        _early.clear()
        _early[key] = asyncio.get_running_loop().create_task(decide(item, words, item["tries"], ask, settled))
    return True


def _steers(item, say):
    """Whether a reply to a meaning question sends him back to saying the Japanese."""
    return item["kind"] == answers.MEAN and not _YOU_SAY.match(say) and bool(_SAY_IT.search(say))


def _elsewhere(question):
    """Whether what he asks after an answer is for someone else: an end to practice, or the main brain."""
    return answers.control(question) == answers.STOP or an_order(question, {"accept": []})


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
    item["tries"] += 1
    hint = "" if item.get("hinted") else _hint(item, state, rng)
    item["hinted"] = True
    return [_line(lines.TRY_AGAIN, item, state, rng), hint, aside, _again(state, rng)]


def _reveal(state, now, rng, aside="", missed=True, guessed=False):
    """The answer, and on to the next question. missed is False when nothing he said was a wrong answer,
    so the word is not marked as one he does not know. guessed says this comes on a wrong guess."""
    item = state["item"]
    if missed and not item["tries"]:
        _mark(state, False, now)
    state["missed"] += bool(missed or item["tries"])
    _comes_back(state)
    choices = lines.NOT_QUITE if guessed else lines.REVEAL if item["kind"] == answers.MEAN else lines.REVEAL_SAID
    return [_line(choices, item, state, rng, line=item["answer"] or item["line"]), aside, _onwards(state, now, rng)]


def settle(state, verdict, now, rng, aside=""):
    """What to say for a verdict reached here or by Haiku; moves the session along. aside is the answer
    to a question he put himself. There is always something to say."""
    item = state["item"]
    state.update(status=ASKING, silences=0, asked_at=now)
    if verdict == answers.RIGHT:
        _mark(state, True, now)
        state["right"] += 1
        if item["tries"] or item.get("guessing"):
            _comes_back(state)
        right = state["plan"]["right"]
        return [right, aside, _onwards(state, now, rng)]
    if verdict == answers.CLOSE:
        return [_line(lines.CLOSE, item, state, rng, line=item["answer"] or item["line"]), aside, _onwards(state, now, rng)]
    if verdict == "explain":
        return [aside, _again(state, rng)]
    if verdict == answers.REPEAT:
        return [_line(lines.REPEATED, item, state, rng)]
    if verdict == answers.GIVE_UP and item["kind"] in lines.GUESS and not (item.get("guessing") or item["tries"]):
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
        return [_line(lines.MISHEARD, item, state, rng), _again(state, rng)]
    if verdict == "thinking":
        return [_line(lines.WAIT, item, state, rng), _again(state, rng)]
    return [_line(lines.WAIT, item, state, rng)]


async def take(text, source="voice", client_id=None, now=None, rng=random, ask=None, named=False, item_id=""):
    """His line while a question is open: what practice answers, or None when the line is not practice
    and belongs to the main brain. item_id is the question he was answering, when the client knows it: a
    late answer to another is dropped."""
    earlier = answered(client_id)
    if earlier:
        return None if earlier.get("passed") else earlier
    stamp = _now(now)
    session, state = _open()
    bare, called = _unnamed(text)
    if item_id and (state is None or state["item"]["id"] != item_id):
        if state is not None and answers.control(bare) == answers.STOP:
            return await asyncio.to_thread(_stopped, bare, source, client_id, stamp, rng)
        return None if called or an_order(bare, {"accept": []}) else _stale(state)
    if state is None or not state.get("item"):
        return None
    item = state["item"]
    verdict, left = answers.judge(hearing.fix(bare) if source == "voice" else bare, item)
    asks, aside = answers.aside(verdict, bare, item), ""
    if verdict == answers.UNSURE:
        if called or named or an_order(bare, item):
            return None
        found = await _decided(item, left or bare, ask)
        short = answers.guesswork(bare)
        if found is None:
            verdict = "misheard"
        elif short and (found["kind"] in ("other", "thinking") or found["kind"] == "explain" and not answers.about(bare)):
            verdict = "wrong"
        elif found["kind"] == "other":
            return None
        elif found["kind"] == "answer":
            verdict, aside = (answers.RIGHT if found["right"] else "wrong"), found["say"] if "?" in bare or answers.asked(bare)[1] else ""
        elif found["kind"] == "repeat":
            verdict = answers.ECHO if item["kind"] == answers.MEAN else "misheard"
        elif found["kind"] == "explain":
            verdict, aside = "explain", found["say"]
            if not aside:
                return None
            if _steers(item, aside):
                aside = ""
        else:
            verdict = {"lost": answers.GIVE_UP, "tell": answers.TELL, "hint": answers.HINT}.get(found["kind"], "thinking")
    elif asks:
        found = None if _elsewhere(asks) else await _decided(item, asks, ask, settled=True)
        if _elsewhere(asks) or found and found["kind"] == "other":
            # His answer counts, and what he asked is for the main brain, or ends practice.
            ends = answers.control(asks) == answers.STOP
            await asyncio.to_thread(_taken, session, item["id"], bare, source, None if ends else client_id, verdict, "", stamp, rng, True)
            if not ends:
                return None
            return await asyncio.to_thread(_stopped, asks, source, client_id, stamp, rng)
        aside = found and found["say"] or lines.vary(lines.NO_ANSWER, state["phrases"], rng)
    if verdict == answers.STOP:
        return await asyncio.to_thread(_stopped, bare, source, client_id, stamp, rng)
    if verdict == answers.GIVE_UP and answers.tells(bare):
        verdict = answers.TELL
    return await asyncio.to_thread(_taken, session, item["id"], bare, source, client_id, verdict, aside, stamp, rng)


def _stopped(text, source, client_id, now, rng):
    with _lock:
        earlier = answered(client_id)
        if earlier:
            return earlier
        session, _ = _open()
        if session is not None:
            db.coach_add_line(session, "user", text, {"source": source, "verdict": answers.STOP}, now, client_id)
        return stop(now, rng, source=source, client_id=client_id) or _stale(None)


def _taken(session, item_id, text, source, client_id, verdict, aside, now, rng, passed=False):
    """Settles his line. passed says the rest of it goes elsewhere, so nothing is said here; a line sent
    again goes there again."""
    with _lock:
        earlier = answered(client_id)
        if earlier:
            return earlier
        current, state = _open()
        if current != session or state["item"]["id"] != item_id:
            return _stale(state)
        item = state["item"]
        if verdict == answers.RIGHT and item.get("if_known") and answers.doubted(text, item["accept"]):
            item["guessing"] = True
        said = settle(state, verdict, now, rng, aside)
        if passed:
            said = []
        result = dict(_result(state, said, verdict), **({"passed": True} if passed else {}))
        if state["item"]["id"] != item_id:
            state["was"] = result["was"] = {
                "id": item["id"], "line": item["answer"] or item["line"], "meaning": item["meaning"], "right": verdict == answers.RIGHT,
                "colour": item.get("colour", ""), "pitch": pitch.of(item["line"], item["reading"]) if item["kind"] == answers.SAY else None}
        _keep(session, state, said, verdict, now, text, source, client_id, result)
        return result


def _told(rows, item):
    """The lines of the session for a screen, [(row, text)]. What was said about the open line in an earlier
    round would answer it now, so that is left out: its question, his answers and what came back on them."""
    asked, out = {}, []
    for row in rows:
        meta, text = row["meta"] or {}, row["text"]
        if row["role"] == "user":
            mine = meta.get("item")
            if mine != item["id"] and asked.get(mine) == item["line"]:
                continue
        else:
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
    if state is None:
        past = db.coach_sessions(1)
        return {"on": coach.coaching(), "session": None, "last": _past(past[0]) if past else None}
    item = state["item"]
    hidden = item["kind"] == answers.SAY
    shown = {"id": item["id"], "kind": item["kind"], "question": state["question"], "asked_at": state["asked_at"],
             "line": "" if hidden else item["line"], "reading": "" if hidden else item["reading"],
             "meaning": item["meaning"] if hidden else "", "colour": shown_colour(item), "word": _word(item), "pitch": _pitch(item)}
    return {"on": True, "last": None, "session": {
        "id": session, "persona": state["persona"], "status": state["status"], "started": state["started"],
        "right": state["right"], "missed": state["missed"], "item": shown, "was": state.get("was"),
        "lines": [{"id": row["id"], "ts": row["ts"], "role": row["role"], "text": text,
                   "verdict": (row["meta"] or {}).get("verdict", ""), "client_id": row["client_id"]} for row, text in _told(db.coach_lines(session, 60), item)],
    }}


def _past(row):
    state = row["state"]
    return {"id": row["id"], "started": row["started"], "ended": row["ended"], "persona": row["persona"],
            "right": state.get("right", 0), "missed": state.get("missed", 0), "new": state.get("new", [])}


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
        stop(now, say=False)
        return True
    return False


async def run():
    while True:
        try:
            await asyncio.to_thread(tidy)
        except Exception:
            logger.exception("the practice sweep failed")
        await asyncio.sleep(TICK_S)


def written(raw, have):
    """The usable practice lines in what Haiku wrote: Japanese script, a kana reading, an English meaning."""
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


async def fill(ask=None, now=None):
    """Has Haiku write more lines when few new ones are left within his reach."""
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
    await asyncio.to_thread(db.coach_bank_add, items, _now(now))
    return len(items)


def fill_soon():
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _filling["task"] is None or _filling["task"].done():
        async def job():
            try:
                await fill()
            except Exception as error:
                logger.warning("no new practice lines: %s", str(error)[:200])

        _filling["task"] = loop.create_task(job())
