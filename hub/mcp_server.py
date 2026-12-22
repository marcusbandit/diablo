import json
import logging
import os
import re
import shlex
import socket
import subprocess
import sys
import time
import uuid

import httpx

from . import agent, artifacts, character, components, db, deliver, devices, fleet, lockguard, memory, modules, onscreen, owner, packs, personas, questions, settings, skillbook, streamer, t3link, talk, tasks, tts, voicebook
from .modules import purchase
from .config import get_config

logger = logging.getLogger("diablo.mcp")

DB_PATH = os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))
SERVER_INFO = {"name": "diablo", "version": "2.0"}
DESKTOP = fleet.by_role("desktop") or "the desktop"
SHARED = (
    "save_fact", "recall_facts", "forget_fact", "confirm_fact", "emit_object", "workspace_todo", "hue_light",
    "phone_status", "fleet_power", "fleet_where", "brain_search", "brain_read", "brain_log", "update_task", "list_tasks",
    "ask_user", "cancel_question", "now", "room_camera", "choose_voice", "catalogue_voice", "japanese_level",
    "japanese_coach",
)
# Loaded into the prompt up front instead of behind the claude CLI's tool search, so a quick turn
# answers without a round trip to load them: what quick questions, small errands and handing work
# to T3 reach for first. Each costs prompt tokens on every turn, so the long tail stays deferred.
ALWAYS_LOADED = packs.ALWAYS_LOADED
LOADED_META = {"anthropic/alwaysLoad": True}
EXTRA = owner.fill_all([
    {
        "name": "show_on_screen",
        "description": "Show something on {owner}'s desktop, beside your orb, whichever channel he asked on. size small: a card that grows out of the orb and fades after a while, for a quick fact, a figure, a short list. size large: the big central card, for anything worth looking at properly; he can also say \"enlarge this\" to make a small one big. A whole HTML page (html) renders in the card, scripts and https resources allowed, no local files: use it for interactive explanations, charts and 3D. Plain facts go in title, big (one short figure) and lines. A list or checklist with more than a few items (packing, shopping, steps, todos) goes in sections, never in html: it always opens in the central card, laid out in columns so all of it shows at once, and he can tick items off there. Show things in colour: every section, list and figure takes an accent on its own, and color picks one that means something, such as green for done or bought, orange for soon, pink for urgent; an HTML page gets strong colours of its own, never grey on black. Code and commands go in code, never in lines or html. Run commands yourself whenever you can; every command {owner} has to run himself goes in code with run true, which gives it two buttons: Execute runs exactly that text on his desktop and shows the output in the card, and the one beside it runs it in a terminal window, for a command that asks for a password or takes the whole screen. Never click them for him. The central card floats or is a window on his grid, his choice with the button in its bar, and he can drag the floating one anywhere; your words stay beside it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "a few words, shown small above"},
                "big": {"type": "string", "description": "one short figure or word, shown large (at most 24 characters)"},
                "lines": {"type": "array", "items": {"type": "string"}, "description": "a few short lines"},
                "html": {"type": "string", "description": "a whole HTML page to render instead of or below the lines, at most 512 KB"},
                "color": {"type": "string", "enum": list(onscreen.COLORS), "description": "the accent of the title, the figure and the first line; left out, the title picks one"},
                "sections": {
                    "type": "array",
                    "description": "a list or checklist: its sections in order, each a heading and its items; done ticks an item off, color is the section's accent, and without one each section takes the next colour",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "color": {"type": "string", "enum": list(onscreen.COLORS)},
                            "items": {"type": "array", "items": {
                                "type": "object",
                                "properties": {"text": {"type": "string"}, "done": {"type": "boolean"}},
                                "required": ["text"],
                            }},
                        },
                        "required": ["items"],
                    },
                },
                "code": {
                    "type": "array",
                    "description": "code blocks, coloured like his terminal. Commands that belong together go in one block, a line each: they run in order in one shell",
                    "items": {
                        "type": "object",
                        "properties": {
                            "language": {"type": "string", "description": "bash, python, json, diff..."},
                            "code": {"type": "string", "description": "the exact text, real values filled in, no prompt signs"},
                            "run": {"type": "boolean", "description": "true for a shell command he should run: adds the Execute and terminal buttons"},
                            "cwd": {"type": "string", "description": "the folder on his desktop to run it in, absolute or starting with ~/; his home when left out"},
                        },
                        "required": ["code"],
                    },
                },
                "size": {"type": "string", "enum": ["small", "large"]},
                "ttl": {"type": "number", "description": "seconds a small card stays; leave out for the default"},
            },
        },
    },
    {
        "name": "open_settings",
        "description": "Open your central card on {owner}'s desktop at a page of your Settings tab, whichever channel he asked on. page settings: when he asks to open, see or go to your settings. page voice: Settings at Your voice, with Teach him again, when he asks to train or retrain your voice or ears, to teach you his voice, or to learn his voice. It only opens the page; he starts the training there. page history: the History tab, everything he said on every channel and every reply, when he asks to see his history, the chat history, or everything he has said. page tasks: Tasks, every task card with the ones waiting on him first, when he asks to see the tasks, what is running or what waits on him on screen.",
        "inputSchema": {
            "type": "object",
            "properties": {"page": {"type": "string", "enum": ["settings", "voice", "history", "tasks"]}},
        },
    },
    {
        "name": "calendar_show",
        "description": "Open {owner}'s Diablo calendar in the big central card on his desktop: his study plan term by term with the ECTS, and the dated items in it. Use it when he asks to see his study plan, his terms or his calendar on screen, from any channel; study_plan answers questions about it.",
        "inputSchema": {"type": "object", "properties": {"variant": {"type": "string", "description": "a what-if of the study plan to show, by name; left out, the real plan"}}},
    },
    {
        "name": "keep_sound_up",
        "description": "While {owner} talks with you by voice at his desk, other sound (a video, music) is turned down so you can hear him. Call this when he says not to turn it down, or that he wants to hear the video or music while you talk: it keeps the sound up for the rest of this spoken conversation. on false turns it down again.",
        "inputSchema": {
            "type": "object",
            "properties": {"on": {"type": "boolean", "description": "true keeps the sound up (the default), false turns it down again"}},
        },
    },
    {
        "name": "guests",
        "description": "Guest mode. Call it with present true when {owner} says guests or friends are over, or that someone else is in the room, and with present false when he says they have left. While guests are over, a spoken order to change how you speak or who you are waits; everything else works as usual. It ends by itself after hours (12 by default).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "present": {"type": "boolean", "description": "true: guests are over; false: they have left"},
                "hours": {"type": "number", "description": "how long guest mode lasts, when he says (default 12)"},
            },
            "required": ["present"],
        },
    },
    {
        "name": "streamer_mode",
        "description": "Streamer mode. While it is on, viewers of his stream see his screen and hear your voice, so nothing personal is said or shown at the desk and private tools are refused there. state on when {owner} says he is streaming, recording or going live, or asks for streamer mode; off when he says he has stopped; auto lets it follow OBS, on while it streams or records. A voice in the room can turn it on but never off.",
        "inputSchema": {
            "type": "object",
            "properties": {"state": {"type": "string", "enum": ["on", "off", "auto"]}},
            "required": ["state"],
        },
    },
    {
        "name": "focus_window",
        "description": "Focus a window on {owner}'s desktop by its app name or part of its title, when he says focus, switch to or go to an app. Uses real workspace keybinds and smooth pointer motion only (never hyprctl dispatch). It never stages, centers or resizes anything.",
        "inputSchema": {"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]},
    },
    {
        "name": "desk_call",
        "description": "{owner}'s phone calls at his desk: his phone is linked to the desktop over Bluetooth hands-free, so a call plays on the desk speakers and the desk microphone carries his voice, and a card by the orb shows it. Use when he says answer, pick up, decline, hang up, end the call, mute or unmute, or asks you to call a number. action status says whether a call rings or runs and who it is. To call a person by name, find the number first; dial takes digits only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "answer", "decline", "hangup", "mute", "unmute", "dial"]},
                "number": {"type": "string", "description": "for dial: the phone number, digits with an optional leading +"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "play_at_desk",
        "description": "Play audio files on {owner}'s desk speakers, such as Fish voice samples you generated: files on this box or on the desktop box (wav, mp3, ogg, opus or flac), played in the order given through the ears' own speaker queue. Your spoken reply waits until the last clip has played, so it never talks over them, and his name cuts them off. It answers at once with their total length. Never play sound on the desk with pw-play, paplay, aplay or mpv over ssh; use this.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string"},
                          "description": "absolute paths of the clips, on this box or already on the desktop box, in the order to play them (at most 20)"},
            },
            "required": ["files"],
        },
    },
    {
        "name": "review_wake_clips",
        "description": "Go through the low-confidence recordings of {owner}'s wake words with him, by voice at his desk: moments that sounded a little like Diablo or Milim but woke neither of you. Each call plays one clip on his desk speakers, the most promising first, and your spoken reply waits until it is over. next starts, or carries on where he left off. Then ask him in one short line whether that was him saying the name the answer gives, and end your turn. His answer decides and nothing else does: yes keeps the clip as training for that name, no keeps it as an example of what is not the name, skip leaves it for later; each needs the id of the clip he just heard, files it and plays the next one in the same call. again plays the same clip once more, stop ends for now, status says how many wait without playing anything. Only file yes or no when he said so about that clip; when his answer is unclear, ask again. Never bring the recordings up unasked.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["next", "yes", "no", "skip", "again", "stop", "status"]},
                "id": {"type": "string", "description": "for yes, no and skip: the id of the clip he just heard, from the last answer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "stage_window",
        "description": "Put a window on the stage on {owner}'s desktop by focusing it with real input and pressing Super+Shift+Enter (never hyprctl eval), when he says center or stage and an app (\"center T3 Code\"). Leave target out for \"stage it\" or \"center this\": the focused window.",
        "inputSchema": {"type": "object", "properties": {"target": {"type": "string", "description": "app name or part of the title; leave out for the focused window"}}},
    },
    {
        "name": "notify",
        "description": "Send {owner} a message in his app right now, outside the current reply; his phone shows it as a notification. For reports he should see when the reply itself goes elsewhere. It reaches Telegram only when the turn came from Telegram.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    {
        "name": "send_voice",
        "description": "Send {owner} a Telegram voice note in your own voice, spoken from text, on a turn he wrote on Telegram; on any other turn the text goes to his app instead. Use it whenever he asks you to say, read or speak something aloud, or to answer as a voice note. Write the text in the script of its language, Japanese in kana and kanji, never romaji.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "what to say"},
                "language": {"type": "string", "description": "two letter code of the text: en, ja or da. Defaults to en"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "pair_device",
        "description": "Make a one-time pairing code for a new phone or browser to reach the hub, when {owner} asks to pair, connect or log in a device. Give him the text it returns as is; the code lasts ten minutes and works once.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_devices",
        "description": "The phones and browsers paired with the hub, with their numbers and when each was last seen.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "revoke_device",
        "description": "Lock one paired device out of the hub by its number from list_devices, when {owner} asks to unpair or revoke it or says it is lost.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
    {
        "name": "t3_where",
        "description": "Where T3 Code work can run right now: which machines are up and which projects (title, id, GitHub repo) each one has. Call it before you launch project work, to pick the machine and the projectId.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "wake_desktop",
        "description": f"Wake {DESKTOP}, his desktop, when project work needs a project that only exists there and t3_where says it is down. The hub sends wake-on-LAN, waits for its T3 to come up, then gives you a new turn with the order in then, where the t3-{DESKTOP} tools are loaded. Tell {{owner}} you are waking it and end your turn.",
        "inputSchema": {
            "type": "object",
            "properties": {"then": {"type": "string", "description": f"the full order to carry on with once {DESKTOP} is up: project, what to do, which model"}},
            "required": ["then"],
        },
    },
    {
        "name": "restart_self",
        "description": "Restart the hub, which is your own body, when a change needs it and it is safe. The hub checks first: no turn running anywhere, {owner} neither speaking nor being listened to, no reply or approval waiting for him, no watched T3 thread waiting on an answer. If it is safe the restart follows once this reply is finished and the warm session resumes. If not it lists the reasons and the watched T3 threads that are running, so you can ask them with t3_thread_send whether a quick restart is fine, and try again later. dry_run only checks, so call it first. Wait for the threads' answers before you go on. When it refuses, say nothing to him about it and try again later; when it passes, call it with a reason and end your turn. Only the hub restarts: T3 Code keeps running, your watches and session carry on. After a restart you get a turn to tell {owner} in one line. Never restart twice within a few minutes, never to look busy, and never stop or restart the unit by hand with systemctl.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "why, in a few words; {owner} hears it afterwards. Needed unless dry_run"},
                "dry_run": {"type": "boolean", "description": "only check, never schedule"},
            },
            "required": [],
        },
    },
    {
        "name": "watch_t3_thread",
        "description": "Watch a T3 Code thread, or change the title or kind of one that is watched. Every thread you launch or message with the T3 tools is watched already, so that needs no call. The hub keeps its task card live for {owner} from then on, with no turn from you. You get a new turn when it waits on an approval or a question, when it fails, when only {owner} can say how it ends, and when partner work finishes; finished self-improvement work only updates its card. The hub then carries the thread to its end: it has an open pull request finished and settles the thread.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "environment": {"type": "string", "description": f"the T3 environment, like {' or '.join(fleet.t3_hosts()[:2]) or 'the name of a T3 box'}"},
                "thread_id": {"type": "string"},
                "title": {"type": "string", "description": "a few words naming the work, shown on its task card"},
                "kind": {"type": "string", "enum": list(tasks.KINDS), "description": "self_improvement for work on yourself (the diablo repo, or anything you started for yourself), partner for his other projects or anything he asked for. Leave it out to decide from the thread's project"},
            },
            "required": ["environment", "thread_id"],
        },
    },
    {
        "name": "thread_history",
        "description": "Search everything ever said with {owner} since the first day: both personas, every client and section, tool calls and their results, and the talks between Diablo and Milim. When he points at something you were not given, search a word or two here before saying it is not there.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "a few words naming what he means"}},
            "required": ["query"],
        },
    },
])


TALK = owner.fill_all({
    personas.DIABLO: {
        "name": "talk_to_milim",
        "description": "Talk to Milim, his other assistant, directly, and get her answer back. She answers from her own session and memory, in her own voice; nothing either of you says here is spoken to {owner} or sent to his phone. Use it when he tells you to talk to her or ask her something, when she handled something you need to know more about, or when the two of you should agree on something. Say it plainly, as one message. Her answer comes back as this tool's result; tell {owner} what came of it only when it matters to him. One turn may send her at most three messages.",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string", "description": "what you say to Milim"}},
            "required": ["message"],
        },
    },
    personas.MILIM: {
        "name": "talk_to_diablo",
        "description": "Talk to Diablo, his demon butler and your other half, directly, and get his answer back. He answers from his own session and memory, in his own voice; nothing either of you says here is spoken to {owner} or sent to his phone. Use it when he tells you to talk to Diablo or ask him something, when Diablo handled something you need to know more about, or when the two of you should agree on something. Say it plainly, as one message. His answer comes back as this tool's result; tell {owner} what came of it only when it matters to him. One turn may send him at most three messages.",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string", "description": "what you say to Diablo"}},
            "required": ["message"],
        },
    },
})
TALK_NAMES = {spec["name"]: who for who, spec in TALK.items()}


def me():
    return personas.of(os.environ.get("DIABLO_PERSONA"))


def turn_stamp():
    """Which turn of this session is running, so the hub can count the messages one turn sends."""
    path = os.environ.get("DIABLO_TURN_FILE")
    if not path:
        return ""
    try:
        with open(path) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return path
    return f"{path}:{data.get('ts') if isinstance(data, dict) else ''}"


def talk_to(name, arguments, post=None):
    """A message to the other persona through the hub, which runs her own turn and hands back her answer."""
    caller = me()
    if TALK_NAMES.get(name) != caller:
        return f"{name} is not yours; you are {personas.name(caller)}."
    callee = personas.name(personas.other(caller))
    text = str(arguments.get("message") or arguments.get("text") or "").strip()
    if not text:
        return f"Say what to tell {callee}."
    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    body = {"persona": caller, "text": text[:4000], "conv": os.environ.get("DIABLO_CONVERSATION") or "main",
            "turn": turn_stamp(), "guard": guard_conv()}
    try:
        response = post(f"{devices.public_url()}/v1/personas/talk", headers={"X-Diablo-Token": token}, json=body,
                        timeout=talk.TIMEOUT_S + 30)
    except httpx.HTTPError as error:
        return f"Could not reach the hub to talk to {callee}: {error}"
    if response.status_code != 200:
        return f"The hub refused the talk with {callee} ({response.status_code})."
    data = response.json()
    if data.get("refused"):
        return data["refused"]
    if data.get("reply"):
        return f"{callee} answered: {data['reply']}"
    return f"{callee} could not answer: {data.get('error') or 'no reply'}"


def tools():
    """The tools this server offers: the shared house tools and its own, without those of components
    that are off (hub/components.py)."""
    listed = []
    for entry in agent.TOOLS:
        function = entry.get("function") or {}
        if function.get("name") in SHARED or modules.owner(function.get("name") or "") is not None:
            listed.append({
                "name": function["name"],
                "description": function.get("description", ""),
                "inputSchema": function.get("parameters") or {"type": "object", "properties": {}},
            })
    offered = [tool for tool in listed + EXTRA + [packs.tool_spec(), TALK[me()]] + skillbook.TOOLS + artifacts.TOOLS
               if components.tool_on(tool["name"]) and modules.module_enabled(tool["name"])]
    return [dict(tool, _meta=LOADED_META) if tool["name"] in ALWAYS_LOADED else tool for tool in offered]


def turn_origin():
    """Where the current turn came from, read from this session's own turn file (hub/brains.py writes it
    as each turn starts), so a turn running beside it in another session never changes it."""
    path = os.environ.get("DIABLO_TURN_FILE")
    if path:
        return lockguard.turn_origin(path)
    return str(lockguard.armed(os.environ.get("DIABLO_CONVERSATION") or "main").get("origin") or "")


def guard_conv():
    """The conversation as the lock guard knows this session: a turn beside another has a guard of its own."""
    return os.environ.get("DIABLO_GUARD") or os.environ.get("DIABLO_CONVERSATION") or "main"


def asker():
    """Whose question it is and the turn whose reply carries it."""
    return {"turn": os.environ.get("DIABLO_TURN") or "", "persona": os.environ.get("DIABLO_PERSONA") or ""}


def turn_message():
    """The message the current turn answers, so a fact saved in it can say where it came from."""
    path = os.environ.get("DIABLO_TURN_FILE")
    return lockguard.turn_message(path) if path else None


def write_fact(action, fact_id=None, text=None, tags=(), source=None, reason=None):
    """A change to his memory through the hub, so the apps hear of it at once; straight to the
    database only when the hub is away. A refusal is raised, never written behind the hub's back."""
    token = str(get_config().get("hub_token") or "")
    if action == "save":
        path, body = "/v1/facts", {"text": text, "tags": list(tags), "told": True, "source": source}
    elif action == "forget":
        path, body = f"/v1/facts/{fact_id}/forget", {"reason": reason}
    else:
        path, body = f"/v1/facts/{fact_id}/confirm", {}
    try:
        response = httpx.post(f"{devices.public_url()}{path}", headers={"X-Diablo-Token": token}, json=body, timeout=10)
    except httpx.HTTPError as error:
        logger.info("hub not reachable for the memory write: %s", error)
        return memory.apply(action, fact_id, text=text, tags=tags, source=source, reason=reason)
    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        raise memory.Refused(f"{response.status_code} {response.text[:200]}")
    data = response.json()
    return {"id": data.get("id"), "text": text} if action == "save" else data.get("fact")


def notify(text, kind="report"):
    """Through the hub's POST /v1/notify, so it lands in the app and the phone hears of it at once
    (hub/deliver.py); straight into the main conversation when the hub is away. Both carry the same
    client_id, so a hub that stored it but answered late never leaves two copies."""
    text = str(text or "").strip()[:3900]
    if not text:
        return "nothing to send"
    token = str(get_config().get("hub_token") or "")
    client_id = "notify-" + uuid.uuid4().hex
    try:
        response = httpx.post(f"{devices.public_url()}/v1/notify", headers={"X-Diablo-Token": token},
                              json={"text": text, "kind": kind, "origin": turn_origin(), "client_id": client_id},
                              timeout=20)
        if response.status_code == 200:
            return "sent to Telegram and the app" if response.json().get("telegram") else "sent to his app"
        logger.info("hub refused the notify (%s): %s", response.status_code, response.text[:200])
    except (httpx.HTTPError, ValueError) as error:
        logger.info("hub not reachable for the notify: %s", error)
    deliver.store(text, kind, client_id=client_id)
    return "saved in his app; the hub did not answer, so his phone gets no ping until he opens it"


def send_voice(text, language):
    text = str(text or "").strip()[:2000]
    language = str(language or "en").strip().lower()[:2] or "en"
    if not text:
        return "nothing to say"
    if not deliver.to_telegram(turn_origin()):
        said = notify(text, "voice")
        return f"{said}, as text: voice notes go to Telegram only on a turn he wrote there"
    token = settings.get("telegram_bot_token")
    chat_id = settings.get("telegram_chat_id")
    if not token or not chat_id:
        return "telegram is not set up, no chat to send to"
    try:
        audio = tts.speak(text, True, language)
    except Exception as error:
        return f"speech failed: {error}"
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendVoice",
            data={"chat_id": int(chat_id)},
            files={"voice": ("voice.ogg", audio, "audio/ogg")},
            timeout=60,
        )
    except httpx.HTTPError as error:
        return f"telegram failed: {error}"
    if response.status_code != 200:
        return f"telegram refused: {response.text[:200]}"
    deliver.store(text, "voice", meta={"voice_reply": True})
    return "voice note sent"


class TaskRefused(RuntimeError):
    pass


def save_task(task_id, fields):
    """Writes a task through the hub, so the apps hear of it at once; straight to the database
    only when the hub is away. A refusal is raised, never written behind the hub's back."""
    token = str(get_config().get("hub_token") or "")
    try:
        response = httpx.post(f"{devices.public_url()}/v1/tasks", headers={"X-Diablo-Token": token},
                              json=dict(fields, id=task_id), timeout=10)
    except httpx.HTTPError as error:
        logger.info("hub not reachable for the task write: %s", error)
        return tasks.save(task_id, fields)
    if 400 <= response.status_code < 500:
        raise TaskRefused(f"the hub refused the task card ({response.status_code}): {response.text[:200]}")
    try:
        if response.status_code == 200:
            return response.json()["task"]
    except (ValueError, KeyError):
        pass
    logger.info("hub failed the task write (%s), writing it here", response.status_code)
    return tasks.save(task_id, fields)


MEANT = re.compile(r"did you mean\W+([\w:-]+)", re.IGNORECASE)


def real_thread_id(env, thread_id):
    """The id T3 knows the thread by. One given without its prefix could never be read, so T3's own
    correction is taken over it."""
    if ":" in thread_id:
        return thread_id
    try:
        t3link.call_tool(env, "t3_thread_read", {"threadId": thread_id, "limit": 1, "maxCharsPerItem": 1, "runLimit": 1}, 10)
    except Exception as error:
        found = MEANT.search(str(error)) if "thread_not_found" in str(error) else None
        return found.group(1) if found else thread_id
    return thread_id


def watch(arguments):
    env = str(arguments.get("environment") or "").strip()
    thread_id = str(arguments.get("thread_id") or "").strip()
    if not env or not thread_id:
        return "environment and thread_id are both needed"
    conv = os.environ.get("DIABLO_CONVERSATION") or "main"
    title = str(arguments.get("title") or "").strip()
    thread_id = real_thread_id(env, thread_id)
    db.add_watch(thread_id, env, title, conv)
    kind = str(arguments.get("kind") or "").strip()
    source = "arg"
    known = db.get_task(thread_id)
    if kind not in tasks.KINDS and known and known.get("kind_source") in ("arg", "project"):
        kind, source = known["kind"], known["kind_source"]
    elif kind not in tasks.KINDS:
        kind, source = tasks.kind_at_watch(env, thread_id)
    fields = {"kind": kind, "kind_source": source, "machine": env, "state": "working", "step": "Starting",
              "source": f"t3:{thread_id}"}
    if title:
        fields["title"] = title
    try:
        task = save_task(thread_id, fields)
    except TaskRefused as error:
        return f"watching {thread_id} on {env}, but {error}"
    when = "when it waits on him or fails" if kind == "self_improvement" else "when it finishes, fails or waits on him"
    return f"watching {thread_id} on {env}; its task card ({task['kind']}) shows him the progress, you get a turn {when}"


def update_task(arguments, writer=None):
    writer = writer or save_task
    task_id = str(arguments.get("id") or "").strip()
    if not task_id and not str(arguments.get("title") or "").strip():
        return "a new task needs a title"
    if task_id and db.get_task(task_id) is None and not str(arguments.get("title") or "").strip():
        return f"no task {task_id}; give a title to create one"
    if arguments.get("kind") and arguments["kind"] not in tasks.KINDS:
        return f"kind is one of {', '.join(tasks.KINDS)}"
    if arguments.get("state") and arguments["state"] not in tasks.STATES:
        return f"state is one of {', '.join(tasks.STATES)}"
    fields = {key: arguments[key] for key in ("title", "kind", "state", "step", "result", "machine") if arguments.get(key) is not None}
    links = {key: arguments[key] for key in ("pr", "issue", "thread") if arguments.get(key)}
    if links:
        fields["links"] = links
    if arguments.get("question"):
        options = arguments.get("options")
        if not isinstance(options, list) or not 2 <= len(options) <= tasks.OPTIONS_MAX:
            return "a question needs a list of two to four options"
        if fields.get("state", "waiting") != "waiting":
            return "a question goes on a waiting card; leave state out or give waiting"
        ask = tasks.clean_ask({"question": arguments["question"], "options": options,
                               "recommended": arguments.get("recommended")})
        if not ask or len(ask["options"]) != len(options):
            return "a question needs two to four options, each a short label"
        fields["ask"] = ask
        fields["state"] = "waiting"
    known = db.get_task(task_id) if task_id else None
    state = fields.get("state") or (known or {}).get("state")
    if state == "waiting" and not fields.get("ask") and not (known or {}).get("ask"):
        return "a waiting card needs the question it waits on: give question, options and recommended"
    if not task_id:
        fields.setdefault("kind", "partner")
        fields.setdefault("source", "tool")
    task = writer(task_id or tasks.new_id(), fields)
    return f"task {task['id']} saved: {task['state']}, {task['kind']}. Its card shows it; no need to tell him"


def ask_through_hub(name, arguments, conv, post=None):
    """ask_user and cancel_question go through the hub, so the apps hear of the question at once; straight to
    the database only when the hub cannot be reached at all, never after it may have stored the question."""
    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    if name == "ask_user":
        url, body = f"{devices.public_url()}/v1/questions", dict(arguments, conv=conv, origin=turn_origin(), **asker())
    else:
        url, body = f"{devices.public_url()}/v1/questions/cancel", {"conv": conv, "id": arguments.get("id")}
    try:
        response = post(url, headers={"X-Diablo-Token": token}, json=body, timeout=10)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        logger.info("hub not reachable for %s: %s", name, error)
        return questions.call(name, arguments, conv)
    except httpx.HTTPError as error:
        logger.info("hub did not confirm %s: %s", name, error)
        return (f"the hub did not confirm it ({type(error).__name__}); it may have the question already. "
                "Do not ask again this turn; end it with one short line.")
    if response.status_code == 400 and name == "ask_user":
        try:
            return f"not asked: {response.json().get('detail')}"
        except ValueError:
            return "not asked: the hub refused it"
    if response.status_code != 200:
        logger.info("hub refused %s (%s)", name, response.status_code)
        return f"not done: the hub answered {response.status_code}"
    found = (response.json() or {}).get("question")
    if name == "ask_user":
        return questions.tool_text(found)
    return f"question {found['id']} withdrawn" if found else "no pending question to withdraw"


def artifact_through_hub(name, arguments, conv, post=None):
    """An artifact tool, run in the hub so the apps hear of the change at once; straight on the database only
    when the hub cannot be reached at all, never after it may have saved the version."""
    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    body = {"name": name, "arguments": arguments, "conv": conv, **asker()}
    try:
        response = post(f"{devices.public_url()}/v1/artifacts/tool", headers={"X-Diablo-Token": token}, json=body, timeout=30)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        logger.info("hub not reachable for %s: %s", name, error)
        return artifacts.call(name, arguments, conv, **asker())
    except httpx.HTTPError as error:
        logger.info("hub did not confirm %s: %s", name, error)
        return (f"the hub did not confirm it ({type(error).__name__}); it may be saved already. "
                "Look with artifact_find before you try again.")
    if response.status_code != 200:
        return f"not done: the hub answered {response.status_code}"
    return str((response.json() or {}).get("text") or "")


def hub_question(card, conv, ttl_s=None, post=None):
    """Asks a question the hub built itself, like a purchase's approval card, through the hub so the apps
    hear of it at once. The stored question, or None when it may not have been asked."""
    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    body = dict(card, conv=conv, origin=turn_origin(), ttl_s=ttl_s, **asker())
    try:
        response = post(f"{devices.public_url()}/v1/questions", headers={"X-Diablo-Token": token}, json=body, timeout=10)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        logger.info("hub not reachable for a question: %s", error)
        try:
            return questions.ask(conv, card, ttl_s=ttl_s, origin=turn_origin())
        except ValueError:
            return None
    except httpx.HTTPError as error:
        logger.info("hub did not confirm a question: %s", error)
        return None
    if response.status_code != 200:
        logger.info("hub refused a question (%s)", response.status_code)
        return None
    try:
        return (response.json() or {}).get("question")
    except ValueError:
        return None


def restart_text(verdict):
    lines = []
    if verdict.get("restarting"):
        lines.append("Restart scheduled. It happens once this reply is finished and nothing else is going on; the session resumes and you get a turn afterwards.")
    elif verdict.get("safe"):
        lines.append("Safe to restart now (dry run, nothing scheduled).")
    else:
        lines.append("Not restarting. Reasons: " + "; ".join(verdict.get("reasons") or ["unknown"]) + ". Try again later.")
    running = [t for t in verdict.get("threads") or [] if t.get("status") == "running"]
    if running:
        lines.append("Watched T3 threads running, ask them before a restart: " + "; ".join(
            f"{t['title']} ({t['thread_id']} on {t['environment']})" for t in running))
    return "\n".join(lines)


def screen_call(path, body=None, method="POST"):
    """One of the hub's /v1/screen routes: (None, its answer) when it worked, else (why not, {})."""
    token = str(get_config().get("hub_token") or "")
    try:
        url, headers = f"{devices.public_url()}{path}", {"X-Diablo-Token": token}
        if method == "GET":
            response = httpx.get(url, headers=headers, timeout=20)
        else:
            response = httpx.post(url, headers=headers, json=body, timeout=20)
    except httpx.HTTPError as error:
        return f"could not reach the hub: {error}", {}
    if response.status_code == 200:
        try:
            reply = response.json()
        except ValueError:
            reply = {}
        return None, reply if isinstance(reply, dict) else {}
    try:
        detail = response.json()
        return str(detail.get("detail") if isinstance(detail, dict) else detail), {}
    except ValueError:
        return response.text[:200], {}


def screen_post(path, body):
    """POSTs to one of the hub's /v1/screen routes; None when it worked, else why not."""
    return screen_call(path, body)[0]


def tagged_marks(kind, title, source=None):
    """A send for marks beats that names the thing drawn to the hub's on-screen store
    (hub/onscreen.py): kind on every beat, title and source on the first. got["id"] is its number."""
    got = {}

    def send(body):
        meta = {"kind": kind}
        if "id" not in got:
            meta["title"] = title
            if source is not None:
                meta["source"] = source
        failed, reply = screen_call("/v1/screen/marks", {**body, "item": meta})
        if not failed and reply.get("item"):
            got["id"] = reply["item"]
        return failed

    return send, got


def numbered(text, got):
    return f"{text} It is #{got['id']} on screen." if got.get("id") else text


def show_on_screen(arguments):
    body = {key: arguments[key] for key in ("title", "big", "lines", "html", "sections", "code", "color", "size", "ttl") if arguments.get(key) is not None}
    if isinstance(body.get("lines"), str):
        body["lines"] = [body["lines"]]
    failed, reply = screen_call("/v1/screen", {**body, "item": {"source": dict(body)}})
    if failed:
        return failed if failed.startswith("could not") else f"not shown: {failed}"
    got = {"id": reply.get("item")}
    if body.get("code"):
        return numbered("shown on his desktop.", got)
    size = "large" if body.get("sections") else body.get("size") or "small"
    return numbered("shown in the central card." if size == "large" else "shown beside the orb; he can say enlarge this.", got)


def calendar_show(arguments):
    try:
        card = modules.calendar.screen(arguments.get("variant"))
    except modules.calendar.PlanError as error:
        return f"not shown: {error}"
    failed, reply = screen_call("/v1/screen", {**card, "item": {"source": dict(card)}})
    if failed:
        return failed if failed.startswith("could not") else f"not shown: {failed}"
    return numbered("the calendar is open in the central card.", {"id": reply.get("item")})


def open_settings(arguments):
    page = str(arguments.get("page") or "settings")
    failed = screen_post("/v1/screen/open", {"page": page})
    if failed:
        return failed if failed.startswith("could not") else f"not opened: {failed}"
    if page == "history":
        return "opened the History tab"
    if page == "tasks":
        return "opened Tasks"
    return "opened Settings at Your voice" if page == "voice" else "opened your Settings"


def keep_sound_up(arguments):
    keep = arguments.get("on")
    keep = True if keep is None else bool(keep)
    failed = screen_post("/v1/ears/duck", {"keep_up": keep})
    if failed:
        return failed if failed.startswith("could not") else f"not changed: {failed}"
    return "the sound stays up for the rest of this conversation" if keep else "other sound is turned down again while you talk"


CALL_VERBS = {"status": ["status"], "answer": ["answer"], "decline": ["decline"], "hangup": ["hangup"],
              "mute": ["mute", "on"], "unmute": ["mute", "off"], "dial": ["dial"]}


def desk_call(arguments):
    """Runs presence/call.py on the desktop box, which drives the call over PipeWire's telephony service."""
    from . import desktop

    action = str(arguments.get("action") or "status")
    argv = CALL_VERBS.get(action)
    if argv is None:
        return f"unknown action {action}"
    argv = list(argv)
    if action == "dial":
        number = "".join(str(arguments.get("number") or "").split())
        if not number:
            return "say which number to call"
        argv.append(number)
    try:
        done = desktop.desktop_run(["python3", "-I", "presence/call.py", *argv], timeout=20)
    except desktop.Unreachable as error:
        return str(error)
    line = desktop.last_json(done.stdout)
    try:
        got = json.loads(line) if line else {}
    except ValueError:
        got = {}
    if not got:
        said = (done.stdout or done.stderr).strip().splitlines()
        return (said[-1] if said else "the desk said nothing")[:300]
    if not got.get("ok"):
        return f"not done: {got.get('error') or 'failed'}"
    if action == "status":
        c = got.get("call")
        if not c:
            return "no call"
        who = c.get("name") or c.get("number") or "unknown caller"
        return f"{c.get('state')} call with {who}" + (", muted" if c.get("muted") else "")
    if action == "dial":
        return f"calling {got.get('dialing')}"
    if action in ("mute", "unmute"):
        return "muted" if got.get("muted") else "unmuted"
    return {"answer": "answered", "decline": "declined", "hangup": "hung up"}[action]


CLIP_TYPES = (".wav", ".mp3", ".ogg", ".oga", ".opus", ".flac", ".m4a", ".aac")
CLIPS_MAX = 20
CLIPS_MAX_BYTES = 100 * 1024 * 1024
DESK_CLIPS = ".cache/diablo/clips"


def play_at_desk(arguments, run=None):
    """Copies clips from this box to the desktop box and hands them to the ears (voice.quiet clip),
    which play them through the same speaker queue as his replies. A path not on this box is taken
    as one already on the desktop box; the ears say when it is not there either."""
    from . import desktop

    files = arguments.get("files")
    if isinstance(files, str):
        files = [files]
    if not isinstance(files, list) or not files:
        return "give files, the clips to play"
    if len(files) > CLIPS_MAX:
        return f"at most {CLIPS_MAX} clips at once"
    paths = []
    for raw in files:
        path = os.path.abspath(os.path.expanduser(str(raw)))
        if not path.lower().endswith(CLIP_TYPES):
            return f"{os.path.basename(path)} is not an audio file this can play"
        paths.append(path)
    here = [p for p in paths if os.path.isfile(p)]
    if sum(os.path.getsize(p) for p in here) > CLIPS_MAX_BYTES:
        return "the clips are over 100 MB together"
    run = run or subprocess.run
    host = desktop.desktop_host()
    if socket.gethostname() == host or not here:
        targets = paths
    else:
        folder = f"{DESK_CLIPS}/{uuid.uuid4().hex[:12]}"
        ssh = ["-o", "ConnectTimeout=8", "-o", "BatchMode=yes"]
        targets = []
        try:
            made = run(["ssh", *ssh, host, f"mkdir -p {shlex.quote(folder)}"], capture_output=True, text=True, timeout=20)
            if made.returncode != 0:
                return f"could not reach {host}: {(made.stderr or '').strip()[-200:]}"
            for i, path in enumerate(paths):
                if path not in here:
                    targets.append(path)
                    continue
                safe = re.sub(r"[^\w.-]", "_", os.path.basename(path))
                target = f"{folder}/{i:02d}-{safe}"
                sent = run(["scp", "-q", *ssh, path, f"{host}:{target}"], capture_output=True, text=True, timeout=120)
                if sent.returncode != 0:
                    return f"could not copy {os.path.basename(path)} to {host}: {(sent.stderr or '').strip()[-200:]}"
                targets.append(f"~/{target}")
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"could not copy the clips to {host}: {error}"
    try:
        done = desktop.desktop_run(["python3", "-m", "voice.quiet", "clip", *targets], timeout=40, run=run)
    except desktop.Unreachable as error:
        return str(error)
    line = desktop.last_json(done.stdout)
    try:
        got = json.loads(line) if line else {}
    except ValueError:
        got = {}
    if not got.get("ok"):
        return f"not played: {got.get('why') or (done.stderr or 'the desk said nothing').strip()[-200:]}"
    seconds = float(got.get("seconds") or 0)
    count = f"{len(paths)} clips" if len(paths) > 1 else "the clip"
    return f"playing {count} at the desk, {seconds:.1f} s in all; your spoken reply waits until they are over"


def review_wake_clips(arguments, run=None):
    """One step of the near miss review, run in the ears on the desktop box (voice/nearmiss.py), which
    hold the clips: they never leave that box."""
    from . import desktop

    action = str(arguments.get("action") or "next")
    clip = str(arguments.get("id") or "").strip()
    if action in ("yes", "no", "skip") and not clip:
        return f"{action} needs the id of the clip he just heard"
    try:
        done = desktop.desktop_run(["python3", "-m", "voice.quiet", "review", action, *([clip] if clip else [])],
                                   timeout=40, run=run)
    except desktop.Unreachable as error:
        return str(error)
    line = desktop.last_json(done.stdout)
    try:
        got = json.loads(line) if line else {}
    except ValueError:
        got = {}
    if not got:
        return f"not done: {(done.stderr or 'the desk said nothing').strip()[-200:]}"
    return review_text(action, got)


def review_text(action, got):
    """What the ears answered to one step, as the model reads it."""
    said, name = [], lambda word: str(word or "").capitalize()
    if got.get("filed"):
        said.append(f"filed as {'him saying' if got['filed'] == 'yes' else 'not'} {name(got.get('word'))}")
    elif action == "skip" and got.get("ok"):
        said.append("left for later")
    clip, left, skipped = got.get("clip") or {}, int(got.get("left") or 0), int(got.get("skipped") or 0)
    if not got.get("ok"):
        said.append(f"{'the next clip did not play' if got.get('filed') else 'not done'}: {got.get('why') or 'the ears refused'}")
        if clip:
            said.append(f"the clip he heard last is {clip['id']}, heard as {name(clip.get('word'))}, and waits for his answer")
        return "; ".join(said)
    if clip:
        why = "the name was clear but the voice check doubted it was him" if clip.get("why") == "voice" else \
            f"score {float(clip.get('score') or 0):.2f}"
        said.append(f"playing clip {clip['id']}, heard as {name(clip.get('word'))}, {why}, {left} left counting this one. "
                    f"Ask him if that was him saying {name(clip.get('word'))}")
    elif got.get("done"):
        said.append(f"nothing new left to play, {skipped} skipped for later" if skipped else "no recordings are waiting")
    else:
        said.append(f"{left} waiting, {skipped} of them skipped" if skipped else f"{left} waiting")
    return "; ".join(said)


def window_verb(verb, arguments):
    """Runs voice/window.py on the desktop box: the one place focus and stage are done."""
    from . import desktop

    target = " ".join(str(arguments.get("target") or "").split())
    if verb == "focus" and not target:
        return "say which window to focus"
    try:
        done = desktop.desktop_run([".venv-voice/bin/python", "-m", "voice.window", verb, target], timeout=30)
    except desktop.Unreachable as error:
        return str(error)
    said = (done.stdout or done.stderr).strip().splitlines()
    return (said[-1] if said else f"{verb} said nothing")[:300]


HANDS_WINDOW = {"type": "string", "description": "front (the default), a window address, or part of an app class or title"}
HANDS = owner.fill_all([
    {
        "name": "desktop_front",
        "description": "What has the focus on {owner}'s desktop right now: the focused window's app class, title, address, pid and box in screen pixels, its monitor and scale, and whether the screen is locked. It takes about 50 ms; use it to see where you are before you act.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "read_window",
        "description": "Read a window on {owner}'s desktop through accessibility: numbered controls (role, name, value, states such as focused or checked, box as [x, y, w, h] in global screen pixels) and the visible text. Use it for the exact controls of a form or a list. To press something whose words you can see, skip this and call act_on_desktop with click_text. Ids stay valid for act_on_desktop's click step while the window does not change. Chromium and Electron apps often show no controls; click_text and find_on_screen then read the screen by OCR.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "window": HANDS_WINDOW,
                "max": {"type": "integer", "description": "most controls to list, 300 when left out"},
            },
        },
    },
    {
        "name": "find_on_screen",
        "description": "Where some visible words are on {owner}'s desktop, in global screen pixels: the window's accessibility names first, OCR of the window when they miss. Returns matches with x, y, w, h and source. Only for positions without acting: to click words, call act_on_desktop with click_text straight away.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "the words to find"},
                "window": HANDS_WINDOW,
                "all": {"type": "boolean", "description": "also run OCR when accessibility already found it"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "act_on_desktop",
        "description": "Do a task on {owner}'s desktop using real user input only (smooth visible mouse movement, clicks, wheel scroll, and keyboard events; never hyprctl dispatch, xdg-open, playerctl, or accessibility actions). Steps run in order and stop at the first failure. The result holds the front window, controls, text and recorded input events. Steps: {do: focus} brings the window forward via real keys/mouse; {do: click_text, text, near?, button?, double?} moves the mouse visibly to visible words and clicks; {do: click, id, name?} moves the mouse visibly to a control from read_window and clicks; {do: click_at, x, y}; {do: fill, field?, text} clicks the field, selects all and types; {do: type, text}; {do: key, key} such as ctrl+t, ctrl+l, Return or super+1; {do: scroll, direction, amount?}; {do: open, target} opens a URL in the browser via Ctrl+T/Ctrl+L/typing/Return or an app via the launcher keybind; {do: wait, seconds} up to 5. To play a video or open a site, finish the whole flow through the UI (pick a sensible video and click play, never stop at a channel page). Risky clicks (delete, remove, pay, buy, send, sign out, uninstall, transfer) return needs_confirm until {owner} says yes. Nothing runs while the screen is locked.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "window": HANDS_WINDOW,
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "do": {"type": "string", "enum": ["focus", "click_text", "click", "click_at", "fill", "type", "key", "scroll", "open", "wait"]},
                            "text": {"type": "string"},
                            "near": {"type": "string"},
                            "field": {"type": "string"},
                            "id": {"type": "integer"},
                            "name": {"type": "string"},
                            "x": {"type": "integer"},
                            "y": {"type": "integer"},
                            "button": {"type": "string", "enum": ["left", "right", "middle"]},
                            "double": {"type": "boolean"},
                            "key": {"type": "string"},
                            "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
                            "amount": {"type": "integer"},
                            "target": {"type": "string"},
                            "seconds": {"type": "number"},
                            "confirmed": {"type": "boolean"},
                        },
                        "required": ["do"],
                    },
                },
            },
            "required": ["steps"],
        },
    },
    {
        "name": "computer_audit",
        "description": "Read recent local computer-control audit records (partials, final transcript, transcript gaps, understood goal, timed actions with real input events, checked end state, and done/partly_done/failed verdict).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "last": {"type": "integer", "description": "how many recent records to return, default 10"},
            },
        },
    },
])
EXTRA += HANDS
HANDS_COMMANDS = {"desktop_front": "front", "read_window": "ui", "find_on_screen": "find-text", "act_on_desktop": "act", "computer_audit": "audit"}


def hands_argv(name, arguments):
    """The diablo-hands command line for one hands tool call."""
    command = HANDS_COMMANDS[name]
    if command == "audit":
        argv = ["audit"]
        if arguments.get("last"):
            argv += ["--last", str(int(arguments["last"]))]
        return argv
    target = " ".join(str(arguments.get("window") or "").split())
    argv = [command] + (["--window", target] if target and command != "front" else [])
    if command == "ui" and arguments.get("max"):
        argv += ["--max", str(int(arguments["max"]))]
    if command == "find-text":
        text = " ".join(str(arguments.get("text") or "").split())
        if not text:
            raise ValueError("say what text to find")
        argv += (["--all"] if arguments.get("all") else []) + ["--", text]
    if command == "act":
        steps = arguments.get("steps")
        if not steps:
            raise ValueError("give the steps to run")
        argv += ["--steps", steps if isinstance(steps, str) else json.dumps(steps, ensure_ascii=False)]
    return argv


def hands(name, arguments):
    """Runs diablo-hands on the desktop box and hands back its one JSON line as is."""
    from . import desktop

    try:
        argv = hands_argv(name, arguments)
    except (TypeError, ValueError) as error:
        return json.dumps({"error": str(error)})
    try:
        done = desktop.desktop_run(["./deploy/diablo-hands", *argv], timeout=120 if argv[0] == "act" else 40)
    except desktop.Unreachable as error:
        return json.dumps({"error": str(error)})
    line = desktop.last_json(done.stdout)
    if line:
        return line[:60000]
    said = (done.stderr or done.stdout or "").strip().splitlines()
    return json.dumps({"error": (said[-1] if said else f"diablo-hands exited {done.returncode}")[:300]})


POINT_TOOL = owner.fill_all({
    "name": "point_on_screen",
    "description": (
        "Point at things on {owner}'s real screen while you talk at his desk: a ring round a control, an arrow to it, "
        "an underline under a sentence, numbered steps. Use it for \"where is the export button\", \"show me how to do X\" "
        "and \"explain this\" about what he is looking at. One call per answer, made before you say the lines: give beats in "
        "order, each a short say line (the words you then speak, a few seconds each) and the marks that go with it. Target a "
        "mark by the words visible on the control or in the text (target {text: \"Export\"}), never by guessing pixels; "
        "window front is the focused window, or name the app; near disambiguates (\"Export\" near \"File\"). All lookups run "
        "at once and the first beat shows as soon as its own targets are found. Kinds: ring and arrow to point at a control, "
        "label for a word or two beside it, num for step n, underline or highlight for text, spotlight to dim all but it, "
        "check and cross for right and wrong. For a walkthrough give each step wait click: it stays until his pointer has "
        "been on the thing and left, and the next step is looked up on the screen as it is then. caption true shows the say "
        "line on screen too, only when he asks for it written. The result says which targets were not found: tell him in a "
        "few words instead of marking. clear true alone takes every mark down."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "beats": {
                "type": "array",
                "description": "in the order you say them; at most 8",
                "items": {
                    "type": "object",
                    "properties": {
                        "say": {"type": "string", "description": "the line you speak during this beat, short"},
                        "marks": {
                            "type": "array",
                            "description": "at most 8",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "kind": {"type": "string", "enum": ["ring", "underline", "arrow", "label", "spotlight", "highlight", "num", "check", "cross"]},
                                    "target": {
                                        "type": "object",
                                        "description": "{text, window?, near?}: the visible words to find, preferred; or {box: {x, y, w, h}} in global screen pixels",
                                        "properties": {
                                            "text": {"type": "string"},
                                            "window": {"type": "string", "description": "front (the default) or the app's name"},
                                            "near": {"type": "string", "description": "other visible words close to it, to pick the right one"},
                                            "box": {"type": "object", "properties": {"x": {"type": "number"}, "y": {"type": "number"}, "w": {"type": "number"}, "h": {"type": "number"}}},
                                        },
                                    },
                                    "text": {"type": "string", "description": "label only: the words beside it, at most 40 characters"},
                                    "n": {"type": "integer", "description": "num only: the step number"},
                                },
                                "required": ["kind", "target"],
                            },
                        },
                        "wait": {"type": "string", "enum": ["click"], "description": "a walkthrough step: hold until he has used it"},
                        "caption": {"type": "boolean", "description": "show the say line on screen as well"},
                    },
                },
            },
            "clear": {"type": "boolean", "description": "take every mark down"},
        },
    },
})
EXTRA.append(POINT_TOOL)


def point_on_screen(arguments, find=None, send=None):
    """Looks the targets up on the desktop and sends the beats to presence as each is ready."""
    from . import desktop, pointing

    if arguments.get("clear") and not arguments.get("beats"):
        failed = screen_post("/v1/screen/marks", {"clear": True})
        return failed or "every mark is down"
    beats = pointing.clean_beats(arguments.get("beats"))
    if not beats:
        return "nothing to point at: give beats, each with marks that have a target"
    if find is None:
        find = pointing.ssh_runner(desktop.desktop_host(), desktop.desktop_repo())
    got = {}
    if send is None:
        send, got = tagged_marks("pointing", beats[0].get("say") or "pointing", {"beats": arguments.get("beats")})
    report = pointing.play(beats, find, send)
    return numbered(pointing.summary(report, beats), got)


DIAGRAM_TOOL = owner.fill_all({
    "name": "draw_diagram",
    "description": (
        "Draw a diagram on {owner}'s real screen piece by piece while you talk, the way a teacher draws on a whiteboard: "
        "box by box and arrow by arrow, each beat drawn while you say its line. Use it for any flow, process, pipeline, "
        "architecture, hierarchy or \"how does X work\" with parts, at his desk. Never write an HTML page for these. One call "
        "per answer, made before you say the lines, and fast: 3 to 6 beats, each a short say line (the words you then speak) "
        "plus the 1 to 3 pieces that line is about. Pieces add up across beats: a later beat adds boxes and arrows, it never "
        "replaces them, so give each node once, in the beat that introduces it. Nodes are {id, label, shape?}: a short id you "
        "reuse in edges, a label of at most 28 characters, shape box (default), round for a start or end, diamond for a "
        "decision or hub. Edges are {from, to, label?} by node id; an arrow can go in the same beat as its new node. A beat's "
        "circle lists node ids to ring by hand for emphasis, the way you would circle the key box on a whiteboard. It is all "
        "drawn by hand, wobbly lines and handwriting, so keep labels short. The "
        "hub lays it out in rows from the sources down (direction down) or in columns left to right (direction right) and "
        "scales it to his monitor. At most 8 beats, 14 nodes, 20 edges. It stays up 45 s after the last beat; the next "
        "drawing, point_on_screen clear, or sending you away takes it down. On a typed turn from his app the same drawing "
        "also lands in his chat as a picture by itself, so never emit it again as a page. 3D stays for things that really "
        "turn in space."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "a few words, written above the drawing"},
            "direction": {"type": "string", "enum": ["down", "right"], "description": "down (default) or right"},
            "beats": {
                "type": "array",
                "description": "in the order you say them; 3 to 6, at most 8",
                "items": {
                    "type": "object",
                    "properties": {
                        "say": {"type": "string", "description": "the line you speak while this beat draws, short"},
                        "nodes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "label": {"type": "string", "description": "at most 28 characters"},
                                    "shape": {"type": "string", "enum": ["box", "round", "diamond"]},
                                },
                                "required": ["id", "label"],
                            },
                        },
                        "edges": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "from": {"type": "string", "description": "a node id"},
                                    "to": {"type": "string", "description": "a node id"},
                                    "label": {"type": "string", "description": "a word or two, at most 28 characters"},
                                },
                                "required": ["from", "to"],
                            },
                        },
                        "circle": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "node ids to circle by hand on this beat: the one piece the line is really about; "
                                           "use it on one or two beats, not every one",
                        },
                    },
                    "required": ["say"],
                },
            },
        },
        "required": ["title", "beats"],
    },
})
EXTRA.append(DIAGRAM_TOOL)

TIMELINE_TOOL = owner.fill_all({
    "name": "show_timeline",
    "description": (
        "Play a visual on {owner}'s real screen, item by item at set times, so it builds up in the order you choose instead "
        "of all at once. Write the whole visual as one JSON document in one call: items in the order they appear, each with "
        "at (milliseconds from the start, never earlier than the item above it; left out, it comes 600 ms after the one above) "
        "and kind. card {title?, text?}: a box with a heading and up to 140 characters. step {text, title?}: a numbered "
        "card, numbered in order. bar {text, value, max?, unit?}: one bar of a chart; bars in a row form one chart scaled to "
        "its largest value or max. label {text, near?}: a short hand-written note under the card, step or bar named in "
        "near, else under the item above it. connector {from?, to?, text?}: an arrow between two items, by default from the "
        "item above it to the one below it. Any item may carry an id for near, from and to; without one its id is its place "
        "in the list, from 1. Top level: items, title?, direction? (right, the default, or down) and hold? (seconds it "
        "stays after the last item, 20 by default). A run of one kind sits on one line and a new kind starts the next. "
        "At most 24 items and 60 s. A bad document is refused with the item and field that is wrong, so fix that and "
        "call again. Use draw_diagram for boxes and arrows you explain beat by beat while you talk; this is for a "
        "visual with its own timing. It only shows on his desktop; for his phone or the browser use emit_object."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "a few words above the visual, at most 60 characters"},
            "direction": {"type": "string", "enum": ["right", "down"]},
            "hold": {"type": "number", "description": "seconds it stays after the last item, 1 to 60"},
            "items": {
                "type": "array",
                "description": "in the order they appear, at most 24",
                "items": {
                    "type": "object",
                    "properties": {
                        "at": {"type": "number", "description": "ms from the start, 0 to 60000"},
                        "kind": {"type": "string", "enum": ["card", "step", "bar", "label", "connector"]},
                        "id": {"type": "string"},
                        "title": {"type": "string", "description": "card or step, at most 40 characters"},
                        "text": {"type": "string"},
                        "value": {"type": "number", "description": "bar"},
                        "max": {"type": "number", "description": "bar"},
                        "unit": {"type": "string", "description": "bar, at most 8 characters"},
                        "near": {"type": "string", "description": "label: the item it sits under"},
                        "from": {"type": "string", "description": "connector"},
                        "to": {"type": "string", "description": "connector"},
                    },
                },
            },
        },
        "required": ["items"],
    },
})
EXTRA.append(TIMELINE_TOOL)


def desktop_screen(run=None):
    """The focused monitor in global logical pixels, from the hands' front on the desktop, or None."""
    from . import desktop, pointing

    try:
        done = desktop.desktop_run([pointing.HANDS, "front"], 8, connect=5, run=run)
    except desktop.Unreachable:
        return None
    try:
        body = json.loads(desktop.last_json(done.stdout) or "{}")
    except ValueError:
        return None
    return body.get("screen") if isinstance(body, dict) else None


def draw_diagram(arguments, screen=None, send=None):
    """Lays the diagram out on the focused monitor and sends every beat at once; presence paces them."""
    from . import diagram

    planned = diagram.plan(arguments, screen if screen is not None else desktop_screen())
    if isinstance(planned, str):
        return planned
    beats, notes = planned
    got = {}
    if send is None:
        send, got = tagged_marks("diagram", str(arguments.get("title") or ""), arguments)
    sent, failed = [], None
    for beat in beats:
        failed = send(beat)
        if failed:
            break
        sent.append(beat["n"])
    return numbered(diagram.summary(sent, beats, notes, failed), got)


def show_timeline(arguments, screen=None, send=None):
    """Checks the timeline, lays it out on the focused monitor and sends it as one beat; presence
    draws each item at its own time."""
    from . import timeline

    doc = timeline.validate(arguments)
    if isinstance(doc, str):
        return f"not shown: {doc}"
    beat = timeline.plan(doc, screen if screen is not None else desktop_screen())
    got = {}
    if send is None:
        send, got = tagged_marks("timeline", str(arguments.get("title") or ""), arguments)
    failed = send(beat)
    return numbered(timeline.summary(doc, failed), got) if not failed else timeline.summary(doc, failed)


ON_SCREEN_TOOL = owner.fill_all({
    "name": "on_screen",
    "description": (
        "What you have up on {owner}'s desktop, and changing it. Everything you draw or show (draw_diagram, "
        "show_timeline, point_on_screen, show_on_screen, the choice cards of ask_user) gets a number and is kept, up "
        "or not. action list: what is up now. history: the last 20 things, up or not, to find \"the diagram from "
        "before\" or \"the choice before\". get: one in full, with the source it was made from. show: put one back up "
        "(seconds it stays, 120 by default, at most 600). hide: take one off his screen; it stays in history. clear: "
        "take everything down. edit: change one and it redraws at once; source is the whole new input in the shape of "
        "the tool that made it (draw_diagram's arguments for a diagram, show_timeline's for a timeline, show_on_screen's "
        "for a card), so get it first and change what he asked. indicator: on true labels everything you drew with its "
        "kind and number on his screen, the same switch as Label drawings and cards in your Settings. place: where your "
        "orb, face, his words and your answer cards sit on his desktop. mode follow keeps them beside his cursor; mode dock "
        "keeps them still in one spot and never moves them with the cursor, the cards growing toward the middle of the screen, "
        "so they stop covering what he clicks while he works with his hands. anchor is one of top-left, top, top-right, left, "
        "right, bottom-left, bottom, bottom-right; with no mode it docks you there. Without mode or anchor it says where you "
        "are now. It is the same switch as Follow the cursor and Dock position in your Settings, and he can drag you to any "
        "other spot himself. text: where your status and written replies go. mode beside, the default, grows the cards out of "
        "your orb; mode panel gives them one fixed panel at the top of the screen he uses, at corner top-left, top or "
        "top-right, and what you point at then stays marked until he closes it or you hide or clear it. Without mode or "
        "corner it says which it is. It is the same switch as Keep replies at the top in your Settings. When he says take that down or remove it, hide it; when you are done with something you put up, "
        "hide it."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["list", "history", "get", "show", "hide", "clear", "edit", "indicator", "place", "text"]},
            "id": {"type": "integer", "description": "the item's number, for get, show, hide and edit"},
            "seconds": {"type": "number", "description": "show and edit: how long it stays up, 1 to 600"},
            "source": {"type": "object", "description": "edit: the whole new input of the tool that made it"},
            "on": {"type": "boolean", "description": "indicator: labels on or off"},
            "mode": {"type": "string", "enum": ["follow", "dock", "beside", "panel"],
                     "description": "place: follow his cursor, or dock in one spot. text: beside your orb, or in the panel"},
            "anchor": {"type": "string", "enum": ["top-left", "top", "top-right", "left", "right", "bottom-left", "bottom", "bottom-right"],
                       "description": "place: where to dock"},
            "corner": {"type": "string", "enum": ["top-left", "top", "top-right"], "description": "text: where the panel sits"},
        },
        "required": ["action"],
    },
})
EXTRA.append(ON_SCREEN_TOOL)


def item_line(row):
    state = "up" + (f", {row['left_s']} s left" if "left_s" in row else "") if row.get("visible") else "down"
    title = f' "{row["title"]}"' if row.get("title") else ""
    return f"#{row['id']} {row['kind']}{title}, {state}" + ("" if row.get("editable") else ", not editable")


def edit_body(item, source, screen=None):
    """The edit to POST for one item: the drawing laid out again from its new source, or the card."""
    from . import diagram, timeline

    kind = item["kind"]
    if kind == "diagram":
        planned = diagram.plan(source, screen if screen is not None else desktop_screen())
        if isinstance(planned, str):
            return planned
        return {"action": "edit", "beats": planned[0], "source": source, "title": str(source.get("title") or "")}
    if kind == "timeline":
        doc = timeline.validate(source)
        if isinstance(doc, str):
            return doc
        beat = timeline.plan(doc, screen if screen is not None else desktop_screen())
        return {"action": "edit", "beats": [beat], "source": source, "title": str(source.get("title") or "")}
    if kind in ("card", "panel"):
        card = dict(source)
        if isinstance(card.get("lines"), str):
            card["lines"] = [card["lines"]]
        return {"action": "edit", "card": card, "source": source, "title": str(source.get("title") or "")}
    return f"a {kind} cannot be edited; draw it again instead"


def still_open(question_id):
    """A reminder's card taken off his screen still waits on him, which the answer has to say."""
    return (f"its reminder is still open as question {question_id}: cancel_question {question_id} if he has dealt with it, "
            "otherwise it keeps counting as waiting on him")


def place_line(dock):
    """Where the orb is, in the words the tool answers with."""
    if dock.get("mode") != "dock":
        return "your orb follows his cursor"
    anchor = dock.get("anchor")
    return f"your orb is docked at {anchor}" if anchor else "your orb is docked where he dragged it"


def text_line(text):
    """Where his text goes, in the words the tool answers with."""
    if text.get("mode") != "panel":
        return "your text is beside your orb"
    return f"your text is in the panel at {text.get('corner') or 'top'}"


def on_screen(arguments, screen=None):
    action = str(arguments.get("action") or "list")
    if action in ("list", "history"):
        failed, reply = screen_call("/v1/screen/items" + ("?history=true" if action == "history" else ""), method="GET")
        if failed:
            return failed
        rows = reply.get("items") or []
        labels = "labels on" if reply.get("indicator") else "labels off"
        if reply.get("dock"):
            labels += "; " + place_line(reply["dock"])
        if (reply.get("text") or {}).get("mode") == "panel":
            labels += "; " + text_line(reply["text"])
        if not rows:
            return f"nothing of yours is on his screen ({labels})" if action == "list" else "nothing drawn yet"
        return f"{labels}\n" + "\n".join(item_line(row) for row in rows)
    if action == "clear":
        failed, reply = screen_call("/v1/screen/clear", {})
        if failed:
            return failed
        hidden = reply.get("hidden") or []
        took = "took down " + ", ".join(f"#{n}" for n in hidden) if hidden else "nothing was up"
        return "\n".join([took] + [still_open(q) for q in reply.get("open_questions") or []])
    if action == "place":
        body = {key: arguments[key] for key in ("mode", "anchor") if arguments.get(key)}
        if body:
            failed, reply = screen_call("/v1/screen/dock", body)
        else:
            failed, reply = screen_call("/v1/screen/items", method="GET")
            reply = reply.get("dock") or {}
        return failed or place_line(reply)
    if action == "text":
        body = {key: arguments[key] for key in ("mode", "corner") if arguments.get(key)}
        if body:
            failed, reply = screen_call("/v1/screen/text", body)
        else:
            failed, reply = screen_call("/v1/screen/items", method="GET")
            reply = reply.get("text") or {}
        return failed or text_line(reply)
    if action == "indicator":
        failed, reply = screen_call("/v1/screen/indicator", {"on": bool(arguments.get("on"))})
        return failed or ("labels on: everything you drew shows its kind and number" if reply.get("indicator") else "labels off")
    try:
        item_id = int(arguments.get("id"))
    except (TypeError, ValueError):
        return f"{action} needs the item's number in id; list or history shows them"
    if action == "get":
        failed, reply = screen_call(f"/v1/screen/items/{item_id}", method="GET")
        return failed or json.dumps(reply, ensure_ascii=False)[:12000]
    if action in ("show", "hide"):
        failed, reply = screen_call(f"/v1/screen/items/{item_id}", {"action": action, "seconds": float(arguments.get("seconds") or 0)})
        return failed or "\n".join([item_line(reply)] + [still_open(q) for q in [reply.get("open_question")] if q])
    if action == "edit":
        source = arguments.get("source")
        if not isinstance(source, dict):
            return "edit needs source: the whole new input of the tool that made it"
        failed, item = screen_call(f"/v1/screen/items/{item_id}", method="GET")
        if failed:
            return failed
        body = edit_body(item, source, screen)
        if isinstance(body, str):
            return f"not changed: {body}"
        body["seconds"] = float(arguments.get("seconds") or 0)
        failed, reply = screen_call(f"/v1/screen/items/{item_id}", body)
        return f"not changed: {failed}" if failed else "changed and drawn again: " + item_line(reply)
    return "action is list, history, get, show, hide, clear, edit, indicator, place or text"


def restart(arguments):
    token = str(get_config().get("hub_token") or "")
    body = {
        "reason": str(arguments.get("reason") or ""),
        "conv": os.environ.get("DIABLO_CONVERSATION") or "main",
        "dry_run": bool(arguments.get("dry_run")),
    }
    try:
        response = httpx.post(f"{devices.public_url()}/v1/restart", headers={"X-Diablo-Token": token}, json=body, timeout=20)
    except httpx.HTTPError as error:
        return f"could not reach the hub to ask: {error}. Not restarting."
    if response.status_code != 200:
        return f"the hub refused the restart check ({response.status_code}). Not restarting."
    return restart_text(response.json())


WAKE_KEY = "wake.pending"


def send_wake():
    from . import boot

    return boot.send_wake()


def wake(arguments):
    desktop = fleet.by_role("desktop")
    then = str(arguments.get("then") or "").strip()
    if not then:
        return f"say what to carry on with once {desktop or 'the desktop'} is up"
    if not desktop:
        return "no desktop in DIABLO_FLEET to wake"
    if t3link.is_up(desktop, fresh=True):
        return f"{desktop} is already up; t3-{desktop} tools load on your next turn if they are missing now"
    if not send_wake():
        return "could not send the wake-on-LAN packet from this hub"
    conv = os.environ.get("DIABLO_CONVERSATION") or "main"
    pending = json.loads(settings.get(WAKE_KEY) or "[]")
    pending.append({"then": then[:2000], "conv": conv, "created": time.time()})
    settings.set_setting(WAKE_KEY, json.dumps(pending[-5:]))
    return f"wake packet sent; you get a new turn when {desktop}'s T3 is up (usually 1 to 2 minutes). Tell {owner.called()} and end your turn."


def call(name, arguments):
    conv = os.environ.get("DIABLO_CONVERSATION") or "main"
    off = components.why_off(name) if not (components.tool_on(name) and modules.module_enabled(name)) else ""
    if off:
        return off
    refused = (lockguard.refusal(name, guard_conv(), "mcp", arguments) or character.refusal(name, guard_conv(), arguments, "mcp")
               or streamer.refusal(name, guard_conv(), arguments, "mcp"))
    if refused:
        return refused
    if name == "t3_where":
        return t3link.where()
    if name == "load_pack":
        return packs.tool(arguments)
    if name == "pair_device":
        return devices.pair_text(devices.mint())
    if name == "list_devices":
        return devices.devices_text()
    if name == "revoke_device":
        device_id = int(arguments.get("id") or 0)
        done = devices.revoke(device_id)
        return devices.revoked_text(done) if done else f"no device {device_id}"
    if name == "wake_desktop":
        return wake(arguments)
    if name == "notify":
        return notify(arguments.get("text"))
    if name == "show_on_screen":
        return show_on_screen(arguments)
    if name == "calendar_show":
        return calendar_show(arguments)
    if name == "open_settings":
        return open_settings(arguments)
    if name == "keep_sound_up":
        return keep_sound_up(arguments)
    if name == "guests":
        return character.guest_order(arguments.get("present", True), arguments.get("hours"),
                                     guard_conv())
    if name == "streamer_mode":
        return streamer.order(arguments.get("state"), guard_conv())
    if name == "desk_call":
        return desk_call(arguments)
    if name == "play_at_desk":
        return play_at_desk(arguments)
    if name == "review_wake_clips":
        return review_wake_clips(arguments)
    if name in ("focus_window", "stage_window"):
        return window_verb(name.split("_")[0], arguments)
    if name in HANDS_COMMANDS:
        return hands(name, arguments)
    if name == "point_on_screen":
        return point_on_screen(arguments)
    if name == "draw_diagram":
        return draw_diagram(arguments)
    if name == "show_timeline":
        return show_timeline(arguments)
    if name == "on_screen":
        return on_screen(arguments)
    if name == "send_voice":
        return send_voice(arguments.get("text"), arguments.get("language"))
    if name == "watch_t3_thread":
        return watch(arguments)
    if name == "update_task":
        return update_task(arguments)
    if name == "thread_history":
        from . import threads
        return threads.history(arguments.get("query"), persona=os.environ.get("DIABLO_PERSONA"))
    if name == "restart_self":
        return restart(arguments)
    if name in TALK_NAMES:
        return talk_to(name, arguments)
    if name in skillbook.TOOL_NAMES:
        return skillbook.call(name, arguments)
    if name in artifacts.TOOL_NAMES:
        return artifact_through_hub(name, arguments, conv)
    if name in ("ask_user", "cancel_question"):
        return ask_through_hub(name, arguments, os.environ.get("DIABLO_CONVERSATION") or "main")
    if name in purchase.TOOL_NAMES:
        return purchase.call(name, arguments, ask=lambda card, ttl_s: hub_question(card, conv, ttl_s),
                             look=questions.get, save_task=save_task, conv=conv)
    if modules.owner(name) is not None:
        return modules.call(name, arguments)
    if name in memory.TOOLS:
        return memory.tool(name, arguments, source=turn_message(), write=write_fact, persona=os.environ.get("DIABLO_PERSONA"))
    if name == "choose_voice":
        spoken = bool(lockguard.armed(guard_conv()).get("spoken"))
        return voicebook.choose(arguments, os.environ.get("DIABLO_PERSONA"), turn=turn_message() if spoken else None)
    if name == "catalogue_voice":
        return voicebook.add(arguments, os.environ.get("DIABLO_PERSONA"))
    if name in SHARED:
        return agent._call_tool(name, arguments, {"workspace": os.environ.get("DIABLO_WORKSPACE") or "scratch"})
    return f"unknown tool {name}"


def handle(request):
    method = request.get("method")
    params = request.get("params") or {}
    if method == "initialize":
        return {
            "protocolVersion": params.get("protocolVersion") or "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        }
    if method == "tools/list":
        return {"tools": tools()}
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        started = time.monotonic()
        try:
            text = str(call(name, arguments))
            failed = False
        except Exception as error:
            logger.exception("tool %s failed", name)
            text = f"tool error: {error}"
            failed = True
        logger.info("%s %.1fs -> %s", name, time.monotonic() - started, text[:160])
        return {"content": [{"type": "text", "text": text}], "isError": failed}
    if method == "ping":
        return {}
    raise LookupError(method)


def serve(stdin=sys.stdin, stdout=sys.stdout):
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            continue
        if "id" not in request:
            continue
        try:
            reply = {"jsonrpc": "2.0", "id": request["id"], "result": handle(request)}
        except LookupError:
            reply = {"jsonrpc": "2.0", "id": request["id"], "error": {"code": -32601, "message": f"no method {request.get('method')}"}}
        stdout.write(json.dumps(reply) + "\n")
        stdout.flush()


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    db.init(DB_PATH)
    serve()


if __name__ == "__main__":
    main()
