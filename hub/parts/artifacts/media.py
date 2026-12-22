"""The pictures and videos of the artifacts (docs/artifacts.md, Pictures and videos).

A version of a picture or a video says in JSON what it shows and names the file behind it. The file itself is a row
of its own here, kept as text: the standby pulls rows as text (hub/changes.py) and the nightly copy takes the whole
database, so a picture gets to both without a way of its own. It is named by what is in it, so a version that is
restored names the same file, and nothing ever changes or takes out a row.

The apps, and the chat apps, get one through GET /v1/files/{id} like a file he sent (the "stored file" hook).
"""

import base64
import hashlib
import json
import logging
import os
import re
import subprocess
import tempfile
import time

from ... import db, files, images

logger = logging.getLogger(__name__)

KINDS = ("image", "video")
MOST = {"image": 12 * 1024 * 1024, "video": 30 * 1024 * 1024}
ENDS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "video/mp4": "mp4", "video/webm": "webm"}
SMALL_ENOUGH = 700_000
WORDS_MOST = 3000
STILL_WIDE = 640
ID = re.compile(r"[0-9a-f]{24}")


class MediaProblem(ValueError):
    pass


def media_type(data):
    """The type of a picture or a video from its first bytes, or None."""
    head = bytes(data[:16])
    if head[4:8] == b"ftyp":
        return "video/mp4"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "video/webm"
    return images.media_type(data)


def smaller(data):
    """A big PNG as a JPEG, which is a tenth of it. One that can be seen through stays as it is, and so does any other type."""
    if len(data) <= SMALL_ENOUGH or images.media_type(data) != "image/png" or data[25] not in (0, 2, 3):
        return data
    try:
        import imageio_ffmpeg

        done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", "pipe:0", "-frames:v", "1", "-q:v", "2", "-f", "image2",
                               "-c:v", "mjpeg", "pipe:1"], input=data, capture_output=True, timeout=30)
    except (ImportError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        logger.info("a picture stays a PNG: %s", type(error).__name__)
        return data
    return done.stdout if done.returncode == 0 and done.stdout[:2] == b"\xff\xd8" else data


def still(data):
    """How a video starts, as a small JPEG for a list, or empty bytes where that cannot be made."""
    try:
        import imageio_ffmpeg

        # Some videos keep their table of contents at the end, so it is read from a file and not from a pipe.
        with tempfile.NamedTemporaryFile() as handle:
            handle.write(data)
            handle.flush()
            done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", handle.name, "-frames:v", "1", "-vf", f"scale='min({STILL_WIDE},iw)':-2",
                                   "-q:v", "4", "-f", "image2", "-c:v", "mjpeg", "pipe:1"], capture_output=True, timeout=30)
    except (ImportError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        logger.info("a video has no still: %s", type(error).__name__)
        return b""
    return done.stdout if done.returncode == 0 and images.media_type(done.stdout) == "image/jpeg" else b""


def keep(kind, data, now=None):
    """Stores the bytes and returns what a version says of them: media, type, width, height and bytes, and for a video the
    file of its still. Raises MediaProblem."""
    data = smaller(bytes(data or b"")) if kind == "image" else bytes(data or b"")
    found = media_type(data)
    if found not in ENDS or not found.startswith(kind):
        raise MediaProblem(f"that is no {kind} the hub can keep")
    if len(data) > MOST[kind]:
        raise MediaProblem(f"the {kind} is {len(data):,} bytes and the limit is {MOST[kind]:,}")
    width, height = images.image_size(data) or (0, 0)
    row = {"id": _name(data), "type": found, "width": width, "height": height, "size": len(data),
           "data": base64.b64encode(data).decode(), "created": time.time() if now is None else now}
    put(row)
    poster = still(data) if kind == "video" else b""
    return {"media": row["id"], "type": found, "width": width, "height": height, "bytes": len(data),
            **({"poster": keep("image", poster, now)["media"]} if poster else {})}


def put(row):
    with db.write() as conn:
        conn.execute("INSERT OR IGNORE INTO artifact_media (id, type, width, height, size, data, created)"
                     " VALUES (:id, :type, :width, :height, :size, :data, :created)", row)


def held(media_id):
    """Whether a file with this name is kept, and as what type."""
    with db.read() as conn:
        row = conn.execute("SELECT type FROM artifact_media WHERE id = ?", (str(media_id or ""),)).fetchone()
    return row["type"] if row else None


def known(data):
    """Whether these bytes are kept already."""
    return bool(held(_name(data)))


def _name(data):
    return hashlib.sha256(data).hexdigest()[:24]


def row(media_id):
    with db.read() as conn:
        found = conn.execute("SELECT * FROM artifact_media WHERE id = ?", (str(media_id or ""),)).fetchone()
    return dict(found) if found else None


def data(media_id):
    found = row(media_id)
    return base64.b64decode(found["data"]) if found else None


def address(media_id):
    """One of them written into an address, for a page that may load nothing, or an empty text when it is not kept."""
    found = row(media_id)
    return f"data:{found['type']};base64,{found['data']}" if found else ""


def spec(content):
    """What a version of a picture or a video says, {} when it is not that."""
    try:
        found = json.loads(content)
    except (TypeError, ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def problem(kind, content):
    """Why this cannot be a version of a picture or a video, or an empty string."""
    found = spec(content)
    if not ID.fullmatch(str(found.get("media") or "")) or not (held(found["media"]) or "").startswith(kind):
        return f"a new version of {'a picture' if kind == 'image' else 'a video'} comes from the tool that makes it"
    if found.get("poster") and not (ID.fullmatch(str(found["poster"])) and (held(found["poster"]) or "").startswith("image")):
        return "the still of that video is missing"
    if len(str(found.get("prompt") or "")) > WORDS_MOST:
        return "the description is too long"
    return ""


def name(title, kind):
    return files.safe_name(f"{' '.join(str(title or '').split())[:80] or 'picture'}.{ENDS.get(kind, 'bin')}")


def folder():
    return files.root().with_name("artifact-media")


def stored(file_id):
    """One of them as a file of the store has it (hub/files.py), written out beside the store the first time."""
    if not ID.fullmatch(str(file_id or "")):
        return None
    with db.read() as conn:
        about = conn.execute("SELECT id, type, size, created FROM artifact_media WHERE id = ?", (file_id,)).fetchone()
    if about is None:
        return None
    path = folder() / f"{file_id}.{ENDS.get(about['type'], 'bin')}"
    if not path.is_file() or path.stat().st_size != about["size"]:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            handle.write(data(file_id))
        os.replace(handle.name, path)
    return {"id": file_id, "name": path.name, "size": about["size"], "media_type": about["type"], "created": about["created"], "device": "",
            "path": str(path)}


# What a standby hands back with an artifact (artifacts.whole and take).

def of_versions(versions):
    """The files the versions name, each once."""
    wanted = dict.fromkeys(str(spec(version["content"]).get(name) or "") for version in versions for name in ("media", "poster"))
    return [found for found in map(row, wanted) if found]


def sound(row):
    """Whether a file from another box is what its name says."""
    if not isinstance(row, dict) or not isinstance(row.get("data"), str) or row.get("type") not in ENDS:
        return False
    try:
        data = base64.b64decode(row["data"], validate=True)
    except ValueError:
        return False
    numbers = all(isinstance(row.get(key), (int, float)) and not isinstance(row.get(key), bool) for key in ("width", "height", "size", "created"))
    return numbers and media_type(data) == row["type"] and _name(data) == row.get("id") and len(data) == row["size"]
