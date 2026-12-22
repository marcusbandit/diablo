"""What the brain puts on his screen: cards, marks, diagrams, timelines, and what is up there now."""

import json

import httpx

from ... import deskbox, devices, owner, parts
from . import diagram, onscreen, pointing, timeline
from ...config import get_config
from .monitor import desktop_screen


TOOLS = owner.fill_all([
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
    },
    {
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
    },
    {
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
    },
    {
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
    },
])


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
    (hub/parts/desktop/onscreen.py): kind on every beat, title and source on the first. got["id"] is its number."""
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
        card = parts.ask("calendar card", arguments.get("variant"))
    except ValueError as error:
        return f"not shown: {error}"
    if card is None:
        return "not shown: this hub keeps no calendar"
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


def point_on_screen(arguments, find=None, send=None):
    """Looks the targets up on the desktop and sends the beats to presence as each is ready."""
    if arguments.get("clear") and not arguments.get("beats"):
        failed = screen_post("/v1/screen/marks", {"clear": True})
        return failed or "every mark is down"
    beats = pointing.clean_beats(arguments.get("beats"))
    if not beats:
        return "nothing to point at: give beats, each with marks that have a target"
    if find is None:
        find = pointing.ssh_runner(deskbox.host_name(), deskbox.repo_path())
    got = {}
    if send is None:
        send, got = tagged_marks("pointing", beats[0].get("say") or "pointing", {"beats": arguments.get("beats")})
    report = pointing.play(beats, find, send)
    return numbered(pointing.summary(report, beats), got)


def draw_diagram(arguments, screen=None, send=None):
    """Lays the diagram out on the focused monitor and sends every beat at once; presence paces them."""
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
    doc = timeline.validate(arguments)
    if isinstance(doc, str):
        return f"not shown: {doc}"
    beat = timeline.plan(doc, screen if screen is not None else desktop_screen())
    got = {}
    if send is None:
        send, got = tagged_marks("timeline", str(arguments.get("title") or ""), arguments)
    failed = send(beat)
    return numbered(timeline.summary(doc, failed), got) if not failed else timeline.summary(doc, failed)


def item_line(row):
    state = "up" + (f", {row['left_s']} s left" if "left_s" in row else "") if row.get("visible") else "down"
    title = f' "{row["title"]}"' if row.get("title") else ""
    return f"#{row['id']} {row['kind']}{title}, {state}" + ("" if row.get("editable") else ", not editable")


def edit_body(item, source, screen=None):
    """The edit to POST for one item: the drawing laid out again from its new source, or the card."""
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
