"""Pre-recorded acknowledgements, cached per voice.

When Diablo hands work up to Raphael he says one of these lines. They never
change, so paying the speech API for them every time is waste: each line is
fetched once per voice and kept on disk. A new voice id on the hub gets its own
folder, so switching voices regenerates the set instead of playing the old one.
"""

import contextlib
import json
import os
import random
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from hub import fishaudio, personas, voices

ROOT = Path.home() / ".local/share/diablo/phrases"

ACKS = [
    "One moment.",
    "I'll be right on that, sir.",
    "Consider it underway.",
    "Leave it with me.",
    "Already moving on it.",
    "Give me a moment, I will look.",
    "At once, sir.",
    "I shall see to it.",
    "On it. I will report back.",
    "A moment, and you shall have it, sir.",
]

# The training cue. One clip, so its length is known before a round starts.
COUNTDOWN = ["Three, two, one."]

# About ten seconds of him for the voice test. Measured at fourteen characters a
# second with the archie voice, so this sits a little over ten.
SAMPLE = [
    "Allow me a moment of your attention. I am Diablo, and this household runs on my word. "
    "The lights, the doors, the machines that hum through the night, all answer to me."
]

# Spoken when a quick skill just worked. No generation, no synthesis, no doubt.
DONE = [
    "Right away, sir.",
    "Consider it done.",
    "It is already so.",
    "Naturally.",
    "Done, before you finished asking.",
    "As you wish.",
    "Of course. It is handled.",
    "Your will, made real.",
    "Done. Was there ever any doubt?",
    "Handled, with pleasure.",
]

# Spoken on the control words. Index matters: listen, deafen, unmute.
CONTROL = ["Listening.", "I will not hear another word.", "My voice returns."]

# A photo or a screenshot just landed in Pictures.
CAMERA = [
    "Captured, and rather flattering.",
    "Taken. It is in your pictures.",
    "One image, kept for posterity.",
]

# The pizza page is open in his browser. He orders, Diablo holds the door.
PIZZA = [
    "The pizza house awaits your order, sir.",
    "Dinner is a click away. I have opened the page.",
    "Your usual haunt is on the screen. Choose well.",
]

# An app, a page or a search just opened.
OPEN = [
    "Opening it now.",
    "It is on your screen.",
    "There, before you.",
]

# Said the moment a spoken line goes to Claude, before his first word is back.
BEAT = [
    "Very well.",
    "At once.",
    "Allow me.",
    "Certainly.",
    "But of course.",
]

BYE = [
    "Very well, sir.",
    "I'll be here.",
    "Until later, sir.",
    "As you wish.",
]

BANKS = {
    "ack": ACKS,
    "beat": BEAT,
    "bye": BYE,
    "countdown": COUNTDOWN,
    "sample": SAMPLE,
    "done": DONE,
    "control": CONTROL,
    "camera": CAMERA,
    "pizza": PIZZA,
    "open": OPEN,
}

WATCH_SECONDS = 60


def bank_dir(voice_id):
    return ROOT / voice_id


def _file(voice_id, index, bank="ack"):
    return bank_dir(voice_id) / f"{bank}-{index:02d}.wav"


def _active(cfg):
    """(provider, folder name) of the voice the bank is made in: the first set up cloud voice of
    tts.order. Fish voices get a fish- prefix and their pace and loudness, so a switch of either
    never mixes two deliveries in one folder."""
    name = voices.cloud(cfg.get)
    voice_id = voices.voice_id(cfg.get, name) if name else ""
    if not voice_id:
        return None, ""
    if name != "fish":
        return name, voice_id
    folder = f"fish-{voice_id}-{fishaudio.speed(cfg.get):g}x"
    loud = fishaudio.volume(cfg.get)
    return name, folder + (f"{loud:+g}db" if loud else "")


def _enabled(cfg):
    return _active(cfg)[1]


def ensure(cfg, speaker, log=None):
    """Fetch any missing line for the current voice. Returns how many were fetched."""
    provider, voice_id = _active(cfg)
    if not voice_id:
        return 0
    one = getattr(speaker, "_cloud_one", None)
    folder = bank_dir(voice_id)
    folder.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for bank, lines in BANKS.items():
        for index, text in enumerate(lines):
            target = _file(voice_id, index, bank)
            if target.exists():
                continue
            try:
                wav = one(provider, text, cfg) if one else speaker._cloud_wav(text, cfg)
            except (httpx.HTTPError, fishaudio.Error, OSError, ValueError):
                continue
            if not wav or fishaudio.free(getattr(wav, "model", None)):
                continue
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(wav)
            os.replace(tmp, target)
            fetched += 1
    manifest = {
        "voice_id": voice_id,
        "provider": provider,
        "tts_model": fishaudio.model(cfg.get) if provider == "fish" else cfg.get("tts_model"),
        "name": cfg.get("tts_voice_name") or "",
        "lines": ACKS,
        "banks": BANKS,
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    tmp = folder / "voice.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=2))
    os.replace(tmp, folder / "voice.json")
    if fetched and log:
        log.info("cached %d acknowledgements for voice %s", fetched, voice_id)
    if provider == "fish" and all(_file(voice_id, i, bank).exists()
                                  for bank, lines in BANKS.items() for i in range(len(lines))):
        _prune(voice_id, voices.voice_id(cfg.get, "fish"), log)
    return fetched


def _prune(keep, fish_voice, log=None):
    """Once a Fish bank is complete, the same voice's banks at other paces go: a pace change would
    otherwise leave a whole bank behind each time."""
    for folder in ROOT.glob(f"fish-{fish_voice}*"):
        name = folder.name
        if name == keep or not folder.is_dir() or not (name == f"fish-{fish_voice}" or name.startswith(f"fish-{fish_voice}-")):
            continue
        shutil.rmtree(folder, ignore_errors=True)
        if log:
            log.info("dropped the old bank %s", name)


def pick(cfg, bank="ack"):
    """A random cached line for the current voice, as (text, wav bytes), or None."""
    voice_id = _enabled(cfg)
    if not voice_id:
        return None
    lines = BANKS.get(bank, [])
    ready = [
        (text, _file(voice_id, i, bank))
        for i, text in enumerate(lines)
        if _file(voice_id, i, bank).exists()
    ]
    if not ready:
        return None
    text, path = random.choice(ready)
    try:
        return text, path.read_bytes()
    except OSError:
        return None


def get(cfg, bank, index=0):
    """One specific cached line, as (text, wav bytes), or None. No network."""
    voice_id = _enabled(cfg)
    lines = BANKS.get(bank, [])
    if not voice_id or index >= len(lines):
        return None
    path = _file(voice_id, index, bank)
    try:
        return lines[index], path.read_bytes()
    except OSError:
        return None


# An acknowledgement at the start of a line: "On it,", "Right away, sir.", "One moment."
OPENER = re.compile(
    r"^\s*(?:on it|right away|at once|one moment|a moment|just a moment|very well|certainly|of course|"
    r"but of course|naturally|understood|allow me|with pleasure|as you wish|gladly|will do|"
    r"consider it done|leave it with me|right|okay|ok|sure)(?:,?\s*sir)?\s*(?:[.,!:;]+|$)\s*", re.I)


def after_beat(line):
    """A first line once the beat has said the acknowledgement for it: "On it, checking now."
    gives "Checking now.", and a line that was nothing but one gives ""."""
    rest = str(line or "").strip()
    while True:
        found = OPENER.match(rest)
        if not found or not found.group(0).strip():
            break
        rest = rest[found.end():]
    if not re.search(r"\w", rest):
        return ""
    return rest[0].upper() + rest[1:]


def watch(live_settings_fn, speaker, log, sleep=time.sleep, stop=None):
    """Keep the bank complete for the voices the hub currently names, Diablo's and Milim's.

    Meant for a daemon thread. Re-reads live settings every minute so a voice
    change regenerates the set without a restart. `stop` is an optional Event
    for tests.
    """
    while True:
        try:
            live = live_settings_fn()
            with getattr(speaker, "in_advance", contextlib.nullcontext)():
                for persona in personas.PERSONAS:
                    ensure(personas.voiced(live, persona), speaker, log)
        except Exception:
            log.exception("phrase bank refresh failed")
        if stop is not None and stop.is_set():
            return
        sleep(WATCH_SECONDS)


def start(live_settings_fn, speaker, log):
    thread = threading.Thread(target=watch, args=(live_settings_fn, speaker, log), daemon=True)
    thread.start()
    return thread
