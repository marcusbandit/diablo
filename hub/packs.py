"""The rules and tools that load only when a line needs them, with Jev as the gate (#600).

Everything in the charter is paid for with every message, so it keeps what holds on any turn. What
belongs to one kind of work is a pack: its rules, written in hub/charter.py between @pack lines, and
the exact tools it needs, so one tool search gets them all. A pack goes into the turn's message,
never into the system prompt or the tool list, so the prompt cache holds. A session gets each pack
once (`session.seen`), and again when it starts over or was compacted.

Three things hand out a pack:

    the state of things   forced(): coach mode or a [japanese] note, an open workout, a T3 event,
                          or wake event, work the router hands over, and a line that reports a
                          meal, a drink or a set. Certain, whatever Jev says
    Jev                   questions(): asked in the call he already gets for the line, never in one of
                          its own. Slow or down, the turn goes ahead as it always did
    Diablo himself        the load_pack tool, from the index that is always in the charter

A pick only ever adds: every tool stays behind tool search whatever was picked. What may never wait
for a pick (the locked screen, buying, guests, asking before sending or deleting, his privacy,
languages and manner) stands in the charter itself.

T3 Code keeps growing, so its groups are built from the live tool list of its servers
(hub/t3link.py). A tool nobody filed here yet comes in T3_OTHER with its own description.
"""

import fnmatch
import re

from . import settings

T3_OTHER = "t3-other"
ALWAYS_LOADED = (
    "recall_facts", "save_fact", "forget_fact", "phone_status", "hue_light", "ask_user", "add_reminder", "list_reminders",
    "fleet_where", "t3_where", "watch_t3_thread", "thread_history", "list_tasks", "guests", "now",
    "choose_voice", "japanese_coach", "load_pack",
)
INDEX = {
    "t3": "handing code or project work to T3 Code, and following or steering its threads",
    "mail": "his mail, calendar, Drive, bookings and flights",
    "phone": "making his phone act, calls, alarms, navigation, the running trip, the camera in his room",
    "food": "what he eats and should eat, ordering food",
    "health": "training, sleep, steps and other health numbers",
    "study": "his courses, ECTS and exams, the Diablo calendar",
    "screen": "showing, drawing or pointing on his desktop, where your orb sits, working its windows, keeping other sound up",
    "japanese": "Japanese words, how much of it you use, his practice",
    "voice": "voices and how you sound, recordings of his wake words",
    "fleet": "his machines, shells, waking and shutting down, restarting yourself",
    "people": "photos of people he knows",
    "artifacts": "pages, charts and code he keeps",
    "t3-pulls": "pull requests and their checks, through T3",
    "t3-issues": "issues in a project's tracker, through T3",
    "t3-scheduled": "T3 work that runs on a schedule",
    "t3-threads": "moving, configuring, renaming, waiting for or force stopping a T3 thread, and its attachments",
    "t3-worktrees": "a thread's queued messages, T3 workflows and worktrees",
    "t3-projects": "listing, reading, changing or deleting T3 projects",
    "t3-settings": "T3's own settings, theme, linked machines and MCP servers",
    T3_OTHER: "whatever T3 can do that is not named here",
}
WHEN = {
    "t3": "the line asks to build, fix, change or review code, an app, a website or a project, names T3 or a pull request, or is about a thread: a piece of work a coding agent does, its state, or a message for it",
    "mail": "the line needs his mail, his calendar or plans for a day, a file in his Drive, a booking, a delivery or a flight",
    "phone": "the line wants his phone to do something: call or text someone, navigate, set an alarm or timer, open an app, asks how long the drive or ride he is on right now takes, or wants the camera in his room off or on",
    "food": "the line is about food, drink, a meal, hunger, groceries, ordering, or what he likes and dislikes",
    "health": "the line is about training, exercise, sleep, steps, weight or his body, or reports a set he did, like a number of reps or I did some of these",
    "study": "the line is about his studies: a course, a term, an exam, a grade, ECTS, what his degree still needs or taking an extra year, or names the Diablo calendar; plans for a day alone do not count",
    "screen": "the line wants something shown, drawn or pointed at on his computer screen, a window or a drawing there moved or changed, or a video or music not turned down while he talks",
    "japanese": "the line is about Japanese, words he is learning, or his practice, which is called coach mode",
    "voice": "the line is about how the assistant sounds, its voice, or recordings of its name being said",
    "fleet": "the line is about his computers or servers: whether one is up, waking, shutting down, running a command, or restarting Diablo",
    "people": "the line asks to see a photo or picture of someone, asks who is in a picture, or names, renames or forgets a person in his photos",
    "artifacts": "the line asks to make, change, find or open something he keeps: a web page, a small tool or game, a document, a drawing, a chart, a table or a script, or carries a note naming an artifact",
}
T3_WHEN = {
    "t3-pulls": "pull requests, merging, reviews or CI checks",
    "t3-issues": "issues or tickets in a tracker",
    "t3-scheduled": "a coding agent in T3 Code that should work later or again and again, never a reminder for himself",
    "t3-threads": "renaming, moving, handing over, configuring, waiting for or force stopping a thread, or sending it a file",
    "t3-worktrees": "queued messages, workflows or worktrees",
    "t3-projects": "listing, changing or deleting projects",
    "t3-settings": "the settings, theme, linked machines or MCP servers of T3 Code itself",
}
T3_ALWAYS = (
    "t3_thread_launch", "t3_thread_send", "t3_thread_read", "t3_thread_list", "t3_thread_search", "t3_thread_organize",
    "t3_thread_interrupt", "t3_pending_request", "t3_project_create", "t3_project_clone",
)
T3_GROUPS = {
    "t3-pulls": (
        "pull_request_read", "pull_request_list", "pull_request_create", "pull_request_update", "pull_request_respond",
        "pull_request_review", "pull_request_merge", "ci_logs", "ci_rerun", "link_pull_request", "link_pull_requests",
        "unlink_pull_request", "unlink_pull_requests", "list_thread_pull_requests", "watch_pull_request",
        "unwatch_pull_request", "write_pull_request_guides", "read_pull_request_guide",
    ),
    "t3-issues": (
        "list_issues", "read_issue", "create_issue", "comment_on_issue", "set_issue_state", "link_issue", "unlink_issue",
        "list_thread_issues",
    ),
    "t3-scheduled": ("schedule_task", "list_scheduled_tasks", "delete_scheduled_task", "run_scheduled_task_now"),
    "t3-threads": (
        "t3_thread_update", "t3_thread_wait", "t3_thread_force_stop", "t3_thread_handoff", "t3_thread_configure",
        "t3_thread_transfer", "t3_thread_send_attachments", "t3_attachment_prepare_upload", "t3_attachment_discard",
        "orchestrator_capabilities",
    ),
    "t3-worktrees": ("t3_queue", "t3_workflow", "t3_workflow_stop", "t3_worktree_list"),
    "t3-projects": ("t3_project_list", "t3_project_read", "t3_project_update", "t3_project_delete"),
    "t3-settings": (
        "t3_environment_read", "t3_environment_links", "t3_environment_link", "t3_environment_unlink",
        "t3_environment_preferences_update", "t3_mcp_servers_read", "t3_mcp_server_update", "t3_theme_read", "t3_theme_set",
    ),
}
CALENDAR, DRIVE = ("claude_ai_Google_Calendar", "claude_ai_Google_Drive")
HOUSE = {
    "t3": ("wake_*", "update_task"),
    "mail": ("mail_*", "parcels*", "emit_object"),
    "phone": ("phone_trip", "phone_command", "phone_recipe*", "phone_hooks", "desk_call", "room_camera"),
    "food": ("meal_*", "food_delivery_options", "pizza_size", "grocery_*", "purchase_*"),
    "health": ("workout_*", "health_*"),
    "study": ("study_*", "calendar_*"),
    "screen": ("show_on_screen", "point_on_screen", "draw_diagram", "show_timeline", "on_screen", "open_settings",
               "keep_sound_up", "desktop_front", "read_window", "find_on_screen", "act_on_desktop", "computer_audit", "focus_window", "stage_window"),
    "japanese": ("japanese_level",),
    "voice": ("catalogue_voice", "review_wake_clips", "play_at_desk"),
    "fleet": ("fleet_power", "restart_self", "wake_*", "focus_window", "stage_window"),
    "people": ("people_*",),
    "artifacts": ("artifact_*",),
}
CONNECTED = {
    "mail": tuple(f"mcp__{CALENDAR}__{name}" for name in ("list_events", "create_event", "update_event"))
    + (f"mcp__{DRIVE}__search_files", f"mcp__{DRIVE}__read_file_content"),
}
OTHER_CHARS = 160
NEW_CHARS = 80
NEW_TOOLS = 12
NOT_EATEN = (r"(?:to|been|better|forgotten|planned|thought|hoped|wanted|known|seen|made|done|gone|said|asked|already|never|not|no|enough|"
             r"trouble|fun)\b|(?:an?|the|my|some|two|three)\s+(?:\w+\s+)?(?:meetings?|calls?|class|lessons?|lectures?|exams?|ideas?|"
             r"questions?|problems?|issues?|look|dreams?|nap|day|week|night|time|shower|appointments?|chat|talk|feeling)\b")
ATE = re.compile(rf"\b(?:had(?!\s+(?:{NOT_EATEN}))|ate|eaten|eating|drank|drunk|drinking)\b", re.I)
EXERCISE = r"(?:reps?|sets?|push[ -]?ups?|pull[ -]?ups?|sit[ -]?ups?|squats?|crunches|burpees|lunges)"
SEVERAL = (r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|"
           r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)")
TRAINED = re.compile(rf"\b(?:did|done|finished)\s+(?:(?:another|about|like|only|all)\s+)?{SEVERAL}\b|"
                     rf"\b(?:one|{SEVERAL})\b[^.?!]*\b{EXERCISE}\b|\b{SEVERAL}\s+(?:more\s+|of\s+(?:these|those|them)\s+)?done\b", re.I)
EVENTS = ("[t3 event]", "[wake event]")
YES = "yes"
NONE = "none"
PREFIX = "pack_"
T3_QUESTION = "t3_group"
T3_WORK = ("t3-pulls", "t3-scheduled", "t3-threads", "t3-worktrees")
CONFIDENCE = 0.5


def enabled():
    return str(settings.get("packs.enabled") or "on").strip().lower() not in ("0", "off", "false", "no")


def index():
    """The packs whose components are on (hub/components.py), each with what it is for."""
    from . import components

    return {name: what for name, what in INDEX.items() if components.pack_on(name)}


def questions(live=None):
    """What Jev is asked beside the rest of the line: yes or no for each pack, and which part of T3.
    Tools T3 added that nobody filed here are one more part of it, named by their own descriptions."""
    from . import t3link

    live = t3link.known_tools() if live is None else live
    new = [f"{tool}: {' '.join(str(live[tool] or '').split())[:NEW_CHARS]}" for tool in grouped(live)[T3_OTHER][:NEW_TOOLS]]
    parts = {**T3_WHEN, T3_OTHER: "; ".join(new)} if new else T3_WHEN
    on = index()
    asked = {
        PREFIX + name: {"type": "choice", "instructions": f"Does answering the new line need this: {INDEX[name]}",
                        "criteria": {YES: when, "no": "it does not"}}
        for name, when in WHEN.items() if name in on
    }
    if "t3" not in on:
        return asked
    asked[T3_QUESTION] = {"type": "choice", "instructions": "Which part of T3 Code, the coding agent app, the new line names",
                          "criteria": {**parts, NONE: "none of these, or not about T3 Code at all"}}
    return asked


def picked(answer):
    """The packs Jev picked, [] when he gave no answer."""
    if not answer:
        return []
    on = index()
    names = [name for name in WHEN if name in on and answer.get(PREFIX + name) == YES
             and float(answer.get(f"{PREFIX}{name}_confidence") or 0) >= CONFIDENCE]
    group = answer.get(T3_QUESTION)
    if "t3" in on and (group in T3_WHEN or group == T3_OTHER) and float(answer.get(f"{T3_QUESTION}_confidence") or 0) >= CONFIDENCE:
        if group in T3_WORK and "t3" not in names:
            names.append("t3")
        names.append(group)
    return names


def forced(text="", nihongo="", coaching=False, training=False, handoff=False, machine=False):
    """The packs the state of things calls for, whatever Jev says. A turn the hub wrote itself, a
    machine one, reports no meal and no set."""
    names = []
    if handoff or str(text).lstrip().startswith(EVENTS):
        names.append("t3")
    if nihongo or coaching:
        names.append("japanese")
    if training or (not machine and TRAINED.search(str(text))):
        names.append("health")
    if not machine and ATE.search(str(text)):
        names.append("food")
    on = index()
    return [name for name in names if name in on]


def grouped(live):
    """The live T3 tools, {name: description}, by group. With no list, as with every server down, the
    ones known here. A tool that is neither always named nor filed goes to T3_OTHER."""
    known = {tool for tools in T3_GROUPS.values() for tool in tools} | set(T3_ALWAYS)
    groups = {name: [tool for tool in tools if not live or tool in live] for name, tools in T3_GROUPS.items()}
    groups[T3_OTHER] = [tool for tool in live if tool not in known]
    return groups


def house_tools(name):
    from . import mcp_server

    listed = [tool["name"] for tool in mcp_server.tools() if not tool.get("_meta")]
    found = [tool for pattern in HOUSE.get(name, ()) for tool in listed if fnmatch.fnmatch(tool, pattern)]
    return [f"mcp__diablo__{tool}" for tool in dict.fromkeys(found)]


def render(name, live=None):
    """One pack as it goes into a turn, or "" for a name nobody knows."""
    from . import charter, t3link

    if name not in index():
        return ""
    if name.startswith("t3-"):
        live = t3link.known_tools() if live is None else live
        tools = grouped(live)[name]
        if not tools:
            return f"(Pack {name}: T3 has no such tool right now.)"
        lines = [f"(Pack {name}, {INDEX[name]}. On the server of the machine it is about, in one tool search: select:"
                 + ",".join(f"mcp__t3-<machine>__{tool}" for tool in tools)]
        if name == T3_OTHER:
            lines += [f"- {tool}: {' '.join(str(live[tool] or '').split())[:OTHER_CHARS]}" for tool in tools]
        return "\n".join(lines) + ")"
    tools = house_tools(name) + list(CONNECTED.get(name, ()))
    load = f"\nIts tools, in one tool search: select:{','.join(tools)}" if tools else ""
    return f"(Pack {name}, part of your standing rules and it holds for the rest of this session.\n{charter.packed().get(name, '')}{load})"


def for_turn(names, seen=()):
    """(text, keys) for a turn: the named packs this session was not given yet, and what to note in
    its seen (hub/rolling.py carried) once the turn ran."""
    on = index()
    fresh = [name for name in dict.fromkeys(names) if name in on and ("pack", name) not in seen]
    return "\n".join(render(name) for name in fresh), [("pack", name) for name in fresh]


def named(arguments):
    """The names a load_pack call asks for, as the packs spell them."""
    names = (arguments or {}).get("names") or []
    return [str(name).strip().lower() for name in ([names] if isinstance(names, str) else names)]


def tool(arguments):
    """load_pack: the packs he asks for himself."""
    names, on = named(arguments), index()
    unknown = [name for name in names if name not in on]
    parts = [render(name) for name in names if name in on]
    if unknown or not parts:
        parts.append(f"No pack called {', '.join(unknown) or 'that'}. There are: {', '.join(on)}.")
    return "\n".join(parts)


TOOL = {
    "name": "load_pack",
    "description": "Read the rules and exact tool names of one or more packs from your instructions when the turn did not bring them.",
    "inputSchema": {
        "type": "object",
        "properties": {"names": {"type": "array", "items": {"type": "string", "enum": list(INDEX)}}},
        "required": ["names"],
    },
}


def tool_spec():
    """load_pack as offered now: only the packs whose components are on."""
    names = list(index())
    return dict(TOOL, inputSchema={"type": "object", "properties": {"names": {"type": "array", "items": {"type": "string", "enum": names}}},
                                   "required": ["names"]})
