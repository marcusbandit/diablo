"""The ways a line reaches him, in the words its origin carries through the turn bracket, the lock guard and guest mode.

The guards read them from a bare subprocess, so this file imports nothing of the hub."""

import re

KINDS = {
    "desktop": "desktop app",
    "phone": "phone app",
    "web": "web app",
    # The banditshell launcher sends source desktop with client launcher; the phone assistant
    # sends source phone with client assist (docs/api.md, "Where a line came from").
    "launcher": "launcher",
    "assist": "phone assistant",
    "watch": "watch app",
    # The ears speak the reply, so the brain should answer in a few plain spoken sentences.
    # The words are a Whisper transcript, so the brain must read them as heard speech.
    "voice": "spoken aloud at his desk, transcribed by Whisper, the reply is spoken aloud",
}
SPOKEN_ON = "spoken aloud on {host}, transcribed by Whisper, the reply is spoken aloud"
CLIENT_SOURCES = {"launcher": "desktop", "assist": "phone", "watch": "phone"}
WITH_LOCK = " with its screen locked"
PHONE = "phone"
CARRIED = {PHONE: PHONE, "assist": PHONE, "watch": "watch"}


ROOM = "room-"
MAIN = "main"
ELSEWHERE = "this takes a yes of his that is asked for in the main conversation, never in this room. Tell him to ask you there"


def room(conv):
    """Whether a conversation, or a turn beside it, is a room where he writes with several assistants at once."""
    return str(conv or "").startswith(ROOM)


def lasting(conv):
    """The conversation that hears of work which outlives the turn that began it. A room has no session of its own to come back to."""
    return MAIN if room(conv) else conv or MAIN


def apart(conv):
    """Whether what is asked there has nothing to do with what he says in the main conversation: a room, or another chat of the web app."""
    return room(conv) or str(conv or "").startswith("web-")


CHAT_APP = re.compile(r"(?:(telegram)|chat app ([a-z]+))\b", re.I)


def chat_origin(app, voice=False, shared=False):
    """A line from a chat app, as its origin reads: telegram, or chat app and its id. Telegram was there before the others."""
    name = "telegram" if app == "telegram" else f"chat app {app}"
    return name + (" voice note" if voice else "") + (", where other people read along" if shared else "")


def chat_app(origin):
    """The id of the chat app a line came from, or nothing for any other door."""
    found = CHAT_APP.match(str(origin or "").strip())
    return (found.group(1) or found.group(2)).lower() if found else ""


def clean_host(host):
    """A box name as the tailnet knows it: lower case, short name, nothing but name characters."""
    return re.sub(r"[^\w-]", "", str(host or "").strip().lower().split(".")[0])[:40]


def locked_phone(origin):
    """"phone" or "watch" when the line was said to one whose screen was locked, else empty."""
    text = " ".join(str(origin or "").split())
    return next((what for kind, what in CARRIED.items() if re.match(re.escape(KINDS[kind] + WITH_LOCK) + r"\b", text)), "")


def spoken(origin):
    """Whether he said the line, at a desk or in a voice note."""
    origin = str(origin or "")
    return "spoken aloud" in origin or "voice note" in origin


def desk_spoken(origin):
    """Said aloud into the desk microphone, which guests can speak into. A voice note comes from his
    own phone, so guest mode does not hold it."""
    return "spoken aloud" in str(origin or "")
