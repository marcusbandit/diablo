"""What a turn shows beside its words, for the bubbles beside the orb (presence/, docs/presence.md, Pictures and
objects in the bubbles).

A reply carries `visuals`: the pictures on this machine its text points at, a Markdown image or a picture's path, then every
object the brain drew with emit_object, in order. An address in the text stays a link, since showing it would load it. A picture is
{"kind": "image", "path" | "url" | "file", "caption"}; any other visual is the object as it is stored with the reply.
His own line carries the pictures he attached, from the file store. They are for the eye: unspoken() takes every
picture out of a text before it reaches a voice.
"""

import re

IMAGE_TYPES = ("png", "jpg", "jpeg", "gif", "webp", "svg", "bmp")
_EXT = "|".join(IMAGE_TYPES)
_FENCED = re.compile(r"```.*?```", re.S)
_MARKDOWN = re.compile(r"!\[([^\]\n]*)\]\(\s*(?:<([^>\n]+)>|((?:[^()\n]|\([^()\n]*\)|\()*?))(?:\s+\"[^\"\n]*\")?\s*\)")
_LINK = re.compile(r"(?<!!)\[([^\]\n]+)\]\([^)\n]*\)")
_URL = re.compile(rf"(?<![\w/])(https?://[^\s()<>\"'`]+?\.(?:{_EXT})(?:\?[^\s()<>\"'`]*[^\s()<>\"'`.,;:!?])?)(?=$|[\s)\]>\"'`.,;:!?])", re.I)
_PATH = re.compile(rf"(?<![\w/:.~-])((?:~|/)[^\s()<>\"'`]*?[^\s()<>\"'`/]\.(?:{_EXT}))(?=$|[\s)\]>\"'`.,;:!?])", re.I)
IMAGES_MOST = 6
VISUALS_MOST = 8
CAPTION_CHARS = 200
# The colours of the desktop's cards (presence/Style.qml), for a page drawn in one (voice/visuals.py, hub/parts/artifacts/page.py).
THEME = {"bg": "#0f1114", "raised": "#181b1f", "sunken": "#08090b", "ink": "#f1ebe4", "muted": "#a3abb5", "faint": "#6b7480",
         "line": "#262b31", "accent": "#a98fe0", "ok": "#63c7a4", "warn": "#e9b44c", "fail": "#f4708f"}


def _source(src):
    src = str(src or "").strip()
    if src.lower().startswith(("https://", "http://")):
        return {"url": src}
    if src.lower().startswith("file://"):
        src = src[len("file://"):]
    if src.startswith(("/", "~")):
        return {"path": src}
    return None


def _image(src, caption=""):
    where = _source(src)
    if where is None:
        return None
    return {"kind": "image", **where, "caption": " ".join(str(caption or "").split())[:CAPTION_CHARS]}


def _key(visual):
    return visual.get("file") or visual.get("url") or visual.get("path")


def images_in(text):
    """The pictures on this machine a text points at, in the order it names them, each once: Markdown images first in
    place, then bare paths that end in a picture's type. Code in fences is never searched."""
    text = _FENCED.sub(" ", str(text or ""))
    found = []
    for match in _MARKDOWN.finditer(text):
        image = _image(match.group(2) or match.group(3), match.group(1))
        if image is not None and "path" in image:
            found.append((match.start(), image))
    rest = _URL.sub(lambda m: " " * len(m.group(0)), _MARKDOWN.sub(lambda m: " " * len(m.group(0)), text))
    for match in _PATH.finditer(rest):
        found.append((match.start(), _image(match.group(1))))
    out, seen = [], set()
    for _, image in sorted(found, key=lambda pair: pair[0]):
        if _key(image) not in seen:
            seen.add(_key(image))
            out.append(image)
    return out[:IMAGES_MOST]


def _object(obj):
    if not isinstance(obj, dict) or not str(obj.get("kind") or ""):
        return None
    if obj.get("kind") != "image":
        return dict(obj)
    out = {"kind": "image", "caption": " ".join(str(obj.get("caption") or obj.get("title") or "").split())[:CAPTION_CHARS]}
    for key in ("file", "url", "path"):
        if str(obj.get(key) or "").strip():
            out[key] = str(obj[key]).strip()
            break
    else:
        return None
    if obj.get("name"):
        out["name"] = str(obj["name"])
    if obj.get("private"):
        out["private"] = True
    return out


def of_reply(text, objects=()):
    """A reply's visuals: the pictures in its text, then its objects, a picture the text already named once."""
    out = images_in(text)
    seen = {_key(v) for v in out}
    for obj in objects or ():
        visual = _object(obj)
        if visual is None:
            continue
        if visual["kind"] == "image" and _key(visual) in seen:
            named = next(v for v in out if _key(v) == _key(visual))
            named["caption"] = named["caption"] or visual["caption"]
            continue
        seen.add(_key(visual))
        out.append(visual)
    return out[:VISUALS_MOST]


def of_files(records):
    """The pictures among a line's attached files (hub/files.py records), by their id in the file store."""
    out = []
    for record in records or ():
        kind = str((record or {}).get("media_type") or "")
        if kind.startswith("image/") and record.get("id"):
            out.append({"kind": "image", "file": str(record["id"]), "name": str(record.get("name") or ""), "caption": ""})
    return out[:IMAGES_MOST]


def _before(pattern):
    """The pattern with the spaces before it, so nothing is left hanging where a picture stood."""
    return re.compile(r"[ \t]*" + pattern.pattern, pattern.flags)


def unspoken(text):
    """The text without its pictures: no Markdown image, image address or picture path is ever said."""
    text = _LINK.sub(r"\1", _before(_MARKDOWN).sub("", str(text or "")))
    return _before(_PATH).sub("", _before(_URL).sub("", text))
