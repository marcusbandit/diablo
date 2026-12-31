"""Where a line he sent came from: the client, the device, how he put it in, and what came with it.

The record is stored on his message as meta.origin when the hub takes the line, and the apps draw
it as the badge on his bubble and the sheet behind it (docs/api.md, "Where a line came from").
The brain reads one line of it in the turn bracket, so he knows where his answer goes back to.
Every word in a record is set here, when the line arrives, so a client only draws it.
"""

import contextvars
import re
import time

from . import devices, parts
from .doors import CARRIED, CLIENT_SOURCES

LINE_ORIGIN = contextvars.ContextVar("line_origin", default=None)

CLIENTS = {
    "phone": "Phone app",
    "web": "Web app",
    "desktop": "Desktop app",
    "launcher": "Launcher",
    "assist": "Phone assistant",
    "watch": "Watch app",
    "ears": "Ears",
    "telegram": "Telegram",
    "fleet": "Fleet app",
}

SOURCE_CLIENT = {"voice": "ears"}

DEVICE_KINDS = ("phone", "desktop", "laptop", "tablet", "server")

INPUTS = {"typed": "Typed", "voice": "Spoken", "voice note": "Voice note"}

TRANSCRIBERS = {"hub": "Hub", "whisper": "Whisper", "device": "Device"}

LOCK_WORDS = {"locked": "Locked", "unlocked": "Unlocked", "unknown": "Unknown"}

WINDOWS = {"attached": "Attached", "detached": "Detached"}

FIELD_CHARS = 60
VALUE_CHARS = 400
ITEMS_MAX = 12


def _slug(value, limit=24):
    return re.sub(r"[^a-z0-9_-]", "", str(value or "").strip().lower())[:limit]


def _plain(value, limit=FIELD_CHARS):
    return " ".join(str(value or "").split())[:limit]


def client_of(source, client=""):
    """The client id for a line: what its source says, or the client it names when that client
    belongs to the source (the launcher on desktop, the assistant on phone), as the bracket reads it."""
    source = _slug(source) or "fleet"
    named = _slug(client)
    if named and CLIENT_SOURCES.get(named) == source:
        return named
    return SOURCE_CLIENT.get(source, source)


def client_label(client):
    return CLIENTS.get(client) or (client.replace("-", " ").replace("_", " ").capitalize() + " app")


def window_of(client, window):
    """attached or detached for a launcher line that said so, else empty."""
    window = _slug(window)
    return window if client == "launcher" and window in WINDOWS else ""


def label_of(rec):
    """What the client of a record is called: the name a chat app came with, else the one its id has here."""
    return rec.get("app") or client_label(rec["client"])


def from_chat_app(rec):
    return bool(rec.get("app")) or rec.get("client") == "telegram"


def shown_client(rec):
    """The client as the title, the bracket and the reply line name it: a detached launcher says so."""
    label = label_of(rec)
    return f"Detached {label.lower()}" if rec.get("window") == "detached" else label


def laptops():
    from . import settings

    try:
        raw = str(settings.get("origin.laptops") or "")
    except Exception:
        raw = ""
    return {word for part in raw.split(",") for word in _words(part.split(".")[0])}


def _words(text):
    return set(re.findall(r"[a-z0-9]+", str(text or "").lower()))


def device_kind(client, device, named=""):
    """phone, desktop, laptop or empty: what the client said it runs on, else read off the client
    and the device's name, with the boxes in origin.laptops counted as laptops."""
    named = _slug(named)
    if named in DEVICE_KINDS:
        return named
    if client in ("phone", "assist"):
        return "phone"
    words = _words(device)
    if words & (laptops() | {"laptop"}):
        return "laptop"
    if words & {"phone", "pixel", "fold"}:
        return "phone"
    if client in ("ears", "desktop", "launcher"):
        return "desktop"
    return ""


def input_of(client, source, named="", spoken=False):
    named = " ".join(str(named or "").lower().split())
    if named in INPUTS:
        return named
    if client in ("ears", "assist") or source == "voice" or spoken:
        return "voice"
    return "typed"


def item(kind, label, value):
    value = _plain(value, VALUE_CHARS)
    return {"kind": kind, "label": label, "value": value} if value else None


def place_line(where):
    parts = [_plain(part) for part in (where or [])]
    return " > ".join(part for part in parts if part)


def files_line(attached):
    names = [_plain((record or {}).get("name"), 80) for record in attached or []]
    return ", ".join(name for name in names if name)


def desktop_line(desktop):
    if not isinstance(desktop, dict):
        return ""
    windows = desktop.get("windows") if isinstance(desktop.get("windows"), list) else []
    players = desktop.get("players") if isinstance(desktop.get("players"), list) else []
    parts = []
    if windows:
        parts.append(f"{len(windows)} window" + ("s" if len(windows) != 1 else "") + " open")
    if players:
        parts.append(f"{len(players)} media player" + ("s" if len(players) != 1 else ""))
    return ", ".join(parts)


def phone_place(now=None):
    """The place the phone last reported and how old it is, when the phone sent one."""
    location = (parts.ask("last phone report") or {}).get("location")
    if not isinstance(location, dict):
        return ""
    place = _plain(location.get("place"))
    if not place:
        return ""
    try:
        age = (now or time.time()) - float(location.get("ts"))
    except (TypeError, ValueError):
        return place
    if age < 0:
        return place
    minutes = int(age // 60)
    if minutes < 1:
        return f"{place}, at the time"
    if minutes < 120:
        return f"{place}, {minutes} min before"
    return f"{place}, {minutes // 60} h before"


def title(rec):
    client = shown_client(rec)
    device = rec.get("device") or ""
    if rec["client"] == "ears":
        return f"Spoken at {device}" if device else "Spoken"
    if from_chat_app(rec):
        return f"{client} voice note" if rec.get("input") == "voice note" else client
    head = f"Spoken to the {client.lower()}" if rec.get("input") == "voice" else client
    return f"{head} on {device}" if device else head


def record(caller, source, *, client="", host="", input_mode="", kind="", spoken=False, context=None,
           images=0, where=None, attached=None, desktop=None, transcript="", phone_device=False, now=None,
           machine="", window="", aloud=False):
    """The origin of one line, ready to store on the message.

    caller is the token's owner (a paired device names the device), host the box whose ears heard
    a spoken line. Everything a client sends is trimmed here, so no client can flood the record.
    phone_device says the caller is the phone that posts the phone report, whose last place may go
    on its line. machine is the computer the client says it runs on, used only when no paired device
    names one, and window whether the launcher sent the line attached or detached. Both are words to
    show: the lock guard reads devices.origin_for, which never sees them. aloud says the phone reads the
    reply out by itself; it is never a sign that he spoke.
    """
    client = client_of(source, client)
    device = _plain(((caller or {}).get("device") or {}).get("name")) or devices.clean_host(machine)
    if client == "ears":
        device = devices.clean_host(host) or devices.desk_host()
    rec = {
        "client": client,
        "device": device,
        "kind": device_kind(client, device, kind),
        "input": input_of(client, source, input_mode, spoken),
    }
    window = window_of(client, window)
    if window:
        rec["window"] = window
    if aloud:
        rec["aloud"] = True
    things = []
    lines = [_plain(line, VALUE_CHARS) for line in (context or [])]
    lines = [line for line in lines if line]
    if lines:
        things.append(item("screen_text", "On screen", " | ".join(lines)))
    if images:
        things.append(item("screenshot", "Screenshot", f"{images} included" if images > 1 else "Included"))
    things.append(item("place", "In the app", place_line(where)))
    things.append(item("files", "Files", files_line(attached)))
    things.append(item("desktop", "Desktop", desktop_line(desktop)))
    heard = _plain(transcript)
    heard = TRANSCRIBERS.get(heard.lower(), heard) or ("Whisper" if client == "ears" else "")
    if rec["input"] != "typed" and heard:
        things.append(item("transcript", "Transcribed by", heard))
    if phone_device:
        things.append(item("location", "Location", phone_place(now)))
    rec["attached"] = [thing for thing in things if thing][:ITEMS_MAX]
    return finish(rec)


def finish(rec):
    """Adds the words a client shows: the sheet's title and its device, client, window and input rows."""
    rec["title"] = title(rec)
    rows = [("Device", rec.get("device") or ""), ("Client", label_of(rec)),
            ("Window", WINDOWS.get(rec.get("window"), "")), ("Input", INPUTS.get(rec.get("input"), ""))]
    rec["rows"] = [{"label": label, "value": value} for label, value in rows if value]
    return rec


def chat_app(app, name, voice=False, images=0, shared=False):
    """The origin of a line he wrote in a chat app (hub/chatapps.py). shared says that other people read there too."""
    rec = {"client": app, "app": name, "device": "", "kind": "phone", "input": "voice note" if voice else "typed"}
    if shared:
        rec["shared"] = True
    things = []
    if images:
        things.append(item("screenshot", "Picture", f"{images} included" if images > 1 else "Included"))
    if voice:
        things.append(item("transcript", "Transcribed by", "Whisper"))
    rec["attached"] = [thing for thing in things if thing]
    return finish(rec)


def with_screen(rec, screen):
    """The record with the lock state the turn's guard read, for a line from the locked box. A typed line
    that names another computer says whose screen was read, since the guard reads the lock host's."""
    word = LOCK_WORDS.get(str(screen or "").strip().lower())
    if not word or not isinstance(rec, dict):
        return rec
    device = str(rec.get("device") or "").lower()
    read = devices.desk_host()
    if device and rec.get("client") not in ("ears", *CARRIED) and read not in device:
        word = f"{word} on {read}"
    out = dict(rec)
    out["attached"] = [thing for thing in rec.get("attached") or [] if thing.get("kind") != "lock"]
    out["attached"].insert(0, item("lock", "Screen lock", word))
    return out


def posted(meta):
    """What a client stores beside a message, without the mark of a chat app: only the hub knows who wrote there."""
    came = (meta or {}).get("origin")
    if not isinstance(came, dict) or "app" not in came:
        return meta
    return {**meta, "origin": {key: value for key, value in came.items() if key != "app"}}


def bracket(trusted, rec):
    """The origin as the turn bracket names it: the trusted one from devices.origin_for, with the window
    and computer the client claimed added to a typed line. Only the brain reads it. The lock guard and
    every other rule keep the trusted one, so a claim can never loosen them."""
    if not isinstance(rec, dict) or rec.get("client") in (None, "ears") or from_chat_app(rec):
        return trusted
    device = rec.get("device") or ""
    named = trusted if not device or " on " in trusted else f"{trusted} on {device}"
    return f"detached {named}" if rec.get("window") == "detached" else named


READ_ALOUD = ("Write it as a spoken reply: a few plain sentences, with no table, list, heading, code or link in them, "
              "and your voice may act, so cues are welcome. Read his own words as written, not as a transcript")


def reply_line(rec):
    """One line for the turn bracket: where the line came from and where his answer goes."""
    if not isinstance(rec, dict) or not rec.get("client"):
        return None
    app = label_of(rec) if from_chat_app(rec) else ""
    client = shown_client(rec).lower()
    device = rec.get("device") or ""
    on = f" on {device}" if device else ""
    how = {"voice": "spoken", "voice note": "a voice note"}.get(rec.get("input"), "typed")
    if rec["client"] == "ears":
        back = f"is spoken aloud by the ears{on}"
    elif rec["client"] == "assist":
        back = f"is spoken aloud by the phone assistant{on} and shown in the app"
    elif rec["client"] == "watch":
        back = f"is shown on the small round screen of the watch{on} and read aloud there, so keep it short"
    elif rec.get("shared"):
        back = (f"goes back to a channel on {app} that other people read too. Put nothing private of his in it: say there that you "
                "will tell him in your own chat, and use notify for the rest")
    elif app:
        back = f"goes back to the {app} chat"
    elif rec.get("aloud"):
        back = f"shows in the {client}{on} as text and is also read aloud to him there. {READ_ALOUD}"
    else:
        back = f"goes back to the {client}{on}, as text"
    via = app or f"the {client}{on}"
    return f"(Came in {how} through {via}. Your answer {back}.)"


def with_origin(meta):
    """meta for his stored line, with the turn's origin record when chat_turn made one."""
    came = LINE_ORIGIN.get()
    return dict(meta, origin=came) if came else meta


MACHINE_SOURCES = ("schedule",)


def is_turn(message):
    """A line of real conversation: something he said, or a reply to it. Lines either persona said on
    her own (check-ins, offers, mail news, T3 events) carry a kind or a t3_event and do not count, and
    neither does a scheduled task's prompt."""
    meta = message.get("meta") or {}
    if message.get("source") in MACHINE_SOURCES or meta.get("t3_event"):
        return False
    if message.get("role") == "user":
        return True
    return message.get("role") == "assistant" and not meta.get("kind")
