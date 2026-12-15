"""Spoken commands for the workout card on the desk, read with no model.

"Diablo, start the timer", "pause", "resume", "stop", "start the countdown" and "snooze this
for five minutes", "remove this exercise" and "undo" while pushup's card is up. The desk ears (voice/ears.py) and the hub's direct
route (hub/server.py) both read a line with command() and say what the card did with spoken().
The card side, its control file and its answers, is pushup/cardctl.py.
"""

import re

COMMANDS = ("start", "countdown", "pause", "resume", "stop", "snooze", "remove", "undo")
SNOOZE_DEFAULT = 5
SNOOZE_MAX = 120
MAX_WORDS = 12

NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "forty five": 45, "fifty": 50, "sixty": 60, "a couple": 2, "a couple of": 2, "a few": 3,
}

LEAD = re.compile(
    r"^(?:(?:hey|ok|okay|oi|yo|right|alright|so|and|now|diablo|milim)\W+)*"
    r"(?:(?:can|could|would|will) you\s+|(?:can|could|may) i\s+|please\s+|let'?s\s+|let me\s+|go ahead and\s+|just\s+)*",
    re.I)
TAIL = re.compile(r"(?:\W+(?:please|(?<!not )now|then|diablo|milim|thanks|thank you|for me|right now|already))+\W*$", re.I)
THING = r"(?:the |my |this |that )?(?:timer|hold|stretch|clock|exercise|workout|set|card|countdown|it|this|that)"
START = re.compile(rf"^(?:start|begin|go|start {THING}|begin {THING}|start (?:the )?(?:hold|stretch|timer) now|i'?m ready|ready|i'?m in position|go go go)$", re.I)
COUNTDOWN = re.compile(r"^(?:(?:start|begin|do|give me) (?:the |a )?(?:count ?down|countdown|get ready|lead in)|count ?down|count me in|"
                       r"give me (?:ten|10|a few) seconds(?: to get (?:in|into) position)?)$", re.I)
PAUSE = re.compile(rf"^(?:pause|pause {THING}|hold on|hold it|wait|wait a (?:sec|second|moment)|stop the clock)$", re.I)
RESUME = re.compile(rf"^(?:resume|resume {THING}|unpause|unpause {THING}|continue|carry on|keep going|go again|start again|back on|"
                    rf"restart {THING}|start {THING} again)$", re.I)
STOP = re.compile(rf"^(?:stop|stop {THING}|end {THING}|end it|finish|finish {THING}|done|i'?m done|log it|"
                  rf"(?:i'?m )?finished)$", re.I)
AMOUNT = r"(?:\d+|half an hour|an hour|one hour|" + "|".join(sorted((k for k in NUMBERS), key=len, reverse=True)) + r")"
SNOOZE = re.compile(rf"^(?:snooze|snooze {THING}|put {THING} off|(?:remind me|come back|bring {THING} back|ask me) (?:later|again)|"
                    rf"not now)(?:\W+(?:for|in|by)?\W*(?P<n>{AMOUNT})(?:\s*(?:min|mins|minute|minutes|m))?)?$", re.I)
MOVE = r"(?:(?:the|this|that) (?:exercise|move|stretch|one)|this|that|it)"
THIS = r"(?:this|(?:the|this|that) (?:exercise|move|stretch|one))"
LIST = r"(?:the |my )?(?:daily |exercise |workout )?(?:list|rotation|workouts?|exercises)"
REMOVE = re.compile(rf"^(?:(?:remove|delete|drop|cut|get rid of) {THIS}|"
                    rf"(?:remove|delete|drop|cut|take|get|kick|throw) {THIS} (?:off|from|out of) {LIST}|"
                    rf"(?:stop giving me|never give me|never show me|don'?t give me|don'?t show me|stop showing me) {MOVE}(?: again| any ?more)?|"
                    rf"i (?:don'?t|never) want (?:to do |to see )?{MOVE} (?:again|any ?more))$", re.I)
UNDO = re.compile(rf"^(?:undo|undo (?:that|it|this)|(?:put|add) {MOVE} back(?: (?:on|in|to|into) {LIST})?)$", re.I)
HOUR = re.compile(r"^(?:an|one) hour$|^half an hour$", re.I)


def clean(text):
    words = " ".join(str(text or "").replace("’", "'").split())
    words = re.sub(r"[.!?,;:]+$", "", words).strip()
    for _ in range(3):
        before = words
        words = LEAD.sub("", words)
        words = TAIL.sub("", words).strip()
        if words == before:
            break
    return re.sub(r"[.!?,;:]+$", "", words).strip()


def minutes_of(raw):
    raw = " ".join(str(raw or "").lower().split())
    if not raw:
        return SNOOZE_DEFAULT
    if HOUR.match(raw):
        return 30 if raw.startswith("half") else 60
    if raw.isdigit():
        n = int(raw)
    else:
        n = NUMBERS.get(raw)
        if n is None:
            return None
    return max(1, min(SNOOZE_MAX, n))


def command(text):
    """(command, minutes) for a line that is a card command, else None. minutes is only for snooze."""
    words = clean(text)
    if not words or len(words.split()) > MAX_WORDS:
        return None
    if COUNTDOWN.match(words):
        return "countdown", None
    if RESUME.match(words):
        return "resume", None
    if START.match(words):
        return "start", None
    if PAUSE.match(words):
        return "pause", None
    if STOP.match(words):
        return "stop", None
    if REMOVE.match(words):
        return "remove", None
    if UNDO.match(words):
        return "undo", None
    found = SNOOZE.match(words)
    if found:
        minutes = minutes_of(found.group("n"))
        return ("snooze", minutes) if minutes is not None else None
    return None


SAY = {
    "started": "Timer started. Hold steady.",
    "countdown": "Take your position. {n} seconds.",
    "paused": "Timer paused.",
    "resumed": "Resumed. Carry on.",
    "stopped": "Stopped. {n} seconds logged.",
    "cancelled": "Countdown cancelled.",
    "snoozed": "Snoozed. Back in {m} minutes.",
    "snoozed_until": "Snoozed. Back at {back_at}.",
    "next_set": "Very well. Next set.",
    "session_ended": "Session ended.",
    "no_timer": "No timer on this card.",
    "already": "It is already running.",
    "not_paused": "Nothing is paused.",
    "nothing_running": "Nothing is running.",
    "no_card": "No workout card is open.",
    "unreachable": "I cannot reach the desktop.",
    "ending": "That set is already done.",
    "back": "Bringing it back.",
    "let_go": "Let go. No skip.",
    "removed": "I have removed {name} from your list.",
    "undone": "I have restored {name} to your list.",
    "last_one": "That is your only exercise left. It stays.",
    "nothing_undo": "There is nothing to undo.",
    "no_move": "This card has no exercise to remove.",
}


def spoken(answer):
    """What Diablo says for the card's answer: {"said": code, "n": seconds, "m": minutes,
    "back_at": the time a snoozed card waits for, "name": the move}."""
    answer = answer or {}
    said = str(answer.get("said") or "")
    line = SAY.get("snoozed_until" if said == "snoozed" and answer.get("back_at") else said, SAY["no_card"])
    return line.format(n=int(answer.get("n") or 0), m=int(answer.get("m") or SNOOZE_DEFAULT),
                       back_at=str(answer.get("back_at") or ""), name=str(answer.get("name") or "it"))
