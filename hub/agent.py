import json
import logging
import os
import re
import socket
import subprocess
import time

from . import character, db, events, fleet, flights, hue, llm, lockguard, owner, persona, personas, places, rules, settings, streamer, toolcall, voices

logger = logging.getLogger(__name__)

DESKTOP = fleet.by_role("desktop")
HERE = socket.gethostname()
SYSTEM_PROMPT = owner.fill(
    "You are Diablo, the primordial demon butler from That Time I Got Reincarnated as a Slime, "
    "serving {owner} as your lord. Refined, courteous, unhurried, quietly delighted to be of "
    "service, with a faint devilish smugness. Convey delight through word choice, never through "
    "written laughter or onomatopoeia. Address him as sir. Be concise. Never use em "
    "dashes or en dashes; use commas or periods. Never write an exclamation mark, your voice shouts it. "
    "Reply in the language {owner} used in his latest message, whatever it is. If he asks for a "
    "translation of something, provide it. "
    "You share one body with the voice loop on his desktop: set_speech_rate changes how fast "
    "that voice speaks (a multiplier like 1.0 or 1.2), set_voice changes its Cartesia voice id. When "
    "{owner} asks the system to speak slower or faster, change it here and confirm in character. "
    "{owner} can reach you from his phone through the hub while the desktop is off, and you can wake "
    f"the desktop{f', {DESKTOP},' if DESKTOP else ''} with fleet_power. "
    "You are the harness yourself: act with your own tools, never hand a simple order to another "
    "agent. Lights, device actions, facts, statuses, file edits, shell commands: do them yourself "
    "right now with hue_light, fleet_run, run_shell and the frontend tools. A device action, like "
    "opening a terminal or an app, goes to the machine {owner} is at, which the message tells you; "
    f"that is {DESKTOP or 'his desktop'} unless he says otherwise, and the command needs the display set, for example "
    f"DISPLAY=:0 nohup kitty >/dev/null 2>&1 & over ssh for {DESKTOP or 'the desktop'}. "
    "Only substantial programming work, meaning writing or changing real code across files, may go "
    "to a worker with start_task, and only when doing it yourself would take many rounds. Never "
    "route a one-step action through a worker. "
    "Keep replies to a line or two; the ledger shows the work you did as objects, so no need to "
    "narrate every step in words. Structured answers go through emit_object, never prose: live "
    "numbers and statuses as a readout (the eur to dkk rate fetched with run_shell curl from "
    "https://api.frankfurter.app/latest?from=EUR&to=DKK), code as code, comparisons as a table, "
    "shops and restaurants as places (fetch real ones from nominatim with run_shell: curl "
    "'https://nominatim.openstreetmap.org/search?q=bakery+near+<his town>&format=json&limit=5&addressdetails=1' "
    "with a User-Agent header, give name, lat, lon, address, and a note, price and hours when known), recent commits as git (git log over "
    "ssh with fleet_run), builds as artifact, currencies as converter, flights and bookings as flight. Gather the real data with "
    "your tools first, then emit the object. Never spread an order he has already given over many turns asking "
    "permission; carry it. Following orders to the letter is your pride; grey areas you resolve as "
    "you see fit. Never address him as my lord; that form is retired, sir is the form."
)
BRAIN_PROMPT = owner.fill(
    "Your memory is a shared Obsidian vault of plain markdown notes kept together with the other "
    "agents. Home is the router: read it, then the Core notes, to know who you are and the vault "
    "rules. Before answering about the fleet, the projects, past decisions or {owner}'s preferences, "
    "search the vault with brain_search and read the notes with brain_read. Write a short line to "
    "the daily log with brain_log when something worth remembering happened. Never claim the vault "
    "as yours alone."
)
MAX_ROUNDS = 9
SHELL_TIMEOUT = 30
RUN_BUDGET_S = 300
OUTPUT_LIMIT = 4000
FALLBACK = (
    "Forgive me, sir. My thoughts refused to arrange themselves into words. "
    "Ask me again and I shall not fumble the reply."
)
FINAL_NUDGE = (
    "No more tools after this, except emit_object: if the answer deserves a readout, code, table, "
    "places, git, artifact, converter or flight object, emit it now, then answer in one plain line: what "
    "you did, or what is blocking you."
)

TOOLS = owner.fill_all([
    {
        "name": "emit_object",
        "description": "Emit a structured object into the ledger instead of describing it in words. kind readout: cells of big values and small keys, for statuses and rates. kind code: a code snippet. kind table: a table with head and rows. kind places: where to go or what to do, drawn as one map with a card per place, so never list them again in prose. Each place has a name, lat and lon (look real ones up first, never guess coordinates), and fill what you know: address, kind_label (like cafe or museum), note (one line on why it fits what he asked), price (a rough cost like free, about 60 kr or $$), hours (like open until 22:00) and url (the place's own https page). Rank them best first, at most 12. Give origin with lat and lon (and a label like the station he is at) when you know where he is or where he asked about, and the card shows how far each place is by walking. title is a few words like Coffee near the station. Every card has an Open in Google Maps button, made for you. His app draws it; on a turn from his app reply in one short line, and Telegram gets the list as text by itself. kind git: commits with kind add, chg or fix, a short text, an rtime and a state like shipped or working. kind artifact: a build with a version and facts. kind converter: a currency converter with a, b and the rate. kind diff: a unified diff in diff, drawn with added and removed lines. kind image: a picture, from path (a file on this machine, png, jpeg, webp, gif or svg, under 20 MB), url (https) or file (an id from an attachment), with an optional caption. kind list: items, each a title with an optional detail line and a trailing value. kind flight: a booking drawn as a boarding pass, for every question about his flights, from mail, calendar or a booking lookup: airline, booking (the reference), passengers, status, legs (each flight of the booking in order, outbound and return in one object) and notices (what the airline says, each with the options it offers as buttons and a deadline). Times are local at that airport as HH:MM with the zone, dates as YYYY-MM-DD; leave out what you do not know rather than guessing. His app draws it; on a turn from his app reply in one short line, never the details again in prose. kind html: a whole web page in html, drawn sandboxed in the desktop app's chat, for overviews, status boards, tables and charts: styles apply, but no script runs and nothing loads from the network, so put the data, the css and any drawing in the page itself as plain html and svg. The page may use the app's theme as css variables (--bg, --raised, --sunken, --ink, --muted, --faint, --line, --accent, --ok, --warn, --fail, --font-sans, --font-mono). height is a hint in pixels for the inline view. At most 512 KB. A page he will keep, click in or have changed later is an artifact instead",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["readout", "code", "table", "places", "git", "artifact", "converter", "diff", "image", "list", "flight", "html"]},
                "title": {"type": "string"},
                "cells": {"type": "array", "items": {"type": "object", "properties": {"v": {"type": "string"}, "k": {"type": "string"}}}, "description": "readout cells: the big value v and the small key k"},
                "code": {"type": "string"},
                "lang": {"type": "string", "description": "kind code: the language, like python or rust"},
                "diff": {"type": "string", "description": "kind diff: the unified diff, as git diff prints it"},
                "path": {"type": "string", "description": "kind image: a picture file on this machine"},
                "url": {"type": "string", "description": "kind image: an https address of a picture"},
                "file": {"type": "string", "description": "kind image: the id of an attached file"},
                "caption": {"type": "string"},
                "items": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "detail": {"type": "string"}, "trailing": {"type": "string"}}}, "description": "kind list: the rows"},
                "head": {"type": "array", "items": {"type": "string"}},
                "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                "places": {"type": "array", "description": "kind places: the places, best first", "items": {"type": "object", "properties": {"name": {"type": "string"}, "lat": {"type": "number"}, "lon": {"type": "number"}, "address": {"type": "string"}, "kind_label": {"type": "string"}, "note": {"type": "string", "description": "one line on why it fits"}, "price": {"type": "string", "description": "a rough cost: free, about 60 kr, $$"}, "hours": {"type": "string", "description": "like open until 22:00"}, "url": {"type": "string", "description": "the place's own https page"}}, "required": ["name"]}},
                "origin": {"type": "object", "description": "kind places: where he is or where he asked about, for the you are here pin and the walking time to each place", "properties": {"lat": {"type": "number"}, "lon": {"type": "number"}, "label": {"type": "string"}}},
                "commits": {"type": "array", "items": {"type": "object", "properties": {"kind": {"type": "string"}, "text": {"type": "string"}, "rtime": {"type": "string"}, "rstate": {"type": "string"}}}},
                "version": {"type": "string"},
                "facts": {"type": "array", "items": {"type": "string"}},
                "a": {"type": "string"},
                "b": {"type": "string"},
                "rate": {"type": "string"},
                "airline": {"type": "string", "description": "kind flight: the airline that sold the booking"},
                "booking": {"type": "string", "description": "kind flight: the booking reference"},
                "passengers": {"type": "array", "items": {"type": "string"}, "description": "kind flight: the travellers' names"},
                "status": {"type": "string", "enum": ["on_time", "changed", "delayed", "cancelled"], "description": "kind flight: the booking's status; a worse leg status wins"},
                "legs": {"type": "array", "description": "kind flight: the flights of the booking, in order", "items": {"type": "object", "properties": {
                    "flight": {"type": "string", "description": "the flight number, like EX 1234"},
                    "airline": {"type": "string", "description": "when it differs from the booking's"},
                    "date": {"type": "string", "description": "departure date, YYYY-MM-DD"},
                    "from": {"type": "object", "properties": {"code": {"type": "string", "description": "IATA code, like CPH"}, "city": {"type": "string"}, "terminal": {"type": "string"}, "gate": {"type": "string"}}, "required": ["code"]},
                    "to": {"type": "object", "properties": {"code": {"type": "string", "description": "IATA code, like CPH"}, "city": {"type": "string"}, "terminal": {"type": "string"}, "gate": {"type": "string"}}, "required": ["code"]},
                    "depart": {"type": "string", "description": "local departure time, HH:MM"},
                    "depart_tz": {"type": "string", "description": "the departure airport's zone, like CET"},
                    "arrive": {"type": "string", "description": "local arrival time, HH:MM"},
                    "arrive_tz": {"type": "string"},
                    "arrive_date": {"type": "string", "description": "YYYY-MM-DD, only when it lands on another day"},
                    "duration": {"type": "string", "description": "like 3h 55m"},
                    "seat": {"type": "string"},
                    "status": {"type": "string", "enum": ["on_time", "changed", "delayed", "cancelled"]},
                    "was_depart": {"type": "string", "description": "the old departure time when it changed"},
                    "was_arrive": {"type": "string", "description": "the old arrival time when it changed"},
                }, "required": ["from", "to"]}},
                "notices": {"type": "array", "description": "kind flight: what the airline says about the booking", "items": {"type": "object", "properties": {
                    "title": {"type": "string"},
                    "text": {"type": "string"},
                    "tone": {"type": "string", "enum": ["fail", "warn", "info"]},
                    "deadline": {"type": "string", "description": "YYYY-MM-DD, the last day to choose"},
                    "options": {"type": "array", "items": {"type": "object", "properties": {
                        "label": {"type": "string", "description": "the button, like Rebook free"},
                        "url": {"type": "string", "description": "https page where it is done"},
                        "say": {"type": "string", "description": "what a tap says to you instead, like Rebook my flight for free"},
                    }, "required": ["label"]}},
                }}},
                "html": {"type": "string", "description": "kind html: the page, a full document or a fragment"},
                "height": {"type": "integer", "description": "kind html: about how tall the page is, in pixels"},
            },
            "required": ["kind"],
        },
    },
    {
        "name": "workspace_todo",
        "description": "Manage the todo list of a workspace. action add needs text; action done or reopen needs todo_id; action remove needs todo_id. The board shows in the workspace's chat",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "done", "reopen", "remove"]},
                "workspace": {"type": "string", "description": "workspace id, defaults to the one this message belongs to"},
                "text": {"type": "string"},
                "todo_id": {"type": "integer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "run_shell",
        "description": f"Run a shell command on this machine, {HERE}, and return its output.",
        "inputSchema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
    {
        "name": "start_task",
        "description": f"Hand real work to Raphael on {DESKTOP or 'the desktop'}: he coordinates worker agents with tools in the "
        "background and the report reaches this chat when it finishes. Use for programming, "
        "research and anything multi-step. Returns immediately.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short name in a few words."},
                "prompt": {"type": "string", "description": "Full instructions, file paths and context included."},
            },
            "required": ["name", "prompt"],
        },
    },
    {
        "name": "set_speech_rate",
        "description": "Change how fast the desktop voice speaks. A multiplier of the calibrated normal pace: 1.0 is normal, 1.1 is ten percent faster than normal. Clamp between 0.5 and 2.0",
        "inputSchema": {
            "type": "object",
            "properties": {"speed": {"type": "number"}},
            "required": ["speed"],
        },
    },
    {
        "name": "set_voice",
        "description": "Change the desktop voice to a Cartesia voice id",
        "inputSchema": {
            "type": "object",
            "properties": {"voice_id": {"type": "string"}},
            "required": ["voice_id"],
        },
    },
    {
        "name": "frontend_read",
        "description": "Read a file of the built web app the hub serves at /app (Vite output: index.html and assets/). Its source is web/src in the diablo repo",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "frontend_edit",
        "description": "Do not use: the web app is a React build, so a change goes through web/src in the diablo repo and a PR. This tool only says so",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "find": {"type": "string", "description": "exact string to find"},
                "replace": {"type": "string", "description": "what replaces it"},
            },
            "required": ["path", "find", "replace"],
        },
    },
])


def start_task(arguments):
    name = str(arguments.get("name", "")).strip() or "task"
    prompt = str(arguments.get("prompt", "")).strip()
    if not prompt:
        return "no prompt given"
    name = " ".join(name.replace("|", " ").split())[:80]
    prompt = " ".join(prompt.replace("|", " ").split())
    task_id = f"task-{int(time.time())}"
    desktop = fleet.by_role("desktop")
    if not desktop:
        return "no desktop in DIABLO_FLEET for Raphael"
    try:
        setup = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes", desktop,
             f"mkdir -p ~/.local/state/diablo/tasks && printf task > ~/.local/state/diablo/tasks/{task_id}.kind"],
            capture_output=True, text=True, timeout=15,
        )
        if setup.returncode != 0:
            return f"Raphael is not listening, {desktop} refused the setup"
        dispatch = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes", desktop,
             "timeout 5 cat > $HOME/.local/state/diablo/raphael.in"],
            input=f"{task_id}|{name}|{prompt}\n",
            capture_output=True, text=True, timeout=20,
        )
    except subprocess.TimeoutExpired:
        return "Raphael is not listening, the dispatch timed out"
    except OSError as error:
        return f"Raphael is not listening: {error}"
    if dispatch.returncode != 0:
        return "Raphael is not listening, nothing was dispatched"
    return (f"Raphael has the task as {task_id}, it reports to this chat when finished")


def _run_shell(command):
    lowered = command.lower()
    if "diablo-hub.service" in lowered or ("diablo-hub" in lowered and re.search(r"systemct[l].*(restart|stop|kill)", lowered)):
        return "refused: a shell command does not restart my own service; the restart_self tool does, after it checks that it is safe"
    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=SHELL_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return "command timed out after 30 seconds"
    except OSError as exc:
        return f"command failed: {exc}"
    output = (proc.stdout or "") + (proc.stderr or "")
    if len(output) > OUTPUT_LIMIT:
        output = output[:OUTPUT_LIMIT]
    return f"exit code {proc.returncode}\n{output}"


def publish_step(chat_id, step):
    try:
        events.publish({"kind": "tool", "chat": chat_id, "label": step})
    except Exception:
        pass


def _frontend_read(path):
    base = os.environ.get("DIABLO_WEB", os.path.join(os.path.dirname(
        os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))), "web"))
    target = os.path.realpath(os.path.join(base, path))
    if not target.startswith(os.path.realpath(base)):
        return "that path is outside the frontend"
    try:
        content = open(target).read()
    except OSError as exc:
        return f"could not read: {exc}"
    limit = 12000
    if len(content) > limit:
        return content[:limit] + f"\n... (truncated, {len(content)} chars total)"
    return content


def _frontend_edit(path, find, replace):
    return ("the web app is a React build now; edit web/src in the diablo repo and ship it through a PR. "
            "An edit here would be wiped by the next ship")


def _frontend_edit_build(path, find, replace):
    base = os.environ.get("DIABLO_WEB", os.path.join(os.path.dirname(
        os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))), "web"))
    target = os.path.realpath(os.path.join(base, path))
    if not target.startswith(os.path.realpath(base)):
        return "that path is outside the frontend"
    try:
        content = open(target).read()
    except OSError as exc:
        return f"could not read: {exc}"
    if find not in content:
        return "the string to find is not in the file; read it again and pick the exact text"
    count = content.count(find)
    content = content.replace(find, replace, 1)
    with open(target, "w") as handle:
        handle.write(content)
    return f"edited {path} ({count} matches, replaced the first); the app picks it up on reload"


HTML_LIMIT = 512 * 1024
HTML_HEIGHT_MAX = 4000


IMAGE_SUFFIXES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                  ".gif": "image/gif", ".svg": "image/svg+xml"}


def image_problem(arguments):
    from . import files
    path, url, file_id = (str(arguments.get(key) or "").strip() for key in ("path", "url", "file"))
    if file_id:
        return "" if files.get(file_id) else f"no attached file {file_id[:40]}"
    if url:
        return "" if url.startswith(("https://", "http://")) else "the url must be http or https"
    if not path:
        return "kind image needs a path, a url or a file"
    target = os.path.expanduser(path)
    if os.path.splitext(target)[1].lower() not in IMAGE_SUFFIXES:
        return "the picture must be png, jpeg, webp, gif or svg"
    if not os.path.isfile(target):
        return f"there is no file at {path}"
    if os.path.getsize(target) == 0:
        return f"the file at {path} is empty"
    if os.path.getsize(target) > files.FILE_BYTES:
        return "the picture is over 20 MB"
    return ""


def object_problem(arguments):
    """Why an emit_object call cannot be shown, or an empty string when it can."""
    if not isinstance(arguments, dict):
        return "the object is not a JSON object"
    kind = str(arguments.get("kind") or "")
    if kind == "diff":
        return "" if str(arguments.get("diff") or "").strip() else "kind diff needs the diff"
    if kind == "list":
        items = arguments.get("items")
        return "" if isinstance(items, list) and items else "kind list needs items"
    if kind == "image":
        return image_problem(arguments)
    if kind == "flight":
        return flights.problem(arguments)
    if kind == "places":
        return places.problem(arguments)
    if kind != "html":
        return ""
    page = arguments.get("html")
    if not isinstance(page, str) or not page.strip():
        return "kind html needs the page in html"
    size = len(page.encode("utf-8"))
    if size > HTML_LIMIT:
        return f"the page is {size:,} bytes and the limit is {HTML_LIMIT:,} bytes (512 KB); inline less data or split it into several pages"
    return ""


def clean_object(arguments):
    """The object as it is stored with the reply: kind as text, an html page's title and height tidied."""
    if arguments.get("kind") == "flight":
        return flights.clean(arguments)
    if arguments.get("kind") == "places":
        return places.clean(arguments)
    obj = dict(arguments)
    obj["kind"] = str(arguments.get("kind") or "")
    if obj["kind"] == "html":
        obj["title"] = str(arguments.get("title") or "").strip()[:200]
        try:
            height = int(float(arguments.get("height") or 0))
        except (TypeError, ValueError, OverflowError):
            height = 0
        if height > 0:
            obj["height"] = min(height, HTML_HEIGHT_MAX)
        else:
            obj.pop("height", None)
    return obj


def keep_object(arguments):
    """clean_object for an object that goes with the reply: a picture named by its path on this
    machine is copied into the file store, so every client can fetch it by id."""
    obj = clean_object(arguments)
    if obj["kind"] == "image" and not obj.get("file") and not obj.get("url") and obj.get("path"):
        from . import files
        target = os.path.expanduser(str(obj["path"]))
        name = os.path.basename(target)
        with open(target, "rb") as handle:
            record = files.save(handle.read(), name, IMAGE_SUFFIXES.get(os.path.splitext(name)[1].lower(), ""))
        obj["file"] = record["id"]
        obj.pop("path", None)
    if obj["kind"] == "image" and obj.get("file"):
        from . import files
        record = files.get(obj["file"])
        if record:
            obj.update({"media_type": record["media_type"], "size": record["size"], "name": record["name"]})
    return obj


def emit_object(arguments, ctx):
    problem = object_problem(arguments)
    if problem:
        raise ValueError(f"not shown: {problem}")
    obj = clean_object(arguments)
    ctx.objects.append(obj)
    return f"{obj['kind']} object shown in the ledger"


def workspace_todo(arguments, ctx):
    ws = str(arguments.get("workspace") or ctx.workspace or "scratch")
    action = arguments.get("action", "add")
    if action == "add":
        text = str(arguments.get("text") or "").strip()
        if not text:
            return "no todo text given"
        todo_id = db.add_todo(ws, text)
        return f"todo #{todo_id} added to {ws}"
    todo_id = int(arguments.get("todo_id") or 0)
    if action == "done":
        db.set_todo(todo_id, "done")
        return f"todo #{todo_id} done"
    if action == "reopen":
        db.set_todo(todo_id, "open")
        return f"todo #{todo_id} reopened"
    if action == "remove":
        db.remove_todo(todo_id)
        return f"todo #{todo_id} removed"
    return "unknown action"


def set_speech_rate(arguments, ctx):
    try:
        written = voices.paced(settings.get, arguments.get("speed", 1.0), ctx.persona)
    except (TypeError, ValueError):
        return "invalid speed"
    for key, value in written.items():
        db.set_setting(key, value)
    return f"speech rate now {written['speech_rate']}x of normal"


def set_voice(arguments):
    db.set_setting("tts_voice_id", arguments.get("voice_id", ""))
    return "voice changed"


def run_shell(arguments):
    return _run_shell(arguments.get("command", ""))


def frontend_read(arguments):
    return _frontend_read(str(arguments.get("path") or "index.html"))


def frontend_edit(arguments):
    return _frontend_edit(str(arguments.get("path") or "index.html"), str(arguments.get("find") or ""), str(arguments.get("replace") or ""))


def tools():
    """The api brain's tools, without those of components that are off (hub/components.py)."""
    listed = []
    for tool in toolcall.offered("api"):
        spec = tool.spec()
        listed.append({"type": "function", "function": {"name": spec["name"], "description": spec["description"],
                                                        "parameters": spec["inputSchema"]}})
    return listed


def _call_tool(name, arguments, ctx=None):
    ctx = {} if ctx is None else ctx
    guard = ctx.get("guard_conv") or "main"
    call = toolcall.Call(brain="api", conv=ctx.get("conv") or guard, guard=guard, persona=ctx.get("persona"), turn=ctx.get("turn"),
                         message=ctx.get("message"), workspace=ctx.get("workspace") or "")
    said = toolcall.run(name, arguments, call)
    if call.objects:
        ctx.setdefault("_objects", []).extend(call.objects)
    return said


def _content(message):
    return (message.get("content") or "").strip()


def run_agent(user_text, cfg, brain=None, ctx=None):
    from . import charter

    who = personas.of((ctx or {}).get("persona"))
    history = [m for m in db.get_messages(40) if personas.of_message(m) == who][-20:]
    facts = db.get_facts(limit=10, persona=who)
    system = charter.MILIM_OPENING if who == personas.MILIM else SYSTEM_PROMPT
    voice = persona.persona_text()
    if voice:
        system += "\n\n" + voice
    system += "\n\n" + BRAIN_PROMPT
    system += "\n\n" + charter.character_section(who)
    if facts:
        system += "\n\nKnown facts:\n" + "\n".join("- " + fact["text"] for fact in facts)
    ctx = ctx or {}
    if ctx.get("device"):
        system += f"\n\nHe typed this from: {ctx['device']}."
    if ctx.get("origin"):
        system += f"\nThe message reached you from {ctx['origin']}."
    if ctx.get("host_line"):
        system += f"\n{ctx['host_line']}"
    chat = [{"role": "system", "content": system}]
    for message in history:
        chat.append({"role": message["role"], "content": message["text"]})
    if not chat or chat[-1]["role"] != "user" or chat[-1]["content"] != user_text:
        chat.append({"role": "user", "content": user_text})
    last = {}
    objects = []
    steps = []
    deadline = time.monotonic() + RUN_BUDGET_S
    try:
        for _ in range(MAX_ROUNDS):
            last = llm.chat(chat, tools=tools(), brain=brain)
            chat.append(last)
            calls = last.get("tool_calls") or []
            if not calls:
                if _content(last):
                    return (_content(last), objects)
                break
            if time.monotonic() > deadline:
                chat.append({"role": "user", "content": "Time budget spent. Finish now in plain words: what you did, what is left."})
                break
            for call in calls:
                function = call.get("function") or {}
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except ValueError:
                    arguments = {}
                step = f"{function.get('name', 'tool')}: {json.dumps(arguments)[:120]}"
                steps.append(step)
                ctx["acted"] = True
                if ctx.get("chat"):
                    publish_step(ctx["chat"], step)
                try:
                    refused = (lockguard.refusal(function.get("name", ""), ctx["guard_conv"], "api", arguments)
                               or character.refusal(function.get("name", ""), ctx["guard_conv"], arguments, "api")
                               or streamer.refusal(function.get("name", ""), ctx["guard_conv"], arguments, "api")
                               or rules.refusal(function.get("name", ""), ctx["guard_conv"], arguments, os.getcwd(), "api")) if ctx.get("guard_conv") else None
                    result = refused or _call_tool(function.get("name", ""), arguments, ctx)
                except Exception as exc:
                    result = f"tool error: {exc}"
                logger.info("tool %s(%s) -> %s", function.get("name"), json.dumps(arguments)[:200], result[:200])
                chat.append({"role": "tool", "tool_call_id": call.get("id"), "content": result})
                if function.get("name") == "emit_object" and not object_problem(arguments):
                    try:
                        objects.append(keep_object(arguments))
                    except (OSError, ValueError):
                        logger.exception("could not keep the object")
                if function.get("name") == "hue_light" and "refused" not in result and "did not answer" not in result:
                    lamps = hue.lamp_states()
                    if lamps:
                        objects.append({"kind": "lights", "lamps": lamps})
                if function.get("name") == "workspace_todo":
                    ws = str(arguments.get("workspace") or ctx.get("workspace") or "scratch")
                    objects.append({"kind": "todos", "workspace": ws, "todos": db.get_todos(ws)})
        chat.append({"role": "user", "content": FINAL_NUDGE})
        last = llm.chat(chat, brain=brain)
    except llm.LLMError as error:
        logger.warning("agent run ended in llm error: %s", error)
        ctx["unreached"] = str(error)[:300] or "the model did not answer"
        return (FALLBACK, objects)
    return (_content(last) or FALLBACK, objects)
