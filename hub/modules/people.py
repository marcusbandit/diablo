"""People: the photos of the people in his life, found by face, named by him (docs/people.md).

The index lives on the box that holds his photos, the desktop box unless the people.host setting
names another, and runs there as deploy/diablo-people (people/). The hub reaches it over ssh the
way the hands tools do, and nothing of it leaves his machines. A photo it hands back is put in the
hub's file store, and the turn that asked shows it as a picture in the chat and by the orb: the tool
keeps it here and the turn claims it when it ends, the way questions are claimed.
"""

import base64
import fcntl
import json
import os
import time
from pathlib import Path

from .. import desktop, files, settings

ID = "people"
TITLE = "People"
WRITES = ()
CACHES = ()

SHOWN = Path(os.environ.get("DIABLO_PEOPLE_SHOWN") or Path.home() / ".local" / "state" / "diablo" / "people-shown.json")
KEEP_S = 900
COMMAND = "deploy/diablo-people"
SHOW_MOST = 6
UNNAMED_MOST = 5
TIMEOUT_S = 120
CHAT = "chat:"

TOOLS = [
    {
        "name": "people_show",
        "description": "Show him photos of a person in his life: the best few from his own pictures and the ones sent in chat, "
                       "drawn in the chat and by your orb, where a tap opens one full screen. Use it whenever he asks to see "
                       "someone (show me Toby, what does Anna look like, a picture of my brother) and then reply in one short "
                       "line at most, never describing the photos. Give the name as he said it; other names he gave a person "
                       "work too. When nobody has that name, the answer says who comes close: ask him with ask_user which he "
                       "meant, or offer people_unnamed so he can name them.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "the person, as he named them"},
                "count": {"type": "integer", "description": "how many photos, 1 to 6, 4 when left out"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "people_list",
        "description": "Who has a name in his photos, with their other names and how many photos each is in, and how many "
                       "groups of faces still have no name. Use it when he asks who you know by face, or before naming "
                       "someone to check the name is not taken.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "people_unnamed",
        "description": "Show him the faces nobody has named yet, biggest group first: each group is one picture of its faces "
                       "side by side, with its group number in the answer. Use it when he wants to name people in his photos "
                       "or asks who you do not know yet. Ask him who each one is, one group at a time; when he says, call "
                       "people_name with the group. Never guess who a face is yourself.",
        "inputSchema": {
            "type": "object",
            "properties": {"count": {"type": "integer", "description": "how many groups, 1 to 5, 1 when left out"}},
        },
    },
    {
        "name": "people_name",
        "description": "Name a person in his photos, only from his own words. With group: the group of faces from "
                       "people_unnamed is this person (that's Toby). With file: a picture he sent shows this person (this "
                       "photo is Toby); when the picture has several faces the answer shows them numbered, so ask him which "
                       "and call again with face. A name that is already someone's joins the two. aliases are other names "
                       "for the same person (Toby for Tobias); with only name and aliases they are added. new_name renames "
                       "the person and keeps the old name as another one.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "the person's name, as he said it"},
                "group": {"type": "integer", "description": "a group number from people_unnamed"},
                "file": {"type": "string", "description": "the id of a picture he attached"},
                "face": {"type": "integer", "description": "which face in that picture, numbered from 1 as the answer showed them"},
                "aliases": {"type": "array", "items": {"type": "string"}, "description": "other names for the same person"},
                "new_name": {"type": "string", "description": "the person's new name"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "people_forget",
        "description": "Forget a person or a photo, only when he asks. name drops the person, every other name of theirs and "
                       "every face of theirs from the index; their photos stay where they are, and a new photo of them comes "
                       "back as an unnamed face. photo drops one picture from the index for good: a photo id from "
                       "people_show or the id of a picture he attached. His own files are never deleted.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "the person to forget"},
                "photo": {"type": "string", "description": "the photo to forget"},
            },
        },
    },
]


def panel(section):
    return []


def host():
    return str(settings.get("people.host") or "").strip() or desktop.desktop_host()


def ask(argv, stdin=None, timeout=TIMEOUT_S, run=None):
    """One diablo-people command on the photo box, as its JSON answer. Raises desktop.Unreachable."""
    if stdin is not None and run is None:
        import subprocess

        def run(full, **kwargs):
            return subprocess.run(full, input=stdin, **kwargs)
    done = desktop.desktop_run([COMMAND, *[str(a) for a in argv]], timeout, host=host(), run=run)
    line = desktop.last_json(done.stdout)
    if not line:
        raise desktop.Unreachable(f"the people index on {host()} gave no answer: {(done.stderr or '').strip()[-300:]}")
    return json.loads(line)


def _locked(handle):
    fcntl.flock(handle, fcntl.LOCK_EX)


def _read(handle):
    handle.seek(0)
    try:
        return json.loads(handle.read() or "[]")
    except ValueError:
        return []


def _write(handle, rows):
    handle.seek(0)
    handle.truncate()
    handle.write(json.dumps(rows))


def _open():
    SHOWN.parent.mkdir(parents=True, exist_ok=True)
    return open(SHOWN, "a+")


def keep_shown(objects, conv=None, turn=None, now=None):
    """Keeps pictures for the reply of the turn that showed them."""
    now = time.time() if now is None else now
    conv = conv or os.environ.get("DIABLO_CONVERSATION") or "main"
    turn = turn if turn is not None else os.environ.get("DIABLO_TURN") or ""
    with _open() as handle:
        _locked(handle)
        rows = [row for row in _read(handle) if now - float(row.get("at") or 0) < KEEP_S]
        rows.append({"conv": conv, "turn": turn, "at": now, "objects": list(objects)})
        _write(handle, rows)


def claim(conv, since, turn=None, now=None):
    """The pictures a turn showed, each handed to one turn only: the ones tagged with its turn, or, when
    untagged, any shown in conv since the turn began."""
    if not SHOWN.exists():
        return []
    now = time.time() if now is None else now
    out, rest = [], []
    with _open() as handle:
        _locked(handle)
        for row in _read(handle):
            if now - float(row.get("at") or 0) >= KEEP_S:
                continue
            mine = row.get("conv") == str(conv or "main") and (
                row.get("turn") == turn if row.get("turn") else float(row.get("at") or 0) >= since - 1)
            (out if mine else rest).append(row)
        _write(handle, rest)
    return [obj for row in out for obj in row["objects"]]


def stored(data, name):
    record = files.save(data, name, "image/jpeg", device="people")
    return {"kind": "image", "file": record["id"], "name": record["name"], "media_type": record["media_type"],
            "size": record["size"], "shown": True, "private": True}


def _count(value, default, most):
    try:
        return max(1, min(most, int(value)))
    except (TypeError, ValueError):
        return default


def _person_line(person):
    others = f" (also {', '.join(person['aliases'])})" if person.get("aliases") else ""
    return f"{person['name']}{others}: {person.get('photos', 0)} photos"


def _unknown(out):
    close = out.get("close") or []
    hint = f" Close names: {', '.join(close)}." if close else " Nobody close either; people_unnamed shows the faces with no name yet."
    return f"Nobody called {out.get('unknown')} in his photos.{hint}"


def show(arguments):
    name = str(arguments.get("name") or "").strip()
    if not name:
        return "Say whose photos to show."
    out = ask(["show", name, "--count", _count(arguments.get("count"), 4, SHOW_MOST)])
    if out.get("unknown"):
        return _unknown(out)
    if out.get("error"):
        return f"The people index could not answer: {out['error']}"
    person, photos = out["person"], out.get("photos") or []
    if not photos:
        return f"{person['name']} has a name but no photo of them is on disk any more."
    shown = []
    for photo in photos:
        visual = stored(base64.b64decode(photo["jpeg"]), f"{photo['id']}.jpg")
        visual["caption"] = person["name"]
        visual["photo"] = photo["id"]
        shown.append(visual)
    keep_shown(shown)
    ids = ", ".join(v["photo"] for v in shown)
    return (f"Showing {len(shown)} photos of {person['name']} in the chat and by your orb (of {person['photos']} he has). "
            f"Photo ids, for people_forget only: {ids}.")


def listing(arguments):
    out = ask(["people"])
    if out.get("error"):
        return f"The people index could not answer: {out['error']}"
    people = out.get("people") or []
    lines = [_person_line(p) for p in people] or ["Nobody has a name yet."]
    lines.append(f"{out.get('unnamed', 0)} groups of faces have no name yet.")
    return "\n".join(lines)


def unnamed(arguments):
    out = ask(["unnamed", "--count", _count(arguments.get("count"), 1, UNNAMED_MOST)])
    if out.get("error"):
        return f"The people index could not answer: {out['error']}"
    groups = out.get("groups") or []
    if not groups:
        return "Every face in his photos that shows up more than once has a name."
    shown, lines = [], []
    for group in groups:
        visual = stored(base64.b64decode(group["sheet"]), f"group-{group['id']}.jpg")
        visual["caption"] = f"Group {group['id']}, in {group['photos']} photos"
        shown.append(visual)
        lines.append(f"group {group['id']}: in {group['photos']} photos")
    keep_shown(shown)
    return f"Showing {len(groups)} of {out.get('unnamed', len(groups))} unnamed groups: " + "; ".join(lines) + ". Ask him who each is."


def _picture(file_id):
    record = files.get(file_id)
    if record is None:
        raise LookupError(f"no attached file {str(file_id)[:40]}")
    if not str(record.get("media_type") or "").startswith("image/"):
        raise LookupError(f"{record['name']} is not a picture")
    return Path(record["path"]).read_bytes(), float(record.get("created") or 0)


def name(arguments):
    person = " ".join(str(arguments.get("name") or "").split())
    if not person:
        return "Say the person's name."
    aliases = [str(a) for a in arguments.get("aliases") or [] if str(a).strip()]
    extra = [arg for alias in aliases for arg in ("--alias", alias)]
    if arguments.get("new_name"):
        out = ask(["rename", person, arguments["new_name"]])
    elif arguments.get("file"):
        try:
            data, taken = _picture(str(arguments["file"]))
        except LookupError as error:
            return str(error)
        face = ["--face", int(arguments["face"])] if arguments.get("face") else []
        out = ask(["photo-is", person, "--base64", "--ref", CHAT + str(arguments["file"]), "--taken", f"{taken:.0f}", *face, *extra],
                  stdin=base64.b64encode(data).decode("ascii"))
        if out.get("ask"):
            visual = stored(base64.b64decode(out["sheet"]), "faces.jpg")
            visual["caption"] = f"Which one is {person}?"
            keep_shown([visual])
            return f"The picture has {out['faces']} faces, shown numbered from 1. Ask him which is {person}, then call again with face."
        if out.get("faces") == 0:
            return "No face in that picture is clear enough to know again."
    elif arguments.get("group") not in (None, ""):
        out = ask(["name", int(arguments["group"]), person, *extra])
    elif aliases:
        out = ask(["alias", person, *aliases])
    else:
        return "Give a group from people_unnamed, a picture he sent, other names or a new name."
    if out.get("unknown"):
        return _unknown(out)
    if out.get("error"):
        return f"Not named: {out['error']}"
    return "Named. " + _person_line(out["person"])


def forget(arguments):
    if arguments.get("photo"):
        out = ask(["forget-photo", str(arguments["photo"]).removeprefix(CHAT)])
        if out.get("error"):
            return f"Not forgotten: {out['error']}"
        return "That photo is out of the index for good; the file itself is untouched."
    if arguments.get("name"):
        out = ask(["forget-person", str(arguments["name"])])
        if out.get("unknown"):
            return _unknown(out)
        if out.get("error"):
            return f"Not forgotten: {out['error']}"
        return f"Forgot {out['forgot']['name']}: the name and {out['forgot']['faces']} faces are gone from the index."
    return "Say which person or which photo to forget."


CALLS = {"people_show": show, "people_list": listing, "people_unnamed": unnamed, "people_name": name, "people_forget": forget}


def call(tool, arguments):
    try:
        return CALLS[tool](arguments or {})
    except desktop.Unreachable as error:
        return f"The people index is out of reach: {error}. It lives on {host()}; try again once that box is up."
    except (ValueError, OSError) as error:
        return f"The people index failed: {error}"
