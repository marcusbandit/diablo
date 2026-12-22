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


def clean_host(host):
    """A box name as the tailnet knows it: lower case, short name, nothing but name characters."""
    return re.sub(r"[^\w-]", "", str(host or "").strip().lower().split(".")[0])[:40]


def spoken(origin):
    """Whether he said the line, at a desk or in a voice note."""
    origin = str(origin or "")
    return "spoken aloud" in origin or "voice note" in origin


def desk_spoken(origin):
    """Said aloud into the desk microphone, which guests can speak into. A voice note comes from his
    own phone, so guest mode does not hold it."""
    return "spoken aloud" in str(origin or "")
