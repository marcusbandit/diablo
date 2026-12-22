"""What he writes and is told in an online meeting, and what is said when one came to nothing."""

from ..dialogue.words import DANISH, ENGLISH

NAMES = ("Diablo", "Diabolo", "Diablos")
SHOWN = "Diablo, AI assistant for {name}"
SERVICES = {"meet": "Google Meet", "zoom": "Zoom", "teams": "Teams", "example": "Example"}
CHAT = {
    DANISH: "Hej, jeg er Diablo, en AI-assistent, og jeg er med på vegne af {name}. Jeg skriver noter ud fra det, der bliver sagt, og gemmer ingen lyd. Sig eller skriv til, hvis du ikke vil have det, så sletter jeg noterne og går. Sig mit navn, hvis jeg skal svare på noget.",
    ENGLISH: "Hi, I'm Diablo, an AI assistant here for {name}. I write notes from what is said and keep no sound. If you don't want that, say or write so, and I'll delete the notes and leave. Say my name when you want an answer from me.",
}
MORE = """
In this meeting
- You sit in an online meeting with several people and take notes. You are only given the floor when somebody says your name, which is Diablo. What was said since you last spoke stands before it, each line with who said it where that is known.
- Answer the one who said your name, in one to three sentences, from what was said here and from what stands below. You may say who said what, and what was agreed.
- [hang up] when somebody tells you to leave the meeting, after one short goodbye. Stay otherwise."""
BRIEF = "You are in the meeting \"{title}\" in place of {name}, who reads your notes afterwards."
MAY_SAY = "This you may tell them when they ask: {may_say}"
NOTHING = "About {name} you may tell them nothing."

WHY_NOT = {
    "refused": "They did not let me in.",
    "nobody": "Nobody let me in for half an hour, so I gave up.",
    "elsewhere": "The link did not lead to a meeting.",
    "sign_in": "It only lets in people who are signed in, and I join as a guest.",
    "captcha": "It wanted proof that I am a person, and I am not one.",
    "removed": "They took me out of it.",
    "link": "That is no link to a meeting I can join.",
    "busy": "I was still in another meeting.",
    "off": "Meetings were turned off.",
    "box_away": "{box}, where I sit in meetings, did not answer. It is probably off.",
    "key": "{box} no longer knows this hub, so meetings have to be set up again.",
    "head": "I had no voice or no head for it, so I did not join.",
    "late": "I was too late for it.",
    "gone": "It is no longer in your calendar at that time.",
    "crashed": "The meeting page broke down.",
    "early": "The meeting was over before anybody else was there.",
}
BROKE = "I lost it at {time}, so I did not hear the rest."
LONGEST = "I left at {time}, since I had been there as long as I may."
CUT = "The hub restarted in the middle of it."
STOPPED = "You called it off before I was in."
UNKEPT = "Somebody did not want it written down, so I deleted my notes and left."
SILENT = "Nobody said anything I could write down."
UNREAD = "I could not sum it up. What was said is on the Meetings page."
KEPT = "The notes are here."

PROBLEMS = {
    "device": "You can only do that on an approved device.",
    "busy": "It is already being set up.",
    "sitting": "Diablo sits in a meeting right now. Set it up again when it is over.",
    "box_away": "{box} does not answer. It is probably off.",
    "unknown_box": "{box} is not one of your computers any more. Pick another one on the Browser page.",
    "no_systemd": "{box} does not run systemd for your user, which this needs.",
    "no_sandbox": "{box} needs bubblewrap. Install it and try again.",
    "no_python": "{box} needs Python 3. Install it and try again.",
    "no_program": "{box} needs Chrome or Chromium. Install one and try again.",
    "no_address": "{box} is not on your tailnet. Install Tailscale and try again.",
    "no_port": "Port 8764 on {box} is taken by something else.",
    "home": "The home folder on {box} has a space or an unusual character in its path, so it cannot run there.",
    "packages": "{box} could not download what it needs. Check its connection and try again.",
    "no_start": "Chrome did not start on {box}.",
    "slow": "Chrome took too long to start on {box}.",
    "failed": "Setting it up on {box} failed.",
}


def said(code, box="", words=PROBLEMS, other="failed"):
    return (words.get(code) or words[other]).format(box=box or "This computer")
