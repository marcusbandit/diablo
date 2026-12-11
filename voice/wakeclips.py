"""The recordings of each name that the Voice page lists, plays and deletes.

Two groups per name, both under that name's samples folder and both trained on:
- activation: every wake from everyday use that was really him being called (live-pos), saved
  by the ears with the detector's score beside it (wake.keep_live)
- training: the takes from the guided setup (pos), one name each, numbered in the order they
  were saved. They carry no date: the noise filter rewrites old takes, so their file time lies.

Misfires (live-neg) train as well, as not the name, but are not listed here.
"""

import json
import re

from . import wake

GROUPS = {"activation": wake.LIVE_KINDS["pos"], "training": "pos"}
_ID_RE = re.compile(r"^[0-9]{1,16}$")


def _folder(word, group):
    if group not in GROUPS:
        raise KeyError(group)
    return wake.word_of(word).samples / GROUPS[group]


def path(word, group, clip):
    """The wav of one recording, or None when the name, group or id is unknown or it is gone."""
    try:
        folder = _folder(word, group)
    except KeyError:
        return None
    clip = str(clip or "")
    if not _ID_RE.match(clip):
        return None
    found = folder / f"{clip}.wav"
    return found if found.is_file() else None


def _about(wav):
    try:
        about = json.loads(wav.with_suffix(".json").read_text())
    except (OSError, ValueError):
        return {}
    return about if isinstance(about, dict) else {}


def listed(word, group):
    """Every recording in a group, newest first: id, and for a wake when and its score."""
    folder = _folder(word, group)
    rows = []
    for wav in folder.glob("*.wav"):
        if not wav.stem.isdigit():
            continue
        if group == "activation":
            about = _about(wav)
            row = {"id": wav.stem, "at": about.get("heard_at") or int(wav.stem) / 1000}
            for key in ("score", "voice", "outcome"):
                if about.get(key) is not None:
                    row[key] = about[key]
        else:
            row = {"id": wav.stem, "take": int(wav.stem) + 1}
        rows.append(row)
    return sorted(rows, key=lambda r: int(r["id"]), reverse=True)


def all_listed(word):
    return {group: listed(word, group) for group in GROUPS}


def delete(word, group, clip):
    """Removes one recording and what was noted about it. True when it was there."""
    found = path(word, group, clip)
    if found is None:
        return False
    found.unlink(missing_ok=True)
    found.with_suffix(".json").unlink(missing_ok=True)
    return True
