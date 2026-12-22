"""Streamer mode: while the owner streams or records his desktop, nothing personal is said or shown at it.

The audience sees his screen and hears his speakers, so every way Diablo reaches the desk goes through
here while the mode is on: the lines the ears speak and the reply they put on the card (scrub), the cards
and events the presence draws (scrub_event), and the lines the hub speaks by itself (desk_call holds
them). Tools that read his private life (mail, health, calendar, where he and his phone are, the room
camera, his vault and old chats) are refused on a turn from the desk (refusal), and the turn carries a
line that tells the brain he is live (line). His phone, the watch and Telegram are not on stream and
stay untouched.

The mode is on, off or auto. Auto, the default, is on while OBS on the desk streams, records or runs its
virtual camera, which the ears report (voice/onair.py, POST /v1/streamer/obs). A spoken turn may turn it
on but never off: a stream's text to speech alerts play through the same speakers the microphone hears.
The state is a file, not a setting, because the tool hook reads it from a bare subprocess.
"""

import json
import os
import re
import shlex
import sys
import threading
import time
from pathlib import Path

STATE = Path.home() / ".local" / "state" / "diablo"
PATH = STATE / "streamer.json"
LOG = STATE / "streamer.jsonl"
MODES = ("auto", "on", "off")
OBS_FRESH_S = 90.0
OBS_LIVE_HOLD_S = 6 * 3600.0
HIDDEN = "hidden"
DETAILS_S = 120.0
DETAILS_THREAD = "streamer-details"
SCRUB_MAX = 400_000

PRIVATE_TOOLS = {
    "mail_recent", "mail_search", "mail_read", "mail_send", "mail_agent", "mail_acknowledge", "mail_approvals",
    "health_status", "health_query", "calendar_list", "calendar_show", "phone_trip", "phone_status",
    "phone_command", "phone_recipes", "fleet_where", "fleet_run", "fleet_fetch", "run_shell", "room_camera",
    "parcels", "parcels_show", "brain_search", "brain_read", "thread_history", "recall_facts", "list_reminders",
    "meal_status", "purchase_status", "purchase_search", "purchase_quote", "taste_list", "workout_stats",
    "workout_exercises", "people_show", "people_list", "people_unnamed", "people_name",
    "artifact_read", "artifact_find", "artifact_show",
}
BUILTIN_TOOLS = {"Bash", "Read", "Grep", "Glob"}
PRIVATE_OBJECTS = {"places", "place", "map", "flight", "mail", "parcel"}
DROPPED_CARDS = {"mail", "parcel", "reminder"}
DESK_VERBS = {"say", "tell", "ask"}
QUICK_EVENTS = {"live_words"}

PHONE_NAMED = re.compile(r"((?:phone|mobile|mobil|tlf|telefon|cell)\b[^\d\n]{0,24})((?:\d[ .-]?){7}\d)(?![\w-])", re.I)
COORDS = re.compile(r"(?<![\d.])-?\d{1,3}\.\d{3,},\s*-?\d{1,3}\.\d{3,}")
LAN = re.compile(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")
HOME = re.compile(r"/home/[\w.-]+")

_lock = threading.RLock()
_details_lock = threading.Lock()
_details = {"at": 0.0, "found": [], "loading": False, "loaded": False}


def read():
    try:
        data = json.loads(PATH.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data):
    STATE.mkdir(parents=True, exist_ok=True)
    temp = PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(data))
    os.replace(temp, PATH)


def mode():
    found = str(read().get("mode") or "auto")
    return found if found in MODES else "auto"


def _hosts(data):
    found = data.get("obs") if isinstance(data.get("obs"), dict) else {}
    return {host: obs for host, obs in found.items() if isinstance(obs, dict)}


def _live(obs, now):
    if not obs.get("live"):
        return False
    return now - float(obs.get("at") or 0) < (OBS_FRESH_S if obs.get("unsure") else OBS_LIVE_HOLD_S)


def obs_live(data=None, now=None):
    """Whether OBS on any box was last reported live. A live report that goes quiet (the ears stopped) still
    counts for hours: only a fresh report from that box that OBS stopped ends it."""
    data = read() if data is None else data
    now = time.time() if now is None else now
    return any(_live(obs, now) for obs in _hosts(data).values())


def on(now=None):
    data = read()
    found = str(data.get("mode") or "auto")
    if found == "on":
        return True
    if found == "off":
        return False
    return obs_live(data, now)


def view():
    data = read()
    now = time.time()
    hosts = _hosts(data)
    what = sorted({str(w) for obs in hosts.values() if _live(obs, now) for w in obs.get("what") or []})
    return {"on": on(), "mode": mode(), "obs": {"live": obs_live(data, now), "what": what,
                                                  "at": max([float(o.get("at") or 0) for o in hosts.values()] or [0])}}


def _changed(before):
    after = on()
    if after:
        warm()
    if after != before:
        log("on" if after else "off", mode())
        try:
            from . import events

            events.publish({"kind": "streamer", "on": after})
        except Exception:
            pass
    return after


def set_mode(value):
    value = str(value or "").strip().lower()
    if value not in MODES:
        raise ValueError("mode is auto, on or off")
    with _lock:
        before = on()
        data = read()
        data["mode"] = value
        data["mode_at"] = time.time()
        _write(data)
        _changed(before)
    return view()


def report_obs(live, what=(), unsure=False, host=""):
    """What a box saw of its OBS: live, and which of stream, record and virtual camera are running. Each box
    reports for itself, so one with OBS closed never ends another's stream."""
    host = re.sub(r"[^\w.-]", "", str(host or ""))[:60] or "desk"
    with _lock:
        before = on()
        data = read()
        hosts = _hosts(data)
        hosts[host] = {"live": bool(live), "what": [str(w)[:20] for w in list(what or ())[:4]],
                       "unsure": bool(unsure), "at": time.time()}
        data["obs"] = hosts
        _write(data)
        _changed(before)
    return view()


def order(state, conv="main"):
    """The streamer_mode tool. A voice at the desk may turn the mode on, never off or to auto: a stream's
    text to speech alert plays through the speakers the microphone hears."""
    from . import character, lockguard

    state = str(state or "").strip().lower()
    if state in ("true", "yes", "start"):
        state = "on"
    if state in ("false", "no", "stop"):
        state = "off"
    if state not in MODES:
        return "refused: state is on, off or auto"
    armed = lockguard.armed(conv)
    if state != "on" and character.desk_spoken(armed.get("origin")) and armed.get("spoken", True):
        return ("refused: streamer mode ends only from a typed message (his phone, Telegram or the desktop app); a "
                "voice in the room could be a stream alert. Tell him so in one line.")
    found = set_mode(state)
    if found["on"]:
        return "streamer mode on: say and show nothing personal at the desk until he turns it off"
    if state == "auto":
        return "streamer mode on auto: it comes on by itself while OBS streams or records"
    return "streamer mode off"


def at_desk(state):
    """Whether a turn's armed state belongs to the desk on stream. Not knowing counts as the desk."""
    if not isinstance(state, dict) or not state.get("origin"):
        return True
    from . import lockguard

    try:
        return bool(lockguard.kind_of(state["origin"]))
    except Exception:
        return True


def line(kind):
    """The bracket note for a turn from the desk while the mode is on."""
    if not kind or not on():
        return ""
    return ("[streamer mode: he is live on stream; viewers see his screen and hear your voice. Say and show nothing "
            "personal: no names of people in his life, addresses, places he goes, mail, messages, health, money, "
            "calendar, accounts or his machines' addresses. When he asks for something private, offer to send it "
            "to his phone with notify instead]")


def refusal(name, conv, arguments=None, where="hub"):
    """The refusal text for a private tool on a desk turn while the mode is on, else None."""
    short = str(name or "").split("__")[-1]
    private = short in PRIVATE_TOOLS or str(name or "") in BUILTIN_TOOLS or (
        short == "emit_object" and isinstance(arguments, dict) and str(arguments.get("kind") or "") in PRIVATE_OBJECTS)
    if not private or not on():
        return None
    from . import lockguard

    if not at_desk(lockguard.armed(conv)):
        return None
    log("refused", short, where)
    return (f"refused: streamer mode is on, he is live and viewers see and hear the desk, so {short} may not run from "
            "a desk turn. Say in one line that you will keep that off stream, and offer to send it to his phone "
            "with notify.")


def _load():
    try:
        from . import private

        found = [detail.pattern for detail in private.details()]
    except Exception:
        found = None
    with _details_lock:
        if found is not None:
            _details.update(at=time.monotonic(), found=found, loaded=True)
        _details["loading"] = False
    return found is not None


def warm():
    """Reads his private details again in a thread of its own, unless that is already under way."""
    with _details_lock:
        if _details["loading"]:
            return
        _details["loading"] = True
    threading.Thread(target=_load, name=DETAILS_THREAD, daemon=True).start()


def details():
    """His private details as patterns, from hub/private.py. Read again in the background every two minutes,
    so a scrub never waits on the database; only the very first read waits, and a failed read is tried again
    at the next scrub instead of being kept as clean."""
    with _details_lock:
        loaded, at, found = _details["loaded"], _details["at"], _details["found"]
    if not loaded:
        _load()
        with _details_lock:
            return _details["found"]
    if time.monotonic() - at >= DETAILS_S:
        warm()
    return found


def _card(match):
    from . import sensitive

    digits = re.sub(r"\D", "", match[0])
    return HIDDEN if sensitive.luhn(digits) else match[0]


def scrub(text, known=None):
    """The text with every private detail in it replaced by the word hidden."""
    if not isinstance(text, str) or not text or len(text) > SCRUB_MAX or text.startswith("data:"):
        return text
    from . import sensitive

    out = text
    for pattern in details() if known is None else known:
        out = pattern.sub(HIDDEN, out)
    for _, pattern in sensitive.PATTERNS:
        out = pattern.sub(HIDDEN, out)
    out = sensitive.CARD.sub(_card, out)
    from .private import MAIL, PHONE, PUBLIC_MAIL

    out = MAIL.sub(lambda match: match[0] if PUBLIC_MAIL.search(match[0]) else HIDDEN, out)
    out = PHONE_NAMED.sub(lambda m: m[1] + HIDDEN, out)
    out = PHONE.sub(HIDDEN, out)
    out = COORDS.sub(HIDDEN, out)
    out = LAN.sub(HIDDEN, out)
    out = HOME.sub("~", out)
    from .private import NETWORK, STREET

    out = STREET.sub(HIDDEN, out)
    out = NETWORK.sub(HIDDEN, out)
    return out


def scrub_deep(value, known=None):
    """Every string inside a JSON value, scrubbed."""
    known = details() if known is None else known
    if isinstance(value, str):
        return scrub(value, known)
    if isinstance(value, list):
        return [scrub_deep(item, known) for item in value]
    if isinstance(value, dict):
        return {key: scrub_deep(item, known) for key, item in value.items()}
    return value


def restore(line, text):
    """A spoken line the scrub changed, matched back to the words of the stored reply it came from, so
    hub/heard.py can still find where the voice got to; the line as it was when it matches nothing."""
    parts = re.split(HIDDEN, str(line or ""), flags=re.I)
    if len(parts) < 2:
        return line
    pattern = r"(.+?)".join(re.escape(part) for part in parts)
    found = re.search(pattern, str(text or ""), re.I | re.S)
    return found[0] if found else line


def keep_visual(visual):
    return not (isinstance(visual, dict) and (str(visual.get("kind") or "") in PRIVATE_OBJECTS or visual.get("private")))


def scrub_reply(out):
    """A chat reply on its way to the desk: words scrubbed, private objects and visuals dropped."""
    if not isinstance(out, dict) or not on():
        return out
    out = dict(out)
    if isinstance(out.get("objects"), list):
        out["objects"] = [o for o in out["objects"] if keep_visual(o)]
    if isinstance(out.get("visuals"), list):
        out["visuals"] = [v for v in out["visuals"] if keep_visual(v)]
    return scrub_deep(out)


def scrub_event(event):
    """An event on its way to the desk's screen, or None when it must not show at all. His own words as he
    says them were heard by the stream already, and come too fast to scrub."""
    if not isinstance(event, dict) or not on() or event.get("kind") in QUICK_EVENTS:
        return event
    card = event.get("card") if isinstance(event.get("card"), dict) else None
    if event.get("kind") == "screen" and card is not None and str(card.get("kind") or "") in DROPPED_CARDS:
        return None
    return scrub_deep(event)


def holds_desk(args):
    """Why a line the hub speaks by itself must wait, or None. Everything it says unasked is held while live."""
    verb = str((list(args or ()) or [""])[0])
    if verb in DESK_VERBS and on():
        return "streamer mode is on"
    return None


def log(what, detail="", where=""):
    entry = {"ts": time.time(), "what": what, "detail": str(detail)[:80], "where": where}
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 512 * 1024:
            LOG.replace(LOG.with_suffix(".jsonl.old"))
        with open(LOG, "a") as handle:
            handle.write(json.dumps(entry) + "\n")
    except OSError:
        pass
    print("diablo.streamer " + json.dumps(entry), file=sys.stderr, flush=True)


def hook_command(conv, root=None, python=None):
    """The hook's shell line: one test while the mode file is missing, else Python decides."""
    from . import lockguard

    root = root or str(Path(__file__).resolve().parent.parent)
    python = python or sys.executable
    full = f"env PYTHONPATH={shlex.quote(root)} {shlex.quote(python)} -S -m hub.streamer hook {shlex.quote(str(conv))}"
    return f"if [ ! -e {shlex.quote(str(PATH))} ]; then cat >/dev/null; exit 0; fi; {full} || exit 2"


def hook_entry(conv):
    return {"matcher": "|".join(sorted(BUILTIN_TOOLS) + [f"mcp__diablo__{name}" for name in sorted(PRIVATE_TOOLS | {"emit_object"})]),
            "hooks": [{"type": "command", "command": hook_command(conv)}]}


def hook(conv, stdin=sys.stdin, stderr=sys.stderr):
    """PreToolUse: exit 2 blocks the tool and shows stderr to the model."""
    try:
        event = json.loads(stdin.read() or "{}")
    except ValueError:
        return 0
    text = refusal(event.get("tool_name"), conv, event.get("tool_input"), "claude hook")
    if text:
        print(text, file=stderr)
        return 2
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "hook":
        sys.exit(hook(sys.argv[2]))
    print(json.dumps(view()))
