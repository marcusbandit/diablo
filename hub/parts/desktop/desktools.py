"""What the brain does at his desk: windows, calls, sound, and the hands on his apps."""

import json
import os
import re
import shlex
import socket
import uuid

from ... import deskbox, jobs, owner, sandbox

HANDS_WINDOW = {"type": "string", "description": "front (the default), a window address, or part of an app class or title"}

TOOLS = owner.fill_all([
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
        "description": "Do a task on {owner}'s desktop using real user input only (smooth visible mouse movement, clicks, wheel scroll, and keyboard events; never hyprctl dispatch, xdg-open, playerctl, or accessibility actions). Steps run in order and stop at the first failure. The result holds the front window, controls, text and recorded input events. Steps: {do: focus} brings the window forward via real keys/mouse; {do: click_text, text, near?, button?, double?} moves the mouse visibly to visible words and clicks; {do: click, id, name?} moves the mouse visibly to a control from read_window and clicks; {do: click_at, x, y}; {do: fill, field?, text} clicks the field, selects all and types; {do: type, text}; {do: key, key} such as ctrl+t, ctrl+l, Return or super+1; {do: scroll, direction, amount?}; {do: open, target} opens a URL in the browser via Ctrl+T/Ctrl+L/typing/Return or an app via the launcher keybind; {do: wait, seconds} up to 5. To play a video or open a site, finish the whole flow through the UI (pick a sensible video and click play, never stop at a channel page). In a job {owner} ordered, also when he only says to go on, its ordinary steps run without a card (opening a site or app, clicking, choosing an account, filling in, next, verify, tabs, scrolling, closing a tab you opened); when a card is needed, put every step you can foresee in that one call. A [[code:...]] place holder from mail_read in a type or fill text is typed as the login code it stands for, only in an ordinary step of that job and only on a page of the site that mailed it. Risky clicks (delete, remove, pay, buy, send to somebody, sign out, uninstall, transfer) return needs_confirm until {owner} says yes. Nothing runs while the screen is locked.",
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
                "ask_first": {"type": "boolean", "description": "true when an answer said to ask him first: the step then waits for his yes"},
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

CALL_VERBS = {"status": ["status"], "answer": ["answer"], "decline": ["decline"], "hangup": ["hangup"],
              "mute": ["mute", "on"], "unmute": ["mute", "off"], "dial": ["dial"]}


def desk_call(arguments):
    """Runs presence/call.py on the desktop box, which drives the call over PipeWire's telephony service."""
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
        done = deskbox.run(["python3", "-I", "presence/call.py", *argv], timeout=20)
    except deskbox.Unreachable as error:
        return str(error)
    line = deskbox.last_json(done.stdout)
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
    here = [p for p in paths if os.path.isfile(sandbox.outside(p))]
    if sum(os.path.getsize(sandbox.outside(p)) for p in here) > CLIPS_MAX_BYTES:
        return "the clips are over 100 MB together"
    host = deskbox.host_name()
    if socket.gethostname() == host or not here:
        targets = [sandbox.outside(p) for p in paths]
    else:
        folder = f"{DESK_CLIPS}/{uuid.uuid4().hex[:12]}"
        targets = []
        try:
            made = deskbox.shell(f"mkdir -p {shlex.quote(folder)}", timeout=20, host=host, run=run)
            if made.returncode != 0:
                return f"could not reach {host}: {(made.stderr or '').strip()[-200:]}"
            for i, path in enumerate(paths):
                if path not in here:
                    targets.append(path)
                    continue
                safe = re.sub(r"[^\w.-]", "_", os.path.basename(path))
                target = f"{folder}/{i:02d}-{safe}"
                sent = deskbox.copy(path, target, timeout=120, host=host, run=run or sandbox.run)
                if sent.returncode != 0:
                    return f"could not copy {os.path.basename(path)} to {host}: {(sent.stderr or '').strip()[-200:]}"
                targets.append(f"~/{target}")
        except deskbox.Unreachable as error:
            return f"could not copy the clips to {host}: {error.__cause__}"
    try:
        done = deskbox.run(["python3", "-m", "voice.quiet", "clip", *targets], timeout=40, run=run)
    except deskbox.Unreachable as error:
        return str(error)
    line = deskbox.last_json(done.stdout)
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
    """One step of the near miss review, run in the ears on the desktop box (voice/modules/nearmiss/nearmiss.py), which
    hold the clips: they never leave that box."""
    action = str(arguments.get("action") or "next")
    clip = str(arguments.get("id") or "").strip()
    if action in ("yes", "no", "skip") and not clip:
        return f"{action} needs the id of the clip he just heard"
    try:
        done = deskbox.run(["python3", "-m", "voice.quiet", "review", action, *([clip] if clip else [])],
                                   timeout=40, run=run)
    except deskbox.Unreachable as error:
        return str(error)
    line = deskbox.last_json(done.stdout)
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
    target = " ".join(str(arguments.get("target") or "").split())
    if verb == "focus" and not target:
        return "say which window to focus"
    try:
        done = deskbox.run([".venv-voice/bin/python", "-m", "voice.window", verb, target], timeout=30)
    except deskbox.Unreachable as error:
        return str(error)
    said = (done.stdout or done.stderr).strip().splitlines()
    return (said[-1] if said else f"{verb} said nothing")[:300]


def window_tool(name, arguments):
    return window_verb(name.split("_")[0], arguments)


HANDS_COMMANDS = {"desktop_front": "front", "read_window": "ui", "find_on_screen": "find-text", "act_on_desktop": "act", "computer_audit": "audit"}


OLD_HANDS = "unrecognized arguments: --job"


def hands_argv(name, arguments, job=False):
    """The diablo-hands command line for one hands tool call. job: an act call that runs as an ordinary step of his job."""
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
        argv += ["--steps", steps if isinstance(steps, str) else json.dumps(steps, ensure_ascii=False)] + (["--job"] if job else [])
    return argv


def hands(name, arguments, ctx=None):
    """Runs diablo-hands on the desktop box and hands back its one JSON line as is. A login code granted to the job he ordered is typed
    where its place holder stands, and taken out of whatever comes back (hub/jobs.py)."""
    conv = getattr(ctx, "conv", None) or "main"
    try:
        acting = name == "act_on_desktop"
        job = acting and jobs.covers(conv, jobs.DESK, arguments)
        argv = hands_argv(name, jobs.fill_codes(conv, arguments) if acting else arguments, job=job)
    except LookupError as error:
        return json.dumps({"error": str(error)})
    except (TypeError, ValueError) as error:
        return json.dumps({"error": str(error)})
    said = ran(argv)
    if job and old_hands(said):
        # The desk's hands are older than --job and cannot check the step for the job. Sent again with ask_first it is no ordinary step,
        # so the gate weighs it as before jobs and the hands keep their own checks.
        if jobs.PLACED.search(json.dumps(arguments.get("steps"), ensure_ascii=False)):
            return json.dumps({"error": "the hands on the desk are older than the hub, so a login code cannot be typed for the job until the desk's checkout is updated"})
        return json.dumps({"error": "the hands on the desk are older than the hub and cannot check this step for the job; nothing ran. Call act_on_desktop "
                                    "again with the same window and steps and ask_first true, so it waits for his yes"})
    return jobs.hide_codes(conv, said)


def old_hands(said):
    """Whether diablo-hands on the desk refused --job, being older than it."""
    try:
        found = json.loads(said)
    except ValueError:
        return False
    return isinstance(found, dict) and str(found.get("error") or "").endswith(OLD_HANDS)


def ran(argv):
    """diablo-hands' one JSON line for a command line, or its error."""
    try:
        done = deskbox.run(["./deploy/diablo-hands", *argv], timeout=120 if argv[0] == "act" else 40)
    except deskbox.Unreachable as error:
        return json.dumps({"error": str(error)})
    line = deskbox.last_json(done.stdout)
    if line:
        return line[:60000]
    said = (done.stderr or done.stdout or "").strip().splitlines()
    return json.dumps({"error": (said[-1] if said else f"diablo-hands exited {done.returncode}")[:300]})
