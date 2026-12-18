"""Where the photos come from, and the scan that indexes what is new in them.

pictures: the folders in people.toml's roots, ~/Pictures when it names none, walked without following
links into other places. chat: the pictures Marcus sent the hub, from its file store over the tailnet
with the box's hub token (GET /v1/people/chat-images, then GET /v1/files/<id>), copied here because the
hub keeps files for 90 days. A file seen before with the same size and time is not read again.
"""

import fnmatch
import json
import os
import ssl
import sys
import time
import tomllib
import urllib.parse
import urllib.request
from pathlib import Path

PICTURE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp"}
SMALLEST = 12 * 1024
LARGEST = 60 * 1024 * 1024


def config_dir():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "diablo"


def settings():
    """people.toml beside the hub's config: roots, exclude (glob patterns on the path) and chat (on or off)."""
    try:
        body = tomllib.loads((config_dir() / "people.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        body = {}
    roots = [Path(os.path.expanduser(r)) for r in body.get("roots") or []] or [Path.home() / "Pictures"]
    return {"roots": roots, "exclude": list(body.get("exclude") or []), "chat": body.get("chat", True)}


def hub_access():
    """The hub's address and the box's machine token, as config.toml holds them for the voice side."""
    url = os.environ.get("DIABLO_PEOPLE_HUB_URL", "")
    token = os.environ.get("DIABLO_PEOPLE_HUB_TOKEN", "")
    if not (url and token):
        try:
            body = tomllib.loads((config_dir() / "config.toml").read_text())
        except (OSError, tomllib.TOMLDecodeError):
            body = {}
        url, token = url or str(body.get("hub_url") or ""), token or str(body.get("hub_token") or "")
    return url.rstrip("/"), token


def pictures(roots, exclude=()):
    """(path, mtime, size) of every picture under the roots, newest folders first."""
    for root in roots:
        if not root.is_dir():
            continue
        for folder, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(folder, d)))
            for name in names:
                path = os.path.join(folder, name)
                if Path(name).suffix.lower() not in PICTURE_TYPES or name.startswith("."):
                    continue
                if any(fnmatch.fnmatch(path, pattern) for pattern in exclude):
                    continue
                try:
                    info = os.stat(path, follow_symlinks=False)
                except OSError:
                    continue
                if os.path.islink(path) or not SMALLEST <= info.st_size <= LARGEST:
                    continue
                yield path, info.st_mtime, info.st_size


def _get(url, token, timeout=30):
    request = urllib.request.Request(url, headers={"X-Diablo-Token": token})
    with urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context()) as response:
        return response.read()


def chat_images(url, token, since, fetch=_get):
    body = json.loads(fetch(f"{url}/v1/people/chat-images?since={urllib.parse.quote(str(since))}", token))
    return list(body.get("images") or [])


def scan(index, sources=("pictures", "chat"), limit=0, budget_s=0, log=None, fetch=_get, now=time.time):
    """Indexes what is new. limit stops after that many new pictures, budget_s after that many seconds;
    the next scan goes on from there. The counts."""
    log = log or (lambda line: print(line, file=sys.stderr, flush=True))
    conf = settings()
    started = now()
    counts = {"looked": 0, "new": 0, "faces": 0, "failed": 0, "chat": "off"}

    def spent():
        return (limit and counts["new"] >= limit) or (budget_s and now() - started > budget_s)

    if "pictures" in sources:
        for path, mtime, size in pictures(conf["roots"], conf["exclude"]):
            if spent():
                break
            counts["looked"] += 1
            if index.seen("pictures", path, mtime, size):
                continue
            try:
                data = Path(path).read_bytes()
            except OSError:
                counts["failed"] += 1
                continue
            try:
                _, new = index.add(data, "pictures", path, path=path, mtime=mtime)
            except Exception as error:
                index.failed("pictures", path, mtime, size, error)
                log(f"could not index {path}: {type(error).__name__}")
                counts["failed"] += 1
                continue
            counts["new"] += 1
            counts["faces"] += len(new)
            if counts["new"] % 100 == 0:
                log(f"{counts['new']} new pictures, {counts['faces']} faces")
    if "chat" in sources and conf["chat"] and not spent():
        url, token = hub_access()
        if url and token:
            try:
                since = float(index.meta("chat_since", "0") or 0)
                for item in sorted(chat_images(url, token, since, fetch), key=lambda i: float(i.get("created") or 0)):
                    if spent():
                        break
                    ref = f"chat:{item['id']}"
                    counts["looked"] += 1
                    if not index.seen("chat", ref):
                        try:
                            data = fetch(f"{url}/v1/files/{urllib.parse.quote(str(item['id']))}", token)
                            _, new = index.add(data, "chat", ref, mtime=float(item.get("created") or 0), keep_copy=True)
                        except Exception as error:
                            index.failed("chat", ref, item.get("created"), item.get("size"), error)
                            counts["failed"] += 1
                            new = None
                        if new is not None:
                            counts["new"] += 1
                            counts["faces"] += len(new)
                    index.set_meta("chat_since", str(float(item.get("created") or 0)))
                counts["chat"] = "read"
            except (OSError, ValueError, KeyError) as error:
                counts["chat"] = f"unreachable: {type(error).__name__}"
        else:
            counts["chat"] = "no hub address or token"
    counts["joined"] = index.merge_close()
    index.drop_empty()
    index.set_meta("last_scan", str(now()))
    counts["seconds"] = round(now() - started, 1)
    return counts
