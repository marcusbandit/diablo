"""How long and how often each of his drawings has been on screen, per persona: the orb's tally
(presence/faceuse.js) that diablo-presence adds to ~/.local/state/diablo/face-usage.json every
minute. `diablo-ears faces` prints it, every drawing listed, the ones never shown included: that is
where a drawn face that never comes up shows. Those of their own heads are counted from the persona's `drawnSince` on."""
import json
import os
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FACES = REPO / "assets/faces"
USAGE_FILE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "diablo/face-usage.json"
PARTS = {"eyes": "eye looks", "mouths": "mouth shapes", "faces": "whole moods", "drawn": "drawn faces"}
PERSONAS = ["diablo", "milim"]
WHOLE = ["asleep", "resting", "wink"]


def drawings(faces=FACES):
    """Every drawing the orb can show, per part: the folders under eyes/ and mouths/, and the
    moods it shows whole instead of assembling them."""
    def folders(path):
        return sorted(d.name for d in path.iterdir() if d.is_dir()) if path.is_dir() else []
    def head(persona):
        try:
            return list(json.loads((faces / persona / "faces.json").read_text()))
        except (OSError, ValueError):
            return []
    return {"eyes": folders(faces / "eyes"), "mouths": folders(faces / "mouths"),
            "faces": [m for m in WHOLE if (faces / m).is_dir()], "drawn": {persona: head(persona) for persona in PERSONAS}}


def load(path=None):
    try:
        usage = json.loads(Path(path or USAGE_FILE).read_text())
    except (OSError, ValueError):
        usage = None
    return usage if isinstance(usage, dict) and isinstance(usage.get("personas"), dict) else {"since": 0, "updated": 0, "personas": {}}


def named(found, part, persona):
    """The drawings of one part that persona can show."""
    return found[part][persona] if part == "drawn" else found[part]


def rows(usage, persona, part, names):
    """(name, seconds, shows, share of the part's time) for every drawing, longest on screen first."""
    seen = ((usage.get("personas") or {}).get(persona) or {}).get(part) or {}
    total = sum(v.get("ms", 0) for v in seen.values()) or 1
    out = [(name, seen.get(name, {}).get("ms", 0) / 1000, seen.get(name, {}).get("shows", 0),
            seen.get(name, {}).get("ms", 0) / total) for name in sorted(set(names) | set(seen))]
    return sorted(out, key=lambda r: (-r[1], r[0]))


def drawn_since(usage, persona):
    """When the drawings of persona's own head were first counted, or None."""
    own = ((usage.get("personas") or {}).get(persona) or {}).get("drawnSince")
    # A date for the whole tally is from when only Milim had drawings.
    return own or (usage.get("drawnSince") if persona == "milim" else None)


def span(seconds):
    if seconds >= 3600:
        return f"{seconds / 3600:.1f} h"
    if seconds >= 60:
        return f"{seconds / 60:.1f} min"
    return f"{seconds:.0f} s"


def text(usage, faces=FACES):
    found = drawings(faces)
    since = usage.get("since") or 0
    lines = [f"counted since {time.strftime('%Y-%m-%d %H:%M', time.localtime(since))}" if since else "nothing counted yet"]
    for persona in PERSONAS:
        lines.append("")
        lines.append(persona.capitalize())
        for part, label in PARTS.items():
            from_ = drawn_since(usage, persona) if part == "drawn" else None
            lines.append(f"  {label}" + (f", since {time.strftime('%Y-%m-%d %H:%M', time.localtime(from_))}" if from_ else ""))
            for name, seconds, shows, share in rows(usage, persona, part, named(found, part, persona)):
                lines.append(f"    {name:14} {share * 100:5.1f}%  {span(seconds):>9}  {shows:6d} times" if shows or seconds
                             else f"    {name:14}   never")
    return "\n".join(lines) + "\n"


def cli(args):
    if args and args != ["--json"]:
        print("usage: diablo-ears faces [--json]")
        return 1
    usage = load()
    if args == ["--json"]:
        found = drawings()
        print(json.dumps({"since": usage.get("since"), "updated": usage.get("updated"),
                          "drawn_since": {p: drawn_since(usage, p) for p in PERSONAS}, "personas": {
            p: {part: [{"name": n, "seconds": round(s, 1), "shows": c, "share": round(sh, 4)}
                       for n, s, c, sh in rows(usage, p, part, named(found, part, p))] for part in PARTS} for p in PERSONAS}}, indent=2))
        return 0
    print(text(usage), end="")
    return 0
