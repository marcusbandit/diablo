"""What Diablo shows on screen: cards for the orb (presence/, a Quickshell instance) to draw.

The orb reads ~/.local/state/diablo/presence.json and his state from ears.json; this module
writes the cards. A card is {id, kind, title, big, lines, at, ttl}: a short title, one big
figure, and a few lines, gone after ttl seconds or a click. A reply card also carries `persona`,
who says it, and its title is that persona's name, and `visuals`, the pictures and objects its turn shows
(voice/visuals.py).
"""

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from hub import personas

from . import platform

STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "diablo"
FILE = STATE_DIR / "presence.json"
KEEP = 3
TTL_S = 10.0
_lock = threading.Lock()


def _body():
    try:
        body = json.loads(FILE.read_text())
    except (OSError, ValueError):
        return {}
    return body if isinstance(body, dict) else {}


def _read():
    cards = _body().get("cards") or []
    now = time.time()
    return [c for c in cards if isinstance(c, dict) and now < float(c.get("at") or 0) + float(c.get("ttl") or TTL_S)]


def _file_lock():
    """presence/busy.py writes this file too; both take presence.lock around a write."""
    import fcntl

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    handle = open(STATE_DIR / "presence.lock", "a")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def _write(cards, **more):
    """Nothing is kept while no overlay draws them."""
    if not platform.standing().overlay.draws():
        return
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({**_body(), **more, "cards": cards}))
        tmp.replace(FILE)
    except OSError:
        pass


_SPOKEN_KEYS = ("said", "voiced", "spoken", "until")
PINNED = ("reminder",)


def kept(cards):
    """The newest KEEP cards, and every pinned one (a due reminder from the hub, presence/busy.py) besides."""
    pinned = [c for c in cards if c.get("kind") in PINNED]
    rest = [c for c in cards if c.get("kind") not in PINNED][-KEEP:]
    keep = {id(c) for c in pinned + rest}
    return [c for c in cards if id(c) in keep]


def show(title="", big="", lines=(), kind="text", ttl=TTL_S, video=None, card_id=None, voiced=False, persona=None,
         message=None, turn=None):
    """Puts a card beside the orb. Returns its id. With `video` (a file path) the card plays
    it once and offers copy, save and open. With card_id of a card still up, that card grows
    in place instead of a new one joining it, unless `persona` says someone else is speaking now:
    then the new words get a card of their own. A `voiced` card is about to be spoken: it shows
    nothing until his first line is heard, then each line as he says it (voice/captions.py).
    `message` is the id of the chat message being read aloud: the chat it is read from follows the
    card, and the orb leaves it out. `turn` is the client id of the line it answers: what that turn
    shows beside its words (attach) goes on the card, whichever comes first."""
    card = {"id": card_id or uuid.uuid4().hex[:10], "kind": kind, "title": str(title or "")[:60], "big": str(big or "")[:24],
            "lines": [str(line) for line in lines if str(line).strip()][:6], "at": time.time(), "ttl": float(ttl)}
    if video:
        card["video"] = str(video)
    if voiced:
        card["voiced"] = True
    if persona:
        card["persona"] = persona
    if message:
        card["message"] = str(message)
    if turn:
        card["turn"] = str(turn)
    with _lock, _file_lock():
        if turn and _turns.get(str(turn)):
            card["visuals"] = _turns[str(turn)]
            card["ttl"] = max(card["ttl"], VISUAL_TTL_S)
        cards = _read()
        at = next((i for i, c in enumerate(cards) if c.get("id") == card["id"]), None)
        if at is not None and (cards[at].get("persona") or None) != (persona or None):
            card["id"], at = uuid.uuid4().hex[:10], None
        if at is None:
            if card.get("visuals"):
                for other in cards:
                    if other.get("turn") == card["turn"]:
                        other.pop("visuals", None)
            cards = kept(cards + [card])
        else:
            old = cards[at]
            card.update({k: old[k] for k in _SPOKEN_KEYS if k in old})
            card.update({k: old[k] for k in ("visuals", "turn") if k in old and k not in card})
            began = float(old.get("at") or card["at"])
            ends = max(began + float(old.get("ttl") or 0), card["at"] + card["ttl"])
            card["at"], card["ttl"] = began, round(ends - began, 3)
            cards[at] = card
        _write(cards)
        if voiced and card["id"] != _voiced["taken"]:
            _voiced.update(id=card["id"], at=time.time())
    return card["id"]


_voiced = {"id": None, "at": 0.0, "taken": None}
VISUAL_TTL_S = 20.0
TURNS_KEPT = 20
_turns = {}


def attach(turn, visuals, now=None):
    """What a turn shows beside its words (voice/visuals.py ready()), on its newest reply card: the card up for
    that turn gets them now, one put up later takes them over as it comes. A card with pictures stays at least
    VISUAL_TTL_S from now. True when a card on screen took them."""
    if not turn or not visuals:
        return False
    now = time.time() if now is None else now
    with _lock, _file_lock():
        _turns[str(turn)] = list(visuals)
        while len(_turns) > TURNS_KEPT:
            _turns.pop(next(iter(_turns)))
        cards = _read()
        card = next((c for c in reversed(cards) if c.get("turn") == str(turn)), None)
        if card is None:
            return False
        card["visuals"] = list(visuals)
        _hold_until(card, now + VISUAL_TTL_S)
        _write(cards)
    return True


def _words(text):
    return [w for w in (re.sub(r"[^\w]", "", t.lower()) for t in str(text or "").split()) if w]


def _belongs(card, text):
    """Whether a spoken line is part of the reply on the card: most of its words are."""
    words = _words(text)
    if not words:
        return False
    on_card = set(_words(" ".join(card.get("lines") or [])))
    return sum(1 for w in words if w in on_card) >= 0.7 * len(words)


def holds(card_id, text):
    """Whether the card up with that id holds the spoken line."""
    with _lock, _file_lock():
        shown = next((c for c in _read() if c.get("id") == card_id), None)
    return shown is not None and _belongs(shown, text)


def take_voiced(fresh_s, text=None):
    """The voiced reply card waiting for his voice, taken once, or None when there is none put
    up in the last fresh_s seconds. With `text`, only a card whose reply holds that line: anything
    else he says meanwhile (a reminder, a training line) never lands on it. A card once taken
    never waits again, so a reply that grows while he says it is not handed to the next thing
    he says."""
    with _lock:
        card, at = _voiced["id"], _voiced["at"]
        if card is None or time.time() - at >= fresh_s:
            _voiced.update(id=None, at=0.0)
            return None
        if text is not None:
            with _file_lock():
                shown = next((c for c in _read() if c.get("id") == card), None)
            if shown is None or not _belongs(shown, text):
                return None
        _voiced.update(id=None, at=0.0, taken=card)
    return card


def _change(card_id, change):
    with _lock, _file_lock():
        cards = _read()
        for card in cards:
            if card.get("id") == card_id:
                change(card)
                _write(cards)
                return True
    return False


def _hold_until(card, until):
    card["ttl"] = round(max(float(card.get("ttl") or TTL_S), until - float(card.get("at") or until)), 3)


def add_said(card_id, said, linger=8.0, voice=None):
    """Lines of the card heard aloud, each {text, at, words, cues?}: the card stays up until a little
    after the last of them. voice is who said them, {engine, model, dropped}."""
    def change(card):
        if voice:
            card["voice"] = dict(voice, dropped=bool(voice.get("dropped") or (card.get("voice") or {}).get("dropped")))
        card["said"] = (card.get("said") or []) + said
        card["voiced"] = True
        card["spoken"] = "speaking"
        last = said[-1]
        words = last.get("words") or [[0, 0]]
        _hold_until(card, float(last["at"]) + float(words[-1][1]) + linger)
    return _change(card_id, change)


HELD_S = 3600.0


def hold_said(card_id, at):
    """His voice went quiet at `at` in the middle of the card's reply and may go on: no word is marked, and the
    lines after that wait."""
    def change(card):
        card["until"] = round(at, 3)
        for line in card.get("said") or []:
            if float(line.get("at") or 0) > at:
                line["at"] = round(float(line["at"]) + HELD_S, 3)
        _hold_until(card, at + VISUAL_TTL_S)
    return _change(card_id, change)


def move_said(card_id, first, starts, linger=8.0):
    """His voice goes on: the lines from `first` on start at these times now."""
    def change(card):
        card.pop("until", None)
        said = card.get("said") or []
        for line, at in zip(said[first:], starts):
            line["at"] = at
        if said:
            words = said[-1].get("words") or [[0, 0]]
            _hold_until(card, float(said[-1]["at"]) + float(words[-1][1]) + linger)
    return _change(card_id, change)


def retime_said(card_id, first, moved, linger=8.0):
    """More is known of when the words of the lines from `first` on are said: their starts and word times, the
    rest of each line as it was."""
    def change(card):
        said = card.get("said") or []
        for line, new in zip(said[first:], moved):
            line.update({key: new[key] for key in ("at", "words", "parts") if key in new})
        if said:
            words = said[-1].get("words") or [[0, 0]]
            _hold_until(card, float(said[-1]["at"]) + float(words[-1][1]) + linger)
    return _change(card_id, change)


def end_said(card_id, spoke=True, linger=8.0, now=None):
    """He is done with the card's reply, heard to the end or cut: lines a cut kept him from
    starting go, and the card stops following his voice at `now`. One that never got a line
    (nothing could be heard) shows its whole text instead."""
    now = time.time() if now is None else now

    def change(card):
        card["said"] = [line for line in card.get("said") or [] if float(line.get("at") or 0) <= now]
        card["spoken"] = "done" if spoke and card["said"] else "unspoken"
        card["until"] = round(now, 3)
        if card["spoken"] == "unspoken":
            card["voiced"] = False
        _hold_until(card, now + linger)
    return _change(card_id, change)


def clear(kind="reply", persona=None):
    """Takes his cards of one kind off the screen at once, or only that persona's: they were sent away."""
    with _lock, _file_lock():
        more = {}
        if kind == "reply":
            away = dict(_body().get("away") or {})
            away.update({who: time.time() for who in ([persona] if persona else personas.PERSONAS)})
            more["away"] = away
        _write([c for c in _read() if c.get("kind") != kind
                or persona is not None and (personas.valid(c.get("persona")) or personas.DIABLO) != persona], **more)


PRACTICE_TTL_S = 600.0
PRACTICE_TITLE = "Japanese"
# What the hub may send with the question beyond what the card always shows (#825): how each question of the session
# went, how many it has, and the language practised. The card asks the hub itself for any that are missing.
_PASSED = ("results", "size", "language")


def cut_words(line):
    """A line as the words it is said in, each with the spaces after it, so the card's big line breaks only between
    them: Japanese is cut by the reader (voice/morae.py, cut), any other text at its spaces. Joined they are the line;
    [] when the line cannot be cut, and then it wraps as before."""
    line = str(line or "")
    if not line.strip():
        return []
    try:
        from voice import morae

        found = [written for written, _ in morae.cut(line)]
    except Exception:
        return []
    out, at = [], 0
    for written in found:
        start = line.find(written, at)
        if start < 0:
            return []
        if out:
            out[-1] += line[at:start]
            out.append(written)
        else:
            out.append(line[:start] + written)
        at = start + len(written)
    if out:
        out[-1] += line[at:]
    return out if "".join(out) == line else []


def show_practice(item, was=None, persona=None):
    """The one card of a language practice session (voice/practice.py): the question that is open with what he last said
    to it, and the line he answered before it with his words, how it went, and its reading and meaning. It stays in place
    from question to question and goes when practice waits or ends, when item is None. The big line comes with the
    words it is cut into (`parts`), and the card is titled with the language when the hub names it."""
    if not item:
        clear("practice")
        return
    say, question = item.get("kind") == "say", str(item.get("question") or "")
    if say and item.get("line") and item["line"] in question:
        question = ""
    ask = "" if say else str(item.get("line") or "")
    parts = cut_words(ask) if ask else []
    language = item.get("language") if isinstance(item.get("language"), dict) else None
    with _lock, _file_lock():
        cards = _read()
        old = next((c for c in cards if c.get("kind") == "practice"), None)
        shown = {"id": item.get("id", ""), "question": question,
                 "ask": ask, "say": item.get("meaning", "") if say else "",
                 "colour": item.get("colour", ""), "word": "" if say else item.get("word", ""),
                 "pitch": None if say else item.get("pitch"), "right": item.get("right", 0), "missed": item.get("missed", 0),
                 "last": item.get("last"), "tone": item.get("tone"), "was": was or ((old or {}).get("practice") or {}).get("was")}
        if parts:
            shown["parts"] = parts
        shown.update({key: item[key] for key in _PASSED if item.get(key) is not None})
        if language is None:
            shown.pop("language", None)
        card = {"id": old["id"] if old else uuid.uuid4().hex[:10], "kind": "practice",
                "title": str((language or {}).get("name") or PRACTICE_TITLE), "big": "", "lines": [],
                "at": time.time(), "ttl": PRACTICE_TTL_S, "persona": persona or item.get("persona"), "practice": shown}
        _write(kept([c for c in cards if c.get("kind") not in ("practice", "reply")] + [card]))


def show_reply(words, ttl=None, card_id=None, voiced=False, persona=None, message=None, turn=None):
    """What he says, to read as well: a card that stays about as long as it takes to say, headed
    with the name of the persona saying it (Diablo when none is named). With card_id the reply
    already on screen grows instead of a second card appearing, as long as the same persona is
    still speaking. `voiced` when he is about to say it: the card then follows his voice line by
    line (voice/captions.py)."""
    words = " ".join(str(words or "").split())
    if not words:
        return None
    persona = personas.valid(persona) or personas.DIABLO
    seconds = ttl if ttl is not None else max(TTL_S, len(words) / 14 + 6)
    return show(personas.name(persona), "", [words], kind="reply", ttl=seconds, card_id=card_id, voiced=voiced,
                persona=persona, message=message, turn=turn)
