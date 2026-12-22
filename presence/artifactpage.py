"""The page of an artifact for the web view (webcard.py): its newest version as the hub makes it, or a line that says why
there is none. A card names it "artifact:<id>" where another has the path of a page. Standard library only."""

import json
import re
import urllib.error
import urllib.request

import busy

NAME = re.compile(r"artifact:([0-9a-f]{12})")
MOST = 64 * 1024 * 1024
WAIT_S = 20
WORDS = {
    "loading": "This is still loading.",
    "away": "The hub cannot be reached to load this.",
    "gone": "This was deleted or no longer exists.",
    "failed": "The hub answered, but this failed to load.",
    "empty": "This loaded, but there is nothing to show.",
}


def named(page):
    """The id of the artifact a card names, or an empty text for the path of a page."""
    found = NAME.fullmatch(str(page or ""))
    return found[1] if found else ""


def note(word):
    """A line in the middle of the card. "loading" only shows once it takes a moment."""
    wait = "animation:come 0s .4s both" if word == "loading" else ""
    return ("<!doctype html><meta charset=utf-8><style>@keyframes come{from{opacity:0}}html,body{height:100%;margin:0;background:#0f1114}"
            f"body{{display:flex;align-items:center;justify-content:center;color:#a3abb5;font:20px system-ui,sans-serif}}p{{{wait}}}</style><p>{WORDS[word]}</p>")


def stays(had, got):
    """Whether the page on show stays when the hub was asked again: `had` and `got` are the version of each, or the word of its note.
    A new name or a pin is no new version, and a page someone is using outlives a hub that is away for a moment."""
    return isinstance(had, int) and got in (had, "away")


def fetched(artifact, opener=urllib.request.urlopen):
    """The page of its newest version and that version, or the line that stands there instead and its word. Never raises."""
    try:
        cfg = busy.config()
        request = urllib.request.Request(f"{cfg['hub_url'].rstrip('/')}/v1/artifacts/{artifact}/page", headers={"X-Diablo-Token": cfg["hub_token"]})
        with opener(request, timeout=WAIT_S) as reply:
            found = json.loads(reply.read(MOST))
        page, version = found["page"], int(found["version"])
        return (page, version) if page.strip() else (note("empty"), "empty")
    except urllib.error.HTTPError as error:
        word = "gone" if error.code == 404 else "failed"
    except OSError:
        word = "away"
    except Exception:
        word = "failed"
    return note(word), word
